"""
Lightweight CLI predictor for verifying an exported Stage C multi-task bundle
before wiring it into Stage D (`services/nlp`).

Emits the agreed Option C confidence schema:
  - confidence (= Head 1 wellbeing calibrated probability)
  - wellbeing_confidence (Head 1)
  - emotional_tone_confidence (Head 2)
Never averages confidence across the two heads.
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Dict

import numpy as np

from calibration import softmax
from multitask_model import load_multitask_bundle


def predict_text(
    text: str,
    model: Any,
    tokenizer: Any,
    metadata: Dict[str, Any],
    device: str = "cpu",
) -> Dict[str, Any]:
    import torch

    bundle_cfg = metadata["bundle_config"]
    label_maps = metadata["label_maps"]
    cal = metadata["calibration"]

    max_len = int(bundle_cfg.get("max_seq_length", 128))
    t_wb = float(cal.get("T_wellbeing", 1.0))
    t_em = float(cal.get("T_emotion", 1.0))

    enc = tokenizer(
        text,
        truncation=True,
        max_length=max_len,
        return_tensors="pt",
    )
    with torch.inference_mode():
        out = model(
            input_ids=enc["input_ids"].to(device),
            attention_mask=enc["attention_mask"].to(device),
        )

    wb_logits = out["wellbeing_logits"].cpu().numpy()[0]
    em_logits = out["emotional_tone_logits"].cpu().numpy()[0]

    wb_probs = softmax(wb_logits, temperature=t_wb)
    em_probs = softmax(em_logits, temperature=t_em)

    wb_idx = int(np.argmax(wb_probs))
    em_idx = int(np.argmax(em_probs))

    wb_label = label_maps["wellbeing_labels"][wb_idx]
    em_label = label_maps["emotion_labels"][em_idx]
    review_priority = label_maps["wellbeing_to_priority"][wb_label]

    wb_conf = round(float(wb_probs[wb_idx]), 4)
    em_conf = round(float(em_probs[em_idx]), 4)

    return {
        "model_version": bundle_cfg["model_version"],
        "wellbeing_indicator": wb_label,
        "review_priority": review_priority,
        "emotional_tone": em_label,
        "confidence": wb_conf,
        "wellbeing_confidence": wb_conf,
        "emotional_tone_confidence": em_conf,
        "calibrated": bool(cal.get("calibrated", False)),
        "synthetic": bool(bundle_cfg.get("synthetic", True)),
        "wellbeing_probabilities": {
            lbl: round(float(p), 4) for lbl, p in zip(label_maps["wellbeing_labels"], wb_probs)
        },
        "emotional_tone_probabilities": {
            lbl: round(float(p), 4) for lbl, p in zip(label_maps["emotion_labels"], em_probs)
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run single-sentence inference on an exported Stage C bundle.")
    parser.add_argument("--bundle-dir", required=True, help="Path to saved multi-task model bundle.")
    parser.add_argument("--text", required=True, help="Input text to classify.")
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()

    model, tokenizer, metadata = load_multitask_bundle(args.bundle_dir, device=args.device)
    result = predict_text(args.text, model, tokenizer, metadata, device=args.device)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
