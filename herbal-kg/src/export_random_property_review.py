#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""随机抽取药材性质关系并导出人工审核工作簿。"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent
INPUT_PATH = ROOT / "prelabeled_labelstudio.json"
OUTPUT_PATH = ROOT / "随机药材性质关系审核.xlsx"
SAMPLE_SIZE = 100
RANDOM_SEED = 20260927
PROPERTY_PHRASE = re.compile(
    r"(?:微)?[甘辛苦酸咸涩淡]+(?:[、，,]\s*(?:微)?[甘辛苦酸咸涩淡]+)*"
    r"\s*[；;，,、]?\s*(?:(?:大|小|微)?[温热平凉寒])?"
    r"\s*[；;，,、]?\s*(?:无\s*毒|有\s*(?:大\s*|小\s*|微\s*)?毒|(?:大|小|微)\s*毒)?"
)


def complete_property_text(source_text: str, start: int, end: int, fallback: str) -> str:
    for match in PROPERTY_PHRASE.finditer(source_text):
        if match.start() < end and match.end() > start:
            return match.group().strip()
    return fallback


def load_property_relations() -> list[dict[str, str]]:
    with INPUT_PATH.open("r", encoding="utf-8") as handle:
        tasks = json.load(handle)

    relations = []
    seen = set()
    for task in tasks:
        data = task.get("data", {})
        meta = data.get("meta", {})
        if isinstance(meta, str):
            meta = json.loads(meta)

        herb = str(meta.get("name", "")).strip()
        if not herb:
            continue

        source_text = str(data.get("text", ""))
        for annotation in task.get("annotations") or task.get("predictions") or []:
            for result in annotation.get("result", []):
                value = result.get("value", {})
                if "PROPERTY" not in value.get("labels", []):
                    continue

                raw_property = str(value.get("text", "")).strip()
                if not raw_property:
                    continue

                entity_start = max(0, min(len(source_text), int(value.get("start", 0))))
                entity_end = max(entity_start, min(len(source_text), int(value.get("end", 0))))
                property_value = complete_property_text(
                    source_text, entity_start, entity_end, raw_property
                )
                relation_key = (herb, property_value)
                if relation_key in seen:
                    continue
                seen.add(relation_key)

                excerpt_start = max(0, entity_start - 120)
                excerpt_end = min(len(source_text), entity_end + 280)
                excerpt = source_text[excerpt_start:excerpt_end].strip()
                if excerpt_start:
                    excerpt = "..." + excerpt
                if excerpt_end < len(source_text):
                    excerpt += "..."

                category = str(meta.get("category", "")).strip()
                section = str(meta.get("section", "")).strip()
                source = "《本草纲目》"
                if category:
                    source += f" {category}"
                if section:
                    source += f"·{section}"

                relations.append({
                    "herb": herb,
                    "property": property_value,
                    "source": source,
                    "excerpt": excerpt,
                })

    return relations


def export_excel(
    sample_size: int = SAMPLE_SIZE,
    output_path: Path = OUTPUT_PATH,
    random_seed: int = RANDOM_SEED,
) -> Path:
    relations = load_property_relations()
    if sample_size < 1:
        raise ValueError("抽样数量必须大于 0")
    if len(relations) < sample_size:
        raise ValueError(f"可抽样的去重药材性质关系不足 {sample_size} 条：{len(relations)} 条")

    sample = random.Random(random_seed).sample(relations, sample_size)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "药材性质抽样审核"
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = f"A1:H{sample_size + 1}"
    worksheet.append([
        "序号", "药材名称", "关系", "药材性质", "相关来源", "来源原文",
        "人工审核结论", "审核备注",
    ])

    header_fill = PatternFill("solid", fgColor="D9EAD3")
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for index, row in enumerate(sample, start=1):
        worksheet.append([
            index,
            row["herb"],
            "HAS_PROPERTY",
            row["property"],
            row["source"],
            row["excerpt"],
            "",
            "",
        ])

    widths = [8, 18, 18, 32, 38, 72, 20, 30]
    for index, width in enumerate(widths, start=1):
        worksheet.column_dimensions[get_column_letter(index)].width = width
    worksheet.row_dimensions[1].height = 28
    for row in worksheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        worksheet.row_dimensions[row[0].row].height = 54

    output_path = Path(output_path)
    workbook.save(output_path)
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="随机抽取药材性质关系并导出审核 Excel")
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE, help="抽样数量")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH, help="Excel 输出路径")
    parser.add_argument("--seed", type=int, default=RANDOM_SEED, help="随机种子")
    args = parser.parse_args()

    output_path = export_excel(args.sample_size, args.output, args.seed)
    print(f"导出完成：{output_path}")
    print(f"审核条数：{args.sample_size}；随机种子：{args.seed}")