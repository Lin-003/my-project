"""盘点随机药材性质关系审核工作簿：结构、人工填写情况、修正分布。"""
import json
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3]
FILES = [
    "随机药材性质关系审核.xlsx",
    "随机药材性质关系审核_性质更正补全.xlsx",
    "随机药材性质关系审核_500例.xlsx",
    "随机药材性质关系审核_500例_药性更正补全.xlsx",
    "随机药材性质关系审核_300例.xlsx",
    "随机药材性质关系审核_300例_药性更正补全.xlsx",
]

for name in FILES:
    p = ROOT / name
    if not p.exists():
        print(f"!! 不存在: {name}")
        continue
    wb = load_workbook(p, read_only=True, data_only=True)
    print("=" * 78)
    print(f"{name}   sheets={wb.sheetnames}")
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            print(f"  [{ws.title}] 空表")
            continue
        header = rows[0]
        body = [r for r in rows[1:] if any(c not in (None, "") for c in r)]
        print(f"  [{ws.title}] 表头={list(header)}")
        print(f"    数据行={len(body)}")
        # 统计每一列的填写率
        for i, h in enumerate(header):
            filled = sum(1 for r in body if i < len(r) and str(r[i] or "").strip())
            vals = [str(r[i]).strip() for r in body if i < len(r) and str(r[i] or "").strip()]
            uniq = Counter(vals)
            if len(uniq) <= 8:
                detail = dict(uniq.most_common(8))
            else:
                detail = f"{len(uniq)} 种不同值，例: {vals[:3]}"
            print(f"      col{i} {str(h):<12} 填写={filled:>4}/{len(body):<4} {detail}")
    wb.close()
