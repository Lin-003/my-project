"""诊断 17 条未落实金标：审核值是否与原文一致（可能仅标点差异）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GOLD = ROOT / "论文研究" / "experiment" / "gold"

PUNCT = str.maketrans({"、": "，", ",": "，", "；": "，", ";": "，", "。": "，", " ": ""})


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def norm_strict(s):
    return "".join(str(s or "").split())


def norm_loose(s):
    return str(s or "").translate(PUNCT).replace("，", "").strip()


v2 = load(ROOT / "corrected_bio_v2.json")
gold = load(GOLD / "property_relation_gold_v1.json")["records"]
by_herb = {}
for i, r in enumerate(v2):
    by_herb.setdefault(str(r["meta"].get("name", "")).strip(), []).append(i)


def find(chars, target, loose=False):
    f = norm_loose if loose else norm_strict
    t = f(target)
    if not t:
        return []
    pos = [i for i, c in enumerate(chars) if not c.isspace()]
    src = "".join(f(chars[i]) for i in pos)
    out, off = [], src.find(t)
    while off >= 0:
        out.append((pos[off], pos[min(off + len(t), len(pos)) - 1] + 1))
        off = src.find(t, off + 1)
    return out


def label_ok(labels, s, e):
    return s < len(labels) and labels[s] == "B-PROPERTY" and all(
        x == "I-PROPERTY" for x in labels[s + 1:e])


problems = []
for g in gold:
    if g["verdict"] == "error_no_correction":
        continue
    herb, pg = g["herb"], g["property_gold"]
    idxs = by_herb.get(herb, [])
    strict = [(i, s, e) for i in idxs for s, e in find(v2[i]["chars"], pg)]
    if len(strict) > 1:
        sec = str(g["source"]).rsplit("·", 1)[-1].strip()
        nar = [m for m in strict if str(v2[m[0]]["meta"].get("section", "")).strip() == sec]
        if len(nar) == 1:
            strict = nar
    if len(strict) == 1 and label_ok(v2[strict[0][0]]["labels"], strict[0][1], strict[0][2]):
        continue
    loose = [(i, s, e) for i in idxs for s, e in find(v2[i]["chars"], pg, loose=True)]
    problems.append((g, strict, loose))

print(f"未落实 {len(problems)} 条\n")
recoverable = 0
for g, strict, loose in problems:
    print(f"{g['relation_id']}  {g['herb']}  / {g['property_original']!r} -> {g['property_gold']!r}")
    print(f"   来源: {g['source']}")
    if len(strict) == 0:
        if len(loose) == 1:
            recoverable += 1
            i, s, e = loose[0]
            print(f"   ★ 严格匹配 0 处，宽松（忽略标点）匹配 1 处 -> {''.join(v2[i]['chars'][s:e])!r} 可救回")
        elif len(loose) > 1:
            print(f"   宽松匹配 {len(loose)} 处，仍需人工")
        else:
            idxs = by_herb.get(g["herb"], [])
            for i in idxs[:3]:
                txt = "".join(v2[i]["chars"])
                if "气味" in str(v2[i]["meta"].get("section", "")):
                    print(f"   原文气味栏: {txt[:90]!r}")
            if not idxs:
                print("   !! 该药材在 BIO 中无任何记录")
    else:
        i, s, e = strict[0]
        print(f"   严格匹配 {len(strict)} 处，跨度文本 {''.join(v2[i]['chars'][s:e])!r}")
        print(f"   当前标签: {v2[i]['labels'][s:e]}")

print(f"\n可用于标点归一化救回: {recoverable} 条")
