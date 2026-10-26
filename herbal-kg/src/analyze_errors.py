#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NER 模型错误分析工具
====================
在留出验证集上对模型预测做多维度分析:
  1. 混淆矩阵 (真实类型 vs 预测类型)
  2. 错误类型分解: 完全匹配 / 类型错误 / 边界错误 / 漏标 / 误标
  3. 按栏目(section)分层评估 P/R/F1
  4. 按实体类型评估
  5. 错误样本抽样展示

用法:
  python analyze_errors.py
  python analyze_errors.py --data corrected_bio.json
  python analyze_errors.py --no-split      # 评估全部数据(含训练集, 偏乐观)
"""

import json
import random
import argparse
import torch
from collections import defaultdict, Counter
from torch.utils.data import DataLoader

from train_ner_full import BiLSTMNER, NERDataset, collate


def extract_entities(labels):
    """把标签序列转为实体列表 [(type, start, end)]"""
    ents = []
    s, t = None, None
    for i, l in enumerate(labels):
        if l.startswith('B-'):
            if s is not None:
                ents.append((t, s, i))
            t, s = l[2:], i
        elif l.startswith('I-'):
            if t is None or l[2:] != t:
                if s is not None:
                    ents.append((t, s, i))
                s, t = None, None
        else:
            if s is not None:
                ents.append((t, s, i))
            s, t = None, None
    if s is not None:
        ents.append((t, s, len(labels)))
    return ents


def overlap(a, b):
    s = max(a[0], b[0]); e = min(a[1], b[1])
    return max(0, e - s)


def analyze(model_path, data_path, split=True):
    ckpt = torch.load(model_path, map_location='cpu')
    c2i = ckpt['vocab']['char2id']
    cfg = ckpt['config']
    id2label = ckpt['id2label']

    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if split:
        random.seed(42)
        random.shuffle(data)
        data = data[int(len(data) * 0.85):]
        print(f"[split] 15% 验证集: {len(data)} 条")

    model = BiLSTMNER(len(c2i), cfg['char_embed_dim'], cfg['lstm_hidden'],
                      cfg['lstm_layers'], len(id2label), cfg['dropout'])
    model.load_state_dict(ckpt['model_state_dict'])
    model.eval()

    dl = DataLoader(NERDataset(data, c2i), 32, False, collate_fn=collate)

    samples = []  # (chars, gold_ents, pred_ents, meta)
    with torch.no_grad():
        for bi, b in enumerate(dl):
            preds = model(b['c'], b['m'], b['n'])['preds']
            base = bi * 32
            for i in range(len(preds)):
                L = b['m'][i].sum().item()
                if L == 0:
                    continue
                item = data[base + i]
                gold_labels = item['labels'][:L]
                pred_labels = [id2label.get(int(x), 'O') for x in preds[i][:L]]
                gold_ents = extract_entities(gold_labels)
                pred_ents = extract_entities(pred_labels)
                samples.append({
                    'chars': item['chars'][:L],
                    'gold': gold_ents,
                    'pred': pred_ents,
                    'meta': item.get('meta', {})})

    # ============ 1. 实体级匹配 ============
    stats = Counter()
    conf = defaultdict(Counter)  # 混淆矩阵: gold_type -> pred_type
    by_section = defaultdict(lambda: {'tp': 0, 'fp': 0, 'fn': 0})
    by_type = defaultdict(lambda: {'tp': 0, 'fp': 0, 'fn': 0})
    errors = []  # 错误样本

    for s in samples:
        gold = s['gold']; pred = s['pred']
        gold_unused = list(gold)
        pred_unused = list(pred)
        matched_gold = set()
        matched_pred = set()

        for gi, g in enumerate(gold):
            best, best_ov = None, 0
            for pi, p in enumerate(pred):
                if pi in matched_pred:
                    continue
                ov = overlap((g[1], g[2]), (p[1], p[2]))
                if ov > best_ov:
                    best, best_ov = (pi, p), ov
            if best and best_ov > 0:
                pi, p = best
                matched_pred.add(pi); matched_gold.add(gi)
                sec = s['meta'].get('section', '?')
                if g[0] == p[0] and g[1] == p[1] and g[2] == p[2]:
                    stats['完全匹配'] += 1
                    by_section[sec]['tp'] += 1
                    by_type[g[0]]['tp'] += 1
                elif g[0] == p[0]:  # 类型对, 边界错
                    stats['边界错误'] += 1
                else:  # 类型错
                    stats['类型错误'] += 1
                    conf[g[0]][p[0]] += 1
                # 记录部分匹配(类型对边界错/类型错)
                if g[0] != p[0] or g[1] != p[1] or g[2] != p[2]:
                    errors.append(('部分匹配', s, g, p))
            else:
                stats['漏标'] += 1
                sec = s['meta'].get('section', '?')
                by_section[sec]['fn'] += 1
                by_type[g[0]]['fn'] += 1
                errors.append(('漏标', s, g, None))

        for pi, p in enumerate(pred):
            if pi not in matched_pred:
                stats['误标'] += 1
                sec = s['meta'].get('section', '?')
                by_section[sec]['fp'] += 1
                by_type[p[0]]['fp'] += 1
                errors.append(('误标', s, None, p))

    total_pp = sum(v['tp'] + v['fp'] for v in by_type.values())
    print("\n" + "=" * 60)
    print("  实体级错误分析")
    print("=" * 60)
    for k, v in stats.most_common():
        print(f"  {k:8s}: {v}")

    print("\n  ── 混淆矩阵 (类型错误: 真实类型 → 预测类型) ──")
    if conf:
        types = sorted(set(list(conf.keys()) + [t for d in conf.values() for t in d]))
        print(f"  {'真实\\预测':<10s}" + "".join(f"{t[:6]:>7s}" for t in types))
        for gt in types:
            row = conf.get(gt, {})
            print(f"  {gt:<10s}" + "".join(f"{row.get(pt,0):>7d}" for pt in types))

    # ============ 2. 按栏目分层 ============
    print("\n  ── 按栏目分层评估 ──")
    print(f"  {'栏目':<8s} {'精确率':>8s} {'召回率':>8s} {'F1':>8s} {'实体数':>8s}")
    print("  " + "-" * 45)
    for sec in sorted(by_section, key=lambda k: -(by_section[k]['tp'] + by_section[k]['fn'])):
        v = by_section[sec]
        tp, fp, fn = v['tp'], v['fp'], v['fn']
        p = tp / (tp + fp) if tp + fp else 0
        r = tp / (tp + fn) if tp + fn else 0
        f = 2 * p * r / (p + r) if p + r else 0
        print(f"  {sec:<8s} {p:>8.3f} {r:>8.3f} {f:>8.3f} {tp+fn:>8d}")

    # ============ 3. 按实体类型 ============
    print("\n  ── 按实体类型评估 ──")
    print(f"  {'类型':<10s} {'精确率':>8s} {'召回率':>8s} {'F1':>8s} {'实体数':>8s}")
    print("  " + "-" * 45)
    for tp_ in sorted(by_type, key=lambda k: -(by_type[k]['tp'] + by_type[k]['fn'])):
        v = by_type[tp_]
        tp, fp, fn = v['tp'], v['fp'], v['fn']
        p = tp / (tp + fp) if tp + fp else 0
        r = tp / (tp + fn) if tp + fn else 0
        f = 2 * p * r / (p + r) if p + r else 0
        print(f"  {tp_:<10s} {p:>8.3f} {r:>8.3f} {f:>8.3f} {tp+fn:>8d}")

    # ============ 4. 错误样本抽样 ============
    print("\n  ── 错误样本抽样 (前 12 条) ──")
    random.seed(7)
    random.shuffle(errors)
    for kind, s, g, p in errors[:12]:
        text = ''.join(s['chars'])
        meta = s['meta']
        if kind == '漏标':
            det = f"漏标  {g[0]}[{''.join(s['chars'][g[1]:g[2]])}]"
        elif kind == '误标':
            det = f"误标  {p[0]}[{''.join(s['chars'][p[1]:p[2]])}]"
        else:
            gtxt = ''.join(s['chars'][g[1]:g[2]])
            ptxt = ''.join(s['chars'][p[1]:p[2]])
            det = f"金:{g[0]}[{gtxt}] 预:{p[0]}[{ptxt}]"
        ctx = text[:60] + ('…' if len(text) > 60 else '')
        print(f"  [{meta.get('name','?')}/{meta.get('section','?')}] {det}")
        print(f"    …{ctx}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default='labeled_bio.json')
    parser.add_argument('--model', default='ner_model/ner_model.pt')
    parser.add_argument('--no-split', action='store_true',
                        help='评估全部数据(含训练集,偏乐观)')
    args = parser.parse_args()
    analyze(args.model, args.data, split=not args.no_split)
