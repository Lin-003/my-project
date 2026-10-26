"""第二轮审核：重复样本、标签体系口径、切分脚本、标注规范、异常栏目。"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPLITS = ROOT / "论文研究" / "experiment" / "splits"


def load(p):
    with p.open(encoding="utf-8") as f:
        return json.load(f)


def section(t):
    print(f"\n{'=' * 70}\n{t}\n{'=' * 70}")


txt = lambda r: "".join(r["chars"]) if "chars" in r else r["data"]["text"]

test = load(SPLITS / "test_review_source.json")
val = load(SPLITS / "validation_silver.json")
train = load(SPLITS / "train_silver.json")

# ---------- 1. test 内部 21 条重复文本 ----------
section("1. test 内部重复文本（同一文本多个 sample_id）")
buckets = defaultdict(list)
for r in test:
    buckets[txt(r)].append(r["meta"])
dups = {k: v for k, v in buckets.items() if len(v) > 1}
print(f"  重复文本种类: {len(dups)}，涉及记录 {sum(len(v) for v in dups.values())} 条")
for k, v in list(dups.items())[:10]:
    names = [(m["name"], m["section"], m["sample_id"]) for m in v]
    print(f"  · {k[:40]!r} ×{len(v)}")
    for n in names:
        print(f"      name={n[0]} section={n[1]} id={n[2]}")
    if len(dups) > 10:
        pass

# 同一 (name, section) 重复
pairs = Counter((r["meta"]["name"], r["meta"]["section"]) for r in test)
print(f"\n  重复的 (药材, section) 组合: {sum(1 for c in pairs.values() if c > 1)} 组")
for k, c in pairs.most_common(5):
    if c > 1:
        print(f"      {k} ×{c}")

# ---------- 2. 异常栏目样本内容 ----------
section("2. 校勘类栏目（附录/校正/正误/修治）样本 —— 是否适合做 NER 金标")
for sec in ("校正", "正误", "附录", "修治"):
    rows = [r for r in test if r["meta"]["section"] == sec]
    print(f"\n  --- {sec} ({len(rows)} 条) ---")
    for r in rows[:2]:
        print(f"      [{r['meta']['name']}] {txt(r)[:110]!r}")

# ---------- 3. 极短样本 ----------
section("3. 极短样本（<10 字符）")
short = sorted([r for r in test if len(txt(r)) < 10], key=lambda r: len(txt(r)))
print(f"  共 {len(short)} 条，全部列出:")
for r in short[:20]:
    print(f"      {len(txt(r)):>3}字 [{r['meta']['section']}] {txt(r)!r}")

# ---------- 4. 空白/异常字符 ----------
section("4. 文本质量")
blank = [r for r in test if not txt(r).strip()]
ws = [r for r in test if txt(r) != txt(r).strip()]
ctrl = [r for r in test if any(ord(c) < 32 and c not in "\n\t" for c in txt(r))]
print(f"  全空白: {len(blank)}   首尾含空白: {len(ws)}   含异常控制字符: {len(ctrl)}")
avg = sum(len(txt(r)) for r in test) / len(test)
print(f"  总字符数: {sum(len(txt(r)) for r in test):,}   平均: {avg:.1f}")

# ---------- 5. labeled vs corrected 差异 ----------
section("5. labeled_bio.json vs corrected_bio.json（划分源 vs 项目金标口径）")
lb, cb = load(ROOT / "labeled_bio.json"), load(ROOT / "corrected_bio.json")
key = lambda r: (r["meta"].get("name"), r["meta"].get("section"), "".join(r["chars"]))
kl, kc = {key(r) for r in lb}, {key(r) for r in cb}
print(f"  labeled={len(lb)}  corrected={len(cb)}")
print(f"  仅在 labeled: {len(kl - kc)}    仅在 corrected: {len(kc - kl)}")
common = kl & kc
print(f"  文本相同的记录: {len(common)}")

# 同一 key 下标签是否变化
lab_map = {key(r): tuple(r.get("labels", [])) for r in cb}
changed = sum(1 for r in lb if key(r) in lab_map and tuple(r.get("labels", [])) != lab_map[key(r)])
print(f"  文本相同但标签被改动的记录: {changed}")

test_keys = {key({"meta": r["meta"], "chars": r["chars"]}) for r in test}
print(f"  test 的 595 条在 corrected_bio 中命中: {len(test_keys & kc)} / {len(test_keys)}")
miss = test_keys - kc
if miss:
    print(f"  未在 corrected_bio 命中的 test 记录 {len(miss)} 条，例:")
    for k in list(miss)[:3]:
        print(f"      {k[0]} / {k[1]} / {k[2][:50]!r}")

# ---------- 6. 切分脚本逻辑 ----------
section("6. 切分脚本 prepare_ner_splits.py —— 关键逻辑")
sp = SPLITS.parent / "scripts" / "prepare_ner_splits.py"
src = sp.read_text(encoding="utf-8")
print(f"  行数: {len(src.splitlines())}")
for kw in ("group", "seed", "shuffle", "strat", "test", "labels", "random", "ratio"):
    hits = [f"L{i+1}: {l.strip()}" for i, l in enumerate(src.splitlines())
            if kw in l.lower() and not l.strip().startswith("#")]
    if hits:
        print(f"\n  -- 含 '{kw}' ({len(hits)}) --")
        for h in hits[:6]:
            print(f"      {h[:120]}")

# ---------- 7. 标注规范文档是否存在 ----------
section("7. 标注规范/指南文档")
hits = []
for p in ROOT.rglob("*"):
    if p.is_file() and p.suffix.lower() in {".md", ".txt"} and ".venv" not in p.parts:
        n = p.name
        if any(k in n for k in ("标注", "规范", "指南", "guideline", "说明", "schema", "label")):
            hits.append(p.relative_to(ROOT))
for h in sorted(hits):
    print(f"  {h}")

# ---------- 8. 实体类型在 test 各 section 的期望分布 ----------
section("8. test 集预期实体覆盖（银标估算）：section × 主要实体类型")
sec_ent = defaultdict(Counter)
for r in lb:
    if r["meta"].get("name") not in {t["meta"]["name"] for t in test}:
        continue
    s = r["meta"].get("section", "<无>")
    for t in r.get("labels", []):
        if t.startswith("B-"):
            sec_ent[s][t[2:]] += 1
for s, c in sorted(sec_ent.items(), key=lambda x: -sum(x[1].values())):
    top = ", ".join(f"{k}:{v}" for k, v in c.most_common(4))
    print(f"  {s:<8} 实体 {sum(c.values()):>5}  | {top}")
