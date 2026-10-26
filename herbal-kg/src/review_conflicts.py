#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Review raw KG conflict candidates and split them into clear human-review buckets."""

import json
import re
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
SRC = BASE / 'kg_conflicts.json'
OUT_JSON = BASE / 'conflict_review_decisions.json'
OUT_MD = BASE / 'conflict_review_report.md'

TOXICITY_WORDS = {'无毒', '有毒', '有小毒', '有大毒', '微毒', '毒'}
PRIMARY_TASTES = {'甘', '苦', '辛', '酸', '咸', '涩', '淡'}
TEMP_WORDS = {'寒', '温', '平', '热', '凉', '微寒', '微温'}


def normalize_value(value):
    text = str(value or '').strip()
    text = text.replace('，', ',').replace('；', ';').replace('。', '.')
    text = re.sub(r'\s+', '', text)
    return text


def split_terms(value):
    text = normalize_value(value)
    if not text:
        return []
    parts = [p for p in re.split(r'[;,]+', text) if p.strip()]
    return [p.strip() for p in parts if p.strip()]


def strip_toxicity(terms):
    return [t for t in terms if t not in TOXICITY_WORDS]


def classify_pair(a, b):
    terms_a = split_terms(a)
    terms_b = split_terms(b)
    clean_a = strip_toxicity(terms_a)
    clean_b = strip_toxicity(terms_b)

    if not clean_a or not clean_b:
        return 'needs_human_review', '缺少关键属性词，需人工确认'

    shared = set(clean_a) & set(clean_b)
    union = set(clean_a) | set(clean_b)

    # Strongly similar wording: same core descriptors, only formatting or minor detail differences.
    if clean_a == clean_b or (shared and len(union) <= 2):
        return 'equivalent_variant', '同义/写法差异，建议合并'

    # One side is subset of the other or similar descriptor cluster.
    if (set(clean_a) <= set(clean_b)) or (set(clean_b) <= set(clean_a)):
        return 'low_risk', '属性主轴相同，差异为扩展/省略，低风险'

    # If main taste/temperature axis is same but one value is just a more explicit variant.
    same_temp = bool((set(clean_a) & TEMP_WORDS) and (set(clean_b) & TEMP_WORDS) and (set(clean_a) & TEMP_WORDS) == (set(clean_b) & TEMP_WORDS))
    same_taste = bool((set(clean_a) & PRIMARY_TASTES) and (set(clean_b) & PRIMARY_TASTES) and (set(clean_a) & PRIMARY_TASTES) == (set(clean_b) & PRIMARY_TASTES))
    if same_temp or same_taste:
        return 'low_risk', '寒温/气味主轴一致，疑为版本或书写差异'

    # Obviously conflicting property direction.
    if (set(clean_a) & PRIMARY_TASTES) and (set(clean_b) & PRIMARY_TASTES) and not (set(clean_a) & set(clean_b)):
        return 'real_conflict', '气味方向明显不同，属于真正冲突'

    if (set(clean_a) & TEMP_WORDS) and (set(clean_b) & TEMP_WORDS) and not (set(clean_a) & set(clean_b)):
        return 'real_conflict', '寒温属性方向明显不同，属于真正冲突'

    return 'needs_human_review', '需人工核对：语义差异不够明确'


def build_report(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    rows = []
    counts = Counter()

    for item in data:
        subject = item.get('subject', '').strip()
        values = item.get('values', [])
        if not subject or not values:
            continue
        pair_results = []
        for i in range(len(values)):
            for j in range(i + 1, len(values)):
                category, reason = classify_pair(values[i], values[j])
                pair_results.append({
                    'value_a': values[i],
                    'value_b': values[j],
                    'category': category,
                    'reason': reason,
                })
        final_category = 'needs_human_review'
        if pair_results:
            # Priority: real_conflict > needs_human_review > low_risk > equivalent_variant
            order = ['real_conflict', 'needs_human_review', 'low_risk', 'equivalent_variant']
            final_category = sorted(pair_results, key=lambda r: order.index(r['category']))[0]['category']
        counts[final_category] += 1

        rows.append({
            'subject': subject,
            'values': values,
            'category': final_category,
            'pairwise': pair_results,
        })

    summary = {
        'total': len(rows),
        'counts': dict(counts),
        'by_category': [
            {'category': c, 'count': counts.get(c, 0), 'examples': [r['subject'] for r in rows if r['category'] == c][:8]}
            for c in ['equivalent_variant', 'low_risk', 'real_conflict', 'needs_human_review']
            if counts.get(c, 0) > 0
        ]
    }

    md_lines = [
        '# 本草纲目冲突人工审核清单',
        '',
        f'- 总候选冲突数：{len(rows)}',
        '- 处理方式：按“同义/低风险/真实冲突”分层人工审核',
        '',
        '## 概览',
        ''
    ]
    for c, n in counts.most_common():
        md_lines.append(f'- {c}: {n} 项')

    md_lines.extend(['', '## 需要重点人工处理的冲突', ''])
    for row in rows:
        if row['category'] in {'real_conflict', 'needs_human_review'}:
            md_lines.append(f"### {row['subject']}")
            md_lines.append(f"- 候选值：{row['values']}")
            md_lines.append(f"- 审核判定：{row['category']}")
            for p in row['pairwise'][:3]:
                md_lines.append(f"  - {p['value_a']} vs {p['value_b']} -> {p['category']} ({p['reason']})")
            md_lines.append('')

    md_lines.extend(['', '## 低风险可合并清单', ''])
    for row in rows:
        if row['category'] in {'equivalent_variant', 'low_risk'}:
            md_lines.append(f"- {row['subject']}: {row['values']}")

    out = {
        'summary': summary,
        'rows': rows,
    }
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    with open(OUT_MD, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md_lines) + '\n')

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f'\n报告已写入: {OUT_JSON}')
    print(f'Markdown 已写入: {OUT_MD}')


if __name__ == '__main__':
    build_report(SRC)
