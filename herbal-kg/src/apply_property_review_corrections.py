#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将人工审核的性质修正同步到 BIO 金标准。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent
GOLD_PATH = ROOT / "corrected_bio.json"
REVIEW_PATH = ROOT / "随机药材性质关系审核_300例_药性更正补全.xlsx"


def normalize_text(value: str) -> str:
    return "".join(str(value or "").split())


def property_spans(labels: list[str]) -> list[tuple[int, int]]:
    spans = []
    index = 0
    while index < len(labels):
        if labels[index] != "B-PROPERTY":
            index += 1
            continue
        end = index + 1
        while end < len(labels) and labels[end] == "I-PROPERTY":
            end += 1
        spans.append((index, end))
        index = end
    return spans


def find_target_spans(chars: list[str], target: str) -> list[tuple[int, int]]:
    normalized_target = normalize_text(target)
    if not normalized_target:
        return []

    source_positions = [index for index, char in enumerate(chars) if not char.isspace()]
    normalized_source = "".join(chars[index] for index in source_positions)
    spans = []
    offset = normalized_source.find(normalized_target)
    while offset >= 0:
        start = source_positions[offset]
        end = source_positions[offset + len(normalized_target) - 1] + 1
        spans.append((start, end))
        offset = normalized_source.find(normalized_target, offset + 1)
    return spans


def repair_truncated_toxicity_spans(data: list[dict]) -> list[dict]:
    suffixes = ("大毒", "小毒", "毒")
    repairs = []

    for record_index, item in enumerate(data):
        chars = item.get("chars", [])
        labels = item.get("labels", [])
        if len(chars) != len(labels):
            continue
        meta = item.get("meta", {})
        herb = str(meta.get("name", "")).strip() if isinstance(meta, dict) else ""

        for start, end in property_spans(labels):
            if "".join(chars[start:end]).strip() != "有":
                continue
            for suffix in suffixes:
                suffix_end = end + len(suffix)
                if chars[end:suffix_end] != list(suffix):
                    continue
                if any(label != "O" for label in labels[end:suffix_end]):
                    break
                for index in range(end, suffix_end):
                    labels[index] = "I-PROPERTY"
                repairs.append({
                    "herb": herb,
                    "property": "有" + suffix,
                    "record_index": record_index,
                    "span": [start, suffix_end],
                })
                break

    return repairs


def reconcile_property_corrections(data: list[dict], corrections: list[dict]) -> dict:
    report = {"applied": [], "unresolved": []}

    for correction in corrections:
        herb = str(correction.get("herb", "")).strip()
        target = str(correction.get("property", "")).strip()
        matches = []

        for record_index, item in enumerate(data):
            meta = item.get("meta", {})
            if not isinstance(meta, dict) or str(meta.get("name", "")).strip() != herb:
                continue
            chars = item.get("chars", [])
            labels = item.get("labels", [])
            if len(chars) != len(labels):
                continue
            for start, end in find_target_spans(chars, target):
                matches.append((record_index, start, end))

        if len(matches) != 1:
            report["unresolved"].append({
                **correction,
                "reason": f"原文匹配数为 {len(matches)}，需人工核实",
            })
            continue

        record_index, start, end = matches[0]
        labels = data[record_index]["labels"]
        if any(label not in {"O", "B-PROPERTY", "I-PROPERTY"} for label in labels[start:end]):
            report["unresolved"].append({
                **correction,
                "reason": "修正范围与非 PROPERTY 实体重叠",
            })
            continue

        overlapping = [
            (span_start, span_end)
            for span_start, span_end in property_spans(labels)
            if span_start < end and span_end > start
        ]
        if not overlapping or any(span_start < start or span_end > end
                                  for span_start, span_end in overlapping):
            report["unresolved"].append({
                **correction,
                "reason": "现有 PROPERTY 跨度无法安全替换",
            })
            continue

        for index in range(start, end):
            labels[index] = "I-PROPERTY"
        labels[start] = "B-PROPERTY"
        report["applied"].append({
            **correction,
            "record_index": record_index,
            "span": [start, end],
        })

    return report


def read_review_corrections(path: Path) -> list[dict]:
    worksheet = load_workbook(path, read_only=True, data_only=True).active
    corrections = []
    for row in worksheet.iter_rows(min_row=2, values_only=True):
        verdict = str(row[6] or "").strip()
        if not verdict.startswith("错误"):
            continue
        corrections.append({
            "row": row[0],
            "herb": str(row[1] or "").strip(),
            "property": str(row[3] or "").strip(),
            "verdict": verdict,
            "note": str(row[7] or "").strip(),
        })
    return corrections


def main() -> None:
    parser = argparse.ArgumentParser(description="同步审核表中的药材性质修正到 BIO 金标准")
    parser.add_argument("--gold", type=Path, default=GOLD_PATH)
    parser.add_argument("--review", type=Path, default=REVIEW_PATH)
    parser.add_argument("--apply", action="store_true", help="确认后写回 BIO 金标准")
    args = parser.parse_args()

    with args.gold.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    toxicity_repairs = repair_truncated_toxicity_spans(data)
    report = reconcile_property_corrections(data, read_review_corrections(args.review))

    print(f"自动修复毒性跨度：{len(toxicity_repairs)}")
    for item in toxicity_repairs:
        print(f"  {item['herb']}：{item['property']}")
    print(f"可安全应用：{len(report['applied'])}")
    print(f"需人工核实：{len(report['unresolved'])}")
    for item in report["unresolved"]:
        print(f"  第 {item['row']} 行 {item['herb']}：{item['reason']}；性质={item['property']}")

    if args.apply and (report["applied"] or toxicity_repairs):
        temporary_path = args.gold.with_suffix(args.gold.suffix + ".tmp")
        temporary_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary_path.replace(args.gold)
        print(f"已更新金标准：{args.gold}")
    elif not args.apply:
        print("当前为预览模式；未写入文件。使用 --apply 应用可安全匹配的修正。")


if __name__ == "__main__":
    main()