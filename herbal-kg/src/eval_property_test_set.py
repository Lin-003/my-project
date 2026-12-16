#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Evaluate herb-property relation predictions against the locked final test set.

金标准版本：药材性质最终版_规范化.xlsx（v1.0-normalized）
依据 2026-11-01 的规范化产物取代原「药材性质最终版.xlsx」（该文件已不存在）。

与旧版（锁定 药材性质最终版.xlsx，4 列，列序固定）的差异：
  1. 金标准文件、工作表名、SHA-256 全部更新
  2. 原文件 4 列按「位置」读取；新文件 14 列，改为**按列名**定位，
     避免列序变化导致静默读错字段
  3. 性质值取 `主述性质`（原文逐字），不取 `主述性质_建模用`
     （后者把「冷」统一为「寒」，仅用于训练取值域；用于评测会让
     各种冷/寒异写互判为正确，改变金标语义）
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent

GOLD_PATH = ROOT / "药材性质最终版_规范化.xlsx"
GOLD_SHA256 = "5C6D5D1F33B8B1F0A5A211491FADDC8AB817987A94EA5BC99A4A4FA33EAD22AB"
GOLD_SHEET = "药材性质_规范化"

# 必填列名（按名称定位，不依赖列序）
HERB_COLUMN = "药材"
PROPERTY_COLUMN = "主述性质"
REQUIRED_COLUMNS = (HERB_COLUMN, PROPERTY_COLUMN)

Relation = tuple[str, str]


def normalize(value: str) -> str:
    return "".join(value.split())


def verify_locked_gold(path: Path = GOLD_PATH) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"找不到最终测试集：{path}")
    if path.resolve() != GOLD_PATH.resolve():
        return

    digest = hashlib.sha256(path.read_bytes()).hexdigest().upper()
    if digest != GOLD_SHA256:
        raise ValueError(
            "最终测试集文件内容与已锁定版本不一致；"
            f"期望 {GOLD_SHA256}，实际 {digest}。"
            "如需更新金标准，请确认新版本后同步更新校验值和文档。"
        )


def _column_index(headers: tuple, name: str) -> int:
    """按列名返回 0 基下标；缺列时抛出可定位的错误。"""
    try:
        return list(headers).index(name)
    except ValueError:
        available = ", ".join(str(h) for h in headers if h is not None)
        raise ValueError(
            f"测试集缺少必需列「{name}」；实际列名为：{available}"
        ) from None


def load_gold_relations(path: Path = GOLD_PATH) -> set[Relation]:
    verify_locked_gold(path)
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if GOLD_SHEET not in workbook.sheetnames:
            raise ValueError(
                f"测试集缺少工作表「{GOLD_SHEET}」；实际工作表：{workbook.sheetnames}"
            )
        worksheet = workbook[GOLD_SHEET]
        rows = worksheet.iter_rows(values_only=True)
        headers = next(rows, None)
        if headers is None:
            raise ValueError("测试集为空，缺少表头行")

        herb_index = _column_index(headers, HERB_COLUMN)
        property_index = _column_index(headers, PROPERTY_COLUMN)

        relations: set[Relation] = set()
        for row_number, row in enumerate(rows, start=2):
            herb = str(row[herb_index] or "").strip() if len(row) > herb_index else ""
            property_value = (
                str(row[property_index] or "").strip()
                if len(row) > property_index
                else ""
            )
            if not herb or not property_value:
                raise ValueError(
                    f"测试集第 {row_number} 行缺少药材名称或主述性质"
                )
            relation = (normalize(herb), normalize(property_value))
            if relation in relations:
                raise ValueError(
                    f"测试集存在重复关系：{herb} — {property_value}"
                )
            relations.add(relation)
    finally:
        workbook.close()

    if not relations:
        raise ValueError("最终测试集没有有效关系")
    return relations


def load_predictions(path: Path) -> list[Relation]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError("预测文件必须是 JSON 对象数组")

    relations = []
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"预测文件第 {index} 项必须是对象")
        herb = item.get("herb")
        property_value = item.get("property")
        if not isinstance(herb, str) or not isinstance(property_value, str):
            raise ValueError(
                f"预测文件第 {index} 项必须包含字符串 herb 和 property"
            )
        herb = normalize(herb.strip())
        property_value = normalize(property_value.strip())
        if not herb or not property_value:
            raise ValueError(f"预测文件第 {index} 项的 herb/property 不能为空")
        relations.append((herb, property_value))
    return relations


def calculate_metrics(
    gold: set[Relation], predictions: Iterable[Relation]
) -> dict[str, int | float]:
    prediction_list = list(predictions)
    predicted = set(prediction_list)
    true_positives = len(gold & predicted)
    false_positives = len(predicted - gold)
    false_negatives = len(gold - predicted)
    precision = (
        true_positives / (true_positives + false_positives)
        if true_positives + false_positives
        else 0.0
    )
    recall = (
        true_positives / (true_positives + false_negatives)
        if true_positives + false_negatives
        else 0.0
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "gold": len(gold),
        "predicted": len(prediction_list),
        "unique_predicted": len(predicted),
        "duplicate_predictions": len(prediction_list) - len(predicted),
        "tp": true_positives,
        "fp": false_positives,
        "fn": false_negatives,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="使用锁定的药材性质最终测试集评估关系抽取预测"
    )
    parser.add_argument(
        "predictions",
        type=Path,
        help='JSON 数组文件，每项格式为 {"herb": "甘草", "property": "甘，平，无毒"}',
    )
    args = parser.parse_args()

    gold = load_gold_relations()
    predictions = load_predictions(args.predictions)
    metrics = calculate_metrics(gold, predictions)

    print(f"金标准：{GOLD_PATH.name} · 工作表 {GOLD_SHEET} · 属性列 {PROPERTY_COLUMN}")
    print(f"金标准关系：{metrics['gold']} 条")
    print(f"预测关系：{metrics['predicted']} 条（去重后 {metrics['unique_predicted']} 条）")
    print(f"TP={metrics['tp']}  FP={metrics['fp']}  FN={metrics['fn']}")
    print(f"Precision={metrics['precision']:.4f}")
    print(f"Recall   ={metrics['recall']:.4f}")
    print(f"F1       ={metrics['f1']:.4f}")
    if metrics["duplicate_predictions"]:
        print(f"重复预测：{metrics['duplicate_predictions']} 条")


if __name__ == "__main__":
    main()
