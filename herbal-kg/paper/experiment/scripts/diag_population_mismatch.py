"""诊断：审核表中的 (药材, 原始性质) 为何有 30 条对不上抽样总体。"""
import json
import re
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3]
PROPERTY_PHRASE = re.compile(
    r"(?:微)?[甘辛苦酸咸涩淡]+(?:[、，,]\s*(?:微)?[甘辛苦酸咸涩淡]+)*"
    r"\s*[；;，,、]?\s*(?:(?:大|小|微)?[温热平凉寒])?"
    r"\s*[；;，,、]?\s*(?:无\s*毒|有\s*(?:大\s*|小\s*|微\s*)?毒|(?:大|小|微)\s*毒)?"
)


def complete_property_text(src, start, end, fallback):
    for m in PROPERTY_PHRASE.finditer(src):
        if m.start() < end and m.end() > start:
            return m.group().strip()
    return fallback


# 复算总体
tasks = json.loads((ROOT / "prelabeled_labelstudio.json").read_text(encoding="utf-8"))
pop = set()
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
            pop.add((herb, complete_property_text(src, s, e, raw)))

# 审核表中的键（用原始版）
BATCHES = ["随机药材性质关系审核_500例.xlsx", "随机药材性质关系审核_300例.xlsx", "随机药材性质关系审核.xlsx"]
ledger = {}
for fn in BATCHES:
    ws = load_workbook(ROOT / fn, read_only=True, data_only=True).active
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not any(c not in (None, "") for c in r):
            continue
        k = (str(r[1] or "").strip(), str(r[3] or "").strip())
        ledger.setdefault(k, []).append(fn)

miss = {k: v for k, v in ledger.items() if k not in pop}
print(f"总体 N={len(pop)}  账本 {len(ledger)}  对不上 {len(miss)}\n")
for k, v in list(miss.items())[:30]:
    print(f"  药材={k[0]!r}  性质={k[1]!r}  来自={[x.split('_')[-1] for x in v]}")

# 对不上的是否能在总体里找到同药材的记录
print("\n同药材在总体中的所有性质值（逐个比对）:")
herbs = {k[0] for k in miss}
for h in sorted(herbs)[:6]:
    props = sorted(p for hh, p in pop if hh == h)
    print(f"  {h!r} -> 总体性质={props}")
    print(f"      账本性质={[k[1] for k in miss if k[0] == h]}")
