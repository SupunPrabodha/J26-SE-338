"""
Real multi-task inference execution and Option C response schema for services/nlp.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

from nlp.loader import LoadedBundle
from nlp.model import temperature_softmax


def run_inference(
    text: str,
    bundle: LoadedBundle,
    max_seq_length_override: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Runs temperature-scaled two-head inference on a single normalized text string.
    Returns Option C fields; never averages confidence across heads.
    """
    import torch

    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Input text must be non-empty.")

    max_len = int(max_seq_length_override or bundle.bundle_config.get("max_seq_length", 128))
    enc = bundle.tokenizer(
        cleaned,
        truncation=True,
        max_length=max_len,
        return_tensors="pt",
    )

    with torch.inference_mode():
        out = bundle.model(
            input_ids=enc["input_ids"].to(bundle.device),
            attention_mask=enc["attention_mask"].to(bundle.device),
        )

    wb_logits = out["wellbeing_logits"].cpu().numpy()[0]
    em_logits = out["emotional_tone_logits"].cpu().numpy()[0]

    t_wb = float(bundle.calibration.get("T_wellbeing", 1.0))
    t_em = float(bundle.calibration.get("T_emotion", 1.0))

    wb_probs = temperature_softmax(wb_logits, temperature=t_wb)
    em_probs = temperature_softmax(em_logits, temperature=t_em)

    wb_idx = int(np.argmax(wb_probs))
    em_idx = int(np.argmax(em_probs))

    wb_label = bundle.label_maps["wellbeing_labels"][wb_idx]
    em_label = bundle.label_maps["emotion_labels"][em_idx]
    review_priority = bundle.label_maps["wellbeing_to_priority"][wb_label]

    wb_conf = round(float(wb_probs[wb_idx]), 4)
    em_conf = round(float(em_probs[em_idx]), 4)

    return {
        "model_version": str(bundle.bundle_config["model_version"]),
        "dataset_version": str(bundle.bundle_config["dataset_version"]),
        "wellbeing_indicator": wb_label,
        "emotional_tone": em_label,
        "stress_language_signals": [],
        "confidence": wb_conf,
        "wellbeing_confidence": wb_conf,
        "emotional_tone_confidence": em_conf,
        "calibrated": bool(bundle.calibration.get("calibrated", False)),
        "review_priority": review_priority,
    }
