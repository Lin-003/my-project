"""C 步验收：逐条核对 corrected_bio_v2 是否落实金标，且未破坏其他实体。

定位逻辑与修复脚本共用 property_gold_common，确保两边判据一致。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from property_gold_common import (  # noqa: E402
    build_index, find_spans, label_ok, property_spans, resolve_match,
)

ROOT = Path(__file__).resolve().parents[3]
GOLD = ROOT / "论文研究" / "experiment" / "gold"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def nonprop(labels):
    return [t for t in labels if t not in ("O", "B-PROPERTY", "I-PROPERTY")]


def bio_errors(labels):
    errs = 0
    for i, t in enumerate(labels):
        if t.startswith("I-"):
            prev = labels[i - 1] if i else "O"
            if prev not in ("I-" + t[2:], "B-" + t[2:]):
                errs += 1
    return errs


v1 = load(ROOT / "corrected_bio.json")
v2 = load(ROOT / "corrected_bio_v2.json")
gold = load(GOLD / "property_relation_gold_v1.json")["records"]
print(f"v1={len(v1)} 条  v2={len(v2)} 条  金标={len(gold)} 条")

print("\n[1] 结构与内容不变性")
print(f"  记录数一致: {len(v1) == len(v2)}")
print(f"  chars 全等: {all(a['chars'] == b['chars'] for a, b in zip(v1, v2))}"
      f"    meta 全等: {all(a['meta'] == b['meta'] for a, b in zip(v1, v2))}")
diff_recs = [i for i, (a, b) in enumerate(zip(v1, v2)) if a["labels"] != b["labels"]]
print(f"  标签被改动的记录: {len(diff_recs)}")

print("\n[2] 非 PROPERTY 标签是否被误改")
bad = [i for i in diff_recs if nonprop(v1[i]["labels"]) != nonprop(v2[i]["labels"])]
print(f"  非 PROPERTY 标签发生变化的记录: {len(bad)}  {'OK' if not bad else '!! 异常'}")

print("\n[3] BIO 序列合法性")
e1 = sum(bio_errors(r["labels"]) for r in v1)
e2 = sum(bio_errors(r["labels"]) for r in v2)
print(f"  非法 I- 起始 v1={e1}  v2={e2}  {'OK' if e2 <= e1 else '!! 恶化'}")

print("\n[4] PROPERTY 实体跨度变化")
s1 = sum(len(property_spans(r["labels"])) for r in v1)
s2 = sum(len(property_spans(r["labels"])) for r in v2)
l1 = sum(e - s for r in v1 for s, e in property_spans(r["labels"]))
l2 = sum(e - s for r in v2 for s, e in property_spans(r["labels"]))
print(f"  跨度数 v1={s1} v2={s2} ({s2 - s1:+d})   覆盖字符 v1={l1} v2={l2} ({l2 - l1:+d})")

print("\n[5] 金标逐条落实核对")
idx2 = build_index(v2)
idx1 = build_index(v1)
ok, fails = Counter(), []
for g in gold:
    if g["verdict"] == "error_no_correction":
        ok["skip_no_correction"] += 1
        continue
    match, nmatch, how = resolve_match(v2, idx2, g["herb"], g["property_gold"], g["source"])
    if match is None:
        ok["unresolved_" + how] += 1
        fails.append((g["relation_id"], g["herb"], g["property_gold"], f"定位失败({how}, {nmatch}处)"))
        continue
    i, s, e = match
    if label_ok(v2[i]["labels"], s, e):
        ok["gold_span_present"] += 1
        if how in ("section", "unlabeled"):
            ok["  (消歧后落实)"] += 1
    else:
        ok["gold_span_missing"] += 1
        fails.append((g["relation_id"], g["herb"], g["property_gold"], "跨度未标为 PROPERTY"))

for k, v in ok.most_common():
    print(f"  {k:<22} {v}")
print(f"  未落实: {len(fails)}")
for f in fails[:15]:
    print(f"    {f[0]} {f[1]} / {f[2]} -> {f[3]}")

print("\n[6] 修复类型分解")
kind = Counter()
for g in gold:
    if g["verdict"] == "error_no_correction":
        continue
    match, _, _ = resolve_match(v2, idx2, g["herb"], g["property_gold"], g["source"])
    if match is None:
        continue
    i, s, e = match
    m1 = find_spans(v1[i]["chars"], g["property_gold"])
    if not m1:
        kind["v1 无从定位"] += 1
        continue
    s1, e1 = m1[0]
    before = v1[i]["labels"][s1:e1]
    if all(t == "O" for t in before):
        kind["纯漏标（全 O → 已标）"] += 1
    elif label_ok(v1[i]["labels"], s1, e1):
        kind["v1 已完整标注"] += 1
    elif any(t in ("B-PROPERTY", "I-PROPERTY") for t in before):
        kind["跨度截断/残缺 → 已补全"] += 1
    else:
        kind["其他实体重叠"] += 1
for k, v in kind.most_common():
    print(f"  {k:<26} {v}")

print("\n[7] 改动样例目视")
rep = load(GOLD / "corrected_bio_v2_change_report.json")
for ch in rep["changes"][:3]:
    i, (s, e) = ch["record_index"], ch["span"]
    print(f"\n  {ch['herb']} / {ch['section']} / {ch['verdict']} / 经 {ch['resolved_by']}")
    print(f"    原值 {ch['property_original']!r} -> 更正值 {ch['property_gold']!r}")
    lo, hi = max(0, s - 8), min(len(v2[i]["chars"]), e + 8)
    print(f"    上下文: {''.join(v2[i]['chars'][lo:hi])!r}")
    print(f"    v1: {''.join(t[0] if t != 'O' else '·' for t in v1[i]['labels'][lo:hi])}")
    print(f"    v2: {''.join(t[0] if t != 'O' else '·' for t in v2[i]['labels'][lo:hi])}")
