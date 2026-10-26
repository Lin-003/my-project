"""本草纲目用户端数据层：药材 JSON / 原文全文 / 页图清单。"""
import bisect
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

HERBS_JSON = ROOT / "本草纲目.json"
SOURCE_TEXT = ROOT / "本草纲目_完整清洗版.txt"
PAGES_DIR = ROOT / "药材图片待筛选"

SECTIONS_ORDER = [
    "释名", "集解", "正误", "校正", "修治", "气味",
    "主治", "发明", "附方", "附录", "property_completion",
]
BENS = [
    "草部", "水部", "火部", "土部", "金石部", "石部", "谷部", "菜部",
    "果部", "木部", "服器部", "虫部", "鳞部", "介部", "禽部", "兽部", "人部",
]
FEATURED_NAMES = ["甘草", "人参", "何首乌", "黄连", "当归", "黄芪", "枸杞", "茯苓", "柴胡", "半夏"]

HERBS = []
HERB_INDEX = {}
HERB_NAMES_SORTED = []

TEXT = ""
LINES = []
LINE_STARTS = []

HEADING_LINES = []
HERB_HEADING = {}
BODY_SPAN = 90
_BODY_CACHE = {}

VOLUMES = []
TOTAL_PAGES = 0


def load_all():
    """启动时一次性载入全部常驻数据。"""
    global HERBS, HERB_INDEX, HERB_NAMES_SORTED
    global TEXT, LINES, LINE_STARTS, VOLUMES, TOTAL_PAGES
    global HEADING_LINES, HERB_HEADING

    HERBS = json.loads(HERBS_JSON.read_text(encoding="utf-8"))
    HERB_INDEX = {h.get("name", ""): h for h in HERBS}
    HERB_NAMES_SORTED = sorted(
        [n for n in HERB_INDEX if len(n) >= 2], key=len, reverse=True
    )

    raw = SOURCE_TEXT.read_text(encoding="utf-8")
    TEXT = raw.replace("\r\n", "\n").replace("\r", "\n")
    LINES = TEXT.split("\n")
    LINE_STARTS = [0]
    for m in re.finditer("\n", TEXT):
        LINE_STARTS.append(m.end())

    headings = {}
    for i, line in enumerate(LINES):
        s = line.strip()
        if len(s) >= 2 and s in HERB_INDEX:
            headings.setdefault(s, []).append(i + 1)
    HERB_HEADING = headings
    HEADING_LINES = sorted(n for ns in headings.values() for n in ns)
    _BODY_CACHE.clear()

    VOLUMES, TOTAL_PAGES = _scan_pages()


def _scan_pages():
    volumes = {}
    total = 0
    if PAGES_DIR.is_dir():
        for f in PAGES_DIR.glob("*.jpg"):
            m = re.match(r"(vol\d+)_page_(\d+)\.jpg", f.name)
            if not m:
                continue
            vol, page = m.group(1), int(m.group(2))
            volumes.setdefault(vol, []).append(page)
            total += 1
    out = []
    for vol in sorted(volumes):
        pages = [
            {"page": p, "image_url": f"/api/user/classics/{vol}/{p}.jpg", "herb": None}
            for p in sorted(volumes[vol])
        ]
        title = "卷一至卷二十五" if vol == "vol1" else vol
        out.append({"id": vol, "title": title, "pages": pages})
    return out, total


def ben_of(category):
    for b in BENS:
        if (category or "").startswith(b):
            return b
    return ""


def volume_of(category):
    m = re.search(r"第[零一二三四五六七八九十百千]+卷", category or "")
    return m.group(0) if m else ""


def herb_sections(herb):
    """只含有内容的栏目，按契约固定顺序。"""
    out = []
    for key in SECTIONS_ORDER:
        text = herb.get(key)
        if text and str(text).strip():
            out.append({"key": key, "title": key, "text": str(text).strip()})
    return out


def property_text(herb):
    qi = herb.get("气味") or ""
    return qi.split("\n")[0].strip()


def indication_excerpt(herb, maxlen=80):
    text = herb.get("主治")
    if not text:
        qi = herb.get("气味") or ""
        m = re.search(r"【主治】([\s\S]*?)(?:【发明】|【附方】|$)", qi)
        text = m.group(1) if m else ""
    return (text or "").replace("\n", " ").strip()[:maxlen]


def _line_no_of(pos):
    return bisect.bisect_right(LINE_STARTS, pos)


def _line_text(line_no):
    start = LINE_STARTS[line_no - 1]
    end = LINE_STARTS[line_no] if line_no < len(LINE_STARTS) else len(TEXT)
    return TEXT[start:end].rstrip("\n")


def _matches_in_line(line_text, q, cap=20):
    out = []
    p = line_text.find(q)
    while p != -1 and len(out) < cap:
        out.append([p, p + len(q)])
        p = line_text.find(q, p + 1)
    return out


def infer_chapter(line_text):
    """在行内找最长出现的药材名，反推其 category。"""
    for name in HERB_NAMES_SORTED:
        if name in line_text:
            h = HERB_INDEX.get(name)
            return name, h.get("category", "") if h else ""
    return None, ""


# ---------------------------------------------------------------- 正文区定位

SECTION_MARKER = re.compile(
    r"【(释名|集解|正误|校正|修治|气味|主治|发明|附方|附录)】"
)
_BOOK_TITLE = re.compile(r"《[^》]{1,20}》")
_PAREN = re.compile(r"（[^）]{1,40}）")
SNIPPET_CHARS = 56


def is_index_line(line_text):
    """目录 / 异名索引行：书名号密排，或「别名（正名）」式密排索引。"""
    if "∶" in line_text:
        return False
    books = len(_BOOK_TITLE.findall(line_text))
    parens = len(_PAREN.findall(line_text))
    if books >= 2 and parens < 2:
        return True
    if parens >= 3 and line_text.count(" ") >= 6:
        return True
    return False


def herb_body_ranges(name):
    """该药材正文区行号区间：以独占一行的药名为锚，到下一个药材标题为止。"""
    if name in _BODY_CACHE:
        return _BODY_CACHE[name]
    out = []
    for h in HERB_HEADING.get(name, ()):
        i = bisect.bisect_right(HEADING_LINES, h)
        limit = HEADING_LINES[i] - 1 if i < len(HEADING_LINES) else len(LINES)
        out.append((h, min(limit, h + BODY_SPAN)))
    _BODY_CACHE[name] = out
    return out


def in_body(name, line_no):
    return any(a <= line_no <= b for a, b in herb_body_ranges(name))


def herb_body_lines(name):
    out = []
    for a, b in herb_body_ranges(name):
        out.extend((n, _line_text(n)) for n in range(a, min(b, len(LINES)) + 1))
    return out


def line_snippet(line_no, limit=SNIPPET_CHARS):
    """某一行的短片段，供引用 chip 使用。"""
    if line_no is None or line_no < 1 or line_no > len(LINES):
        return ""
    text = _line_text(line_no)
    return text[:limit] + ("…" if len(text) > limit else "")


# ---------------------------------------------------------------- 结构化栏目

def sentences(text, maxlen=120):
    """按句读切句，去掉过短残片与纯目录句。"""
    out = []
    for part in re.split(r"(?<=[。！？；])", str(text or "")):
        s = part.replace("\n", " ").strip()
        if len(s) < 4 or is_index_line(s):
            continue
        out.append(s[:maxlen])
    return out


def indication_text(herb):
    """主治：优先独立字段，其次从「气味」里按【主治】标记切出。"""
    text = (herb.get("主治") or "").strip()
    if text:
        return text
    qi = herb.get("气味") or ""
    m = re.search(r"【主治】([\s\S]*?)(?:【发明】|【附方】|【附录】|$)", qi)
    return (m.group(1) if m else "").strip()


def alias_text(herb):
    return (herb.get("释名") or "").strip()


def formula_text(herb):
    return (herb.get("附方") or "").strip()


_PROC_VERBS = ("浸", "蒸", "晒", "曝", "切", "焙", "炙", "炒", "制", "煅", "炮", "刮", "锉",
               "捣", "飞", "煮", "烧", "淬", "研")


def _score_processing(sentence):
    hits = sum(1 for v in _PROC_VERBS if v in sentence)
    return hits * 2 + (1 if "九蒸九晒" in sentence else 2)


def processing_material(name):
    """炮制材料：JSON【修治】→ 原文正文区【修治】→ 散见句；如实标注缺栏目。"""
    h = HERB_INDEX.get(name)
    if not h:
        return {"source": "none", "quotes": [], "line": None, "text": ""}
    direct = (h.get("修治") or "").strip()
    if direct:
        return {
            "source": "section",
            "quotes": _pick_quotes(sentences(direct), 3),
            "line": None,
            "text": direct,
        }
    seg, started, start_line = [], False, None
    for line_no, text in herb_body_lines(name):
        if not started:
            pos = text.find("【修治】")
            if pos < 0:
                continue
            started, start_line = True, line_no
            text = text[pos + len("【修治】"):]
        elif text.startswith("【") or SECTION_MARKER.search(text):
            break
        seg.append(text)
        if sum(len(t) for t in seg) > 700:
            break
    if seg:
        body = " ".join(t.strip() for t in seg if t.strip())
        return {
            "source": "section",
            "quotes": _pick_quotes(sentences(body), 3),
            "line": start_line,
            "text": body,
        }
    # 本书该条未单列「修治」：从气味/集解/附方里抽取含炮制动作的完整句子
    quotes, fields = [], []
    for key in ("气味", "集解", "附方", "发明"):
        raw = (h.get(key) or "").strip()
        if not raw:
            continue
        cand = [s for s in sentences(raw) if any(v in s for v in _PROC_VERBS)]
        if cand:
            fields.append(key)
            quotes.extend(cand)
    return {
        "source": "scattered" if quotes else "none",
        "quotes": _pick_quotes(quotes, 3),
        "line": None,
        "text": "",
        "fields": fields,
    }


def _pick_quotes(cands, limit):
    if not cands:
        return []
    ranked = sorted(
        enumerate(cands), key=lambda p: (-_score_processing(p[1]), p[0])
    )[:limit]
    return [cands[i] for i, _ in sorted(ranked)]


def processing_steps(text):
    """从原文中检出实际出现的炮制工序词，按出现顺序、并收尾于九蒸九晒（不臆造）。"""
    vocab = [
        ("竹刀刮去粗皮", "竹刀刮去粗皮"),
        ("去皮", "去皮"),
        ("浸", "浸洗"),
        ("蒸", "蒸制"),
        ("炒", "炒制"),
        ("炙", "炙制"),
        ("焙", "焙干"),
        ("煅", "煅制"),
        ("炮", "炮制"),
        ("捣", "捣研"),
        ("飞", "水飞"),
        ("煮", "煮制"),
        ("烧", "烧制"),
        ("淬", "淬制"),
        ("曝", "曝晒"),
    ]
    found = []
    for needle, label in vocab:
        pos = text.find(needle)
        if pos >= 0 and label not in [x[1] for x in found]:
            found.append((pos, label))
    found.sort()
    out = [label for _, label in found][:3]
    if "九蒸九晒" in text:
        out.append("九蒸九晒")
    return out


def reverse_search(term, limit=10):
    """反向检索：遍历 1601 条的「主治」（含气味内【主治】）找含 term 的药材。"""
    items = []
    if not term:
        return {"total": 0, "items": []}
    for h in HERBS:
        text = indication_text(h)
        if not text or term not in text:
            continue
        sent = next((s for s in sentences(text) if term in s), text[:60])
        cat = h.get("category", "")
        items.append({
            "name": h.get("name", ""),
            "category": cat,
            "volume": volume_of(cat),
            "sentence": sent,
        })
    return {"total": len(items), "items": items[:limit]}


_MERIDIAN = re.compile(
    r"(足|手)(太阴|少阴|厥阴|太阳|少阳|阳明)|入(气|血)分|入[太厥少阴太阳明]{2}经"
)


def meridian_quotes(name):
    """归经：本书无该栏目时，返回 发明/集解 中的相关原句。"""
    h = HERB_INDEX.get(name)
    if not h:
        return []
    for key in ("发明", "集解", "气味"):
        raw = (h.get(key) or "").strip()
        if not raw:
            continue
        hits = [s for s in sentences(raw) if _MERIDIAN.search(s)]
        if hits:
            return hits[:2]
    return []


def _line_hits(q):
    out = []
    seen = set()
    pos = 0
    n = len(q)
    while True:
        idx = TEXT.find(q, pos)
        if idx < 0:
            break
        line_no = _line_no_of(idx)
        if line_no not in seen:
            seen.add(line_no)
            out.append(line_no)
        pos = idx + n
    return out


def _snippet_of(line_text, matches, context):
    """≤60 字的片段（含省略号），只保留落在片段内的 matches，保证高亮精确。"""
    total = len(line_text)
    first = matches[0]
    if total <= SNIPPET_CHARS:
        return line_text, [[m[0], m[1]] for m in matches]
    span = min(first[1] - first[0], SNIPPET_CHARS)
    left = min(max(context, 0), max(0, (SNIPPET_CHARS - span) // 2))
    start = max(0, first[0] - left)
    end = min(total, start + SNIPPET_CHARS)
    start = max(0, min(start, first[0]))
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < total else ""
    snippet = prefix + line_text[start:end] + suffix
    shift = len(prefix) - start
    rel = [[m[0] + shift, m[1] + shift] for m in matches if start <= m[0] and m[1] <= end]
    return snippet, rel


def _line_score(line_text, line_no, q):
    """正文命中优先于目录命中：正文区 > 栏目标记 > 普通行；目录行重罚。"""
    score = 0.0
    if q in HERB_INDEX and in_body(q, line_no):
        score += 3.0
    if SECTION_MARKER.search(line_text):
        score += 2.0
    if line_text.strip() == q:
        score += 0.2
    if len(line_text) >= 30:
        score += 0.4
    if is_index_line(line_text):
        score -= 6.0
    return score


def text_search(q, limit=10, context=60):
    if not q:
        return {"total": 0, "items": []}
    hits = _line_hits(q)
    scored = sorted(
        (((_line_score(_line_text(n), n, q)), n) for n in hits),
        key=lambda p: (-p[0], p[1]),
    )
    items = []
    for score, line_no in scored[:limit]:
        line_text = _line_text(line_no)
        matches = _matches_in_line(line_text, q)
        snippet, rel = _snippet_of(line_text, matches, context)
        if q in HERB_INDEX and q in line_text:
            herb, chapter = q, HERB_INDEX[q].get("category", "")
        else:
            herb, chapter = infer_chapter(line_text)
        items.append({
            "line": line_no, "chapter": chapter, "snippet": snippet,
            "matches": rel, "herb": herb, "score": round(score, 2),
        })
    return {"total": len(hits), "items": items}


def _quote_item(line_text, q, context=40):
    matches = _matches_in_line(line_text, q, cap=10)
    if not matches:
        return None
    s = max(0, matches[0][0] - context)
    e = min(len(line_text), matches[-1][1] + context)
    text = line_text[s:e]
    prefix = "…" if s > 0 else ""
    suffix = "…" if e < len(line_text) else ""
    text = prefix + text + suffix
    adj = len(prefix)
    return {"text": text, "matches": [[m[0] - s + adj, m[1] - s + adj] for m in matches]}


def origin_quotes(name, limit=3):
    """原文命中片段；正文区优先，纯目录/索引行跳过。"""
    h = HERB_INDEX.get(name)
    if not h:
        return []
    cat = h.get("category", "")
    scored = []
    seen = set()
    pos = 0
    n = len(name)
    while True:
        idx = TEXT.find(name, pos)
        if idx < 0:
            break
        line_no = _line_no_of(idx)
        pos = idx + n
        if line_no in seen:
            continue
        seen.add(line_no)
        line_text = _line_text(line_no)
        item = _quote_item(line_text, name)
        if not item or is_index_line(line_text):
            continue
        score = 3.0 if in_body(name, line_no) else 0.0
        if SECTION_MARKER.search(line_text):
            score += 1.0
        _, chapter = infer_chapter(line_text)
        scored.append((-score, line_no, {"line": line_no, "chapter": chapter or cat, **item}))
    scored.sort(key=lambda p: (p[0], p[1]))
    return [x[2] for x in scored[:limit]]


def search_herbs(q="", ben=None, limit=20, offset=0):
    rows = []
    for h in HERBS:
        name = h.get("name", "")
        cat = h.get("category", "")
        if ben and ben_of(cat) != ben:
            continue
        if not q:
            rows.append((name, h, []))
            continue
        matched = []
        for field in ("name", "释名", "气味", "主治", "附方", "集解"):
            val = h.get(field)
            if val and q in str(val):
                matched.append(field)
        if matched:
            rows.append((name, h, matched))

    if not q:
        rows.sort(key=lambda r: r[0])
    else:
        def _key(r):
            name, _h, matched = r
            if name == q:
                return (0, name)
            if name.startswith(q):
                return (1, name)
            if "name" in matched:
                return (2, name)
            return (3, name)
        rows.sort(key=_key)

    total = len(rows)
    items = []
    for name, h, matched in rows[offset:offset + limit]:
        cat = h.get("category", "")
        items.append({
            "name": name,
            "category": cat,
            "ben": ben_of(cat),
            "volume": volume_of(cat),
            "source": h.get("source", "") or "",
            "property": property_text(h),
            "indication_excerpt": indication_excerpt(h),
            "has_formula": bool((h.get("附方") or "").strip()),
            "matched": matched if q else [],
        })
    return {"total": total, "mode": "json", "items": items}


def _count_formulas(h):
    fang = h.get("附方")
    if not fang:
        return 0
    lines = [x.strip() for x in str(fang).split("\n") if x.strip()]
    if lines and re.match(r"^旧", lines[0]):
        return len(lines) - 1
    return len(lines)


def formula_count(h):
    """供智能体引用的附方条数。"""
    return _count_formulas(h)


def _neighbors(name, ben, cap=6):
    out = []
    for h in HERBS:
        other = h.get("name", "")
        if other == name or ben_of(h.get("category", "")) != ben:
            continue
        out.append({"name": other, "category": h.get("category", "")})
        if len(out) >= cap:
            break
    return out


def herb_detail(name, graph):
    """graph 为带 subgraph(name, depth, limit) 的图谱服务。"""
    h = HERB_INDEX.get(name)
    if not h:
        return None
    cat = h.get("category", "")
    ben = ben_of(cat)
    sections = herb_sections(h)
    neighbors = _neighbors(name, ben)
    graph_data = graph.subgraph(name, depth=1, limit=60)
    return {
        "name": name,
        "category": cat,
        "ben": ben,
        "volume": volume_of(cat),
        "source": h.get("source", "") or "",
        "sections": sections,
        "origin_quotes": origin_quotes(name, 3),
        "stats": {
            "chars": sum(len(s["text"]) for s in sections),
            "formulas": _count_formulas(h),
            "sections": len(sections),
        },
        "neighbors": neighbors,
        "graph": {
            "mode": graph_data["mode"],
            "nodes": graph_data["nodes"],
            "edges": graph_data["edges"],
        },
        "related": [{"name": n["name"], "reason": f"同部（{ben}）"} for n in neighbors],
        "illustration": {"url": "/api/user/classics/vol1/7.jpg", "note": "金陵版书影（示例页）"},
    }


def overview(graph_edges=0):
    cat_set = set()
    ben_counts = Counter()
    ben_vols = {}
    formula_count = 0
    for h in HERBS:
        cat = h.get("category", "")
        cat_set.add(cat)
        b = ben_of(cat)
        ben_counts[b] += 1
        ben_vols.setdefault(b, set()).add(volume_of(cat))
        if (h.get("附方") or "").strip():
            formula_count += 1

    bens = []
    for b in BENS:
        if ben_counts.get(b):
            bens.append({
                "name": b,
                "count": ben_counts[b],
                "volumes": sorted(v for v in ben_vols.get(b, set()) if v),
            })

    featured = []
    for name in FEATURED_NAMES[:5]:
        h = HERB_INDEX.get(name)
        if not h:
            continue
        excerpt = ""
        for key in ("释名", "集解", "气味", "主治"):
            val = h.get(key)
            if val and str(val).strip():
                excerpt = str(val).replace("\n", " ").strip()[:60]
                break
        featured.append({"name": name, "category": h.get("category", ""), "excerpt": excerpt})

    return {
        "title": "本草纲目 · 本草知识门户",
        "metrics": {
            "herbs": len(HERBS),
            "categories": len(cat_set),
            "bens": len(bens),
            "formulas": formula_count,
            "relations": graph_edges,
            "text_chars": len(TEXT),
        },
        "bens": bens,
        "featured": featured,
        "starter_questions": [
            "李时珍如何论述何首乌的炮制方法？",
            "治疗疟疾的本草有哪些？",
            "甘草在《本草纲目》中的性味与主治是什么？",
            "人参有哪些别名与产地记载？",
            "黄连与黄芩在附方中如何配伍使用？",
        ],
    }


def recommend(seen="", limit=6):
    seen_set = {x for x in (seen or "").split(",") if x}
    items = []
    used = set(seen_set)

    seen_bens = []
    for name in seen_set:
        h = HERB_INDEX.get(name)
        if h:
            seen_bens.append((name, ben_of(h.get("category", ""))))

    for src_name, b in seen_bens:
        for h in HERBS:
            name = h.get("name", "")
            if name in used or ben_of(h.get("category", "")) != b:
                continue
            used.add(name)
            items.append({
                "name": name,
                "reason": f"与「{src_name}」同部（{b}）",
                "category": h.get("category", ""),
            })
            if len(items) >= limit:
                return {"items": items}

    for name in FEATURED_NAMES:
        h = HERB_INDEX.get(name)
        if not h or name in used:
            continue
        used.add(name)
        items.append({"name": name, "reason": "精选常用本草", "category": h.get("category", "")})
        if len(items) >= limit:
            break
    return {"items": items}
