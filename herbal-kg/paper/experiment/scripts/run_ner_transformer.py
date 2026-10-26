#!/usr/bin/env python3
"""Fine-tune a local Hugging Face token classifier on the frozen BIO split."""

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

import torch
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForTokenClassification, AutoTokenizer

ROOT = Path(__file__).resolve().parents[3]
SPLITS = ROOT / "论文研究" / "experiment" / "splits"
sys.path.insert(0, str(ROOT))

from train_ner_full import ID2LABEL, LABEL2ID, LABEL_LIST, _metrics


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class BioDataset(Dataset):
    def __init__(self, rows, tokenizer, max_chars):
        self.items = []
        for index, row in enumerate(rows):
            source_chars, source_labels = row["chars"], row["labels"]
            if len(source_chars) != len(source_labels):
                raise ValueError(f"chars/labels length mismatch at row {index}")
            pairs = [
                (char, label)
                for char, label in zip(source_chars, source_labels)
                if not char.isspace()
            ][:max_chars]
            chars = [char for char, _ in pairs]
            labels = [label for _, label in pairs]
            encoding = tokenizer(
                chars,
                is_split_into_words=True,
                truncation=True,
                max_length=max_chars + tokenizer.num_special_tokens_to_add(),
            )
            aligned, previous_word = [], None
            for word_id in encoding.word_ids():
                if word_id is None or word_id == previous_word:
                    aligned.append(-100)
                else:
                    label = labels[word_id]
                    if label not in LABEL2ID:
                        raise ValueError(f"Unknown BIO label: {label}")
                    aligned.append(LABEL2ID[label])
                previous_word = word_id
            self.items.append((dict(encoding), aligned))

    def __len__(self):
        return len(self.items)

    def __getitem__(self, index):
        return self.items[index]


def collate_batch(items, tokenizer):
    features, labels = zip(*items)
    batch = tokenizer.pad(features, padding=True, return_tensors="pt")
    max_length = batch["input_ids"].shape[1]
    padded_labels = [values + [-100] * (max_length - len(values)) for values in labels]
    batch["labels"] = torch.tensor(padded_labels, dtype=torch.long)
    return batch


@torch.inference_mode()
def evaluate(model, loader, device):
    model.eval()
    predictions, gold = [], []
    started = time.perf_counter()
    for batch in loader:
        batch = {key: value.to(device) for key, value in batch.items()}
        with torch.autocast(
            device_type="cuda", dtype=torch.float16, enabled=device.type == "cuda"
        ):
            logits = model(**batch).logits
        mask = batch["labels"] != -100
        batch_predictions = logits.argmax(dim=-1)
        for row in range(mask.shape[0]):
            row_mask = mask[row]
            predictions.extend(batch_predictions[row][row_mask].cpu().tolist())
            gold.extend(batch["labels"][row][row_mask].cpu().tolist())
            predictions.append(LABEL2ID["O"])
            gold.append(LABEL2ID["O"])
    if device.type == "cuda":
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - started
    return _metrics(predictions, gold), elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Local pretrained model directory")
    parser.add_argument("--train", type=Path, default=SPLITS / "train_silver.json")
    parser.add_argument("--validation", type=Path, default=SPLITS / "validation_silver.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--seed", type=int, default=20261014)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=3e-5)
    parser.add_argument("--max-chars", type=int, default=150)
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    run_started = time.perf_counter()

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False

    tokenizer_started = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(args.model, use_fast=True, local_files_only=True)
    if not tokenizer.is_fast:
        raise RuntimeError("A fast tokenizer is required for character-level BIO alignment")
    train_rows = json.loads(args.train.read_text(encoding="utf-8"))
    validation_rows = json.loads(args.validation.read_text(encoding="utf-8"))
    if args.smoke_test:
        probe = BioDataset(train_rows[:1], tokenizer, args.max_chars)
        input_ids, aligned = probe[0]
        assert len(input_ids["input_ids"]) == len(aligned)
        assert sum(label != -100 for label in aligned) == min(
            sum(not char.isspace() for char in train_rows[0]["chars"]),
            args.max_chars,
        )
        print("TOKEN_ALIGNMENT=OK")
        print("MODEL=" + str(Path(args.model).resolve()))
        return

    train_data = BioDataset(train_rows, tokenizer, args.max_chars)
    validation_data = BioDataset(validation_rows, tokenizer, args.max_chars)
    data_preparation_seconds = time.perf_counter() - tokenizer_started
    collate = lambda items: collate_batch(items, tokenizer)
    generator = torch.Generator().manual_seed(args.seed)
    train_loader = DataLoader(
        train_data, batch_size=args.batch_size, shuffle=True, collate_fn=collate,
        generator=generator,
    )
    validation_loader = DataLoader(
        validation_data, batch_size=args.batch_size, shuffle=False, collate_fn=collate
    )

    model_load_started = time.perf_counter()
    model = AutoModelForTokenClassification.from_pretrained(
        args.model,
        num_labels=len(LABEL_LIST),
        id2label=ID2LABEL,
        label2id=LABEL2ID,
        ignore_mismatched_sizes=True,
        local_files_only=True,
    )
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    model_load_seconds = time.perf_counter() - model_load_started
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    best_f1 = -1.0
    epochs = []
    training_started = time.perf_counter()
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)

    for epoch in range(args.epochs):
        model.train()
        epoch_start = time.perf_counter()
        loss_sum = 0.0
        for batch in train_loader:
            batch = {key: value.to(device) for key, value in batch.items()}
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(
                device_type="cuda", dtype=torch.float16, enabled=device.type == "cuda"
            ):
                loss = model(**batch).loss
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            loss_sum += loss.detach().item()
        if device.type == "cuda":
            torch.cuda.synchronize()
        train_seconds = time.perf_counter() - epoch_start
        metrics, eval_seconds = evaluate(model, validation_loader, device)
        f1 = metrics["micro"]["F1"]
        epochs.append({
            "epoch": epoch + 1,
            "mean_train_loss": loss_sum / len(train_loader),
            "train_seconds": train_seconds,
            "validation_seconds": eval_seconds,
            "micro": metrics["micro"],
        })
        print(
            f"EPOCH={epoch + 1} LOSS={loss_sum / len(train_loader):.4f} "
            f"P={metrics['micro']['P']:.4f} R={metrics['micro']['R']:.4f} "
            f"F1={f1:.4f} TRAIN_S={train_seconds:.2f} EVAL_S={eval_seconds:.2f}",
            flush=True,
        )
        if f1 > best_f1:
            best_f1 = f1
            best_dir = args.output_dir / "best_model"
            model.save_pretrained(best_dir)
            tokenizer.save_pretrained(best_dir)
            (args.output_dir / "best_metrics.json").write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    if device.type == "cuda":
        torch.cuda.synchronize()
    training_loop_seconds = time.perf_counter() - training_started
    summary = {
        "experiment_id": args.run_id,
        "model_path": str(Path(args.model).resolve()),
        "task": "NER",
        "train_path": str(args.train),
        "validation_path": str(args.validation),
        "train_sha256": sha256(args.train),
        "validation_sha256": sha256(args.validation),
        "seed": args.seed,
        "epochs_requested": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": args.learning_rate,
        "max_chars": args.max_chars,
        "train_samples": len(train_data),
        "validation_samples": len(validation_data),
        "device": str(device),
        "gpu_name": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
        "peak_gpu_allocated_bytes": (
            torch.cuda.max_memory_allocated(device) if device.type == "cuda" else None
        ),
        "peak_gpu_reserved_bytes": (
            torch.cuda.max_memory_reserved(device) if device.type == "cuda" else None
        ),
        "tokenizer_and_data_preparation_seconds": data_preparation_seconds,
        "model_load_seconds": model_load_seconds,
        "training_and_validation_loop_seconds": training_loop_seconds,
        "best_validation_samples_per_second": (
            len(validation_data) / epochs[-1]["validation_seconds"]
            if epochs[-1]["validation_seconds"]
            else None
        ),
        "epochs": epochs,
        "best_validation_micro_f1": best_f1,
        "repeat_count": 1,
        "cost_notes": "Local training; API and cloud charges are zero; electricity and total cost are unmetered.",
    }
    summary["total_wall_seconds"] = time.perf_counter() - run_started
    (args.output_dir / "run_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("SUMMARY=" + str(args.output_dir / "run_summary.json"), flush=True)


if __name__ == "__main__":
    main()
