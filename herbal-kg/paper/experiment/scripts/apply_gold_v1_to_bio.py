"""C 步：用关系金标 v1 修复 BIO 数据，产出 corrected_bio_v2.json（不动原文件）。

两遍式设计（消除处理顺序依赖）：
  第一遍：对 v1 冻结快照统一解析每条金标的目标跨度，检测跨记录冲突；
  第二遍：一次性落地——先标全部金标跨度，再清除原错误跨度，且清除必须避开所有金标跨度。
定位规则见 property_gold_common.resolve_match（与验收脚本共用）。
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from property_gold_common import (  # noqa: E402
    apply_span, build_index, find_spans, label_ok, norm, resolve_match,
)

ROOT = Path(__file__).resolve().parents[3]
GOLD = ROOT / "论文研究" / "experiment" / "gold"
SRC = ROOT / "corrected_bio.json"
DST = ROOT / "corrected_bio_v2.json"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> None:
    print(f"源文件: {SRC.name}  sha256={sha256(SRC)[:16]}...")
    data = json.loads(SRC.read_text(encoding="utf-8"))
    gold = json.loads((GOLD / "property_relation_gold_v1.json").read_text(encoding="utf-8"))
    idx = build_index(data)
    snapshot = [list(r["labels"]) for r in data]  # 冻结快照，供第一遍解析
    proxy = [{"chars": r["chars"], "labels": snapshot[i], "meta": r["meta"]}
             for i, r in enumerate(data)]

    # ---------- 第一遍：解析目标跨度 + 检测冲突 ----------
    planned: dict[tuple[int, int, int], list[dict]] = defaultdict(list)
    unresolved: list[dict] = []
    actions = Counter()

    for g in gold["records"]:
        herb, verdict = g["herb"], g["verdict"]
        p_gold, p_orig = g["property_gold"], g["property_original"]
        if verdict == "error_no_correction":
            actions["skipped_no_correction"] += 1
            unresolved.append({
                "relation_id": g["relation_id"], "herb": herb, "verdict": verdict,
                "property_original": p_orig, "property_gold": p_gold, "source": g["source"],
                "reason": "判定为错误但未给出正确性质",
            })
            continue
        # 用快照解析，不使用运行中被改动的标签
        match, nmatch, how = resolve_match(proxy, idx, herb, p_gold, g["source"])
        if match is None:
            actions["unresolved_" + how] += 1
            sec = str(g["source"]).rsplit("·", 1)[-1].strip()
            ctx = " / ".join(
                "".join(data[i]["chars"])[:80] for i in idx.get(herb, [])
                if str(data[i].get("meta", {}).get("section", "")).strip() == sec)[:160]
            unresolved.append({
                "relation_id": g["relation_id"], "herb": herb, "verdict": verdict,
                "property_original": p_orig, "property_gold": p_gold, "source": g["source"],
                "match_count": nmatch, "how": how,
                "reason": "更正值在原文中不存在逐字片段" if nmatch == 0 else "同药材多处命中，无法唯一定位",
                "section_context": ctx,
            })
            continue
        planned[match].append({"gold": g, "how": how})

    # 同一跨度被赋予互相矛盾的金标值 → 整组跳过
    target_spans = set(planned)
    conflicted: list[dict] = []
    for span_key, claims in planned.items():
        values = {c["gold"]["property_gold"] for c in claims}
        if len(values) > 1:
            conflicted.append({
                "span": list(span_key), "claims": [
                    {"relation_id": c["gold"]["relation_id"], "herb": c["gold"]["herb"],
                     "property_gold": c["gold"]["property_gold"]} for c in claims],
            })
            for c in claims:
                unresolved.append({
                    "relation_id": c["gold"]["relation_id"], "herb": c["gold"]["herb"],
                    "verdict": c["gold"]["verdict"],
                    "property_original": c["gold"]["property_original"],
                    "property_gold": c["gold"]["property_gold"], "source": c["gold"]["source"],
                    "reason": "同一原文字跨度收到互相矛盾的审核结论",
                })
            del planned[span_key]
    target_spans = set(planned)

    # ---------- 第二遍：落地 ----------
    changes = []
    for (rec_i, s, e), claims in planned.items():
        labels = data[rec_i]["labels"]
        chars = data[rec_i]["chars"]
        g = claims[0]["gold"]
        how = claims[0]["how"]
        if how in ("section", "unlabeled"):
            actions["disambiguated_" + how] += 1

        foreign = [labels[k] for k in range(s, e)
                   if labels[k] not in ("O", "B-PROPERTY", "I-PROPERTY")]
        if foreign:
            actions["skipped_entity_overlap"] += 1
            unresolved.append({
                "relation_id": g["relation_id"], "herb": g["herb"], "verdict": g["verdict"],
                "property_original": g["property_original"], "property_gold": g["property_gold"],
                "source": g["source"], "reason": f"跨度内存在其他实体标签 {sorted(set(foreign))}",
                "section_context": "".join(chars[max(0, s - 10):e + 10]),
            })
            continue

        before = "".join(labels[s:e])
        rec_changed = False
        if not label_ok(labels, s, e):
            apply_span(labels, s, e)
            rec_changed = True
            actions["enforced_correct" if g["verdict"] == "correct" else "migrated_to_correction"] += 1
        else:
            actions["already_ok"] += 1

        cleared = None
        if g["verdict"] == "error_corrected" and norm(g["property_original"]) != norm(g["property_gold"]):
            for os_, oe in find_spans(chars, g["property_original"]):
                if os_ < e and oe > s:            # 与自身金标跨度重叠
                    continue
                if (rec_i, os_, oe) in target_spans:  # 与任何金标跨度重叠 → 保护
                    continue
                if label_ok(labels, os_, oe):
                    cleared = "".join(chars[os_:oe])
                    for k in range(os_, oe):
                        labels[k] = "O"
                    rec_changed = True
                    actions["cleared_original_span"] += 1
                    break

        if rec_changed:
            changes.append({
                "relation_id": g["relation_id"], "herb": g["herb"], "verdict": g["verdict"],
                "record_index": rec_i,
                "section": data[rec_i].get("meta", {}).get("section", ""),
                "property_original": g["property_original"], "property_gold": g["property_gold"],
                "span": [s, e], "labels_before_in_span": before,
                "cleared_original_span": cleared, "resolved_by": how,
                "co_claims": [c["gold"]["relation_id"] for c in claims],
                "source_workbook": g["source_workbook"], "source_seq": g["source_seq"],
            })

    bad_len = sum(1 for r in data if len(r.get("chars", [])) != len(r.get("labels", [])))
    ents = Counter(t[2:] for r in data for t in r["labels"] if t.startswith("B-"))
    DST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n== 修复动作统计 ==")
    for k, v in actions.most_common():
        print(f"  {k:<28} {v}")
    print(f"\n  金标跨度组 = {len(target_spans)}   改动记录数 = {len(changes)}")
    print(f"  未解决 = {len(unresolved)}   自相矛盾跨度 = {len(conflicted)}")
    for c in conflicted:
        print(f"    跨度 {c['span']}: {[x['property_gold'] for x in c['claims']]}")
    print(f"\n  记录数 = {len(data)}  chars/labels 不一致 = {bad_len}")
    print(f"  实体总数 = {sum(ents.values())}")
    for k, v in ents.most_common():
        print(f"    {k:<12}{v:>7}")

    report = {
        "source": SRC.name, "source_sha256": sha256(SRC),
        "output": DST.name, "output_sha256": sha256(DST),
        "gold_file": "property_relation_gold_v1.json",
        "gold_sha256": sha256(GOLD / "property_relation_gold_v1.json"),
        "gold_records_used": len(gold["records"]),
        "actions": dict(actions),
        "target_span_groups": len(target_spans),
        "changed_records": len(changes),
        "unresolved_count": len(unresolved),
        "unresolved": unresolved,
        "conflicted_spans": conflicted,
        "entity_counts_v2": dict(ents),
        "length_mismatch": bad_len,
        "changes": changes,
    }
    out = GOLD / "corrected_bio_v2_change_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写入: {DST}")
    print(f"已写入: {out}")


if __name__ == "__main__":
    main()
