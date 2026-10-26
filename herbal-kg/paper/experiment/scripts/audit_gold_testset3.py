"""审核第三轮：量化 labeled(自动) vs corrected(人工) 口径在 595 条测试样本上的差异。"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def key(r):
    return (r["meta"].get("name"), r["meta"].get("section"), "".join(r["chars"]))


lb = {key(r): r for r in load(ROOT / "labeled_bio.json")}
cb = {key(r): r for r in load(ROOT / "corrected_bio.json")}
test = load(ROOT / "论文研究/experiment/splits/test_review_source.json")
tk = [key(r) for r in test]

print("== 595 条 test 样本在两版标签口径下的实体量 ==")
a, b = Counter(), Counter()
nodiff = 0
subset = 0
for k in tk:
    la = [t for t in lb[k]["labels"] if t.startswith("B-")]
    ca = [t for t in cb[k]["labels"] if t.startswith("B-")]
    for t in la:
        a[t[2:]] += 1
    for t in ca:
        b[t[2:]] += 1
    if la == ca:
        nodiff += 1
    if set(ca) <= set(la):
        subset += 1

print(f"{'类型':<12}{'labeled自动':>12}{'corrected人工':>14}{'变化':>9}")
for t in sorted(set(a) | set(b), key=lambda x: -a.get(x, 0)):
    print(f"{t:<12}{a.get(t, 0):>12}{b.get(t, 0):>14}{b.get(t, 0) - a.get(t, 0):>+9}")
print(f"{'合计':<12}{sum(a.values()):>12}{sum(b.values()):>14}{sum(b.values()) - sum(a.values()):>+9}")
print()
print(f"两版标签完全相同的记录: {nodiff}/595 ({nodiff / 595 * 100:.1f}%)")
print(f"corrected 实体类型集合被 labeled 完全包含的记录: {subset}/595")
print(f"labeled 相对 corrected 多出的实体(潜在假阳性): {sum(a.values()) - sum(b.values())}")
print()

print("== 两文件的 meta 结构对比 ==")
for name, d in (("labeled_bio", lb), ("corrected_bio", cb)):
    r = next(iter(d.values()))
    print(f"  {name}: keys={list(r['meta'].keys())}  labels_len={len(r['labels'])}")
print()

print("== 按 section 看 595 条测试样本的实体收缩幅度 ==")
tot, cor = Counter(), Counter()
for k in tk:
    s = k[1]
    tot[s] += sum(1 for t in lb[k]["labels"] if t.startswith("B-"))
    cor[s] += sum(1 for t in cb[k]["labels"] if t.startswith("B-"))
print(f"{'section':<10}{'test条数':>9}{'labeled实体':>13}{'corrected实体':>15}{'保留率':>10}")
cnt = Counter(k[1] for k in tk)
for s in sorted(cnt, key=lambda x: -tot[x]):
    rate = f"{cor[s] / tot[s] * 100:.1f}%" if tot[s] else "n/a"
    print(f"{s:<10}{cnt[s]:>9}{tot[s]:>13}{cor[s]:>15}{rate:>10}")
