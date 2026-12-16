"""
Post-hoc confidence calibration (Temperature Scaling) & Expected Calibration Error (ECE)
implemented in pure NumPy so it works cleanly in both Stage C training and lightweight
inference/testing environments.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    """Numerically stable temperature-scaled softmax along the last axis."""
    if temperature <= 0:
        raise ValueError(f"Temperature must be > 0, got {temperature}")
    scaled = np.asarray(logits, dtype=np.float64) / float(temperature)
    shifted = scaled - np.max(scaled, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def compute_nll(logits: np.ndarray, labels: np.ndarray, temperature: float = 1.0) -> float:
    """Computes average Negative Log-Likelihood (cross-entropy) for logits & integer labels."""
    probs = softmax(logits, temperature=temperature)
    labels = np.asarray(labels, dtype=np.int64)
    n = len(labels)
    if n == 0:
        return 0.0
    eps = 1e-12
    true_probs = np.clip(probs[np.arange(n), labels], eps, 1.0)
    return float(-np.mean(np.log(true_probs)))


def fit_temperature(
    logits: np.ndarray,
    labels: np.ndarray,
    t_min: float = 0.05,
    t_max: float = 10.0,
) -> float:
    """
    Finds scalar temperature T > 0 minimizing validation NLL via coarse log-space grid search
    followed by golden-section refinement. Deterministic and guaranteed to converge.
    """
    logits = np.asarray(logits, dtype=np.float64)
    labels = np.asarray(labels, dtype=np.int64)
    if len(labels) == 0:
        return 1.0

    # Stage 1: Coarse log-space search
    candidates = np.logspace(math.log10(t_min), math.log10(t_max), num=80)
    losses = [compute_nll(logits, labels, temperature=float(t)) for t in candidates]
    best_idx = int(np.argmin(losses))

    low = float(candidates[max(0, best_idx - 1)])
    high = float(candidates[min(len(candidates) - 1, best_idx + 1)])

    # Stage 2: Golden-section search on [low, high]
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    for _ in range(40):
        c = high - (high - low) / phi
        d = low + (high - low) / phi
        if compute_nll(logits, labels, temperature=c) < compute_nll(logits, labels, temperature=d):
            high = d
        else:
            low = c

    return round(float((low + high) / 2.0), 6)


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> Dict[str, Any]:
    """
    Computes Expected Calibration Error (ECE) and summary confidence statistics.
    """
    probs = np.asarray(probs, dtype=np.float64)
    labels = np.asarray(labels, dtype=np.int64)
    n = len(labels)
    if n == 0:
        return {
            "ece": 0.0,
            "accuracy": 0.0,
            "avg_confidence": 0.0,
            "avg_confidence_correct": None,
            "avg_confidence_incorrect": None,
            "bins": [],
        }

    confidences = np.max(probs, axis=-1)
    predictions = np.argmax(probs, axis=-1)
    correct = (predictions == labels).astype(np.float64)

    bin_edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins: List[Dict[str, Any]] = []

    for i in range(n_bins):
        lo, hi = bin_edges[i], bin_edges[i + 1]
        if i == 0:
            in_bin = (confidences >= lo) & (confidences <= hi)
        else:
            in_bin = (confidences > lo) & (confidences <= hi)
        count = int(np.sum(in_bin))
        if count > 0:
            bin_acc = float(np.mean(correct[in_bin]))
            bin_conf = float(np.mean(confidences[in_bin]))
            ece += (count / n) * abs(bin_acc - bin_conf)
            bins.append({
                "range": [round(float(lo), 3), round(float(hi), 3)],
                "count": count,
                "accuracy": round(bin_acc, 4),
                "avg_confidence": round(bin_conf, 4),
            })

    correct_mask = correct == 1.0
    incorrect_mask = correct == 0.0

    return {
        "ece": round(float(ece), 6),
        "accuracy": round(float(np.mean(correct)), 4),
        "avg_confidence": round(float(np.mean(confidences)), 4),
        "avg_confidence_correct": round(float(np.mean(confidences[correct_mask])), 4) if np.any(correct_mask) else None,
        "avg_confidence_incorrect": round(float(np.mean(confidences[incorrect_mask])), 4) if np.any(incorrect_mask) else None,
        "bins": bins,
    }


def evaluate_calibration(
    logits: np.ndarray,
    labels: np.ndarray,
    temperature: Optional[float] = None,
    n_bins: int = 10,
) -> Dict[str, Any]:
    """
    Fits (if not provided) temperature scaling and reports before/after NLL & ECE.
    """
    before_nll = compute_nll(logits, labels, temperature=1.0)
    before_probs = softmax(logits, temperature=1.0)
    before_ece = compute_ece(before_probs, labels, n_bins=n_bins)

    temp = float(temperature) if temperature is not None else fit_temperature(logits, labels)
    after_nll = compute_nll(logits, labels, temperature=temp)
    after_probs = softmax(logits, temperature=temp)
    after_ece = compute_ece(after_probs, labels, n_bins=n_bins)

    return {
        "temperature": round(temp, 6),
        "before": {"nll": round(before_nll, 6), **before_ece},
        "after": {"nll": round(after_nll, 6), **after_ece},
    }
