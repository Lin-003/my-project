#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a human-review queue with recommended actions and priorities."""

import csv
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
INPUT = BASE / 'conflict_review_decisions.json'
OUT_CSV = BASE / 'conflict_review_queue.csv'
OUT_MD = BASE / 'manual_conflict_plan.md'

CATEGORY_PRIORITY = {
    'real_conflict': 1,
    'needs_human_review': 2,
    'low_risk': 3,
    'equivalent_variant': 4,
}

CATEGORY_ACTION = {
    'real_conflict': '人工确认并修正为唯一药性值',
    'needs_human_review': '人工核对原始文献后决定保留或合并',
    'low_risk': '归并同义/版本差异，保留主值',
    'equivalent_variant': '直接合并为同义表述',
}


def toxicity_status(value):
    if not value:
        return 'unknown'
    text = value.replace('、', '').replace('，', '')
    if '无毒' in text or '没毒' in text or '不毒' in text:
        return '无毒'
    if '有毒' in text or '有小毒' in text or '有大毒' in text or '毒' in text:
        return '有毒'
    return 'unknown'


def annotate_source(value, source_note='本草纲目原文“气味”条'):
    cleaned = value.strip()
    if not cleaned:
        return cleaned
    if '（出处：' in cleaned:
        return cleaned
    return f'{cleaned}（出处：{source_note}）'


def choose_main_value(values):
    if not values:
        return ''

    toxic_values = [v for v in values if toxicity_status(v) in {'有毒', '无毒'}]
    if len({toxicity_status(v) for v in toxic_values}) > 1:
        ordered = []
        seen = set()
        for v in values:
            status = toxicity_status(v)
            if status in {'有毒', '无毒'} and v not in seen:
                ordered.append(annotate_source(v))
                seen.add(v)
        return '；'.join(ordered)

    if len(values) == 1:
        return annotate_source(values[0])

    longest = sorted(values, key=lambda v: len(v), reverse=True)[0]
    return annotate_source(longest)


def build_rows():
    with open(INPUT, 'r', encoding='utf-8') as f:
        data = json.load(f)

    rows = []
    for item in data['rows']:
        subject = item['subject']
        values = item['values']
        category = item['category']
        main_value = choose_main_value(values)
        rows.append({
            'subject': subject,
            'category': category,
            'priority': CATEGORY_PRIORITY.get(category, 99),
            'recommended_action': CATEGORY_ACTION.get(category, '人工审核'),
            'suggested_final_value': main_value,
            'candidate_values': ' | '.join(values),
            'notes': '请核对原始版本/文献来源后再决定最终保留值。'
        })
    rows.sort(key=lambda r: (r['priority'], r['subject']))
    return rows


def write_csv(rows):
    fieldnames = ['subject', 'category', 'priority', 'recommended_action', 'suggested_final_value', 'candidate_values', 'notes']
    with open(OUT_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_md(rows):
    lines = [
        '# 人工审核最终处理清单',
        '',
        '## 优先级说明',
        '',
        '- 1 = 真实冲突，优先处理',
        '- 2 = 需人工确认',
        '- 3 = 低风险，建议归并',
        '- 4 = 同义/写法差异，直接合并',
        '',
        '## 待处理列表',
        '',
    ]

    for row in rows:
        lines.append(f"### {row['subject']} ({row['category']}, priority={row['priority']})")
        lines.append(f"- 建议动作：{row['recommended_action']}")
        lines.append(f"- 候选值：{row['candidate_values']}")
        lines.append(f"- 预推荐最终值：{row['suggested_final_value']}")
        lines.append(f"- 备注：{row['notes']}")
        lines.append('')

    with open(OUT_MD, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def main():
    rows = build_rows()
    write_csv(rows)
    write_md(rows)
    print(f'生成队列数: {len(rows)}')
    print(f'CSV: {OUT_CSV}')
    print(f'Markdown: {OUT_MD}')


if __name__ == '__main__':
    main()
