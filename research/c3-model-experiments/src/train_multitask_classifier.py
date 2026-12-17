"""
Stage C: Multi-Task Joint Fine-Tuning Trainer for Component 3 (C3).

Features:
  - Loads a frozen DAPT MLM checkpoint (or vanilla xlm-roberta-base) as the encoder backbone.
  - Trains Head 1 (wellbeing_indicator, 4 classes) and Head 2 (emotional_tone, 6 classes) jointly.
  - Supports either auto-stratified 70/15/15 split (persisting split files once for reuse)
    or explicit --train-file / --val-file / --test-file for exact 3-way ablation runs.
  - Optional inverse-frequency balanced class weights computed strictly on the training split.
  - Discriminative learning rates (backbone_lr=2e-5, head_lr=1e-4) + linear warmup/decay.
  - Best checkpoint selection via joint validation Macro-F1 (alpha * wb_f1 + (1-alpha) * em_f1).
  - Post-hoc Temperature Scaling fitted on validation logits (NLL & ECE before/after).
  - Language-sliced evaluation (all, sinhala_code_mixed, romanized_singlish, ...).
  - Exports a self-contained inference bundle compatible with Stage D `services/nlp`.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import random
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split

from calibration import evaluate_calibration, softmax
from multitask_model import (
    EMOTION_LABEL2ID,
    EMOTION_LABELS,
    WELLBEING_LABEL2ID,
    WELLBEING_LABELS,
    create_multitask_model,
    save_multitask_bundle,
)


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


def load_jsonl(path: str) -> List[Dict[str, Any]]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def save_jsonl(rows: List[Dict[str, Any]], path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_stratification_keys(rows: List[Dict[str, Any]], min_cell_count: int = 6) -> List[str]:
    """
    Stratifies by (script_type, wellbeing_indicator, emotional_tone) when cell count >= min_cell_count.
    Rare cells fall back to (script_type, wellbeing_indicator) so scikit-learn never fails.
    """
    fine_keys = [
        f"{r.get('script_type', 'unknown')}|{r['wellbeing_indicator']}|{r['emotional_tone']}"
        for r in rows
    ]
    counts = Counter(fine_keys)
    merged_keys = []
    for r, fk in zip(rows, fine_keys):
        if counts[fk] >= min_cell_count:
            merged_keys.append(fk)
        else:
            merged_keys.append(f"{r.get('script_type', 'unknown')}|{r['wellbeing_indicator']}")
    return merged_keys


def create_stratified_splits(
    rows: List[Dict[str, Any]],
    seed: int = 42,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Splits rows into train / val / test using joint stratification and asserts
    every wellbeing and emotion class appears in every split.
    """
    strat_keys = build_stratification_keys(rows, min_cell_count=6)
    holdout_ratio = val_ratio + test_ratio
    train_rows, temp_rows, _, temp_keys = train_test_split(
        rows, strat_keys, test_size=holdout_ratio, random_state=seed, stratify=strat_keys
    )

    # Second split: val vs test (fall back to coarser key if any cell has count < 2)
    temp_counts = Counter(temp_keys)
    safe_temp_keys = [
        k if temp_counts[k] >= 2 else "|".join(k.split("|")[:2]) for k in temp_keys
    ]
    safe_counts = Counter(safe_temp_keys)
    if min(safe_counts.values()) < 2:
        safe_temp_keys = [r["wellbeing_indicator"] for r in temp_rows]

    rel_test_ratio = test_ratio / holdout_ratio
    val_rows, test_rows = train_test_split(
        temp_rows, test_size=rel_test_ratio, random_state=seed, stratify=safe_temp_keys
    )

    for split_name, split_rows in (("train", train_rows), ("val", val_rows), ("test", test_rows)):
        wb_present = {r["wellbeing_indicator"] for r in split_rows}
        em_present = {r["emotional_tone"] for r in split_rows}
        missing_wb = set(WELLBEING_LABELS) - wb_present
        missing_em = set(EMOTION_LABELS) - em_present
        if missing_wb:
            raise ValueError(f"Split '{split_name}' is missing wellbeing classes: {sorted(missing_wb)}")
        if missing_em:
            raise ValueError(f"Split '{split_name}' is missing emotion classes: {sorted(missing_em)}")

    return train_rows, val_rows, test_rows


def compute_balanced_class_weights(label_ids: List[int], num_classes: int) -> np.ndarray:
    """Inverse-frequency balanced class weights computed strictly on training labels."""
    counts = np.bincount(np.asarray(label_ids, dtype=np.int64), minlength=num_classes).astype(np.float64)
    total = float(len(label_ids))
    weights = np.where(counts > 0, total / (num_classes * counts), 0.0)
    return weights.astype(np.float32)


def compute_slice_metrics(
    wb_logits: np.ndarray,
    wb_labels: np.ndarray,
    em_logits: np.ndarray,
    em_labels: np.ndarray,
    t_wb: float = 1.0,
    t_em: float = 1.0,
) -> Dict[str, Any]:
    """Computes Macro-F1, Weighted-F1, per-class report, and confusion matrices for both heads."""
    wb_probs = softmax(wb_logits, temperature=t_wb)
    em_probs = softmax(em_logits, temperature=t_em)
    wb_preds = np.argmax(wb_probs, axis=-1)
    em_preds = np.argmax(em_probs, axis=-1)

    wb_label_ids = list(range(len(WELLBEING_LABELS)))
    em_label_ids = list(range(len(EMOTION_LABELS)))

    wb_report = classification_report(
        wb_labels, wb_preds, labels=wb_label_ids, target_names=WELLBEING_LABELS, output_dict=True, zero_division=0
    )
    em_report = classification_report(
        em_labels, em_preds, labels=em_label_ids, target_names=EMOTION_LABELS, output_dict=True, zero_division=0
    )
    assert isinstance(wb_report, dict)
    assert isinstance(em_report, dict)

    return {
        "count": int(len(wb_labels)),
        "wellbeing": {
            "macro_f1": round(float(f1_score(wb_labels, wb_preds, labels=wb_label_ids, average="macro", zero_division=0)), 4),
            "weighted_f1": round(float(f1_score(wb_labels, wb_preds, labels=wb_label_ids, average="weighted", zero_division=0)), 4),
            "needs_attention_recall": round(float(wb_report["Needs attention"]["recall"]), 4),
            "classification_report": wb_report,
            "confusion_matrix": confusion_matrix(wb_labels, wb_preds, labels=wb_label_ids).tolist(),
        },
        "emotional_tone": {
            "macro_f1": round(float(f1_score(em_labels, em_preds, labels=em_label_ids, average="macro", zero_division=0)), 4),
            "weighted_f1": round(float(f1_score(em_labels, em_preds, labels=em_label_ids, average="weighted", zero_division=0)), 4),
            "classification_report": em_report,
            "confusion_matrix": confusion_matrix(em_labels, em_preds, labels=em_label_ids).tolist(),
        },
    }


def evaluate_all_slices(
    rows: List[Dict[str, Any]],
    wb_logits: np.ndarray,
    wb_labels: np.ndarray,
    em_logits: np.ndarray,
    em_labels: np.ndarray,
    t_wb: float = 1.0,
    t_em: float = 1.0,
) -> Dict[str, Any]:
    """Evaluates `all` plus each unique `script_type` slice."""
    results = {
        "all": compute_slice_metrics(wb_logits, wb_labels, em_logits, em_labels, t_wb=t_wb, t_em=t_em)
    }
    scripts = sorted({r.get("script_type", "unknown") for r in rows})
    for script in scripts:
        idx = np.array([i for i, r in enumerate(rows) if r.get("script_type", "unknown") == script], dtype=np.int64)
        if len(idx) == 0:
            continue
        results[script] = compute_slice_metrics(
            wb_logits[idx], wb_labels[idx], em_logits[idx], em_labels[idx], t_wb=t_wb, t_em=t_em
        )
    return results


def save_confusion_matrix_png(cm: List[List[int]], labels: List[str], title: str, out_path: str) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        arr = np.asarray(cm, dtype=np.int64)
        fig, ax = plt.subplots(figsize=(6, 5))
        im = ax.imshow(arr, cmap="Blues")
        ax.set_xticks(range(len(labels)))
        ax.set_yticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=9)
        ax.set_yticklabels(labels, fontsize=9)
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Actual")
        ax.set_title(title)

        thresh = arr.max() / 2.0 if arr.size else 0
        for i in range(arr.shape[0]):
            for j in range(arr.shape[1]):
                ax.text(
                    j, i, str(arr[i, j]),
                    ha="center", va="center",
                    color="white" if arr[i, j] > thresh else "black",
                    fontsize=9,
                )
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        fig.tight_layout()
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        fig.savefig(out_path, dpi=150)
        plt.close(fig)
    except Exception as exc:
        print(f"[Warning] Failed to save confusion matrix plot '{out_path}': {exc}")


def run_training(args: argparse.Namespace) -> None:
    import torch
    import torch.nn as nn
    from torch.utils.data import DataLoader, Dataset
    from transformers import AutoTokenizer, get_linear_schedule_with_warmup

    set_seed(args.seed)
    device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[Stage C] Using device: {device} | backbone: {args.backbone}")

    # Load or create splits
    if args.train_file and args.val_file and args.test_file:
        train_rows = load_jsonl(args.train_file)
        val_rows = load_jsonl(args.val_file)
        test_rows = load_jsonl(args.test_file)
        dataset_ref = f"{args.train_file} | {args.val_file} | {args.test_file}"
    elif args.input:
        all_rows = load_jsonl(args.input)
        train_rows, val_rows, test_rows = create_stratified_splits(all_rows, seed=args.seed)
        if args.save_splits_dir:
            save_jsonl(train_rows, os.path.join(args.save_splits_dir, "train.jsonl"))
            save_jsonl(val_rows, os.path.join(args.save_splits_dir, "val.jsonl"))
            save_jsonl(test_rows, os.path.join(args.save_splits_dir, "test.jsonl"))
            print(f"[Stage C] Saved deterministic splits to {args.save_splits_dir}")
        dataset_ref = args.input
    else:
        raise ValueError("Provide either --input or all three of --train-file, --val-file, --test-file.")

    print(f"[Stage C] Split sizes -> train: {len(train_rows)}, val: {len(val_rows)}, test: {len(test_rows)}")

    tokenizer: Any = AutoTokenizer.from_pretrained(args.backbone)

    class MultiTaskDataset(Dataset[Dict[str, Any]]):
        def __init__(self, rows: List[Dict[str, Any]]):
            self.rows = rows

        def __len__(self) -> int:
            return len(self.rows)

        def __getitem__(self, index: Any) -> Dict[str, Any]:
            r = self.rows[int(index)]
            enc = tokenizer(
                r["text"],
                truncation=True,
                max_length=args.max_seq_length,
                padding="max_length",
                return_tensors="pt",
            )
            return {
                "input_ids": enc["input_ids"].squeeze(0),
                "attention_mask": enc["attention_mask"].squeeze(0),
                "wellbeing_label": torch.tensor(WELLBEING_LABEL2ID[r["wellbeing_indicator"]], dtype=torch.long),
                "emotion_label": torch.tensor(EMOTION_LABEL2ID[r["emotional_tone"]], dtype=torch.long),
            }

    train_loader = DataLoader(MultiTaskDataset(train_rows), batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(MultiTaskDataset(val_rows), batch_size=args.batch_size, shuffle=False)
    test_loader = DataLoader(MultiTaskDataset(test_rows), batch_size=args.batch_size, shuffle=False)

    model = create_multitask_model(
        backbone_config_or_path=args.backbone,
        pooling=args.pooling,
        dropout=args.dropout,
        from_pretrained=True,
    ).to(device)

    # Loss functions (optional balanced class weights from train split only)
    if args.class_weighting == "balanced":
        wb_train_ids = [WELLBEING_LABEL2ID[r["wellbeing_indicator"]] for r in train_rows]
        em_train_ids = [EMOTION_LABEL2ID[r["emotional_tone"]] for r in train_rows]
        wb_weights = torch.tensor(compute_balanced_class_weights(wb_train_ids, len(WELLBEING_LABELS)), device=device)
        em_weights = torch.tensor(compute_balanced_class_weights(em_train_ids, len(EMOTION_LABELS)), device=device)
        wb_criterion = nn.CrossEntropyLoss(weight=wb_weights)
        em_criterion = nn.CrossEntropyLoss(weight=em_weights)
    else:
        wb_criterion = nn.CrossEntropyLoss()
        em_criterion = nn.CrossEntropyLoss()

    # Discriminative learning rates
    optimizer = torch.optim.AdamW(
        [
            {"params": model.encoder.parameters(), "lr": args.backbone_lr, "weight_decay": args.weight_decay},
            {"params": model.wellbeing_head.parameters(), "lr": args.head_lr, "weight_decay": args.weight_decay},
            {"params": model.emotional_tone_head.parameters(), "lr": args.head_lr, "weight_decay": args.weight_decay},
        ]
    )

    total_steps = max(1, (len(train_loader) // args.grad_accum) * args.epochs)
    warmup_steps = int(total_steps * args.warmup_ratio)
    scheduler = get_linear_schedule_with_warmup(optimizer, warmup_steps, total_steps)

    def collect_logits(loader: DataLoader) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        model.eval()
        wb_logits_all, wb_labels_all = [], []
        em_logits_all, em_labels_all = [], []
        with torch.inference_mode():
            for batch in loader:
                out = model(
                    input_ids=batch["input_ids"].to(device),
                    attention_mask=batch["attention_mask"].to(device),
                )
                wb_logits_all.append(out["wellbeing_logits"].cpu().numpy())
                em_logits_all.append(out["emotional_tone_logits"].cpu().numpy())
                wb_labels_all.append(batch["wellbeing_label"].numpy())
                em_labels_all.append(batch["emotion_label"].numpy())
        return (
            np.concatenate(wb_logits_all, axis=0),
            np.concatenate(wb_labels_all, axis=0),
            np.concatenate(em_logits_all, axis=0),
            np.concatenate(em_labels_all, axis=0),
        )

    best_score = -1.0
    best_state: Optional[Dict[str, Any]] = None
    best_epoch = 0
    history: List[Dict[str, Any]] = []

    for epoch in range(1, args.epochs + 1):
        model.train()
        running_loss = 0.0
        optimizer.zero_grad()

        for step, batch in enumerate(train_loader, start=1):
            out = model(
                input_ids=batch["input_ids"].to(device),
                attention_mask=batch["attention_mask"].to(device),
            )
            wb_loss = wb_criterion(out["wellbeing_logits"], batch["wellbeing_label"].to(device))
            em_loss = em_criterion(out["emotional_tone_logits"], batch["emotion_label"].to(device))
            loss = (args.alpha * wb_loss + (1.0 - args.alpha) * em_loss) / args.grad_accum
            loss.backward()
            running_loss += float(loss.item()) * args.grad_accum

            if step % args.grad_accum == 0 or step == len(train_loader):
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad()

        avg_train_loss = running_loss / max(1, len(train_loader))
        v_wb_logits, v_wb_labels, v_em_logits, v_em_labels = collect_logits(val_loader)
        val_m = compute_slice_metrics(v_wb_logits, v_wb_labels, v_em_logits, v_em_labels)
        joint_f1 = args.alpha * val_m["wellbeing"]["macro_f1"] + (1.0 - args.alpha) * val_m["emotional_tone"]["macro_f1"]

        epoch_record = {
            "epoch": epoch,
            "train_loss": round(avg_train_loss, 4),
            "val_wellbeing_macro_f1": val_m["wellbeing"]["macro_f1"],
            "val_emotion_macro_f1": val_m["emotional_tone"]["macro_f1"],
            "val_joint_macro_f1": round(joint_f1, 4),
        }
        history.append(epoch_record)
        print(f"[Epoch {epoch}/{args.epochs}] {epoch_record}")

        if joint_f1 > best_score:
            best_score = joint_f1
            best_epoch = epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    print(f"[Stage C] Restored best checkpoint from epoch {best_epoch} (joint val Macro-F1={best_score:.4f})")

    # Fit post-hoc temperature scaling strictly on validation logits
    v_wb_logits, v_wb_labels, v_em_logits, v_em_labels = collect_logits(val_loader)
    cal_wb = evaluate_calibration(v_wb_logits, v_wb_labels)
    cal_em = evaluate_calibration(v_em_logits, v_em_labels)

    calibration_payload = {
        "T_wellbeing": cal_wb["temperature"],
        "T_emotion": cal_em["temperature"],
        "calibrated": bool(not args.synthetic),
        "val_calibration_wellbeing": cal_wb,
        "val_calibration_emotion": cal_em,
    }

    # Final evaluation on validation and untouched test set (language-sliced)
    t_wb_logits, t_wb_labels, t_em_logits, t_em_labels = collect_logits(test_loader)
    val_slices = evaluate_all_slices(
        val_rows, v_wb_logits, v_wb_labels, v_em_logits, v_em_labels,
        t_wb=cal_wb["temperature"], t_em=cal_em["temperature"],
    )
    test_slices = evaluate_all_slices(
        test_rows, t_wb_logits, t_wb_labels, t_em_logits, t_em_labels,
        t_wb=cal_wb["temperature"], t_em=cal_em["temperature"],
    )
    test_cal_wb = evaluate_calibration(t_wb_logits, t_wb_labels, temperature=cal_wb["temperature"])
    test_cal_em = evaluate_calibration(t_em_logits, t_em_labels, temperature=cal_em["temperature"])

    metrics_payload = {
        "best_epoch": best_epoch,
        "synthetic": bool(args.synthetic),
        "training_history": history,
        "validation_slices": val_slices,
        "test_slices": test_slices,
        "test_calibration": {
            "wellbeing": test_cal_wb,
            "emotional_tone": test_cal_em,
        },
    }

    manifest_payload = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "model_version": args.model_version,
        "dataset_version": args.dataset_version,
        "backbone": args.backbone,
        "dataset_ref": dataset_ref,
        "split_sizes": {"train": len(train_rows), "val": len(val_rows), "test": len(test_rows)},
        "hyperparameters": {
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "grad_accum": args.grad_accum,
            "backbone_lr": args.backbone_lr,
            "head_lr": args.head_lr,
            "alpha": args.alpha,
            "dropout": args.dropout,
            "pooling": args.pooling,
            "class_weighting": args.class_weighting,
            "max_seq_length": args.max_seq_length,
            "weight_decay": args.weight_decay,
            "warmup_ratio": args.warmup_ratio,
            "seed": args.seed,
        },
        "synthetic": bool(args.synthetic),
    }

    # Export self-contained inference bundle
    save_multitask_bundle(
        model=model,
        tokenizer=tokenizer,
        output_dir=args.output_dir,
        model_version=args.model_version,
        dataset_version=args.dataset_version,
        max_seq_length=args.max_seq_length,
        calibration=calibration_payload,
        metrics=metrics_payload,
        training_manifest=manifest_payload,
        synthetic=args.synthetic,
    )

    # Save confusion matrix plots
    plots_dir = os.path.join(args.output_dir, "plots")
    save_confusion_matrix_png(
        test_slices["all"]["wellbeing"]["confusion_matrix"],
        WELLBEING_LABELS,
        f"Test Wellbeing CM ({args.model_version})",
        os.path.join(plots_dir, "cm_test_wellbeing.png"),
    )
    save_confusion_matrix_png(
        test_slices["all"]["emotional_tone"]["confusion_matrix"],
        EMOTION_LABELS,
        f"Test Emotional Tone CM ({args.model_version})",
        os.path.join(plots_dir, "cm_test_emotion.png"),
    )
    print(f"[Stage C] Exported complete multi-task bundle to: {args.output_dir}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train two-head multi-task XLM-R classifier (Stage C).")
    p.add_argument("--backbone", required=True, help="Path or HF ID of backbone (e.g. models/xlm-roberta-dapt-packed).")
    p.add_argument("--input", default=None, help="Combined JSONL file to auto-split (70/15/15).")
    p.add_argument("--train-file", default=None, help="Explicit train JSONL file (for reproducible ablations).")
    p.add_argument("--val-file", default=None, help="Explicit val JSONL file.")
    p.add_argument("--test-file", default=None, help="Explicit test JSONL file.")
    p.add_argument("--save-splits-dir", default=None, help="Directory to persist train/val/test JSONLs when using --input.")
    p.add_argument("--output-dir", required=True, help="Output directory for exported model bundle.")
    p.add_argument("--model-version", default="xlmr-dapt-mt-dev-v1", help="Model version identifier.")
    p.add_argument("--dataset-version", default="sample-multitask-dev-480", help="Dataset version identifier.")
    p.add_argument("--epochs", type=int, default=6)
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--grad-accum", type=int, default=1)
    p.add_argument("--backbone-lr", type=float, default=2e-5)
    p.add_argument("--head-lr", type=float, default=1e-4)
    p.add_argument("--alpha", type=float, default=0.6, help="Weight on wellbeing loss (1-alpha on emotion loss).")
    p.add_argument("--dropout", type=float, default=0.2)
    p.add_argument("--pooling", choices=["mean", "cls"], default="mean")
    p.add_argument("--class-weighting", choices=["balanced", "none"], default="balanced")
    p.add_argument("--max-seq-length", type=int, default=128)
    p.add_argument("--weight-decay", type=float, default=0.01)
    p.add_argument("--warmup-ratio", type=float, default=0.1)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--device", default=None)
    p.add_argument("--synthetic", action="store_true", help="Mark exported bundle as synthetic/smoke-test (calibrated=false).")
    return p.parse_args()


if __name__ == "__main__":
    run_training(parse_args())
