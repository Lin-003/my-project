"""审核待建人工金标测试集的设计质量（只读，不修改任何数据）。"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPLITS = ROOT / "论文研究" / "experiment" / "splits"


def load(p: Path):
    with p.open(encoding="utf-8") as f:
        return json.load(f)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


manifest = load(SPLITS / "split_manifest.json")
test = load(SPLITS / "test_review_source.json")
tasks = load(SPLITS / "test_labelstudio_tasks.json")
train = load(SPLITS / "train_silver.json")
val = load(SPLITS / "validation_silver.json")

# ---------- 1. 文件哈希一致性 ----------
section("1. 文件哈希 vs manifest 声明")
for name, declared in manifest["files"].items():
    actual = sha256(SPLITS / name)
    print(f"  {'OK  ' if actual == declared else 'MISMATCH'} {name}\n         declared={declared[:16]}... actual={actual[:16]}...")

# ---------- 2. 三集合分组与泄漏 ----------
section("2. 药材分组与跨集合泄漏")
names = {k: [r["meta"]["name"] for r in v] for k, v in
         (("train", train), ("validation", val), ("test", test))}
sets = {k: set(v) for k, v in names.items()}
for a in sets:
    for b in sets:
        if a < b:
            print(f"  {a} & {b}: {len(sets[a] & sets[b])} 个共有药材  {'OK' if not (sets[a] & sets[b]) else '!! 泄漏'}")

print(f"\n  药材数 manifest={manifest['medicine_counts']}  实测={ {k: len(v) for k, v in sets.items()} }")
print(f"  记录数 manifest={manifest['record_counts']}  实测={ {k: len(v) for k, v in names.items()} }")

# 文本级泄漏
text_of = lambda r: "".join(r["chars"]) if "chars" in r else r["data"]["text"]
train_texts = {text_of(r) for r in train}
val_texts = {text_of(r) for r in val}
test_texts = [text_of(r) for r in test]
print(f"  test 文本同时出现在 train: {len(set(test_texts) & train_texts)}")
print(f"  test 文本同时出现在 validation: {len(set(test_texts) & val_texts)}")
print(f"  test 内部重复文本: {len(test_texts) - len(set(test_texts))}")

# 单字药材名（歧义风险）
short = sorted(n for s in sets.values() for n in s if len(n) <= 2)
print(f"  长度<=2 的药材名: {len(short)} 个，例: {short[:12]}")
test_short = sorted(n for n in sets['test'] if len(n) <= 2)
print(f"  其中 test 集内: {len(test_short)} 个 -> {test_short}")

# ---------- 3. 栏目分布（可评测性核心） ----------
section("3. 栏目 section 分布 —— 决定测试集能评哪类实体")
def sec_counter(rows, key="meta"):
    return Counter(r[key].get("section", "<无>") for r in rows)

tc, vc = sec_counter(test), sec_counter(val)
allt = sorted(set(tc) | set(vc), key=lambda x: -tc.get(x, 0))
print(f"  {'section':<14}{'test':>7}{'val':>7}")
for s in allt:
    print(f"  {s:<14}{tc.get(s, 0):>7}{vc.get(s, 0):>7}")

# ---------- 4. 文本长度 ----------
section("4. 文本长度分布（字符数）")
def stats(rows):
    L = sorted(len(text_of(r)) for r in rows)
    n = len(L)
    return dict(n=n, min=L[0], p25=L[n // 4], median=L[n // 2], p75=L[3 * n // 4],
                max=L[-1], mean=round(sum(L) / n, 1))

for label, rows in (("test", test), ("validation", val), ("train", train)):
    st = stats(rows)
    print(f"  {label:<11} n={st['n']:<6} min={st['min']:<5} p25={st['p25']:<5} median={st['median']:<5} p75={st['p75']:<5} mean={st['mean']:<7} max={st['max']}")

for thr in (5, 10, 20, 50):
    c = sum(1 for r in test if len(text_of(r)) < thr)
    print(f"  test 中长度 < {thr} 字符: {c} 条 ({c / len(test) * 100:.1f}%)")

# ---------- 5. sample_id 与两份文件对应 ----------
section("5. test_review_source 与 labelstudio_tasks 对应性")
ids_src = [r["meta"].get("sample_id") for r in test]
ids_tsk = [json.loads(r["data"]["meta"]).get("sample_id") for r in tasks]
print(f"  source 有 sample_id: {sum(1 for i in ids_src if i)}/{len(ids_src)}")
print(f"  tasks  有 sample_id: {sum(1 for i in ids_tsk if i)}/{len(ids_tsk)}")
print(f"  sample_id 唯一性 source: {len(set(ids_src))} / {len(ids_src)}")
print(f"  tasks 未匹配到 source: {len(set(ids_tsk) - set(ids_src))}")
print(f"  文本一致性: {sum(1 for r, t in zip(test, tasks) if text_of(r) == t['data']['text'])} / {len(test)}")
print(f"  tasks 是否含预标注 predictions: {any('predictions' in r for r in tasks)}")
print(f"  tasks 是否含标注配置: {[k for k in tasks[0] if k != 'data']}")

# ---------- 6. meta 字段完整度 ----------
section("6. meta 字段（可追溯证据所需）")
for label, rows in (("test", test), ("validation", val)):
    keys = Counter()
    for r in rows:
        for k in r["meta"]:
            keys[k] += 1
    print(f"  {label}: {dict(keys)}")
print(f"  test 中 section 缺失: {sum(1 for r in test if 'section' not in r['meta'])}")
print(f"  test 中缺 category: {sum(1 for r in test if 'category' not in r['meta'])}")

# ---------- 7. 标签体系对比 ----------
section("7. 标签体系：labeled_bio.json vs corrected_bio.json")
def label_set(path: Path):
    data = load(path)
    tags = set()
    for r in data:
        for t in r.get("labels", []):
            if t != "O":
                tags.add(t.split("-", 1)[1] if "-" in t else t)
    return tags, len(data)

for fn in ("labeled_bio.json", "corrected_bio.json"):
    p = ROOT / fn
    if p.exists():
        tags, n = label_set(p)
        print(f"  {fn:<22} n={n:<6} 实体类型({len(tags)}): {sorted(tags)}")
    else:
        print(f"  {fn:<22} 不存在")

silver_declared = set(manifest["train_validation_entity_counts"]["train"])
print(f"  manifest 声明的类型({len(silver_declared)}): {sorted(silver_declared)}")

# ---------- 8. test 集预期可评测的实体量（用银标参考，非金标） ----------
section("8. test 集可评测实体规模（据 labeled_bio 银标估算，仅作代表性参考）")
labeled = load(ROOT / "labeled_bio.json")
tcnt = Counter()
for r in labeled:
    if r["meta"].get("name") in sets["test"]:
        for t in r.get("labels", []):
            if t.startswith("B-"):
                tcnt[t[2:]] += 1
vcnt = Counter()
for r in labeled:
    if r["meta"].get("name") in sets["validation"]:
        for t in r.get("labels", []):
            if t.startswith("B-"):
                vcnt[t[2:]] += 1
print(f"  {'实体类型':<14}{'test(估)':>10}{'val(估)':>10}")
for k in sorted(set(tcnt) | set(vcnt), key=lambda x: -tcnt.get(x, 0)):
    print(f"  {k:<14}{tcnt.get(k, 0):>10}{vcnt.get(k, 0):>10}")
print(f"  {'合计':<14}{sum(tcnt.values()):>10}{sum(vcnt.values()):>10}")

# ---------- 9. 覆盖率 ----------
section("9. 药材覆盖率")
book = load(ROOT / "本草纲目.json")
book_names = {r["name"] for r in book}
all_names = set().union(*sets.values())
print(f"  本草纲目.json 药材: {len(book_names)}")
print(f"  BIO 划分覆盖药材: {len(all_names)}  ({len(all_names) / len(book_names) * 100:.1f}%)")
print(f"  未被 BIO 覆盖: {len(book_names - all_names)} 个，例: {sorted(book_names - all_names)[:10]}")
print(f"  BIO 有但本草纲目.json 无: {len(all_names - book_names)} 个，例: {sorted(all_names - book_names)[:10]}")
