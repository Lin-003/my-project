#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export the conflict review queue in website order with original source text snippets."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent
FINALIZED_PATH = ROOT / "finalized_conflict_resolution.json"
TXT_PATH = ROOT / "本草纲目_完整清洗版.txt"
OUT_PATH = ROOT / "冲突审核导出.xlsx"

CATEGORY_PRIORITY = {
    "real_conflict": 0,
    "needs_human_review": 1,
    "low_risk": 2,
    "equivalent_variant": 3,
}


def load_final_rows() -> list[dict]:
    with FINALIZED_PATH.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    rows = payload.get("rows", [])
    rows = sorted(
        rows,
        key=lambda row: (
            CATEGORY_PRIORITY.get(str(row.get("category", "")), 999),
            str(row.get("herb", "")),
        ),
    )
    return rows


def extract_excerpt(text: str, herb_name: str, context_chars: int = 1200) -> str:
    if not herb_name:
        return ""
    name = herb_name.strip()
    index = text.find(name)
    if index < 0:
        return "[未在源文本中找到该药材名称]"
    start = max(0, index - context_chars)
    end = min(len(text), index + len(name) + context_chars)
    excerpt = text[start:end].replace("\r", "")
    return excerpt.strip()


def export_excel() -> Path:
    rows = load_final_rows()
    txt_text = TXT_PATH.read_text(encoding="utf-8")

    header = [
        "序号",
        "药材名",
        "冲突类别",
        "候选属性值",
        "最终值",
        "状态",
        "原因",
        "原始文本（本草纲目_完整清洗版.txt）",
    ]

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "冲突审核导出"
    worksheet.freeze_panes = "A2"
    worksheet.append(header)

    header_fill = PatternFill("solid", fgColor="D9EAF7")
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for idx, row in enumerate(rows, start=1):
        herb = str(row.get("herb", ""))
        category = str(row.get("category", ""))
        candidates = " | ".join(str(v) for v in row.get("candidate_values", []))
        final_value = str(row.get("final_value", ""))
        status = str(row.get("status", ""))
        reason = str(row.get("reason", ""))
        raw_excerpt = extract_excerpt(txt_text, herb)

        worksheet.append([
            idx,
            herb,
            category,
            candidates,
            final_value,
            status,
            reason,
            raw_excerpt,
        ])

    for column_cells in worksheet.columns:
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        worksheet.column_dimensions[column_cells[0].column_letter].width = min(max(12, max_length + 2), 120)

    for cell in worksheet["H"]:
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    worksheet.sheet_view.showGridLines = True
    workbook.save(OUT_PATH)
    return OUT_PATH


if __name__ == "__main__":
    out_path = export_excel()
    print(f"导出完成: {out_path}")
    print(f"共导出 {sum(1 for _ in (ROOT / 'finalized_conflict_resolution.json').open('r', encoding='utf-8'))} 行数据")
