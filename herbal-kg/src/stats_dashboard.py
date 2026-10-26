#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《本草纲目》NER 标注统计看板
============================
全面分析标注数据的分布、覆盖率和质量。

用法:
  python stats_dashboard.py                    # 分析预标注数据
  python stats_dashboard.py --input xxx.json   # 分析指定文件
  python stats_dashboard.py --compare          # 对比自动标注 vs 模型预测
"""

import json
import os
import argparse
from collections import defaultdict, Counter

BASE = os.path.dirname(os.path.abspath(__file__))

ENTITY_COLORS = {
    'HERB':        '\033[95m',  # 洋红
    'ALIAS':       '\033[35m',  # 紫色
    'PROPERTY':    '\033[94m',  # 蓝色
    'MERIDIAN':    '\033[36m',  # 青色
    'INDICATION':  '\033[92m',  # 绿色
    'FORMULA':     '\033[93m',  # 黄色
    'ORIGIN':      '\033[33m',  # 棕色
    'PROCESSING':  '\033[90m',  # 灰色
    'PART':        '\033[96m',  # 亮青
    'HARVEST':     '\033[91m',  # 红色
    'PERSON':      '\033[37m',  # 白色
    'BOOK':        '\033[34m',  # 蓝色
}
RESET = '\033[0m'


def load_bio_data(path):
    """加载 BIO 标注数据"""
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_prelabeled(path):
    """加载预标注数据"""
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def bio_stats(data):
    """统计 BIO 数据"""
    stats = {'total': len(data), 'entities': defaultdict(int), 'with_entities': 0,
             'per_section': defaultdict(lambda: {'total': 0, 'entities': defaultdict(int)}),
             'per_drug': defaultdict(lambda: defaultdict(int)),
             'char_lengths': []}

    for item in data:
        labels = item['labels']
        chars = item['chars']
        meta = item.get('meta', {})
        section = meta.get('section', '未知')
        drug = meta.get('name', '未知')
        entity_count = 0

        stats['per_section'][section]['total'] += 1
        stats['char_lengths'].append(len(chars))

        for l in labels:
            if l.startswith('B-'):
                etype = l[2:]
                stats['entities'][etype] += 1
                stats['per_section'][section]['entities'][etype] += 1
                stats['per_drug'][drug][etype] += 1
                entity_count += 1

        if entity_count > 0:
            stats['with_entities'] += 1

    return stats


def prelabeled_stats(data):
    """统计预标注数据"""
    stats = {'total': len(data), 'entities': defaultdict(int),
             'per_drug': defaultdict(lambda: defaultdict(int)),
             'per_section': defaultdict(lambda: {'total': 0, 'entities': defaultdict(int)}),
             'entity_lengths': []}

    for item in data:
        meta = json.loads(item['data']['meta'])
        drug = meta.get('name', '未知')
        section = meta.get('section', '未知')

        stats['per_section'][section]['total'] += 1
        results = item['predictions'][0]['result']

        for r in results:
            etype = r['value']['labels'][0]
            text = r['value']['text']
            stats['entities'][etype] += 1
            stats['per_drug'][drug][etype] += 1
            stats['per_section'][section]['entities'][etype] += 1
            stats['entity_lengths'].append(len(text))

    return stats


def print_header(title):
    """打印分区标题"""
    w = 70
    print(f"\n{'='*w}")
    print(f"  {title}")
    print(f"{'='*w}")


def print_bar(label, count, total, color=''):
    """打印进度条"""
    bar_len = 35
    ratio = count / max(total, 1)
    filled = int(ratio * bar_len)
    bar = '█' * filled + '░' * (bar_len - filled)
    print(f"  {color}{label:12s}{RESET} {count:>6d}  {bar}  {ratio*100:.1f}%")


def show_bio_report(stats):
    """展示 BIO 数据统计报告"""
    print_header(" 自动标注数据统计 (BIO 格式)")

    print(f"\n  总条目:       {stats['total']:,}")
    print(f"  含实体条目:   {stats['with_entities']:,} ({stats['with_entities']/max(stats['total'],1)*100:.1f}%)")
    print(f"  实体总数:     {sum(stats['entities'].values()):,}")
    print(f"  平均每条目:   {sum(stats['entities'].values())/max(stats['total'],1):.1f}")
    print(f"  平均文本长度: {sum(stats['char_lengths'])/max(len(stats['char_lengths']),1):.0f} 字")

    print(f"\n  ── 实体分布 ──")
    total_ents = max(sum(stats['entities'].values()), 1)
    for etype in sorted(stats['entities'].keys()):
        print_bar(etype, stats['entities'][etype], total_ents,
                  ENTITY_COLORS.get(etype, ''))

    print(f"\n  ── 章节分布 ──")
    for sec in sorted(stats['per_section'].keys()):
        info = stats['per_section'][sec]
        ents = sum(info['entities'].values())
        print(f"  【{sec}】: {info['total']} 条, {ents} 实体")

    # Top 10 药物
    print(f"\n  ── 实体最多的前10种药物 ──")
    drug_ents = {d: sum(t.values()) for d, t in stats['per_drug'].items()}
    for i, (drug, count) in enumerate(sorted(drug_ents.items(), key=lambda x: -x[1])[:10], 1):
        types = {t: c for t, c in stats['per_drug'][drug].items()}
        type_str = ' '.join(f"{t}:{c}" for t, c in sorted(types.items()))
        print(f"  {i:2}. {drug:10s} {count:>4d}实体  [{type_str}]")


def show_prelabeled_report(stats):
    """展示预标注数据统计报告"""
    print_header(" 模型预标注数据统计 (Label Studio 格式)")

    print(f"\n  总任务数:     {stats['total']:,}")
    print(f"  实体总数:     {sum(stats['entities'].values()):,}")
    print(f"  平均每任务:   {sum(stats['entities'].values())/max(stats['total'],1):.1f}")

    if stats['entity_lengths']:
        lengths = stats['entity_lengths']
        print(f"  实体长度:     最短 {min(lengths)} / 平均 {sum(lengths)/len(lengths):.1f} / 最长 {max(lengths)} 字")

    print(f"\n  ── 实体分布 ──")
    total_ents = max(sum(stats['entities'].values()), 1)
    for etype in sorted(stats['entities'].keys()):
        print_bar(etype, stats['entities'][etype], total_ents,
                  ENTITY_COLORS.get(etype, ''))

    print(f"\n  ── 章节分布 ──")
    for sec in sorted(stats['per_section'].keys()):
        info = stats['per_section'][sec]
        ents = sum(info['entities'].values())
        print(f"  【{sec}】: {info['total']} 条, {ents} 实体")

    # 缺失统计
    print(f"\n  ── 无实体的任务 ──")
    empty = 0
    for sec in sorted(stats['per_section'].keys()):
        info = stats['per_section'][sec]
        if info['entities']:
            continue
        empty += info['total']
    print(f"  无实体任务数: {empty} ({empty/max(stats['total'],1)*100:.1f}%)")


def compare_bio_vs_predict(bio_path, prelabeled_path):
    """对比自动标注 vs 模型预测"""
    print_header(" 自动标注 vs 模型预测 对比")

    bio = load_bio_data(bio_path)
    pre = load_prelabeled(prelabeled_path)

    bio_ents = Counter()
    for item in bio:
        for l in item['labels']:
            if l.startswith('B-'):
                bio_ents[l[2:]] += 1

    pre_ents = Counter()
    for item in pre:
        for r in item['predictions'][0]['result']:
            pre_ents[r['value']['labels'][0]] += 1

    all_types = sorted(set(list(bio_ents) + list(pre_ents)))

    print(f"\n  {'实体类型':<14s} {'自动标注':>8s} {'模型预测':>8s} {'召回率':>8s} {'差异':>8s}")
    print(f"  {'-'*50}")
    for etype in all_types:
        bc = bio_ents.get(etype, 0)
        pc = pre_ents.get(etype, 0)
        recall = pc / bc * 100 if bc > 0 else 0
        diff = pc - bc
        sign = '+' if diff > 0 else ''
        color = ENTITY_COLORS.get(etype, '')
        print(f"  {color}{etype:12s}{RESET} {bc:>8d} {pc:>8d} {recall:>7.1f}% {sign}{diff:>7d}")

    total_bio = sum(bio_ents.values())
    total_pre = sum(pre_ents.values())
    overall_recall = total_pre / max(total_bio, 1) * 100
    print(f"  {'-'*50}")
    print(f"  {'总计':14s} {total_bio:>8d} {total_pre:>8d} {overall_recall:>7.1f}% {total_pre-total_bio:+d}")


def show_coverage_analysis(prelabeled_path):
    """分析每种药物的实体覆盖情况"""
    print_header(" 药物实体覆盖分析")

    pre = load_prelabeled(prelabeled_path)

    drug_coverage = defaultdict(lambda: defaultdict(int))
    for item in pre:
        meta = json.loads(item['data']['meta'])
        drug = meta.get('name', '未知')
        for r in item['predictions'][0]['result']:
            etype = r['value']['labels'][0]
            drug_coverage[drug][etype] += 1

    # 统计
    target_entities = ['PROPERTY', 'MERIDIAN', 'INDICATION', 'FORMULA',
                       'ORIGIN', 'PROCESSING', 'HARVEST', 'PART']

    coverage_score = {}
    for drug, types in drug_coverage.items():
        covered = sum(1 for t in target_entities if t in types)
        coverage_score[drug] = (covered, sum(types.values()))

    # 覆盖最全的
    print(f"\n  ── 覆盖最全的10种药物 ──")
    top = sorted(coverage_score.items(), key=lambda x: (-x[1][0], -x[1][1]))[:10]
    for i, (drug, (cov, total)) in enumerate(top, 1):
        print(f"  {i:2}. {drug:12s} 覆盖 {cov}/{len(target_entities)} 类, 共 {total} 实体")

    # 覆盖最少的
    print(f"\n  ── 覆盖最少的10种药物 ──")
    bottom = sorted(coverage_score.items(), key=lambda x: (x[1][0], x[1][1]))[:10]
    for i, (drug, (cov, total)) in enumerate(bottom, 1):
        print(f"  {i:2}. {drug:12s} 覆盖 {cov}/{len(target_entities)} 类, 共 {total} 实体")

    # 各类型的覆盖率
    print(f"\n  ── 各实体类型药物覆盖率 ──")
    total_drugs = len(drug_coverage)
    for etype in target_entities:
        count = sum(1 for d, t in drug_coverage.items() if etype in t)
        print(f"  {ENTITY_COLORS.get(etype, '')}{etype:12s}{RESET} {count}/{total_drugs} 种药物 ({count/total_drugs*100:.1f}%)")


def resolve_bio_path():
    for candidate in (os.path.join(BASE, 'corrected_bio.json'), os.path.join(BASE, 'labeled_bio.json')):
        if os.path.exists(candidate):
            return candidate
    return os.path.join(BASE, 'labeled_bio.json')


def main():
    parser = argparse.ArgumentParser(description='《本草纲目》NER 标注统计看板')
    parser.add_argument('--input', type=str, default=None,
                        help='指定输入JSON文件路径')
    parser.add_argument('--compare', action='store_true',
                        help='对比自动标注 vs 模型预测')
    parser.add_argument('--coverage', action='store_true',
                        help='分析药物实体覆盖')
    parser.add_argument('--all', action='store_true', default=True,
                        help='显示全部统计 (默认)')
    args = parser.parse_args()

    bio_path = resolve_bio_path()
    prelabeled_path = os.path.join(BASE, 'prelabeled_labelstudio.json')

    # --- BIO 数据统计 ---
    if os.path.exists(bio_path) and (args.all or not args.compare):
        bio = load_bio_data(bio_path)
        bio_stats_r = bio_stats(bio)
        show_bio_report(bio_stats_r)

    # --- 预标注数据统计 ---
    if os.path.exists(prelabeled_path) and (args.all or args.input):
        input_path = args.input or prelabeled_path
        if not os.path.exists(input_path):
            print(f"文件不存在: {input_path}")
            return

        pre = load_prelabeled(input_path)
        pre_stats_r = prelabeled_stats(pre)
        show_prelabeled_report(pre_stats_r)

    # --- 对比分析 ---
    if args.compare:
        if os.path.exists(bio_path) and os.path.exists(prelabeled_path):
            compare_bio_vs_predict(bio_path, prelabeled_path)
        else:
            print("\n⚠ 需要 labeled_bio.json 和 prelabeled_labelstudio.json 都存在才能对比")

    # --- 覆盖率分析 ---
    if args.coverage or args.all:
        if os.path.exists(prelabeled_path):
            show_coverage_analysis(prelabeled_path)
        else:
            print("\n⚠ prelabeled_labelstudio.json 不存在")

    print(f"\n{'='*70}")
    print(f"  统计完成!")
    print(f"{'='*70}\n")


if __name__ == '__main__':
    main()
