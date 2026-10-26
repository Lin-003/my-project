"""验证 corrected_bio.json 是否只是 Label Studio predictions 的直接转出（零人工输入）。"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


pre = load(ROOT / "prelabeled_labelstudio.json")
cb = load(ROOT / "corrected_bio.json")

# Label Studio predictions -> char-level label seq
def pred_to_seq(item):
    text = item["data"]["text"]
    labs = [["O"] for _ in text]
    for pred in item.get("predictions") or []:
        for r in pred.get("result") or []:
            if r.get("type") != "labels":
                continue
            val = r["value"]
            s, e = int(val["start"]), int(val["end"])
            t = val["labels"][0]
            for i in range(s, min(e, len(text))):
                labs[i] = ["B-" + t if i == s else "I-" + t]
    return "".join(c for c in text), ["".join(x) for x in labs]


# 建立 text -> 期望标签 映射
pred_map = {}
for it in pre:
    txt, seq = pred_to_seq(it)
    pred_map.setdefault(txt, []).append(seq)

cb_map = {}
for r in cb:
    cb_map.setdefault("".join(r["chars"]), []).append(r["labels"])

match = mismatch = notfound = 0
sample_mismatch = []
for txt, seqs in list(cb_map.items()):
    if txt not in pred_map:
        notfound += len(seqs)
        continue
    for seq in seqs:
        if seq in pred_map[txt]:
            match += 1
        else:
            mismatch += 1
            if len(sample_mismatch) < 3:
                sample_mismatch.append((txt, seq, pred_map[txt]))

print("== corrected_bio.json 与 Label Studio predictions 一致性 ==")
print(f"  完全一致: {match}")
print(f"  文本存在但标签不同: {mismatch}")
print(f"  文本在 predictions 中找不到: {notfound}")
print(f"  合计: {match + mismatch + notfound} (corrected_bio 共 {len(cb)} 条)")

if sample_mismatch:
    print("\n  差异样例:")
    for txt, seq, preds in sample_mismatch:
        print(f"    文本: {txt[:50]!r}")
        print(f"    corrected: {seq[:50]}")
        print(f"    predlabel: {preds[0][:50]}")

print("\n== predictions 中的实体统计 ==")
c = Counter()
for it in pre:
    for pred in it.get("predictions") or []:
        for r in pred.get("result") or []:
            if r.get("type") == "labels":
                c[r["value"]["labels"][0]] += 1
print(f"  {dict(c)}")
print(f"  合计 {sum(c.values())}")

print("\n== 全项目 json 里是否存在人工 annotations ==")
cands = [p for p in ROOT.glob("*.json")]
print(f"  根目录 json 文件: {len(cands)}")
for p in cands:
    try:
        d = load(p)
    except Exception:
        continue
    if isinstance(d, list) and d and isinstance(d[0], dict) and "annotations" in d[0]:
        n = sum(len(x.get("annotations") or []) for x in d)
        print(f"    发现含 annotations 字段: {p.name} -> 人工标注总数 {n}")
