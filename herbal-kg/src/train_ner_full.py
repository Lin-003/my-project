#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Step 2: 训练 BiLSTM-CRF NER 模型 (完整版)

使用方法: python train_ner_full.py

输出: ner_model/ner_model.pt
"""

import json, time, os, random, torch
from pathlib import Path
from collections import Counter, defaultdict

import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from torch.nn.utils.rnn import pad_sequence, pack_padded_sequence, pad_packed_sequence

# ============ 配置 ============
CONFIG = {
    "char_embed_dim": 200,
    "lstm_hidden": 256,
    "lstm_layers": 2,
    "dropout": 0.4,
    "batch_size": 64,
    "epochs": 8,
    "lr": 0.001,
    "weight_decay": 1e-5,
    "gradient_clip": 5.0,
    "seed": 42,
    "output_dir": "ner_model",
}

ENTITY_TYPES = ['HERB', 'ALIAS', 'PROPERTY', 'MERIDIAN', 'INDICATION', 'FORMULA',
                 'ORIGIN', 'PROCESSING', 'PART', 'HARVEST', 'PERSON', 'BOOK']
LABEL_LIST = ['O'] + [f'{p}-{t}' for t in ENTITY_TYPES for p in ['B', 'I']]
LABEL2ID = {l: i for i, l in enumerate(LABEL_LIST)}
ID2LABEL = {i: l for i, l in enumerate(LABEL_LIST)}
NUM_LABELS = len(LABEL_LIST)
IGNORE = -100


def resolve_bio_path(base_dir: str | Path | None = None) -> str:
    """优先使用已人工修正的 BIO 文件作为临时金标准；若不存在则回退到自动标注结果。"""
    base = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent
    for candidate in (base / 'corrected_bio.json', base / 'labeled_bio.json'):
        if candidate.exists():
            return str(candidate)
    return str(base / 'labeled_bio.json')


# ============ 数据处理 ============

def build_vocab(data):
    cc = Counter()
    for d in data:
        for c in d['chars']:
            cc[c] += 1
    c2i = {'<PAD>': 0, '<UNK>': 1}
    for c in sorted([c for c, n in cc.items() if n >= 2]):
        c2i[c] = len(c2i)
    return c2i


class NERDataset(Dataset):
    def __init__(self, data, c2i, max_len=150):
        self.s = []
        for d in data:
            c_ids = [c2i.get(c, 1) for c in d['chars'][:max_len]]
            l_ids = [LABEL2ID.get(l, 0) for l in d['labels'][:max_len]]
            self.s.append({'c': torch.tensor(c_ids, dtype=torch.long),
                           'l': torch.tensor(l_ids, dtype=torch.long),
                           'n': len(c_ids)})

    def __len__(self):
        return len(self.s)

    def __getitem__(self, i):
        return self.s[i]


def collate(batch):
    c = pad_sequence([x['c'] for x in batch], batch_first=True, padding_value=0)
    l = pad_sequence([x['l'] for x in batch], batch_first=True, padding_value=0)
    n = torch.tensor([x['n'] for x in batch], dtype=torch.long)
    m = c != 0
    l = torch.where(m, l, torch.tensor(IGNORE))
    return {'c': c, 'l': l, 'n': n, 'm': m}


# ============ 模型 ============

class CRFDecoder(nn.Module):
    def __init__(self, n_tags):
        super().__init__()
        self.T = nn.Parameter(torch.randn(n_tags, n_tags))
        nn.init.xavier_uniform_(self.T)

    def decode(self, emis, mask):
        B, S, N = emis.shape
        v = emis[:, 0, :].clone()
        bp = []
        for t in range(1, S):
            vt = v.unsqueeze(2) + self.T.unsqueeze(0)
            vm, va = vt.max(dim=1)
            vn = vm + emis[:, t, :]
            v = mask[:, t].unsqueeze(1).float() * vn + (1 - mask[:, t].unsqueeze(1).float()) * v
            bp.append(va)
        bt = v.argmax(dim=1)
        bp_full = torch.zeros(B, S, dtype=torch.long)
        bp_full[:, S - 1] = bt
        for t in range(S - 2, -1, -1):
            bt = bp[t][torch.arange(B), bt]
            bp_full[:, t] = bt
        return bp_full


class BiLSTMNER(nn.Module):
    def __init__(self, V, e, h, L, N, dr=0.4):
        super().__init__()
        self.emb = nn.Embedding(V, e, padding_idx=0)
        self.lstm = nn.LSTM(e, h, L, batch_first=True, bidirectional=True,
                            dropout=dr if L > 1 else 0)
        self.drop = nn.Dropout(dr)
        self.cls = nn.Linear(h * 2, N)
        self.crf = CRFDecoder(N)
        self.loss = nn.CrossEntropyLoss(ignore_index=IGNORE)

    def forward(self, c, m, n, l=None):
        e = self.drop(self.emb(c))
        p = pack_padded_sequence(e, n.cpu(), batch_first=True, enforce_sorted=False)
        o, _ = self.lstm(p)
        o, _ = pad_packed_sequence(o, batch_first=True)
        logits = self.cls(self.drop(o))
        if l is not None:
            return {'loss': self.loss(logits.reshape(-1, NUM_LABELS), l.reshape(-1))}
        return {'preds': self.crf.decode(logits, m)}


# ============ 训练 ============

def train_ep(model, dl, opt):
    model.train()
    total = 0.0
    for b in dl:
        opt.zero_grad()
        loss = model(b['c'], b['m'], b['n'], b['l'])['loss']
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), CONFIG['gradient_clip'])
        opt.step()
        total += loss.item()
    return total / len(dl)


@torch.no_grad()
def eval_ep(model, dl):
    model.eval()
    ap, al = [], []
    for b in dl:
        preds = model(b['c'], b['m'], b['n'])['preds']
        for i in range(len(preds)):
            L = b['m'][i].sum().item()
            if L == 0:
                continue
            p = preds[i][:L]
            l = b['l'][i][:L]
            v = l != IGNORE
            ap.extend(p[v].tolist())
            al.extend(l[v].tolist())
    return _metrics(ap, al)


def _metrics(preds, labels):
    def ents(ids):
        res = defaultdict(list)
        s, t = None, None
        for i, tid in enumerate(ids):
            tag = ID2LABEL.get(tid, 'O')
            if tag.startswith('B-'):
                if s is not None: res[t].append((s, i))
                t, s = tag[2:], i
            elif tag.startswith('I-'):
                if t is None or tag[2:] != t:
                    if s is not None: res[t].append((s, i))
                    s = None; t = None
            else:
                if s is not None: res[t].append((s, i))
                s = None; t = None
        if s is not None: res[t].append((s, len(ids)))
        return res

    pe = ents(preds); le = ents(labels)
    types = set(list(pe) + list(le))
    r = {}; ta = fa = na = 0
    for tp in sorted(types):
        ps = set(pe.get(tp, [])); ls = set(le.get(tp, []))
        _tp = len(ps & ls); _fp = len(ps - ls); _fn = len(ls - ps)
        ta += _tp; fa += _fp; na += _fn
        P = _tp / (_tp + _fp) if _tp + _fp else 0
        R = _tp / (_tp + _fn) if _tp + _fn else 0
        F = 2 * P * R / (P + R) if P + R else 0
        r[tp] = {'P': P, 'R': R, 'F1': F, 'n': _tp + _fn}
    mp = ta / (ta + fa) if ta + fa else 0
    mr = ta / (ta + na) if ta + na else 0
    mf = 2 * mp * mr / (mp + mr) if mp + mr else 0
    r['micro'] = {'P': mp, 'R': mr, 'F1': mf}
    return r


# ============ 主程序 ============

def main():
    random.seed(CONFIG['seed']); torch.manual_seed(CONFIG['seed'])

    data_path = resolve_bio_path()
    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    print(f"数据: {data_path} ({len(data)} 条)")
    random.shuffle(data)
    c2i = build_vocab(data)
    print(f"词表: {len(c2i)}")

    sp = int(len(data) * 0.85)
    tr_dl = DataLoader(NERDataset(data[:sp], c2i), CONFIG['batch_size'], True, collate_fn=collate)
    ev_dl = DataLoader(NERDataset(data[sp:], c2i), CONFIG['batch_size'], False, collate_fn=collate)
    print(f"训练: {len(data[:sp])}, 验证: {len(data[sp:])}")

    m = BiLSTMNER(len(c2i), CONFIG['char_embed_dim'], CONFIG['lstm_hidden'],
                  CONFIG['lstm_layers'], NUM_LABELS, CONFIG['dropout'])
    print(f"参数: {sum(p.numel() for p in m.parameters()):,}")

    opt = optim.AdamW(m.parameters(), lr=CONFIG['lr'], weight_decay=CONFIG['weight_decay'])
    sch = optim.lr_scheduler.ReduceLROnPlateau(opt, mode='max', factor=0.5, patience=3)

    bf = 0.0
    print(f"\n训练 {CONFIG['epochs']} epochs...\n" + "=" * 60)
    for ep in range(CONFIG['epochs']):
        t0 = time.time()
        loss = train_ep(m, tr_dl, opt)
        met = eval_ep(m, ev_dl)
        f1 = met['micro']['F1']
        t1 = time.time() - t0
        print(f"Epoch {ep+1}/{CONFIG['epochs']} | Loss={loss:.3f} | Micro F1={f1:.4f} | {t1:.1f}s")
        for tp in sorted(met.keys()):
            mm = met[tp]
            if tp != 'micro' and mm['n'] > 0:
                print(f"  {tp:12s} P={mm['P']:.3f} R={mm['R']:.3f} F1={mm['F1']:.3f} (n={mm['n']})")
        sch.step(f1)
        if f1 > bf:
            bf = f1
            os.makedirs(CONFIG['output_dir'], exist_ok=True)
            torch.save({
                'model_state_dict': m.state_dict(),
                'vocab': {'char2id': c2i, 'vocab_size': len(c2i)},
                'config': CONFIG, 'label_list': LABEL_LIST,
                'label2id': LABEL2ID, 'id2label': ID2LABEL,
            }, os.path.join(CONFIG['output_dir'], 'ner_model.pt'))
            print(f"  -> 保存 (F1={bf:.4f})")
    print(f"\n完成! 最佳 F1: {bf:.4f}")


if __name__ == '__main__':
    main()
