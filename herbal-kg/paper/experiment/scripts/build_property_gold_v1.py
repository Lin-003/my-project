"""A 步：把人工性质关系审核冻结为关系级金标 v1。

键统一用「未补全版」的原始性质值，补全版仅按序号挂接判定与更正，
避免补全版覆写 col3 造成的键错位。
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "论文研究" / "experiment" / "gold"
OUT.mkdir(parents=True, exist_ok=True)

PROPERTY_PHRASE = re.compile(
    r"(?:微)?[甘辛苦酸咸涩淡]+(?:[、，,]\s*(?:微)?[甘辛苦酸咸涩淡]+)*"
    r"\s*[；;，,、]?\s*(?:(?:大|小|微)?[温热平凉寒])?"
    r"\s*[；;，,、]?\s*(?:无\s*毒|有\s*(?:大\s*|小\s*|微\s*)?毒|(?:大|小|微)\s*毒)?"
)

# (标签, 原始工作簿, 补全工作簿, 优先级)
BATCHES = [
    ("500例", "随机药材性质关系审核_500例.xlsx", "随机药材性质关系审核_500例_药性更正补全.xlsx", 3),
    ("300例", "随机药材性质关系审核_300例.xlsx", "随机药材性质关系审核_300例_药性更正补全.xlsx", 2),
    ("100例", "随机药材性质关系审核.xlsx", "随机药材性质关系审核_性质更正补全.xlsx", 1),
]

HEADERS = ["序号", "药材名称", "关系", "药材性质", "相关来源", "来源原文", "人工审核结论", "审核备注"]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def complete_property_text(src: str, start: int, end: int, fallback: str) -> str:
    for m in PROPERTY_PHRASE.finditer(src):
        if m.start() < end and m.end() > start:
            return m.group().strip()
    return fallback


# ---------- 1. 抽样总体 ----------
def build_population() -> list[dict]:
    tasks = json.loads((ROOT / "prelabeled_labelstudio.json").read_text(encoding="utf-8"))
    pop, seen = [], set()
    for task in tasks:
        data = task.get("data", {})
        meta = data.get("meta", {})
        if isinstance(meta, str):
            meta = json.loads(meta)
        herb = str(meta.get("name", "")).strip()
        if not herb:
            continue
        src = str(data.get("text", ""))
        for ann in task.get("annotations") or task.get("predictions") or []:
            for r in ann.get("result", []):
                v = r.get("value", {})
                if "PROPERTY" not in v.get("labels", []):
                    continue
                raw = str(v.get("text", "")).strip()
                if not raw:
                    continue
                s = max(0, min(len(src), int(v.get("start", 0))))
                e = max(s, min(len(src), int(v.get("end", 0))))
                prop = complete_property_text(src, s, e, raw)
                k = (herb, prop)
                if k in seen:
                    continue
                seen.add(k)
                ex_s = max(0, s - 120)
                ex_e = min(len(src), e + 280)
                excerpt = src[ex_s:ex_e].strip()
                if ex_s:
                    excerpt = "..." + excerpt
                if ex_e < len(src):
                    excerpt += "..."
                source = "《本草纲目》"
                if meta.get("category"):
                    source += f" {meta['category']}"
                if meta.get("section"):
                    source += f"·{meta['section']}"
                pop.append({
                    "herb": herb, "property": prop, "source": source, "excerpt": excerpt,
                    "section": str(meta.get("section", "")).strip(),
                })
    return pop


# ---------- 2. 三批按序号挂接 ----------
def read_rows(path: Path) -> dict[int, tuple]:
    ws = load_workbook(path, read_only=True, data_only=True).active
    out = {}
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not any(c not in (None, "") for c in r):
            continue
        try:
            seq = int(r[0])
        except (TypeError, ValueError):
            continue
        out[seq] = r
    return out


def verdict_class(v: str) -> str:
    v = (v or "").strip()
    if v == "正确":
        return "correct"
    if v.startswith("错误"):
        return "error"
    return "unfilled"


def build_ledger() -> tuple[dict, list]:
    ledger: dict[tuple, list] = defaultdict(list)
    audit = []
    for tag, raw_fn, fix_fn, prio in BATCHES:
        raw_p, fix_p = ROOT / raw_fn, ROOT / fix_fn
        if not (raw_p.exists() and fix_p.exists()):
            audit.append(f"跳过 {tag}：文件缺失")
            continue
        raw, fix = read_rows(raw_p), read_rows(fix_p)
        missing = sorted(set(raw) ^ set(fix))
        audit.append(
            f"{tag}: 原始 {len(raw)} 行 / 补全 {len(fix)} 行，序号不一致 {len(missing)} 个"
            + (f"（{missing[:5]}）" if missing else "")
        )
        changed = 0
        for seq, rfix in fix.items():
            rraw = raw.get(seq)
            if rraw is None:
                continue
            herb = str(rraw[1] or "").strip()
            prop_raw = str(rraw[3] or "").strip()
            prop_fix = str(rfix[3] or "").strip()
            verdict = str(rfix[6] or "").strip()
            note = str(rfix[7] or "").strip()
            if prop_fix and prop_fix != prop_raw:
                changed += 1
            ledger[(herb, prop_raw)].append({
                "batch": tag, "priority": prio, "seq": seq,
                "verdict_raw": verdict,
                "verdict": verdict_class(verdict),
                "property_gold": prop_fix or prop_raw,
                "has_correction": bool(prop_fix and prop_fix != prop_raw),
                "note": note,
                "source": str(rraw[4] or "").strip(),
                "excerpt": str(rraw[5] or "").strip(),
                "workbook_fix": fix_fn, "workbook_raw": raw_fn,
            })
        audit.append(f"    └ 补全版相对原始版改动性质值 {changed} 行")
    return ledger, audit


def resolve(obs: list) -> dict:
    """同一条关系多批判定时，按批优先级取最高；记录冲突。"""
    obs = sorted(obs, key=lambda x: -x["priority"])
    judged = [o for o in obs if o["verdict"] != "unfilled"]
    pick = judged[0] if judged else obs[0]
    conflicts = sorted({o["verdict_raw"] or "<空>" for o in obs})
    return {
        "resolved": pick,
        "conflict": len([c for c in conflicts if c not in ("<空>",)]) > 1,
        "conflict_detail": conflicts if len(set(conflicts)) > 1 else [],
        "batches": [o["batch"] for o in obs],
    }


def main() -> None:
    pop = build_population()
    ledger, audit = build_ledger()
    pop_keys = {(r["herb"], r["property"]) for r in pop}

    print("== 构建审计 ==")
    for a in audit:
        print("  " + a)
    print(f"  抽样总体 N = {len(pop)}（涉及药材 {len({r['herb'] for r in pop})}）")
    print(f"  审核账本唯一关系 = {len(ledger)}")

    gold, pending, conflicts, legacy = [], [], [], []
    stats = Counter()
    for key, obs in ledger.items():
        res = resolve(obs)
        pick = res["resolved"]
        if res["conflict"]:
            conflicts.append((key, res))
        if key not in pop_keys:
            # 100例批由旧版 export 脚本导出（无 complete_property_text 补全），
            # 性质值为截断原值，无法对齐当前总体；保留为 legacy 证据，不计入金标。
            stats["legacy_unmapped"] += 1
            legacy.append({
                "herb": key[0],
                "property_in_sheet": key[1],
                "verdict_raw": pick["verdict_raw"],
                "property_gold": pick["property_gold"],
                "note": pick["note"],
                "source_workbook": pick["workbook_fix"],
                "source_seq": pick["seq"],
                "reason": "旧版 export 脚本导出的截断性质值，无法对齐当前总体键",
            })
            continue
        if pick["verdict"] == "correct":
            stats["correct"] += 1
            gold.append({
                "relation_id": f"PROP-{len(gold) + 1:04d}",
                "herb": key[0],
                "property_original": key[1],
                "property_gold": key[1],
                "verdict": "correct",
                "error_type": None,
                "evidence_excerpt": pick["excerpt"],
                "source": pick["source"],
                "note": pick["note"],
                "reviewer": "<待补>",
                "reviewed_at": "<待补>",
                "source_workbook": pick["workbook_fix"],
                "source_seq": pick["seq"],
                "batches": pick["batch"],
            })
        elif pick["verdict"] == "error":
            stats["error"] += 1
            gold.append({
                "relation_id": f"PROP-{len(gold) + 1:04d}",
                "herb": key[0],
                "property_original": key[1],
                "property_gold": pick["property_gold"],
                "verdict": "error_corrected" if pick["has_correction"] else "error_no_correction",
                "error_type": None,
                "evidence_excerpt": pick["excerpt"],
                "source": pick["source"],
                "note": pick["note"],
                "reviewer": "<待补>",
                "reviewed_at": "<待补>",
                "source_workbook": pick["workbook_fix"],
                "source_seq": pick["seq"],
                "batches": pick["batch"],
            })
        else:
            stats["unfilled"] += 1
            pending.append({"key": key, "reason": "has_row_no_verdict", "obs": pick})

    # 从未审核
    for key in sorted(pop_keys - set(ledger)):
        stats["untouched"] += 1
        r = next(x for x in pop if (x["herb"], x["property"]) == key)
        pending.append({"key": key, "reason": "never_reviewed", "obs": r})

    in_ledger = len(gold) + len(legacy) + stats["unfilled"]
    covered = len(gold) + len(pending)
    print(f"\n== 判定结果 == {dict(stats)}")
    print(f"  金标 v1 = {len(gold)} 条（correct {stats['correct']} + error {stats['error']}）")
    print(f"  待补审 = {len(pending)} 条（未触及 {stats['untouched']} + 有行无判定 {stats['unfilled']}）")
    print(f"  legacy 未映射 = {len(legacy)} 条（100例批截断值，单独归档）")
    print(f"  校验① 金标+legacy+无判定 == 账本： {in_ledger} == {len(ledger)} "
          f"{'OK' if in_ledger == len(ledger) else '不一致'}")
    print(f"  校验② 金标+待补审 == 总体（legacy 不属总体）： {covered} == {len(pop)} "
          f"{'OK' if covered == len(pop) else '不一致'}")
    print(f"  当前判定覆盖率 = {len(gold)}/{len(pop)} = {len(gold) / len(pop) * 100:.1f}%")
    print(f"  跨批判定冲突 = {len(conflicts)} 条")
    for k, r in conflicts[:5]:
        print(f"    {k[0]} / {k[1]} -> {r['conflict_detail']}")

    # ---------- 落盘 ----------
    gold_doc = {
        "schema_version": 1,
        "task": "herb_property_relation_verification",
        "granularity": "relation: (herb, property) —— 非字符级 BIO 标注",
        "population_size": len(pop),
        "reviewed_unique": len(ledger),
        "records": gold,
        "legacy_unmapped": legacy,
    }
    (OUT / "property_relation_gold_v1.json").write_text(
        json.dumps(gold_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    pending_doc = {
        "schema_version": 1,
        "population_size": len(pop),
        "population": pop,
        "pending": pending,
    }
    (OUT / "_pending_review_v1.json").write_text(
        json.dumps(pending_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # 错误率（仅 500 例批：全填、内部一致）
    b500 = [(k, o) for k, obs in ledger.items() for o in obs if o["batch"] == "500例"]
    e500 = sum(1 for k, o in b500 if o["verdict"] == "error")
    c500 = sum(1 for k, o in b500 if o["verdict"] == "correct")
    import math
    n = e500 + c500
    p = e500 / n
    z = 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = z / d * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    lo, hi = max(0, c - m), min(1, c + m)

    manifest = {
        "schema_version": 1,
        "gold_file": "property_relation_gold_v1.json",
        "gold_sha256": sha256(OUT / "property_relation_gold_v1.json"),
        "population_size": len(pop),
        "population_definition": "prelabeled_labelstudio.json 中 PROPERTY 标注，按 (药材名, 完整性味短语) 去重",
        "reviewed_unique": len(ledger),
        "coverage": round(len(ledger) / len(pop), 4),
        "gold_records": len(gold),
        "pending_records": len(pending),
        "legacy_unmapped_records": len(legacy),
        "conflicts": len(conflicts),
        "error_rate_500_batch": {
            "errors": e500, "judged": n, "rate": round(p, 4),
            "wilson_95ci": [round(lo, 4), round(hi, 4)],
            "note": "唯一内部一致且全填的一批；其余两批只标错误不标正确，其表面错误率不可用",
        },
        "source_workbooks": {
            p.name: sha256(p) for p in sorted(ROOT.glob("随机药材性质关系审核*.xlsx"))
        },
        "limitations": [
            "关系级而非字符级：不能用于实体边界 F1 评测",
            "单人单遍，无独立性，无标注者一致性（κ）",
            "reviewer / reviewed_at 尚未登记",
            "覆盖率见 coverage；未达全覆盖，不可直接当训练集金标",
        ],
    }
    (OUT / "property_relation_gold_v1_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n已写入: {OUT / 'property_relation_gold_v1.json'}")
    print(f"已写入: {OUT / 'property_relation_gold_v1_manifest.json'}")
    print(f"已写入: {OUT / '_pending_review_v1.json'}")
    print(f"\n500 例批错误率 = {p * 100:.1f}% [{lo * 100:.1f}%, {hi * 100:.1f}%]  (n={n})")


if __name__ == "__main__":
    main()
