"""可插拔智能体：mock（图谱检索式占位）与 llm（OpenAI 兼容流式）。"""
import json
import os
import random
import re
import time
import urllib.request

from ..services import data

DISCLAIMER = "以上为古籍原文摘录与结构化摘要，不作诊疗建议。"

_STOPWORDS = {
    "的", "了", "是", "有", "哪些", "什么", "如何", "怎么", "请问", "一下",
    "本草", "纲目", "治疗", "论述", "方法", "李时珍", "怎样", "为什么",
    "可以", "吗", "呢", "与", "及", "或", "和",
}

_PROCESSING_WORDS = ("炮制", "炮炙", "修治", "炮", "炙", "炒", "煅", "煨", "浸", "蒸", "减毒", "去毒", "制法")
_MERIDIAN_WORDS = ("归经", "入何经", "走何经", "何经")
_ALIAS_WORDS = ("别名", "异名", "又名", "又叫", "别称")
_FORMULA_WORDS = ("附方", "方剂", "配伍", "组成", "配方", "同用")
_PROPERTY_WORDS = ("性味", "气味", "寒热", "有毒", "温凉", "味")
_INDICATION_WORDS = ("主治", "功效", "能治", "治什么", "有什么用", "有何用", "治疗", "作用", "疗何")


def get_adapter():
    """环境变量齐备时启用 llm，否则 mock。"""
    base = os.environ.get("BENCAO_LLM_BASE_URL")
    key = os.environ.get("BENCAO_LLM_API_KEY")
    model = os.environ.get("BENCAO_LLM_MODEL")
    if base and key and model:
        return LLMAdapter(base, key, model)
    return MockAdapter()


def _last_user(session):
    messages = session.get("messages") or []
    for m in reversed(messages):
        if m.get("role") == "user":
            return m.get("content") or ""
    return ""


def _extract_herbs(text):
    found = []
    for name in data.HERB_NAMES_SORTED:
        if name in text:
            found.append(name)
            if len(found) >= 3:
                break
    return found


def _herb_refs(question, context):
    names = _extract_herbs(question)
    if context.get("herb") and context["herb"] in data.HERB_INDEX and context["herb"] not in names:
        names.insert(0, context["herb"])
    return [{"type": "herb", "name": n} for n in names[:3]]


def _chunks(text, lo=8, hi=24):
    i = 0
    n = len(text)
    while i < n:
        size = random.randint(lo, hi)
        yield text[i:i + size]
        i += size


def _has(text, words):
    return any(w in text for w in words)


_FANG_COUNT = re.compile(r"^旧[^，]{0,4}，新[^。]{0,6}。?$")


def _guess_herb(question):
    """问题里没写全名时，用后缀匹配找出最可能的药材（如「扁豆」→「白扁豆」）。"""
    best = None
    for name in data.HERB_INDEX:
        if len(name) >= 3 and name[1:] in question:
            if best is None or len(name) < len(best):
                best = name
    return best


def _keywords(question):
    cleaned = question
    for w in sorted(_STOPWORDS, key=len, reverse=True):
        cleaned = cleaned.replace(w, " ")
    tokens = re.split(r"[\s，。；：？！、（）《》“”\"'?？!！\-,;:.]+", cleaned)
    return [t for t in tokens if len(t) >= 2]


def _classify(question, names):
    """意图判定：反向检索 > 炮制/归经/别名/附方/性味/主治 > 综述。"""
    if not names and _has(question, ("哪些", "什么药", "何种", "何药")) and "治" in question:
        return "reverse"
    if _has(question, _PROCESSING_WORDS):
        return "processing"
    if _has(question, _MERIDIAN_WORDS):
        return "meridian"
    if _has(question, _ALIAS_WORDS):
        return "alias"
    if _has(question, _FORMULA_WORDS):
        return "formula"
    if _has(question, _PROPERTY_WORDS):
        return "property"
    if _has(question, _INDICATION_WORDS):
        return "indication"
    return "summary"


def _reverse_term(question):
    """从「治疗 X 的本草有哪些」里取出 X。"""
    t = question
    for w in ("有哪些", "哪些药", "什么药", "何种", "何药", "本草", "药材", "药物",
              "请问", "可以", "能治", "治疗", "治", "的", "吗", "呢", "？", "?", "。", "，"):
        t = t.replace(w, " ")
    tokens = [x for x in re.split(r"[\s、,;；:：]+", t) if x and x not in _STOPWORDS]
    return tokens[0] if tokens else ""


def _compose(head, quotes):
    parts = [head.strip()]
    if quotes:
        parts.append("原文：" + "".join(f"「{q}」" for q in quotes))
    parts.append(DISCLAIMER)
    return "\n".join(parts)


class MockAdapter:
    """图谱检索式占位智能体：意图 → 结构化栏目 → 结论 + 原文摘录。"""

    name = "mock"
    model = "bencao-graph-retriever"

    def stream(self, session):
        start = time.time()
        yield ("meta", {"adapter": self.name, "model": self.model})
        question = _last_user(session)
        answer, refs = self._build(question, session.get("context") or {})
        yield ("refs", refs)
        for chunk in _chunks(answer):
            yield ("delta", {"text": chunk})
            time.sleep(random.uniform(0.01, 0.03))
        yield ("done", {"elapsed_ms": int((time.time() - start) * 1000), "refs": len(refs)})

    def _build(self, question, context):
        names = _extract_herbs(question)
        if context.get("herb") and context["herb"] in data.HERB_INDEX:
            if context["herb"] not in names:
                names.insert(0, context["herb"])
        intent = _classify(question, names)
        if intent == "reverse":
            term = _reverse_term(question)
            if term:
                return self._reverse_answer(term)
            return self._text_answer(question)
        if not names:
            guess = _guess_herb(question)
            if guess:
                names = [guess]
            else:
                return self._text_answer(question)
        return self._herb_answer(names[:2], intent, question)

    # ------------------------------------------------------------ 单味/两味

    def _herb_answer(self, names, intent, question=""):
        heads, quotes, refs = [], [], []
        for name in names:
            h = data.HERB_INDEX[name]
            refs.append({"type": "herb", "name": name})
            head, picked, extra = self._section(name, h, intent, question)
            heads.append(head)
            for q in picked:
                if len(quotes) < 3:
                    quotes.append(q)
            refs.extend(extra)
        return _compose("".join(heads), quotes), refs

    def _section(self, name, h, intent, question=""):
        """返回 (结论句, 原文摘录列表, 追加引用)。"""
        cat = h.get("category", "")
        where = cat or "本书"
        refs = []

        if intent == "processing":
            pm = data.processing_material(name)
            if pm["source"] == "section":
                steps = data.processing_steps(pm["text"] or " ".join(pm["quotes"]))
                if steps:
                    head = f"《本草纲目》{where}「{name}」条单列【修治】一项，记载了{'、'.join(steps)}等炮制工序。"
                else:
                    head = f"《本草纲目》{where}「{name}」条单列【修治】一项，原文载有炮制工序。"
            elif pm["source"] == "scattered":
                fields = "、".join(f"【{f}】" for f in pm.get("fields", ())) or "【气味】等"
                head = f"本书该条未单列「修治」栏目，{name}的炮制记载散见于{fields}原文。"
            else:
                head = f"本书{where}「{name}」条未单列「修治」栏目，原文亦无明确的炮制记载。"
            if pm.get("line"):
                refs.append({
                    "type": "text",
                    "line": pm["line"],
                    "herb": name,
                    "snippet": data.line_snippet(pm["line"]),
                })
            refs.extend(self._quote_refs(name, 1))
            return head, pm["quotes"][:3], refs

        if intent == "indication":
            text = data.indication_text(h)
            sents = data.sentences(text, 120)
            if sents:
                head = f"《本草纲目》{where}「{name}」条记载其主治为：{sents[0]}"
            else:
                head = f"《本草纲目》{where}「{name}」条未见明确的主治记载。"
            return head, sents[:2], refs + self._quote_refs(name, 2)

        if intent == "property":
            prop = data.property_text(h) or (data.sentences(h.get("气味") or "", 60) or [""])[0]
            sents = data.sentences(h.get("气味") or "", 120)
            if prop:
                head = f"《本草纲目》{where}「{name}」条，{h.get('source') or '历代本草'}所载性味为：{prop}"
            else:
                head = f"《本草纲目》{where}「{name}」条未载性味。"
            if _has(question, ("主治", "功效", "治")):
                ind = data.sentences(data.indication_text(h), 120)
                if ind:
                    head += f"其主治为：{ind[0]}"
            return head, sents[:2], refs + self._quote_refs(name, 1)

        if intent == "alias":
            sents = data.sentences(data.alias_text(h), 120)
            if sents:
                head = f"《本草纲目》{where}「{name}」条的【释名】记载了它的异名与命名由来。"
            else:
                head = f"《本草纲目》{where}「{name}」条未单列『释名』，原文未见异名记载。"
                sents = data.sentences(data.indication_text(h), 120)[:1]
            return head, sents[:2], refs + self._quote_refs(name, 1)

        if intent == "formula":
            sents = [s for s in data.sentences(data.formula_text(h), 120) if not _FANG_COUNT.match(s)]
            if sents:
                head = f"《本草纲目》{where}「{name}」条【附方】共收录 {data.formula_count(h)} 首，可与诸药配伍应用。"
            else:
                head = f"《本草纲目》{where}「{name}」条未收【附方】，原文无配伍记载。"
                sents = data.sentences(data.indication_text(h), 120)[:1]
            return head, sents[:2], refs + self._quote_refs(name, 1)

        if intent == "meridian":
            quotes = data.meridian_quotes(name)
            if h.get("归经"):
                head = f"《本草纲目》{where}「{name}」条载其归经为：{h['归经']}"
            elif quotes:
                head = f"本书该条未单列『归经』栏目，但《发明》等原文论及其归经。"
            else:
                head = f"本书{where}「{name}」条未单列『归经』栏目，原文亦无明确归经论述。"
            return head, quotes[:2], refs + self._quote_refs(name, 1)

        # summary
        prop = data.property_text(h)
        ind = data.sentences(data.indication_text(h), 120)
        head = f"《本草纲目》{where}「{name}」条，{h.get('source') or '历代本草'}所载性味“{prop}”。" if prop \
            else f"《本草纲目》{where}「{name}」条。"
        picked = []
        if prop and len(prop) <= 120:
            picked.append(prop)
        picked.extend(ind[:1])
        if not picked:
            picked = data.sentences(data.alias_text(h), 120)[:1]
        return head, picked[:2], refs + self._quote_refs(name, 2)

    def _quote_refs(self, name, limit):
        out = []
        for quote in data.origin_quotes(name, limit):
            out.append({
                "type": "text",
                "line": quote["line"],
                "herb": name,
                "snippet": quote["text"],
            })
        return out

    # ------------------------------------------------------------ 反向检索

    def _reverse_answer(self, term):
        result = data.reverse_search(term, limit=10)
        items = result["items"]
        if not items:
            return self._text_answer(term)
        listed = "、".join(f"{it['name']}（{it['category'] or it['volume'] or '卷次未详'}）" for it in items)
        head = (
            f"《本草纲目》「主治」项下记载可治{term}的本草共 {result['total']} 种，"
            f"其中 {len(items)} 种为：{listed}。"
        )
        quotes = []
        for it in items[:3]:
            s = (it["sentence"] or "").strip()
            if s:
                quotes.append(f"{it['name']}条：{s}")
        refs = [{"type": "herb", "name": it["name"]} for it in items[:5]]
        for it in items[:2]:
            refs.extend(self._quote_refs(it["name"], 1))
        return _compose(head, [q if "「" in q else q for q in quotes]), refs

    # ------------------------------------------------------------ 原文兜底

    def _text_answer(self, question):
        kws = _keywords(question)
        cands = []
        for token in sorted(kws, key=len, reverse=True):
            for size in range(min(4, len(token)), 1, -1):
                for i in range(len(token) - size + 1):
                    part = token[i:i + size]
                    if part not in cands:
                        cands.append(part)
        result, query = None, None
        for token in cands[:40]:
            probe = data.text_search(token, limit=5, context=50)
            if probe["items"]:
                result, query = probe, token
                break
        if result is None:
            query = kws[0] if kws else (question[:8] if len(question) >= 8 else question)
            result = data.text_search(query, limit=5, context=50)
        hits = result["items"]
        if not hits:
            return (
                "未能在《本草纲目》原文中找到相关内容。"
                "您可以换一个更具体的药材名或症状词，例如“何首乌如何炮制？”“治疗疟疾的本草有哪些？”。"
            ), []
        refs = []
        quotes = []
        for item in hits[:3]:
            refs.append({
                "type": "text",
                "line": item["line"],
                "herb": item.get("herb"),
                "snippet": item["snippet"],
            })
            quotes.append(item["snippet"])
        herbs = []
        for item in hits[:3]:
            h = item.get("herb")
            if h and (query in h or h in query) and h not in herbs:
                herbs.append(h)
        head = f"围绕「{query}」检索《本草纲目》原文，共命中 {result['total']} 处。"
        if herbs:
            head += "相关药材：" + "、".join(herbs) + "。"
        return _compose(head, quotes[:3]), refs


class LLMAdapter:
    """OpenAI 兼容流式 adapter；失败时回退 mock 并写明。"""

    name = "llm"

    def __init__(self, base_url, api_key, model):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def stream(self, session):
        start = time.time()
        yield ("meta", {"adapter": self.name, "model": self.model})
        question = _last_user(session)
        refs = _herb_refs(question, session.get("context") or {})
        yield ("refs", refs)
        started = False
        try:
            for delta in self._llm_stream(session):
                started = True
                yield ("delta", {"text": delta})
            yield ("done", {"elapsed_ms": int((time.time() - start) * 1000), "refs": len(refs)})
        except Exception as exc:
            note = f"（大模型调用失败，已回退本地图谱检索：{exc}）"
            yield ("delta", {"text": note})
            if not started:
                answer, _ = MockAdapter()._build(question, session.get("context") or {})
                for chunk in _chunks(answer):
                    yield ("delta", {"text": chunk})
                    time.sleep(random.uniform(0.01, 0.03))
            yield ("done", {"elapsed_ms": int((time.time() - start) * 1000), "refs": len(refs)})

    def _llm_stream(self, session):
        body = json.dumps({
            "model": self.model,
            "messages": session.get("messages") or [],
            "stream": True,
        }).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    obj = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                choices = obj.get("choices") or []
                if not choices:
                    continue
                content = (choices[0].get("delta") or {}).get("content")
                if content:
                    yield content
