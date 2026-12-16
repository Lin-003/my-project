#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成最终的 KG 导出包：Cypher、增强版 JSON、增量差异表。

路径统一说明：原「本草纲目_更新版.json」与「本草纲目_修正增强版.json」内容
完全相同（前者由后者直接字节拷贝而来），已合并为单一产物，不再生成副本。
增强版 JSON 由 kg_gold_enrichment.py 写入，本脚本只读取并据此生成差异表。
"""

import csv
import json
import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parent
ORIG_PATH = BASE / '本草纲目.json'
ENHANCED_PATH = BASE / '本草纲目_修正增强版.json'
CYPHER_PATH = BASE / 'kg_gold.cypher'
DIFF_JSON_PATH = BASE / 'kg_gold_diff.json'
DIFF_CSV_PATH = BASE / 'kg_gold_diff.csv'


def read_json(path: Path):
    if not path.exists():
        return []
    with path.open('r', encoding='utf-8') as f:
        return json.load(f)


def build_diff(orig, enhanced):
    orig_by = {str(item.get('name', '')).strip(): item for item in orig if isinstance(item, dict) and item.get('name')}
    enh_by = {str(item.get('name', '')).strip(): item for item in enhanced if isinstance(item, dict) and item.get('name')}
    rows = []

    for name in sorted(set(orig_by) | set(enh_by)):
        old = orig_by.get(name, {})
        new = enh_by.get(name, {})
        if old == new:
            continue
        rows.append({
            'name': name,
            'old_category': old.get('category', ''),
            'new_category': new.get('category', ''),
            'old_property_count': len(old.get('properties', [])) if isinstance(old.get('properties', []), list) else 0,
            'new_property_count': len(new.get('properties', [])) if isinstance(new.get('properties', []), list) else 0,
            'old_indication_count': len(old.get('indications', [])) if isinstance(old.get('indications', []), list) else 0,
            'new_indication_count': len(new.get('indications', [])) if isinstance(new.get('indications', []), list) else 0,
            'old_meridian_count': len(old.get('meridians', [])) if isinstance(old.get('meridians', []), list) else 0,
            'new_meridian_count': len(new.get('meridians', [])) if isinstance(new.get('meridians', []), list) else 0,
            'added_fields': sorted(set(new.keys()) - set(old.keys())),
            'added_aliases': sorted(set(new.get('aliases', [])) - set(old.get('aliases', []))),
            'added_properties': sorted(set(new.get('properties', [])) - set(old.get('properties', []))),
            'added_indications': sorted(set(new.get('indications', [])) - set(old.get('indications', []))),
            'added_meridians': sorted(set(new.get('meridians', [])) - set(old.get('meridians', []))),
        })

    return rows


def write_csv(rows):
    fieldnames = [
        'name', 'old_category', 'new_category', 'old_property_count', 'new_property_count',
        'old_indication_count', 'new_indication_count', 'old_meridian_count', 'new_meridian_count',
        'added_fields', 'added_aliases', 'added_properties', 'added_indications', 'added_meridians'
    ]
    with DIFF_CSV_PATH.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                **row,
                'added_fields': ';'.join(row['added_fields']),
                'added_aliases': ';'.join(row['added_aliases']),
                'added_properties': ';'.join(row['added_properties']),
                'added_indications': ';'.join(row['added_indications']),
                'added_meridians': ';'.join(row['added_meridians']),
            })


def main():
    subprocess.run(['python', str(BASE / 'build_kg.py'), '--dump', str(CYPHER_PATH)], check=True)

    if not ENHANCED_PATH.exists():
        raise FileNotFoundError(f'未找到增强版 JSON: {ENHANCED_PATH}')
    enhanced = read_json(ENHANCED_PATH)

    orig = read_json(ORIG_PATH)
    diff_rows = build_diff(orig, enhanced)
    DIFF_JSON_PATH.write_text(json.dumps(diff_rows, ensure_ascii=False, indent=2), encoding='utf-8')
    write_csv(diff_rows)

    print(json.dumps({
        'cypher': str(CYPHER_PATH),
        'enhanced_json': str(ENHANCED_PATH),
        'diff_json': str(DIFF_JSON_PATH),
        'diff_csv': str(DIFF_CSV_PATH),
        'diff_records': len(diff_rows),
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
