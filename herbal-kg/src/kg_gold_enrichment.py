#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将修正后的 BIO 金标准数据写入增强版知识图谱数据。"""

import json
from collections import defaultdict, Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
STRUCTURED_PATH = BASE / '本草纲目.json'
GOLD_PATH = BASE / 'corrected_bio.json'
OUT_PATH = BASE / '本草纲目_修正增强版.json'
REPORT_PATH = BASE / 'kg_gold_enrichment_report.md'

ENTITY_TYPES = {
    'HERB', 'ALIAS', 'PROPERTY', 'MERIDIAN', 'INDICATION', 'FORMULA',
    'ORIGIN', 'PROCESSING', 'PART', 'HARVEST', 'PERSON', 'BOOK'
}


def load_json(path: Path, default=None):
    try:
        with path.open('r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


BUCKET_FOR_TYPE = {
    'HERB': 'aliases', 'ALIAS': 'aliases', 'PROPERTY': 'properties', 'MERIDIAN': 'meridians',
    'INDICATION': 'indications', 'FORMULA': 'formulas', 'ORIGIN': 'origins',
    'PROCESSING': 'processings', 'PART': 'parts', 'HARVEST': 'harvests',
    'PERSON': 'persons', 'BOOK': 'books',
}
MAX_EVIDENCE_PER_VALUE = 5


def file_sha256(path: Path, chunk_size=1 << 20):
    import hashlib
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b''):
            digest.update(chunk)
    return digest.hexdigest()


def iter_bio_spans(item):
    """返回 BIO 解码后的 (类型, start, end, 值)，保留字符偏移。"""
    chars = item.get('chars', [])
    labels = item.get('labels', [])
    if len(chars) != len(labels):
        return []
    spans = []
    current_type = None
    start_index = None

    def finalize(end_index):
        nonlocal current_type, start_index
        if current_type and start_index is not None:
            value = ''.join(chars[start_index:end_index]).strip()
            if value:
                spans.append((current_type, start_index, end_index, value))
        current_type = None
        start_index = None

    for idx, label in enumerate(labels):
        if label.startswith('B-'):
            finalize(idx)
            current_type = label[2:]
            start_index = idx
        elif label.startswith('I-'):
            if current_type != label[2:]:
                finalize(idx)
                current_type = label[2:]
                start_index = idx
        elif label == 'O':
            finalize(idx)
    finalize(len(labels))
    return spans


def flush_entity(current_type, start_index, end_index, chars, herb_name, value_store):
    if current_type is None or start_index is None:
        return
    value = ''.join(chars[start_index:end_index]).strip()
    if not value:
        return
    if current_type == 'HERB':
        if value != herb_name:
            value_store['aliases'].add(value)
        return
    if current_type in ENTITY_TYPES:
        value_store[current_type.lower() + 's'].add(value)


def build_gold_entity_map(data):
    keyed = defaultdict(lambda: {
        'aliases': set(),
        'properties': set(),
        'meridians': set(),
        'indications': set(),
        'formulas': set(),
        'origins': set(),
        'processings': set(),
        'parts': set(),
        'harvests': set(),
        'persons': set(),
        'books': set(),
    })

    for item in data or []:
        if not isinstance(item, dict):
            continue
        meta = item.get('meta', {})
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except json.JSONDecodeError:
                meta = {}
        herb_name = str(meta.get('name', '')).strip()
        if not herb_name:
            continue

        for bio_type, _start, _end, value in iter_bio_spans(item):
            if bio_type not in ENTITY_TYPES:
                continue
            bucket = BUCKET_FOR_TYPE[bio_type]
            if bucket == 'aliases' and value == herb_name:
                continue
            keyed[herb_name][bucket].add(value)

    return keyed


def build_gold_evidence_map(data, source_sha256=''):
    """按值收集可回查证据，用于修正增强版 JSON 的溯源字段。"""
    keyed = {}
    for item in data or []:
        if not isinstance(item, dict):
            continue
        meta = item.get('meta', {})
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except json.JSONDecodeError:
                meta = {}
        herb_name = str(meta.get('name', '')).strip()
        if not herb_name:
            continue
        section = str(meta.get('section', '') or '')
        chars = item.get('chars', [])
        buckets = keyed.setdefault(herb_name, {k: defaultdict(list) for k in BUCKET_FOR_TYPE.values()})
        for bio_type, start, end, value in iter_bio_spans(item):
            if bio_type not in ENTITY_TYPES:
                continue
            bucket = BUCKET_FOR_TYPE[bio_type]
            if bucket == 'aliases' and value == herb_name:
                continue
            buckets[bucket][value].append({
                'start': start,
                'end': end,
                'section': section,
                'snippet': ''.join(chars[max(0, start - 8):min(len(chars), end + 8)]),
                'source_file': GOLD_PATH.name,
                'source_sha256': source_sha256,
            })

    section_counts = {}
    for buckets in keyed.values():
        for bucket, values in buckets.items():
            for value, evidence_list in values.items():
                counts = Counter(ev['section'] for ev in evidence_list)
                section_counts[(bucket, value)] = counts
                reasons = []
                if len(value) == 1:
                    reasons.append('single_char')
                if any(count > 1 for count in counts.values()):
                    reasons.append('repeated_in_section')
                for ev in evidence_list:
                    ev['status'] = 'needs_review' if reasons else 'unreviewed'
                    if reasons:
                        ev['review_reason'] = ','.join(reasons)

    return keyed


def normalize_value_list(values):
    normalized = []
    seen = set()
    for value in values:
        text = str(value or '').strip()
        if not text or text in seen:
            continue
        seen.add(text)
        normalized.append(text)
    return normalized


def evidence_payload(evidence_map, herb_name):
    """把证据列表挂到 gold_enrichment，并单列完整计数。"""
    if not evidence_map:
        return {}
    buckets = evidence_map.get(herb_name, {})
    evidence = {}
    counts = {}
    for bucket, values in buckets.items():
        if not values:
            continue
        counts[bucket] = {value: len(items) for value, items in values.items()}
        evidence[bucket] = {
            value: items[:MAX_EVIDENCE_PER_VALUE] for value, items in values.items()
        }
    if not evidence:
        return {}
    return {
        'evidence': evidence,
        'evidence_count': counts,
        'evidence_limit_per_value': MAX_EVIDENCE_PER_VALUE,
    }


def merge_with_structured(structured, gold_map, evidence_map=None):
    herb_lookup = {}
    for item in structured or []:
        if isinstance(item, dict):
            name = str(item.get('name', '')).strip()
            if name:
                herb_lookup[name] = item

    merged = []
    for herb_name, info in herb_lookup.items():
        gold = gold_map.get(herb_name, {})
        record = dict(info)
        record['aliases'] = normalize_value_list(list(record.get('aliases', [])) + list(gold.get('aliases', set())))
        record['properties'] = normalize_value_list(list(record.get('properties', [])) + list(gold.get('properties', set())))
        record['meridians'] = normalize_value_list(list(record.get('meridians', [])) + list(gold.get('meridians', set())))
        record['indications'] = normalize_value_list(list(record.get('indications', [])) + list(gold.get('indications', set())))
        record['formulas'] = normalize_value_list(list(record.get('formulas', [])) + list(gold.get('formulas', set())))
        record['origins'] = normalize_value_list(list(record.get('origins', [])) + list(gold.get('origins', set())))
        record['processings'] = normalize_value_list(list(record.get('processings', [])) + list(gold.get('processings', set())))
        record['parts'] = normalize_value_list(list(record.get('parts', [])) + list(gold.get('parts', set())))
        record['harvests'] = normalize_value_list(list(record.get('harvests', [])) + list(gold.get('harvests', set())))
        record['persons'] = normalize_value_list(list(record.get('persons', [])) + list(gold.get('persons', set())))
        record['books'] = normalize_value_list(list(record.get('books', [])) + list(gold.get('books', set())))

        if not record.get('气味') and record.get('properties'):
            record['气味'] = '；'.join(record['properties'])
        if not record.get('主治') and record.get('indications'):
            record['主治'] = '；'.join(record['indications'])

        enrichment = {
            'source': 'corrected_bio.json',
            'used_as_gold_standard': True,
            'entity_counts': {
                'aliases': len(record['aliases']),
                'properties': len(record['properties']),
                'meridians': len(record['meridians']),
                'indications': len(record['indications']),
                'formulas': len(record['formulas']),
                'origins': len(record['origins']),
                'processings': len(record['processings']),
                'parts': len(record['parts']),
                'harvests': len(record['harvests']),
                'persons': len(record['persons']),
                'books': len(record['books']),
            },
        }
        enrichment.update(evidence_payload(evidence_map, herb_name))
        record['gold_enrichment'] = enrichment
        merged.append(record)

    # 补充原始库中不存在但在 gold 中出现的药名
    existing_names = {str(item.get('name', '')).strip() for item in merged}
    for herb_name, gold in gold_map.items():
        if herb_name in existing_names:
            continue
        enrichment = {
            'source': 'corrected_bio.json',
            'used_as_gold_standard': True,
            'entity_counts': {k: len(v) for k, v in {
                'aliases': gold.get('aliases', set()),
                'properties': gold.get('properties', set()),
                'meridians': gold.get('meridians', set()),
                'indications': gold.get('indications', set()),
                'formulas': gold.get('formulas', set()),
                'origins': gold.get('origins', set()),
                'processings': gold.get('processings', set()),
                'parts': gold.get('parts', set()),
                'harvests': gold.get('harvests', set()),
                'persons': gold.get('persons', set()),
                'books': gold.get('books', set()),
            }.items()}
        }
        enrichment.update(evidence_payload(evidence_map, herb_name))
        record = {
            'name': herb_name,
            'category': '未知',
            'source': 'gold_standard',
            'aliases': normalize_value_list(list(gold.get('aliases', set()))),
            'properties': normalize_value_list(list(gold.get('properties', set()))),
            'meridians': normalize_value_list(list(gold.get('meridians', set()))),
            'indications': normalize_value_list(list(gold.get('indications', set()))),
            'formulas': normalize_value_list(list(gold.get('formulas', set()))),
            'origins': normalize_value_list(list(gold.get('origins', set()))),
            'processings': normalize_value_list(list(gold.get('processings', set()))),
            'parts': normalize_value_list(list(gold.get('parts', set()))),
            'harvests': normalize_value_list(list(gold.get('harvests', set()))),
            'persons': normalize_value_list(list(gold.get('persons', set()))),
            'books': normalize_value_list(list(gold.get('books', set()))),
            'gold_enrichment': enrichment,
        }
        if record['properties'] or record['indications'] or record['meridians']:
            merged.append(record)

    merged.sort(key=lambda item: str(item.get('name', '')))
    return merged


def build_report(merged_records):
    total = len(merged_records)
    enriched = sum(1 for item in merged_records if item.get('gold_enrichment', {}).get('entity_counts'))
    property_count = sum(len(item.get('properties', [])) for item in merged_records)
    indication_count = sum(len(item.get('indications', [])) for item in merged_records)
    meridian_count = sum(len(item.get('meridians', [])) for item in merged_records)

    sample = [
        {
            'name': item.get('name'),
            'properties': item.get('properties', [])[:5],
            'indications': item.get('indications', [])[:5],
            'meridians': item.get('meridians', [])[:5],
        }
        for item in merged_records[:8]
    ]

    summary = {
        'total_herbs': total,
        'enriched_by_gold': enriched,
        'total_property_values': property_count,
        'total_indication_values': indication_count,
        'total_meridian_values': meridian_count,
        'sample_records': sample,
    }
    return summary


def main():
    structured = load_json(STRUCTURED_PATH, [])
    gold_data = load_json(GOLD_PATH, [])
    if not isinstance(structured, list):
        structured = []
    if not isinstance(gold_data, list):
        gold_data = []

    source_sha256 = file_sha256(GOLD_PATH) if GOLD_PATH.exists() else ''
    gold_map = build_gold_entity_map(gold_data)
    evidence_map = build_gold_evidence_map(gold_data, source_sha256)
    merged = merge_with_structured(structured, gold_map, evidence_map)
    summary = build_report(merged)

    with OUT_PATH.open('w', encoding='utf-8') as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    report_lines = [
        '# 知识图谱修正增强版摘要',
        '',
        f'- 总药材数：{summary["total_herbs"]}',
        f'- 采用修正金标准增强的药材：{summary["enriched_by_gold"]}',
        f'- 属性值总数：{summary["total_property_values"]}',
        f'- 主治值总数：{summary["total_indication_values"]}',
        f'- 经脉值总数：{summary["total_meridian_values"]}',
        f'- 金标准来源：{GOLD_PATH.name}',
        f'- 金标准 SHA-256：{source_sha256}',
        f'- 每个值保留的证据条数上限：{MAX_EVIDENCE_PER_VALUE}',
        '',
        '## 示例',
        '',
    ]
    for item in summary['sample_records']:
        report_lines.append(f"### {item['name']}")
        report_lines.append(f"- properties: {item['properties']}")
        report_lines.append(f"- indications: {item['indications']}")
        report_lines.append(f"- meridians: {item['meridians']}")
        report_lines.append('')

    with REPORT_PATH.open('w', encoding='utf-8') as f:
        f.write('\n'.join(report_lines) + '\n')

    print(json.dumps({
        'output': str(OUT_PATH),
        'report': str(REPORT_PATH),
        'total_herbs': summary['total_herbs'],
        'enriched_by_gold': summary['enriched_by_gold'],
        'property_values': summary['total_property_values'],
        'indication_values': summary['total_indication_values'],
        'meridian_values': summary['total_meridian_values'],
        'gold_sha256': source_sha256,
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
