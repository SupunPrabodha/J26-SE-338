"""Environment-driven configuration for the Component 3 (C3) NLP microservice."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class NlpSettings:
    nlp_mode: str
    model_bundle_dir: str
    device: str
    max_seq_length: Optional[int]


def get_nlp_settings() -> NlpSettings:
    mode = os.environ.get("NLP_MODE", "mock").strip().lower()
    if mode not in {"mock", "model"}:
        raise ValueError(f"Invalid NLP_MODE='{mode}'. Expected 'mock' or 'model'.")

    bundle_dir = os.environ.get(
        "MODEL_BUNDLE_DIR",
        "research/c3-model-experiments/models/smoke-test-multitask",
    ).strip()

    device = os.environ.get("NLP_DEVICE", "cpu").strip().lower()
    max_seq_raw = os.environ.get("NLP_MAX_SEQ_LENGTH", "").strip()
    max_seq = int(max_seq_raw) if max_seq_raw else None

    return NlpSettings(
        nlp_mode=mode,
        model_bundle_dir=bundle_dir,
        device=device,
        max_seq_length=max_seq,
    )
