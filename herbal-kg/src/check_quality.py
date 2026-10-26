#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据质量检查工具
================
检查《本草纲目》NER 标注数据的质量，发现潜在问题。

检查项:
  1. BIO 标签序列是否合法 (B-后必须跟同类型I-)
  2. 实体文本与原文是否对齐
  3. 各实体类型的覆盖率
  4. 低频实体类型
  5. 空白/异常文本
  6. 标签分布均衡性

用法:
  python check_quality.py                    # 检查全部
  python check_quality.py --bio-only         # 只检查 BIO 数据
  python check_quality.py --prelabeled-only  # 只检查预标注数据
"""

import json
import os
from collections import defaultdict, Counter

BASE = os.path.dirname(os.path.abspath(__file__))


def resolve_bio_path():
    for candidate in (os.path.join(BASE, 'corrected_bio.json'), os.path.join(BASE, 'labeled_bio.json')):
        if os.path.exists(candidate):
            return candidate
    return os.path.join(BASE, 'labeled_bio.json')


def check_bio_labels(bio_data):
    """检查 BIO 标签合法性"""
    print(f"\n{'='*60}")
    print(f"  检查 BIO 标签合法性")
    print(f"{'='*60}")

    errors = []
    warnings = []

    for idx, item in enumerate(bio_data):
        labels = item['labels']
        chars = item['chars']

        # 检查1: labels 和 chars 长度一致
        if len(labels) != len(chars):
            errors.append(f"第 {idx} 条: labels 长度 {len(labels)} ≠ chars 长度 {len(chars)}")
            continue

        # 检查2: B- 后不应紧跟不同类的 B-
        prev_type = None
        for i, l in enumerate(labels):
            if l.startswith('B-'):
                ctype = l[2:]
                if prev_type is not None and ctype != prev_type:
                    # 这是正常的（两个不同实体相邻）
                    pass
                prev_type = ctype
            elif l.startswith('I-'):
                ctype = l[2:]
                if prev_type is None or ctype != prev_type:
                    # I- 前没有对应的 B-
                    if i > 0 and labels[i-1] == 'O':
                        warnings.append(
                            f"第 {idx} 条 pos={i}: I-{ctype} 前无 B-{ctype} "
                            f"(上下文: ...{''.join(chars[max(0,i-3):i+4])}...)"
                        )
                prev_type = ctype
            else:
                prev_type = None

        # 检查3: I- 后不能直接 O (可能有截断)
        for i in range(len(labels) - 1):
            if labels[i].startswith('I-') and labels[i+1] == 'O':
                # 其实这是合法的（实体结束）
                pass

    print(f"\n  严重错误: {len(errors)}")
    for e in errors[:5]:
        print(f"    ❌ {e}")
    if len(errors) > 5:
        print(f"    ... 共 {len(errors)} 个")

    print(f"\n  警告: {len(warnings)}")
    for w in warnings[:5]:
        print(f"    ⚠ {w}")
    if len(warnings) > 5:
        print(f"    ... 共 {len(warnings)} 个")

    if not errors and not warnings:
        print(f"  ✅ 所有 BIO 标签序列合法")

    return len(errors) == 0


def check_entity_coverage(bio_data, prelabeled_data):
    """检查实体覆盖情况"""
    print(f"\n{'='*60}")
    print(f"  实体覆盖质量分析")
    print(f"{'='*60}")

    # BIO 数据统计
    bio_entities = Counter()
    bio_drugs = defaultdict(Counter)
    for item in bio_data:
        meta = item.get('meta', {})
        drug = meta.get('name', '未知')
        for l in item['labels']:
            if l.startswith('B-'):
                etype = l[2:]
                bio_entities[etype] += 1
                bio_drugs[drug][etype] += 1

    # 预标注统计
    pre_entities = Counter()
    pre_drugs = defaultdict(Counter)
    if prelabeled_data:
        for item in prelabeled_data:
            meta = json.loads(item['data']['meta'])
            drug = meta.get('name', '未知')
            for r in item['predictions'][0]['result']:
                etype = r['value']['labels'][0]
                pre_entities[etype] += 1
                pre_drugs[drug][etype] += 1

    # 各类型药物覆盖率
    core_types = ['PROPERTY', 'MERIDIAN', 'INDICATION', 'FORMULA', 'ORIGIN',
                  'PROCESSING', 'HARVEST', 'PART', 'ALIAS']

    print(f"\n  ── 药物实体覆盖率 (自动标注) ──")
    print(f"  {'类型':<14s} {'标中药数':>8s} {'覆盖率':>8s} {'总实体数':>8s}")
    print(f"  {'-'*45}")
    total_drugs = len(bio_drugs)
    for etype in core_types:
        drugs_with = sum(1 for d, t in bio_drugs.items() if etype in t)
        count = bio_entities.get(etype, 0)
        rate = drugs_with / max(total_drugs, 1) * 100
        status = '✅' if rate > 30 else ('⚠' if rate > 10 else '❌')
        print(f"  {status} {etype:12s} {drugs_with:>8d} {rate:>7.1f}% {count:>8d}")

    # 药品级覆盖统计
    print(f"\n  ── 每种药物覆盖的实体类型数 ──")
    cov_dist = Counter()
    for drug, types in bio_drugs.items():
        covered = sum(1 for t in core_types if t in types)
        cov_dist[covered] += 1

    for k in sorted(cov_dist.keys()):
        bar = '█' * cov_dist[k]
        print(f"  {k:2} 种类型: {cov_dist[k]:>4d} 药物  {bar}")

    # 完全无覆盖的药物
    no_cover = [d for d, t in bio_drugs.items() if sum(1 for ct in core_types if ct in t) == 0]
    if no_cover:
        print(f"\n  ⚠ 完全无核心实体覆盖的药物 ({len(no_cover)} 种):")
        for d in no_cover[:10]:
            print(f"    - {d}")
        if len(no_cover) > 10:
            print(f"    ... 共 {len(no_cover)} 种")


def check_text_quality(data):
    """检查文本质量"""
    print(f"\n{'='*60}")
    print(f"  文本质量检查")
    print(f"{'='*60}")

    issues = {'empty': 0, 'too_short': 0, 'too_long': 0, 'truncated': 0}

    for idx, item in enumerate(data):
        text = item['data']['text']
        if not text or not text.strip():
            issues['empty'] += 1
        elif len(text) < 5:
            issues['too_short'] += 1
        elif len(text) > 5000:
            issues['too_long'] += 1

    print(f"\n  空/空白文本:    {issues['empty']}")
    print(f"  过短 (<5字):    {issues['too_short']}")
    print(f"  过长 (>5000字): {issues['too_long']}")

    # 文本长度分布
    lengths = [len(item['data']['text']) for item in data]
    if lengths:
        print(f"\n  文本长度分布:")
        print(f"    最小: {min(lengths)}")
        print(f"    25%:  {sorted(lengths)[len(lengths)//4]}")
        print(f"    中位: {sorted(lengths)[len(lengths)//2]}")
        print(f"    75%:  {sorted(lengths)[len(lengths)*3//4]}")
        print(f"    最大: {max(lengths)}")
        print(f"    平均: {sum(lengths)/len(lengths):.0f}")

    if any(v > 0 for v in issues.values()):
        print(f"\n  ⚠ 发现文本质量问题，建议清洗")
    else:
        print(f"\n  ✅ 文本质量合格")


def check_label_distribution(bio_data):
    """检查标签分布是否均衡"""
    print(f"\n{'='*60}")
    print(f"  标签分布均衡性")
    print(f"{'='*60}")

    # 按章节分析
    sec_entities = defaultdict(Counter)
    for item in bio_data:
        meta = item.get('meta', {})
        sec = meta.get('section', '未知')
        for l in item['labels']:
            if l.startswith('B-'):
                sec_entities[sec][l[2:]] += 1

    print(f"\n  ── 各章节实体分布 ──")
    for sec in sorted(sec_entities.keys()):
        entities = sec_entities[sec]
        total = sum(entities.values())
        if total == 0:
            print(f"  【{sec}】: 无实体")
            continue
        top3 = entities.most_common(3)
        top3_str = ', '.join(f'{t}:{c}' for t, c in top3)
        print(f"  【{sec}】: {total} 实体 ({top3_str})")

    # 低频类型警告
    print(f"\n  ── 低频实体类型 (<100个) ──")
    bio_entities = Counter()
    for item in bio_data:
        for l in item['labels']:
            if l.startswith('B-'):
                bio_entities[l[2:]] += 1

    low_freq = [(t, c) for t, c in bio_entities.items() if c < 100]
    if low_freq:
        for t, c in sorted(low_freq, key=lambda x: x[1]):
            print(f"  ⚠ {t:12s}: 仅 {c} 个 (模型可能难以学习)")
    else:
        print(f"  ✅ 所有类型样本充足 (>100)")


def show_overall_summary(bio_data, prelabeled_data):
    """综合评分"""
    print(f"\n{'='*60}")
    print(f"   综合质量评分")
    print(f"{'='*60}")

    score = 100
    checks = []

    # 1. B/I/O合法性
    bio_ok = check_bio_labels_quick(bio_data)
    checks.append(('BIO标签合法性', bio_ok, 10))

    # 2. 文本完整性
    text_ok = all(len(item['data']['text'].strip()) > 0 for item in prelabeled_data or [])
    checks.append(('文本完整性', text_ok, 10))

    # 3. 实体覆盖
    bio_entities = Counter()
    for item in bio_data:
        for l in item['labels']:
            if l.startswith('B-'):
                bio_entities[l[2:]] += 1
    total_ents = sum(bio_entities.values())
    ent_ok = total_ents > 10000
    checks.append(('实体数量充足', ent_ok, 15))

    # 4. 类型完整性
    types_ok = len(bio_entities) >= 10
    checks.append(('实体类型≥10', types_ok, 15))

    # 5. 数据量
    data_ok = len(bio_data) > 3000
    checks.append(('训练数据>3000', data_ok, 20))

    print(f"\n  检查项{'':>6s}通过{'':>3s}权重")
    print(f"  {'-'*30}")
    for name, ok, weight in checks:
        status = '✅' if ok else '❌'
        if not ok:
            score -= weight
        print(f"  {status} {name:<14s} {'是' if ok else '否':>4s}  {weight:>4}分")

    print(f"\n  综合评分: {score}/100")

    if score >= 90:
        print(f"   数据质量优秀，可以直接用于训练")
    elif score >= 70:
        print(f"   数据质量良好，建议人工校正后训练")
    else:
        print(f"  ⚠ 数据质量不足，需要补充标注数据")

    return score


def check_bio_labels_quick(bio_data):
    """快速检查 BIO 合法性"""
    for item in bio_data[:100]:  # 抽查前100条
        labels = item['labels']
        prev = None
        for l in labels:
            if l.startswith('I-'):
                ctype = l[2:]
                if prev is None:
                    return False
                prev_tag = prev[0] if prev != 'O' else 'O'
                prev_type = prev[2:] if prev.startswith(('B-', 'I-')) else None
                if prev_tag not in ('B', 'I') or prev_type != ctype:
                    return False
            prev = l
    return True


def main():
    bio_path = resolve_bio_path()
    prelabeled_path = os.path.join(BASE, 'prelabeled_labelstudio.json')

    print("=" * 60)
    print("  《本草纲目》NER 数据质量检查")
    print("=" * 60)

    # 加载数据
    bio_data = None
    prelabeled_data = None

    if os.path.exists(bio_path):
        with open(bio_path, 'r', encoding='utf-8') as f:
            bio_data = json.load(f)
        label_name = os.path.basename(bio_path)
        print(f"\n加载评估数据: {len(bio_data)} 条 ({label_name})")
    else:
        print(f"\n⚠ {os.path.basename(bio_path)} 不存在")

    if os.path.exists(prelabeled_path):
        with open(prelabeled_path, 'r', encoding='utf-8') as f:
            prelabeled_data = json.load(f)
        print(f"加载预标注数据:   {len(prelabeled_data)} 条 (prelabeled_labelstudio.json)")
    else:
        print(f"⚠ prelabeled_labelstudio.json 不存在")

    # 逐项检查
    if bio_data:
        check_bio_labels(bio_data)
        check_label_distribution(bio_data)

    if prelabeled_data:
        check_text_quality(prelabeled_data)

    if bio_data:
        check_entity_coverage(bio_data, prelabeled_data)

    if bio_data and prelabeled_data:
        show_overall_summary(bio_data, prelabeled_data)

    print(f"\n{'='*60}")
    print(f"  检查完成!")
    print(f"{'='*60}\n")


if __name__ == '__main__':
    main()
