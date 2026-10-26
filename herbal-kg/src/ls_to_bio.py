#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Label Studio 导出 → BIO 训练数据转换
======================================
将 Label Studio 人工校正后的标注导出，转换回 BIO 格式用于重新训练模型。

用法:
  python ls_to_bio.py
  python ls_to_bio.py --input exported_annotations.json
  python ls_to_bio.py --input exported.json --output retrain_bio.json

Label Studio 导出格式要求:
  JSON 文件中每个任务的 annotations 数组包含人工标注结果。
"""

import json
import os
import argparse
from collections import defaultdict, Counter

BASE = os.path.dirname(os.path.abspath(__file__))

ENTITY_TYPES = ['HERB', 'ALIAS', 'PROPERTY', 'MERIDIAN', 'INDICATION', 'FORMULA',
                'ORIGIN', 'PROCESSING', 'PART', 'HARVEST', 'PERSON', 'BOOK']


def char_tokenize(text):
    return list(text)


def annotations_to_bio(data):
    """
    将 Label Studio 标注数据转换为 BIO 格式。
    
    支持两种输入格式:
    1. 预标注格式 (含 predictions)
    2. Label Studio 导出格式 (含 annotations)
    """
    bio_data = []
    stats = {'total': 0, 'converted': 0, 'entities': defaultdict(int),
             'empty': 0, 'errors': 0}

    for item in data:
        stats['total'] += 1
        text = item['data']['text']
        chars = char_tokenize(text)
        n = len(chars)
        labels = ['O'] * n

        # 获取标注结果
        results = []
        has_result_field = False

        # 格式1: predictions
        if 'predictions' in item and item['predictions']:
            for pred in item['predictions']:
                if 'result' in pred:
                    has_result_field = True
                    results.extend(pred['result'])

        # 格式2: annotations (Label Studio 导出)
        if 'annotations' in item and item['annotations']:
            for ann in item['annotations']:
                if 'result' in ann:
                    has_result_field = True
                    results.extend(ann['result'])

        if not results and not has_result_field:
            stats['empty'] += 1
            continue

        # 按 start 排序，处理重叠
        valid_entities = []
        for r in results:
            val = r.get('value', {})
            start = val.get('start', -1)
            end = val.get('end', -1)
            text_val = val.get('text', '')
            labels_list = val.get('labels', [])

            if start < 0 or end <= start or not labels_list:
                continue
            if end > n:
                stats['errors'] += 1
                continue

            # 验证文本匹配
            actual_text = ''.join(chars[start:end])
            if actual_text != text_val:
                # 尝试对齐
                if abs(len(actual_text) - len(text_val)) <= 2:
                    valid_entities.append((start, end, labels_list[0]))
                else:
                    stats['errors'] += 1
                continue

            valid_entities.append((start, end, labels_list[0]))

        # 按 start 排序并处理重叠
        valid_entities.sort(key=lambda x: (x[0], x[1]))

        # 去重叠 (保留更长的)
        merged = []
        for s, e, t in valid_entities:
            if not merged:
                merged.append((s, e, t))
                continue
            prev_s, prev_e, prev_t = merged[-1]
            if s >= prev_e:
                merged.append((s, e, t))
            elif (e - s) > (prev_e - prev_s):
                merged[-1] = (s, e, t)
            # 否则跳过

        # 生成 BIO 标签
        for s, e, t in merged:
            labels[s] = f'B-{t}'
            for i in range(s + 1, e):
                labels[i] = f'I-{t}'
            stats['entities'][t] += 1

        # 获取 meta
        meta = {}
        if 'data' in item and 'meta' in item['data']:
            meta_str = item['data']['meta']
            if isinstance(meta_str, str):
                try:
                    meta = json.loads(meta_str)
                except json.JSONDecodeError:
                    meta = {}
            elif isinstance(meta_str, dict):
                meta = meta_str

        bio_data.append({
            'chars': chars,
            'labels': labels,
            'meta': meta
        })
        stats['converted'] += 1

    return bio_data, stats


def show_stats(stats, title):
    """显示转换统计"""
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")
    print(f"  总任务数:     {stats['total']:,}")
    print(f"  成功转换:     {stats['converted']:,}")
    print(f"  无标注任务:   {stats['empty']:,}")
    print(f"  对齐错误:     {stats['errors']:,}")
    print(f"  实体总数:     {sum(stats['entities'].values()):,}")

    if stats['entities']:
        print(f"\n  ── 实体分布 ──")
        total = max(sum(stats['entities'].values()), 1)
        for etype in sorted(stats['entities'].keys()):
            count = stats['entities'][etype]
            bar_len = 30
            filled = int(count / total * bar_len)
            bar = '█' * filled + '░' * (bar_len - filled)
            print(f"  {etype:12s} {count:>6d}  {bar}  {count/total*100:.1f}%")


def merge_with_auto_labels(bio_data, auto_path):
    """合并人工标注和自动标注数据"""
    if not os.path.exists(auto_path):
        print(f"\n⚠ 自动标注文件不存在: {auto_path}")
        return bio_data

    with open(auto_path, 'r', encoding='utf-8') as f:
        auto_data = json.load(f)

    # 去重：按 meta 中的 name + section 判断
    seen = set()
    merged = []

    for item in bio_data:
        meta = item.get('meta', {})
        key = (meta.get('name', ''), meta.get('section', ''))
        if key not in seen:
            seen.add(key)
            merged.append(item)

    auto_added = 0
    for item in auto_data:
        meta = item.get('meta', {})
        key = (meta.get('name', ''), meta.get('section', ''))
        if key not in seen:
            seen.add(key)
            merged.append(item)
            auto_added += 1

    print(f"\n  人工标注: {len(bio_data)} 条")
    print(f"  自动标注补充: {auto_added} 条")
    print(f"  合并后总计: {len(merged)} 条")

    return merged


def main():
    parser = argparse.ArgumentParser(
        description='Label Studio 标注导出 → BIO 训练数据转换')
    parser.add_argument('--input', type=str, default=None,
                        help='Label Studio 导出的 JSON 文件路径')
    parser.add_argument('--output', type=str, default='corrected_bio.json',
                        help='输出的 BIO 训练数据路径')
    parser.add_argument('--merge', dest='merge', action='store_true', default=True,
                        help='合并自动标注数据 (默认)')
    parser.add_argument('--no-merge', dest='merge', action='store_false',
                        help='不合并自动标注数据；用于独立验证集/测试集')
    args = parser.parse_args()

    input_path = args.input
    if not input_path:
        # 默认使用预标注文件
        input_path = os.path.join(BASE, 'prelabeled_labelstudio.json')

    if not os.path.exists(input_path):
        print(f"文件不存在: {input_path}")
        print("\n用法:")
        print("  1. 在 Label Studio 中完成人工校正")
        print("  2. 点击 Export → JSON 格式导出")
        print("  3. 运行: python ls_to_bio.py --input 导出文件.json")
        return

    # 加载数据
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    print(f"加载数据: {len(data)} 条")

    # 转换
    bio_data, stats = annotations_to_bio(data)
    show_stats(stats, "BIO 转换结果")

    # 合并自动标注
    if args.merge and stats['converted'] < len(data):
        auto_path = os.path.join(BASE, 'labeled_bio.json')
        bio_data = merge_with_auto_labels(bio_data, auto_path)

    # 保存
    output_path = os.path.join(BASE, args.output)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(bio_data, f, ensure_ascii=False, indent=2)

    size_mb = os.path.getsize(output_path) / 1024 / 1024
    print(f"\n✅ 已保存: {output_path} ({size_mb:.1f} MB)")
    print(f"\n下一步: python train_ner_full.py  # 用校正后数据重新训练")


if __name__ == '__main__':
    main()
