#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export the highest-priority real conflict list for manual review."""

import csv
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
INPUT = BASE / 'finalized_conflict_resolution.json'
OUT_CSV = BASE / 'priority1_conflicts.csv'
OUT_MD = BASE / 'priority1_conflicts.md'


def main():
    with open(INPUT, 'r', encoding='utf-8') as f:
        data = json.load(f)

    rows = [r for r in data['rows'] if r['category'] == 'real_conflict']
    rows = sorted(rows, key=lambda r: r['herb'])

    with open(OUT_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['herb', 'candidate_values', 'final_value', 'status', 'action'])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                'herb': row['herb'],
                'candidate_values': ' | '.join(row['candidate_values']),
                'final_value': row['final_value'],
                'status': row['status'],
                'action': row['action'],
            })

    md = ['# Priority 1 冲突人工审核表', '', '## 说明', '', '- 仅包含 category = real_conflict 的条目', '- 这是当前最优先处理的冲突包', '', '## 清单', '']
    for row in rows:
        md.append(f"### {row['herb']}")
        md.append(f"- 候选值：{' | '.join(row['candidate_values'])}")
        md.append(f"- 建议最终值：{row['final_value']}")
        md.append(f"- 状态：{row['status']}")
        md.append(f"- 操作：{row['action']}")
        md.append('')

    with open(OUT_MD, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md) + '\n')

    print(f'Priority 1 conflicts: {len(rows)}')
    print(f'CSV: {OUT_CSV}')
    print(f'MD: {OUT_MD}')


if __name__ == '__main__':
    main()
