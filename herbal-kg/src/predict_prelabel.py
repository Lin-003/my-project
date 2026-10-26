#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Step 3: 预标注预测 - 用训练好的模型预测所有数据，输出 Label Studio 格式

使用方法:
  1. 先运行 python train_ner_full.py 训练模型
  2. 再运行 python predict_prelabel.py 预测并导出

输出: prelabeled_labelstudio.json
"""

import json, os, torch
from collections import defaultdict
from torch.utils.data import Dataset, DataLoader
from torch.nn.utils.rnn import pad_sequence, pack_padded_sequence, pad_packed_sequence

# ============ 模型定义 (与 train_ner_full.py 相同) ============

from train_ner_full import BiLSTMNER, CRFDecoder, LABEL_LIST, LABEL2ID, ID2LABEL, NUM_LABELS, CONFIG


def load_model(model_dir, device):
    """加载训练好的模型"""
    ckpt = torch.load(os.path.join(model_dir, 'ner_model.pt'),
                      map_location=device, weights_only=False)

    c2i = ckpt['vocab']['char2id']
    m = BiLSTMNER(
        V=ckpt['vocab']['vocab_size'],
        e=ckpt['config']['char_embed_dim'],
        h=ckpt['config']['lstm_hidden'],
        L=ckpt['config']['lstm_layers'],
        N=NUM_LABELS,
        dr=ckpt['config']['dropout'],
    )
    m.load_state_dict(ckpt['model_state_dict'])
    m.to(device).eval()
    return m, c2i


# ============ 预测数据集 ============

class PredDataset(Dataset):
    def __init__(self, data, c2i, max_len=200):
        self.s = []
        for d in data:
            txt = d['data']['text']
            chars = list(txt)[:max_len]
            c_ids = [c2i.get(c, c2i.get('<UNK>', 1)) for c in chars]
            self.s.append({'c': torch.tensor(c_ids, dtype=torch.long),
                           't': txt, 'ch': chars, 'meta': d['data']['meta'],
                           'n': len(c_ids)})

    def __len__(self):
        return len(self.s)

    def __getitem__(self, i):
        return self.s[i]


def collate(batch):
    c = pad_sequence([x['c'] for x in batch], batch_first=True, padding_value=0)
    m = c != 0
    n = torch.tensor([x['n'] for x in batch], dtype=torch.long)
    return {'c': c, 'm': m, 'n': n, 't': [x['t'] for x in batch],
            'ch': [x['ch'] for x in batch], 'meta': [x['meta'] for x in batch]}


# ============ BIO标签转Label Studio实体 ============

def tags_to_entities(pid, mask, chars, id2label):
    seq_len = mask.sum().item()
    preds = pid[:seq_len].tolist()
    entities = []
    start, ctype = None, None
    for i, tid in enumerate(preds):
        tag = id2label.get(tid, 'O')
        if tag.startswith('B-'):
            if start is not None:
                entities.append({"start": start, "end": i, "text": ''.join(chars[start:i]), "labels": [ctype]})
            ctype, start = tag[2:], i
        elif tag.startswith('I-'):
            if ctype is None or tag[2:] != ctype:
                if start is not None:
                    entities.append({"start": start, "end": i, "text": ''.join(chars[start:i]), "labels": [ctype]})
                start = None; ctype = None
        else:
            if start is not None:
                entities.append({"start": start, "end": i, "text": ''.join(chars[start:i]), "labels": [ctype]})
            start = None; ctype = None
    if start is not None:
        entities.append({"start": start, "end": len(chars), "text": ''.join(chars[start:]), "labels": [ctype]})
    return entities


# ============ 主流程 ============

def main():
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f"设备: {device}")

    # 加载模型
    model, c2i = load_model('ner_model', device)
    print("模型加载成功")

    # 加载数据
    with open('本草纲目_labelstudio_split.json', 'r', encoding='utf-8') as f:
        data = json.load(f)
    print(f"数据: {len(data)} 条")

    dl = DataLoader(PredDataset(data, c2i), batch_size=32, shuffle=False, collate_fn=collate)

    results = []; total = 0; counts = defaultdict(int)
    with torch.no_grad():
        for b in dl:
            preds = model(b['c'], b['m'], b['n'])['preds']
            for i in range(len(preds)):
                ents = tags_to_entities(preds[i], b['m'][i], b['ch'][i], ID2LABEL)
                for e in ents:
                    counts[e['labels'][0]] += 1
                results.append({
                    "data": {"text": b['t'][i], "meta": b['meta'][i]},
                    "predictions": [{
                        "model_version": "bilstm-crf-v2",
                        "result": [{"from_name": "label", "to_name": "text",
                                    "type": "labels", "value": e} for e in ents]
                    }]
                })
                total += len(ents)

    output = 'prelabeled_labelstudio.json'
    with open(output, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\n预标注完成!")
    print(f"  任务数: {len(results)}")
    print(f"  实体数: {total}")
    print(f"  实体分布:")
    for t in sorted(counts.keys()):
        print(f"    {t}: {counts[t]}")
    print(f"  输出: {output}")
    print(f"\n导入 Label Studio 即可开始人工校正!")


if __name__ == '__main__':
    main()
