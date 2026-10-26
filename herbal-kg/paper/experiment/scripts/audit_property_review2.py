"""性质关系审核表能否升为金标准：总体规模、样本重叠、错误明细、是否已落到 BIO。"""
import json
import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3]
PROPERTY_PHRASE = re.compile(
    r"(?:微)?[甘辛苦酸咸涩淡]+(?:[、，,]\s*(?:微)?[甘辛苦酸咸涩淡]+)*"
    r"\s*[；;，,、]?\s*(?:(?:大|小|微)?[温热平凉寒])?"
    r"\s*[；;，,、]?\s*(?:无\s*毒|有\s*(?:大\s*|小\s*|微\s*)?毒|(?:大|小|微)\s*毒)?"
)


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def complete_property_text(source_text, start, end, fallback):
    for m in PROPERTY_PHRASE.finditer(source_text):
        if m.start() < end and m.end() > start:
            return m.group().strip()
    return fallback


# ---------- 1. 抽样总体 ----------
print("=" * 76)
print("1. 抽样总体（export 脚本口径：按 (herb, property) 去重）")
tasks = load(ROOT / "prelabeled_labelstudio.json")
relations, seen = [], set()
for task in tasks:
    data = task.get("data", {})
    meta = data.get("meta", {})
    if isinstance(meta, str):
        meta = json.loads(meta)
    herb = str(meta.get("name", "")).strip()
    if not herb:
        continue
    src = str(data.get("text", ""))
    for ann in task.get("annotations") or task.get("predictions") or []:
        for r in ann.get("result", []):
            v = r.get("value", {})
            if "PROPERTY" not in v.get("labels", []):
                continue
            raw = str(v.get("text", "")).strip()
            if not raw:
                continue
            s = max(0, min(len(src), int(v.get("start", 0))))
            e = max(s, min(len(src), int(v.get("end", 0))))
            prop = complete_property_text(src, s, e, raw)
            k = (herb, prop)
            if k in seen:
                continue
            seen.add(k)
            relations.append({"herb": herb, "property": prop,
                              "section": meta.get("section", "")})
print(f"  可抽样去重关系总数 N = {len(relations)}")
print(f"  涉及药材 = {len({r['herb'] for r in relations})}")
N = len(relations)
for n in (100, 300, 500):
    print(f"    {n} 例覆盖率 = {n / N * 100:.1f}%")

# ---------- 2. 三批样本 ----------
print("\n" + "=" * 76)
print("2. 三批审核表：样本重叠与判定约定")
SHEETS = {
    "100例补全": "随机药材性质关系审核_性质更正补全.xlsx",
    "500例补全": "随机药材性质关系审核_500例_药性更正补全.xlsx",
    "300例补全": "随机药材性质关系审核_300例_药性更正补全.xlsx",
}
batches = {}
for tag, fn in SHEETS.items():
    ws = load_workbook(ROOT / fn, read_only=True, data_only=True).active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    rows = [r for r in rows if any(c not in (None, "") for c in r)]
    recs = []
    for r in rows:
        recs.append({
            "seq": r[0], "herb": str(r[1] or "").strip(),
            "property": str(r[3] or "").strip(),
            "verdict": str(r[6] or "").strip(),
            "note": str(r[7] or "").strip(),
        })
    batches[tag] = recs
    vc = Counter(x["verdict"] or "<未填>" for x in recs)
    print(f"  {tag:<10} 行数={len(recs):<4} 判定分布={dict(vc)}")

keys = {t: {(x["herb"], x["property"]) for x in v} for t, v in batches.items()}
print("\n  样本重叠:")
for a in keys:
    for b in keys:
        if a < b:
            print(f"    {a} ∩ {b} = {len(keys[a] & keys[b])}")

# ---------- 3. 错误明细与错误类型 ----------
print("\n" + "=" * 76)
print("3. 判定为错误的记录明细")
for tag, recs in batches.items():
    errs = [x for x in recs if x["verdict"].startswith("错误")]
    oks = [x for x in recs if x["verdict"] == "正确"]
    blank = [x for x in recs if not x["verdict"]]
    print(f"\n  --- {tag} ---  错误={len(errs)}  正确={len(oks)}  未填={len(blank)}")
    if errs:
        rate = len(errs) / (len(errs) + len(oks)) * 100 if (errs or oks) else 0
        print(f"      已判定样本错误率 = {len(errs)}/{len(errs)+len(oks)} = {rate:.1f}%")
    for x in errs[:4]:
        print(f"      · {x['herb']} / {x['property']}")
        print(f"        备注: {x['note'][:90]}")

# 备注归类
print("\n" + "=" * 76)
print("4. 错误类型归类（据备注关键词，合并全部已填错误）")
allerr = [x for t, recs in batches.items() for x in recs if x["verdict"].startswith("错误")]
print(f"  全部错误记录（含跨批重复）= {len(allerr)}，唯一 (药材,性质) = {len({(x['herb'],x['property']) for x in allerr})}")
PATTERNS = {
    "截断/残缺(漏记寒热温凉或毒性)": ("截断", "残缺", "截"),
    "误取同栏附药": ("附药", "同栏", "同条目"),
    "误取别家异说/《别录》": ("异说", "别录", "大明", "诸家", "主述"),
    "坐标/跨度错误": ("坐标", "跨度", "位置"),
}
cnt = Counter()
for x in allerr:
    note = x["note"]
    hit = False
    for label, kws in PATTERNS.items():
        if any(k in note for k in kws):
            cnt[label] += 1
            hit = True
            break
    if not hit:
        cnt["其他/未分类"] += 1
for k, v in cnt.most_common():
    print(f"    {k:<28} {v}")

# ---------- 5. 是否已落到 corrected_bio ----------
print("\n" + "=" * 76)
print("5. 这些修正是否已写入 corrected_bio.json")
cb = load(ROOT / "corrected_bio.json")
by_herb = {}
for r in cb:
    by_herb.setdefault(r["meta"].get("name", ""), []).append(r)


def has_property_span(rec, prop):
    chars = rec["chars"]
    labels = rec["labels"]
    norm_target = "".join(prop.split())
    if not norm_target:
        return False
    pos = [i for i, c in enumerate(chars) if not c.isspace()]
    norm_src = "".join(chars[i] for i in pos)
    off = norm_src.find(norm_target)
    while off >= 0:
        s = pos[off]
        e = pos[off + len(norm_target) - 1] + 1
        if labels[s] == "B-PROPERTY" and all(l == "I-PROPERTY" for l in labels[s + 1:e]):
            return True
        off = norm_src.find(norm_target, off + 1)
    return False


found = notfound = noherb = 0
miss = []
for tag, recs in batches.items():
    for x in recs:
        if not x["verdict"].startswith("错误"):
            continue
        recs_h = by_herb.get(x["herb"])
        if not recs_h:
            noherb += 1
            continue
        if any(has_property_span(r, x["property"]) for r in recs_h):
            found += 1
        else:
            notfound += 1
            miss.append((tag, x["herb"], x["property"]))

print(f"  更正后的性质在 corrected_bio 中已标为 PROPERTY: {found}")
print(f"  未找到: {notfound}   该药材不在 BIO: {noherb}")
if miss:
    print("  未落地样例:")
    for m in miss[:8]:
        print(f"    [{m[0]}] {m[1]} / {m[2]}")

# ---------- 6. 关键：439 条"正确"是否可利用 ----------
print("\n" + "=" * 76)
print("6. 判定为「正确」的记录 —— 最被浪费的金标资产")
b500 = batches["500例补全"]
oks = [x for x in b500 if x["verdict"] == "正确"]
ok_found = sum(1 for x in oks if any(has_property_span(r, x["property"]) for r in by_herb.get(x["herb"], [])))
print(f"  500例中判定「正确」= {len(oks)} 条")
print(f"  其中 corrected_bio 里该性质已被标为 PROPERTY: {ok_found} ({ok_found/len(oks)*100:.1f}%)")
print("  → 这些是经人工确认的正样本，可直接作为关系级金标正例")
