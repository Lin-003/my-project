"""本草纲目知识工作台 API。默认读取项目根目录下的现有 JSON/CSV 数据。"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pypdf import PdfReader

BASE = Path(__file__).resolve().parent
HERBS_PATH = BASE / "本草纲目.json"
CONFLICTS_PATH = BASE / "kg_conflicts.json"
FINALIZED_PATH = BASE / "finalized_conflict_resolution.json"
DECISIONS_PATH = BASE / "review_decisions.json"
ILLUSTRATIONS_PATH = BASE / "herb_illustrations.json"
BOOK_DIR = BASE / "本草纲目.明万历二十四年金陵胡承龙刻本"
BOOK_FILES = {
    "vol1": next(BOOK_DIR.glob("*卷01至卷25*.pdf"), None),
    "vol2": next(BOOK_DIR.glob("*卷26至卷52*.pdf"), None),
}

def resolve_bio_path() -> Path:
    for candidate in (BASE / "corrected_bio.json", BASE / "labeled_bio.json"):
        if candidate.exists():
            return candidate
    return BASE / "labeled_bio.json"


BIO_PATH = resolve_bio_path()
PRELABELED_PATH = BASE / "prelabeled_labelstudio.json"

app = FastAPI(title="本草纲目知识工作台", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "bencao-api", "time": datetime.now(timezone.utc).isoformat()}


@app.get("/api/illustrations/{volume}/{page}")
def illustration_page(volume: str, page: int) -> Response:
    reader = book_reader(volume)
    if page < 1 or page > len(reader.pages):
        raise HTTPException(status_code=404, detail="古籍页码超出范围")
    page_object = reader.pages[page - 1]
    resources = page_object.get("/Resources", {})
    xobjects = resources.get("/XObject", {})
    for image_ref in xobjects.values():
        image = image_ref.get_object()
        if str(image.get("/Subtype")) == "/Image":
            image_data = image.get_data()
            if image_data.startswith(b"\xff\xd8\xff"):
                return Response(content=image_data, media_type="image/jpeg")
    raise HTTPException(status_code=404, detail="该页没有可直接展示的扫描图像")


class DecisionPayload(BaseModel):
    status: str = Field(pattern="^(RESOLVED|DISMISSED|PENDING_MANUAL_REVIEW)$")
    final_value: str = ""
    note: str = ""


class HerbIllustrationPayload(BaseModel):
    volume: str = Field(pattern="^(vol1|vol2)$")
    page: int = Field(ge=1, le=1179)
    bbox: list[int] = Field(min_length=4, max_length=4)
    verified: bool
    note: str = ""


def read_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as source:
            return json.load(source)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8") as target:
        json.dump(value, target, ensure_ascii=False, indent=2)


@lru_cache(maxsize=2)
def book_reader(volume: str) -> PdfReader:
    path = BOOK_FILES.get(volume)
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="未找到对应古籍扫描卷")
    return PdfReader(str(path), strict=False)


def herb_illustrations(name: str) -> list[dict[str, Any]]:
    manifest = read_json(ILLUSTRATIONS_PATH, {})
    rows = manifest.get(name, []) if isinstance(manifest, dict) else []
    return [
        {
            **row,
            "image_url": f"/api/illustrations/{row['volume']}/{row['page']}",
            "source_pdf": BOOK_FILES[row["volume"]].name,
        }
        for row in rows
        if isinstance(row, dict)
        and row.get("verified") is True
        and row.get("volume") in BOOK_FILES
        and BOOK_FILES[row["volume"]]
    ]


def herb_records() -> list[dict[str, Any]]:
    records = read_json(HERBS_PATH, [])
    if isinstance(records, dict):
        return [{"name": name, **info} for name, info in records.items()]
    return records if isinstance(records, list) else []


def value_text(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(f"{key} {value_text(nested)}" for key, nested in value.items())
    if isinstance(value, list):
        return " ".join(value_text(nested) for nested in value)
    return str(value) if value is not None else ""


def section_text(item: dict[str, Any], markers: tuple[str, ...], limit: int = 260) -> str:
    excerpts = []
    for key, value in item.items():
        if any(marker in str(key) for marker in markers) and value:
            excerpts.append(value_text(value))
        elif isinstance(value, dict):
            nested = section_text(value, markers, limit=limit)
            if nested:
                excerpts.append(nested)
    combined = "\n".join(excerpts)
    return combined if len(combined) <= limit else combined[:limit].rstrip() + "…"


def herb_mentions(item: dict[str, Any], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = sorted(
        (name for name in {str(record.get("name", "")) for record in records} - {"", str(item.get("name", ""))} if len(name) > 1),
        key=len,
        reverse=True,
    )
    if not names:
        return []
    pattern = re.compile("|".join(re.escape(name) for name in names))
    sections: dict[str, set[str]] = {}
    for key, value in item.items():
        if key in {"name", "category", "source", "property_completion"} or not value:
            continue
        for match in pattern.finditer(value_text(value)):
            sections.setdefault(match.group(), set()).add(key)
    return [
        {"name": name, "sections": sorted(section_names)}
        for name, section_names in sorted(sections.items())
    ]


def conflict_records() -> list[dict[str, Any]]:
    baseline = read_json(CONFLICTS_PATH, [])
    if isinstance(baseline, dict):
        baseline = baseline.get("rows", [])
    finalized = read_json(FINALIZED_PATH, {})
    finalized_rows = finalized.get("rows", []) if isinstance(finalized, dict) else []
    by_subject = {row.get("herb"): row for row in finalized_rows if row.get("herb")}
    decisions = read_json(DECISIONS_PATH, {})
    decisions = decisions if isinstance(decisions, dict) else {}
    result = []
    for row in baseline if isinstance(baseline, list) else []:
        subject = row.get("subject", "")
        final_row = by_subject.get(subject, {})
        decision = decisions.get(subject, {})
        values = row.get("values", final_row.get("candidate_values", []))
        result.append({
            "id": row.get("id", f"PROPERTY:{subject}"),
            "subject": subject,
            "attribute": row.get("attribute", "PROPERTY"),
            "values": values,
            "category": final_row.get("category", row.get("type", "needs_human_review")),
            "reason": row.get("reason", "待领域专家核对原始文献"),
            "status": decision.get("status", final_row.get("status", "PENDING_MANUAL_REVIEW")),
            "final_value": decision.get("final_value", final_row.get("final_value", "")),
            "note": decision.get("note", ""),
            "updated_at": decision.get("updated_at", ""),
        })
    return result


def entity_counts() -> Counter[str]:
    counts: Counter[str] = Counter()
    data = read_json(PRELABELED_PATH, [])
    for item in data if isinstance(data, list) else []:
        for prediction in item.get("predictions", []):
            for result in prediction.get("result", []):
                labels = result.get("value", {}).get("labels", [])
                if labels:
                    counts[labels[0]] += 1
    return counts


def quality_summary() -> dict[str, Any]:
    bio = read_json(BIO_PATH, [])
    pre = read_json(PRELABELED_PATH, [])
    bio = bio if isinstance(bio, list) else []
    pre = pre if isinstance(pre, list) else []
    invalid = sum(1 for item in bio if len(item.get("chars", [])) != len(item.get("labels", [])))
    empty = sum(1 for item in pre if not item.get("data", {}).get("text", "").strip())
    return {
        "bio_records": len(bio),
        "prelabeled_records": len(pre),
        "bio_invalid_sequences": invalid,
        "empty_text_records": empty,
        "entity_counts": dict(entity_counts()),
    }


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    herbs = herb_records()
    conflicts = conflict_records()
    counts = Counter(item.get("category", "未知") for item in herbs)
    status_counts = Counter(item.get("status", "PENDING_MANUAL_REVIEW") for item in conflicts)
    return {
        "title": "本草纲目知识工作台",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            "herbs": len(herbs),
            "categories": len(counts),
            "conflicts": len(conflicts),
            "pending_conflicts": status_counts.get("PENDING_MANUAL_REVIEW", 0),
            "entity_mentions": sum(entity_counts().values()),
        },
        "category_distribution": [{"name": key, "count": value} for key, value in counts.most_common(8)],
        "conflict_distribution": [{"name": key, "count": value} for key, value in Counter(item.get("category") for item in conflicts).most_common()],
        "recent_conflicts": conflict_records()[:5],
        "quality": quality_summary(),
    }


@app.get("/api/herbs")
def herbs(
    q: str = Query("", max_length=80),
    category: str = Query("", max_length=120),
    limit: int = Query(30, ge=1, le=100),
) -> dict[str, Any]:
    normalized = q.strip().lower()
    rows = []
    for item in herb_records():
        name = str(item.get("name", ""))
        item_category = str(item.get("category", "未知"))
        searchable = value_text(item).lower()
        if normalized and normalized not in searchable:
            continue
        if category and category != item_category:
            continue
        rows.append({
            "name": name,
            "category": item_category,
            "source": item.get("source", "未详"),
            "property": item.get("气味", "未载"),
            "indication": item.get("主治", "未载"),
            "preparation": section_text(item, ("炮制", "修治", "制法", "加工")),
            "formulas": section_text(item, ("附方", "方剂")),
            "sections": len([key for key, value in item.items() if key not in {"name", "category", "source"} and value]),
        })
    return {"total": len(rows), "items": rows[:limit]}


@app.get("/api/herbs/{name}")
def herb_detail(name: str) -> dict[str, Any]:
    records = herb_records()
    for item in records:
        if item.get("name") == name:
            return {
                **item,
                "_relations": herb_mentions(item, records),
                "_illustrations": herb_illustrations(name),
            }
    raise HTTPException(status_code=404, detail="未找到该药材")


@app.post("/api/herbs/{name}/illustrations")
def save_herb_illustration(name: str, payload: HerbIllustrationPayload) -> dict[str, Any]:
    known = {row.get("name") for row in herb_records()}
    if name not in known:
        raise HTTPException(status_code=404, detail="未找到该药材")
    if not payload.verified:
        raise HTTPException(status_code=422, detail="请先确认原图题签与药材名称一致")
    reader = book_reader(payload.volume)
    if payload.page > len(reader.pages):
        raise HTTPException(status_code=422, detail="古籍页码超出该册范围")
    x, y, width, height = payload.bbox
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > 10000 or y + height > 10000:
        raise HTTPException(status_code=422, detail="插图选区坐标无效")

    manifest = read_json(ILLUSTRATIONS_PATH, {})
    manifest = manifest if isinstance(manifest, dict) else {}
    record = {
        "volume": payload.volume,
        "page": payload.page,
        "bbox": payload.bbox,
        "note": payload.note.strip(),
        "verified": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    rows = manifest.get(name, [])
    rows = rows if isinstance(rows, list) else []
    rows = [
        row for row in rows
        if (row.get("volume"), row.get("page"), row.get("bbox")) != (payload.volume, payload.page, payload.bbox)
    ]
    rows.append(record)
    manifest[name] = rows
    write_json(ILLUSTRATIONS_PATH, manifest)
    return {"ok": True, "illustration": herb_illustrations(name)[-1]}


@app.delete("/api/herbs/{name}/illustrations")
def remove_herb_illustration(name: str) -> dict[str, Any]:
    manifest = read_json(ILLUSTRATIONS_PATH, {})
    if not isinstance(manifest, dict) or name not in manifest:
        raise HTTPException(status_code=404, detail="该药材尚未关联插图")
    del manifest[name]
    write_json(ILLUSTRATIONS_PATH, manifest)
    return {"ok": True, "name": name}


@app.delete("/api/herbs/{name}/illustrations/{index}")
def remove_herb_illustration_at(name: str, index: int) -> dict[str, Any]:
    manifest = read_json(ILLUSTRATIONS_PATH, {})
    rows = manifest.get(name, []) if isinstance(manifest, dict) else []
    if not isinstance(rows, list) or index < 0 or index >= len(rows):
        raise HTTPException(status_code=404, detail="未找到该插图关联")
    rows.pop(index)
    if rows:
        manifest[name] = rows
    else:
        manifest.pop(name, None)
    write_json(ILLUSTRATIONS_PATH, manifest)
    return {"ok": True, "name": name}


@app.get("/api/conflicts")
def conflicts(
    status: str = Query("", max_length=40),
    category: str = Query("", max_length=60),
    q: str = Query("", max_length=80),
) -> dict[str, Any]:
    all_rows = conflict_records()
    rows = all_rows
    if status:
        rows = [row for row in rows if row.get("status") == status]
    if category:
        rows = [row for row in rows if row.get("category") == category]
    if q:
        rows = [row for row in rows if q.lower() in row.get("subject", "").lower()]
    pending = sum(row.get("status") == "PENDING_MANUAL_REVIEW" for row in all_rows)
    return {"total": len(rows), "pending": pending, "items": rows}


@app.post("/api/conflicts/{subject}/decision")
def save_decision(subject: str, payload: DecisionPayload) -> dict[str, Any]:
    known = {row.get("subject") for row in conflict_records()}
    if subject not in known:
        raise HTTPException(status_code=404, detail="未找到该冲突")
    decisions = read_json(DECISIONS_PATH, {})
    decisions = decisions if isinstance(decisions, dict) else {}
    decisions[subject] = {
        "status": payload.status,
        "final_value": payload.final_value.strip(),
        "note": payload.note.strip(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    write_json(DECISIONS_PATH, decisions)
    return {"ok": True, "subject": subject, "decision": decisions[subject]}


@app.get("/api/quality")
def quality() -> dict[str, Any]:
    return quality_summary()


app.mount("/", StaticFiles(directory=str(BASE / "web"), html=True), name="web")
