"""性质关系金标 ↔ BIO 定位的共享逻辑（修复与验收共用，避免判定漂移）。"""
from __future__ import annotations


def norm(s: str) -> str:
    return "".join(str(s or "").split())


def find_spans(chars: list[str], target: str) -> list[tuple[int, int]]:
    """在字符序列中定位目标串（忽略空白），返回所有 [start, end)。"""
    t = norm(target)
    if not t:
        return []
    pos = [i for i, c in enumerate(chars) if not c.isspace()]
    src = "".join(chars[i] for i in pos)
    out, off = [], src.find(t)
    while off >= 0:
        out.append((pos[off], pos[off + len(t) - 1] + 1))
        off = src.find(t, off + 1)
    return out


def property_spans(labels: list[str]) -> list[tuple[int, int]]:
    spans, i = [], 0
    while i < len(labels):
        if labels[i] != "B-PROPERTY":
            i += 1
            continue
        e = i + 1
        while e < len(labels) and labels[e] == "I-PROPERTY":
            e += 1
        spans.append((i, e))
        i = e
    return spans


def label_ok(labels: list[str], s: int, e: int) -> bool:
    return s < len(labels) and labels[s] == "B-PROPERTY" and all(
        x == "I-PROPERTY" for x in labels[s + 1:e])


def apply_span(labels: list[str], s: int, e: int) -> None:
    labels[s] = "B-PROPERTY"
    for i in range(s + 1, e):
        labels[i] = "I-PROPERTY"


def build_index(data: list[dict]) -> dict[str, list[int]]:
    idx: dict[str, list[int]] = {}
    for i, rec in enumerate(data):
        idx.setdefault(str(rec.get("meta", {}).get("name", "")).strip(), []).append(i)
    return idx


def instance_span(rec: dict, s: int, e: int) -> tuple[tuple[int, int], int, str]:
    """返回跨度归属判定：(index, count) 与消歧方式。"""
    return (s, e), 0, ""


def resolve_match(
    data: list[dict],
    idx: dict[str, list[int]],
    herb: str,
    target: str,
    gold_source: str,
) -> tuple[tuple[int, int, int] | None, int, str]:
    """定位唯一跨度。

    返回 (record_index, start, end) 或 None；同时返回命中数与消歧方式。
    消歧顺序：
      1. 命中 1 处直接采用
      2. 全部命中处均已完整标注 → 视为已落实（取第一处），方式 all_labeled
      3. 按 gold 来源栏目筛选，剩 1 处 → section
      4. 同栏目仍多处时，取唯一未标注的那处 → unlabeled
    """
    matches = [(i, s, e) for i in idx.get(herb, [])
               for s, e in find_spans(data[i]["chars"], target)]
    if not matches:
        return None, 0, "not_found"
    if len(matches) == 1:
        return matches[0], 1, "unique"
    if all(label_ok(data[i]["labels"], s, e) for i, s, e in matches):
        return matches[0], len(matches), "all_labeled"
    sec = str(gold_source or "").rsplit("·", 1)[-1].strip()
    if sec:
        narrowed = [m for m in matches
                    if str(data[m[0]].get("meta", {}).get("section", "")).strip() == sec]
        if len(narrowed) == 1:
            return narrowed[0], len(matches), "section"
        if len(narrowed) > 1:
            unlabeled = [m for m in narrowed
                         if not label_ok(data[m[0]]["labels"], m[1], m[2])]
            if len(unlabeled) == 1:
                return unlabeled[0], len(matches), "unlabeled"
    return None, len(matches), "ambiguous"
