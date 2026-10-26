#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
使用训练好的 NER 模型在标注数据上评估实体级 精确率/召回率/F1
用法:
  python eval_ner.py                       # 评估 labeled_bio.json
  python eval_ner.py --data corrected_bio.json
  python eval_ner.py --data labeled_bio.json --types   # 打印各实体类型明细
输出:
  Micro P / R / F1 及各实体类型的 P / R / F1
"""

import json
import random
import argparse
import time
import torch
from collections import defaultdict
from torch.utils.data import DataLoader

from train_ner_full import BiLSTMNER, NERDataset, collate, _metrics, resolve_bio_path

ID2LABEL = None  # 由 checkpoint 提供


def evaluate(model_path, data_path, batch_size=32, sample_ratio=1.0, seed=42,
             show_types=True, split=False):
    ckpt = torch.load(model_path, map_location='cpu')
    c2i = ckpt['vocab']['char2id']
    cfg = ckpt['config']
    global ID2LABEL
    ID2LABEL = ckpt['id2label']
    label2id = ckpt['label2id']

    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if split:
        # 复现 train_ner_full.py 的 85/15 划分, 只评估 15% 验证集 (无偏估计)
        random.seed(42)
        random.shuffle(data)
        data = data[int(len(data) * 0.85):]
        print(f"[split] 复现训练划分, 使用 15% 验证集: {len(data)} 条")
    elif sample_ratio < 1.0:
        random.seed(seed)
        random.shuffle(data)
        data = data[:int(len(data) * sample_ratio)]

    model = BiLSTMNER(len(c2i), cfg['char_embed_dim'], cfg['lstm_hidden'],
                      cfg['lstm_layers'], len(ID2LABEL), cfg['dropout'])
    model.load_state_dict(ckpt['model_state_dict'])
    model.eval()

    dl = DataLoader(NERDataset(data, c2i), batch_size, False, collate_fn=collate)

    ap, al = [], []
    inference_start = time.perf_counter()
    with torch.no_grad():
        for b in dl:
            preds = model(b['c'], b['m'], b['n'])['preds']
            for i in range(len(preds)):
                L = b['m'][i].sum().item()
                if L == 0:
                    continue
                p = preds[i][:L]
                l = b['l'][i][:L]
                v = l != -100
                ap.extend(p[v].tolist())
                al.extend(l[v].tolist())
    inference_seconds = time.perf_counter() - inference_start
    throughput = len(data) / inference_seconds if inference_seconds else 0.0

    met = _metrics(ap, al)
    micro = met['micro']
    print(f"\n数据: {data_path}  样本数: {len(data)}")
    print("=" * 60)
    print(f"Micro  精确率 P = {micro['P']:.4f}")
    print(f"Micro  召回率 R = {micro['R']:.4f}")
    print(f"Micro  F1      = {micro['F1']:.4f}")
    print(f"评估循环耗时 = {inference_seconds:.4f} 秒（含 DataLoader 批次处理，不含模型/数据加载）")
    print(f"样本吞吐量 = {throughput:.2f} 条/秒")
    print("=" * 60)

    if show_types:
        print(f"\n各实体类型明细:")
        print(f"{'类型':<12s} {'精确率':>8s} {'召回率':>8s} {'F1':>8s} {'实体数':>8s}")
        print("-" * 50)
        for tp in sorted(met.keys()):
            if tp == 'micro':
                continue
            mm = met[tp]
            if mm['n'] > 0:
                print(f"{tp:<12s} {mm['P']:>8.3f} {mm['R']:>8.3f} {mm['F1']:>8.3f} {mm['n']:>8d}")
        print("-" * 50)
    return met


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default=resolve_bio_path(),
                        help='评估数据文件；默认优先使用 corrected_bio.json 作为临时金标准')
    parser.add_argument('--model', default='ner_model/ner_model.pt')
    parser.add_argument('--batch', type=int, default=32)
    parser.add_argument('--sample', type=float, default=1.0,
                        help='随机抽样比例, 例如 0.3 表示只评估 30% 数据')
    parser.add_argument('--split', action='store_true',
                        help='复现训练85/15划分, 仅在15%验证集上评估(无偏)')
    parser.add_argument('--no-types', action='store_true', help='不打印各类型明细')
    args = parser.parse_args()

    evaluate(args.model, args.data, args.batch, args.sample,
             show_types=not args.no_types, split=args.split)
