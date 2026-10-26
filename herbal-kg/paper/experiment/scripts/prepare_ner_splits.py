#!/usr/bin/env python3
"""Prepare reproducible, medicine-grouped NER splits and an unlabeled test queue."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "labeled_bio.json"
OUTPUT_DIR = ROOT / "论文研究" / "experiment" / "splits"
SEED = 20261014
RATIOS = {"train": 0.8, "validation": 0.1, "test": 0.1}


class DisjointSet:
    def __init__(self, values):
        self.parent = {value: value for value in values}

    def find(self, value):
        parent = self.parent[value]
        if parent != value:
            self.parent[value] = self.find(parent)
        return self.parent[value]

    def union(self, left, right):
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_priority(component):
    value = f"{SEED}\0{'\0'.join(component)}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def load_rows():
    rows = json.loads(SOURCE.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("The source BIO file must contain a non-empty JSON list.")

    for index, row in enumerate(rows):
        meta = row.get("meta") or {}
        if not str(meta.get("name", "")).strip():
            raise ValueError(f"Missing meta.name in source record {index}.")
        if len(row.get("chars", [])) != len(row.get("labels", [])):
            raise ValueError(f"chars/labels length mismatch in source record {index}.")
        for label in row["labels"]:
            if label != "O" and not (
                isinstance(label, str)
                and label.startswith(("B-", "I-"))
                and len(label) > 2
            ):
                raise ValueError(f"Invalid BIO label in source record {index}: {label!r}")
    return rows


def make_components(rows):
    names = sorted({str(row["meta"]["name"]).strip() for row in rows})
    disjoint_set = DisjointSet(names)
    labels_by_text = defaultdict(set)
    names_by_text = defaultdict(set)

    for row in rows:
        text = "".join(row["chars"])
        labels_by_text[text].add(tuple(row["labels"]))
        names_by_text[text].add(str(row["meta"]["name"]).strip())

    for text, signatures in labels_by_text.items():
        if len(signatures) != 1:
            raise ValueError(
                "The same exact text has conflicting BIO labels; resolve it before splitting: "
                + repr(text[:100])
            )
        duplicate_names = sorted(names_by_text[text])
        for name in duplicate_names[1:]:
            disjoint_set.union(duplicate_names[0], name)

    components = defaultdict(list)
    for name in names:
        components[disjoint_set.find(name)].append(name)
    return [tuple(sorted(component)) for component in components.values()]


def assign_components(components):
    ordered = sorted(
        components,
        key=lambda component: (-len(component), stable_priority(component)),
    )
    target_sizes = {key: ratio * sum(map(len, components)) for key, ratio in RATIOS.items()}
    assigned = {key: [] for key in RATIOS}
    current_sizes = Counter()

    for component in ordered:
        scores = {}
        for candidate in RATIOS:
            scores[candidate] = sum(
                (
                    (current_sizes[part] + (len(component) if part == candidate else 0)
                     - target_sizes[part])
                    ** 2
                )
                / max(target_sizes[part], 1)
                for part in RATIOS
            )
        destination = min(RATIOS, key=lambda part: scores[part])
        assigned[destination].append(component)
        current_sizes[destination] += len(component)

    names_by_split = {
        split: sorted(name for component in groups for name in component)
        for split, groups in assigned.items()
    }
    return names_by_split


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force", action="store_true", help="overwrite generated split files"
    )
    args = parser.parse_args()

    if not SOURCE.exists():
        raise FileNotFoundError(f"BIO source file not found: {SOURCE}")

    outputs = {
        "train": OUTPUT_DIR / "train_silver.json",
        "validation": OUTPUT_DIR / "validation_silver.json",
        "test_source": OUTPUT_DIR / "test_review_source.json",
        "test_tasks": OUTPUT_DIR / "test_labelstudio_tasks.json",
        "manifest": OUTPUT_DIR / "split_manifest.json",
    }
    existing = [path for path in outputs.values() if path.exists()]
    if existing and not args.force:
        raise FileExistsError(
            "Split outputs already exist; inspect them first or rerun with --force."
        )

    rows = load_rows()
    names_by_split = assign_components(make_components(rows))
    split_for_name = {
        name: split for split, names in names_by_split.items() for name in names
    }
    if len(split_for_name) != len({row["meta"]["name"].strip() for row in rows}):
        raise ValueError("At least one medicine was not assigned to exactly one split.")

    split_rows = {split: [] for split in RATIOS}
    test_source = []
    test_tasks = []
    text_splits = defaultdict(set)
    for index, row in enumerate(rows):
        name = str(row["meta"]["name"]).strip()
        split = split_for_name[name]
        text = "".join(row["chars"])
        text_splits[text].add(split)
        if split != "test":
            split_rows[split].append(row)
            continue

        sample_id = hashlib.sha256(
            f"{index}\0{name}\0{row['meta'].get('section', '')}\0{text}".encode("utf-8")
        ).hexdigest()[:20]
        meta = dict(row["meta"])
        meta["sample_id"] = sample_id
        test_source.append({"chars": row["chars"], "meta": meta})
        test_tasks.append(
            {
                "data": {
                    "text": text,
                    "meta": json.dumps(meta, ensure_ascii=False),
                }
            }
        )

    leakage = [text for text, splits in text_splits.items() if len(splits) > 1]
    if leakage:
        raise ValueError(f"Exact duplicate text crosses splits: {len(leakage)} forms.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    payloads = {
        "train": json_bytes(split_rows["train"]),
        "validation": json_bytes(split_rows["validation"]),
        "test_source": json_bytes(test_source),
        "test_tasks": json_bytes(test_tasks),
    }
    for key, content in payloads.items():
        outputs[key].write_bytes(content)

    group_counts = {split: len(names) for split, names in names_by_split.items()}
    sample_counts = {
        "train": len(split_rows["train"]),
        "validation": len(split_rows["validation"]),
        "test": len(test_source),
    }
    entity_counts = {
        split: dict(
            sorted(
                Counter(
                    label[2:]
                    for row in split_rows[split]
                    for label in row["labels"]
                    if label.startswith("B-")
                ).items()
            )
        )
        for split in ("train", "validation")
    }
    manifest = {
        "schema_version": 1,
        "seed": SEED,
        "ratios_by_medicine": RATIOS,
        "grouping": ["meta.name", "identical exact text"],
        "source": str(SOURCE.relative_to(ROOT)),
        "source_sha256": sha256_file(SOURCE),
        "source_annotation_status": "silver; auto-labeled, not a verified gold standard",
        "test_status": "unlabeled review queue; do not score until human-verified annotations are imported",
        "medicine_counts": group_counts,
        "record_counts": sample_counts,
        "train_validation_entity_counts": entity_counts,
        "exact_text_cross_split": 0,
        "medicine_names": names_by_split,
        "files": {
            outputs[key].name: hashlib.sha256(content).hexdigest()
            for key, content in payloads.items()
        },
    }
    outputs["manifest"].write_bytes(json_bytes(manifest))

    print(f"Source: {SOURCE.relative_to(ROOT)} ({len(rows)} records)")
    print(f"Medicine groups: {group_counts}")
    print(f"Records: {sample_counts}")
    print(f"Exact-text cross-split leakage: {len(leakage)}")
    print(f"Test review tasks: {outputs['test_tasks'].relative_to(ROOT)}")
    print("Note: train/validation labels are silver; test labels must be human-verified.")


if __name__ == "__main__":
    main()