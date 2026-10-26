"""合并三批审核表：去重并集、覆盖率、错误率置信区间。"""
import json
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3]
SHEETS = {
    "100例": "随机药材性质关系审核_性质更正补全.xlsx",
    "300例": "随机药材性质关系审核_300例_药性更正补全.xlsx",
    "500例": "随机药材性质关系审核_500例_药性更正补全.xlsx",
}

ledger = {}
for tag, fn in SHEETS.items():
    ws = load_workbook(ROOT / fn, read_only=True, data_only=True).active
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not any(c not in (None, "") for c in r):
            continue
        k = (str(r[1] or "").strip(), str(r[3] or "").strip())
        v = str(r[6] or "").strip()
        note = str(r[7] or "").strip()
        ledger.setdefault(k, []).append((tag, v, note))

print(f"三批共有唯一 (药材, 性质) 关系 = {len(ledger)}")
N = 1005
print(f"占总体 1005 的 {len(ledger) / N * 100:.1f}%")
print()

# 冲突：同一关系在不同批次判定不同
conf = {k: v for k, v in ledger.items() if len({x[1] for x in v}) > 1}
print(f"跨批判定冲突的关系 = {len(conf)}")
for k, v in list(conf.items())[:6]:
    print(f"  {k[0]} / {k[1]} -> {[(x[0], x[1]) for x in v]}")
print()

# 统一判定
def verdict(v):
    if v == "正确":
        return "correct"
    if v.startswith("错误"):
        return "error"
    return "unfilled"


final = Counter()
for k, obs in ledger.items():
    vs = [verdict(x[1]) for x in obs]
    if "error" in vs:
        final["error"] += 1
    elif "correct" in vs:
        final["correct"] += 1
    else:
        final["unfilled"] += 1
print(f"合并后判定分布: {dict(final)}")
judged = final["error"] + final["correct"]
print(f"  已判定 = {judged}，错误率 = {final['error']}/{judged} = {final['error'] / judged * 100:.1f}%")
print()

# 只用 500 例（唯一完整标注的一批）
b500 = {k: v for k, v in ledger.items() if any(x[0] == "500例" for x in v)}
b500_filled = {k: v for k, v in b500.items() if any(verdict(x[1]) != "unfilled" for x in v)}
print(f"500 例批：唯一关系 {len(b500)}，其中有判定 {len(b500_filled)}")


def wilson(k, n, z=1.96):
    if n == 0:
        return (0, 0, 0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = z / d * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return p, max(0, c - m), min(1, c + m)


p, lo, hi = wilson(61, 500)
print(f"500 例错误率 = {p * 100:.1f}%，Wilson 95% CI = [{lo * 100:.1f}%, {hi * 100:.1f}%]")
print(f"外推总体 {N} 条：预计错误 {round(p * N)} 条，95% CI [{round(lo * N)}, {round(hi * N)}]")
print()
print("若要达到 ≥95% 覆盖率，还需补审约", round(N * 0.95) - len(b500_filled), "条")
