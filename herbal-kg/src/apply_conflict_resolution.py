#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Turn conflict review decisions into a final, reviewable resolution dataset."""

import csv
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
INPUT = BASE / 'conflict_review_decisions.json'
OUT_JSON = BASE / 'finalized_conflict_resolution.json'
OUT_CSV = BASE / 'finalized_conflict_resolution.csv'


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


def choose_final_value(values):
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


def build_final_rows():
    with open(INPUT, 'r', encoding='utf-8') as f:
        data = json.load(f)

    rows = []
    for item in data['rows']:
        subject = item['subject']
        category = item['category']
        values = item['values']
        main_value = item.get('suggested_final_value') if 'suggested_final_value' in item else choose_final_value(values)

        if category == 'real_conflict':
            status = 'PENDING_MANUAL_REVIEW'
            action = '人工确认最终值后更新药材属性'
        elif category == 'needs_human_review':
            status = 'NEEDS_SOURCE_CHECK'
            action = '核对原始版本/文献后再决定保留值'
        elif category == 'low_risk':
            status = 'AUTO_MERGE_SUGGESTED'
            action = '建议合并为主值，保留高可信版本'
        else:
            status = 'AUTO_EQUIVALENT'
            action = '同义写法，直接归并'

        rows.append({
            'herb': subject,
            'attribute': 'PROPERTY',
            'category': category,
            'status': status,
            'action': action,
            'candidate_values': values,
            'final_value': main_value,
            'reason': category,
        })

    rows.sort(key=lambda x: (0 if x['category'] == 'real_conflict' else 1 if x['category'] == 'needs_human_review' else 2 if x['category'] == 'low_risk' else 3, x['herb']))
    return rows


def write_json(rows):
    out = {
        'generated_at': '2026-08-30',
        'total': len(rows),
        'rows': rows,
    }
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)


def write_csv(rows):
    fieldnames = ['herb', 'attribute', 'category', 'status', 'action', 'candidate_values', 'final_value', 'reason']
    with open(OUT_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            row['candidate_values'] = ' | '.join(row['candidate_values'])
            writer.writerow(row)


def main():
    rows = build_final_rows()
    write_json(rows)
    write_csv(rows)
    summary = {
        'total': len(rows),
        'real_conflict': sum(1 for r in rows if r['category'] == 'real_conflict'),
        'needs_human_review': sum(1 for r in rows if r['category'] == 'needs_human_review'),
        'low_risk': sum(1 for r in rows if r['category'] == 'low_risk'),
        'equivalent_variant': sum(1 for r in rows if r['category'] == 'equivalent_variant'),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f'JSON: {OUT_JSON}')
    print(f'CSV: {OUT_CSV}')


if __name__ == '__main__':
    main()
