"""
Minimal inference-only multi-task XLM-RoBERTa model & bundle loader for services/nlp.
Intentionally has zero runtime imports from `research/` for clean container isolation.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Tuple

import numpy as np


def temperature_softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    if temperature <= 0:
        raise ValueError(f"Temperature must be > 0, got {temperature}")
    scaled = np.asarray(logits, dtype=np.float64) / float(temperature)
    shifted = scaled - np.max(scaled, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def build_inference_model(bundle_dir: str, bundle_config: Dict[str, Any]):
    import torch
    import torch.nn as nn
    from transformers import AutoConfig, AutoModel

    pooling = bundle_config["pooling"]
    if pooling not in {"mean", "cls"}:
        raise ValueError(f"Unsupported pooling '{pooling}' in bundle_config.json")

    class InferenceMultiHeadClassifier(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.config = AutoConfig.from_pretrained(bundle_dir)
            self.encoder = AutoModel.from_config(self.config)
            hidden_size = int(self.config.hidden_size)
            self.pooling = pooling
            self.dropout = nn.Dropout(p=float(bundle_config.get("dropout", 0.2)))
            self.wellbeing_head = nn.Linear(hidden_size, int(bundle_config["num_wellbeing_labels"]))
            self.emotional_tone_head = nn.Linear(hidden_size, int(bundle_config["num_emotion_labels"]))

        def _pool(self, last_hidden_state, attention_mask):
            if self.pooling == "cls":
                return last_hidden_state[:, 0, :]
            mask = attention_mask.unsqueeze(-1).expand(last_hidden_state.size()).float()
            summed = torch.sum(last_hidden_state * mask, dim=1)
            counts = torch.clamp(mask.sum(dim=1), min=1e-9)
            return summed / counts

        def forward(self, input_ids, attention_mask) -> Dict[str, Any]:
            outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
            pooled = self._pool(outputs.last_hidden_state, attention_mask)
            dropped = self.dropout(pooled)
            return {
                "wellbeing_logits": self.wellbeing_head(dropped),
                "emotional_tone_logits": self.emotional_tone_head(dropped),
            }

    return InferenceMultiHeadClassifier()


def load_bundle_from_dir(
    bundle_dir: str,
    device: str = "cpu",
) -> Tuple[Any, Any, Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Loads model, tokenizer, and metadata from a Stage C exported bundle."""
    from safetensors.torch import load_file
    from transformers import AutoTokenizer

    required_files = [
        "config.json",
        "bundle_config.json",
        "model.safetensors",
        "label_maps.json",
        "calibration.json",
    ]
    for fname in required_files:
        fpath = os.path.join(bundle_dir, fname)
        if not os.path.isfile(fpath):
            raise FileNotFoundError(f"Missing required bundle file: {fpath}")

    with open(os.path.join(bundle_dir, "bundle_config.json"), "r", encoding="utf-8") as f:
        bundle_config = json.load(f)
    with open(os.path.join(bundle_dir, "label_maps.json"), "r", encoding="utf-8") as f:
        label_maps = json.load(f)
    with open(os.path.join(bundle_dir, "calibration.json"), "r", encoding="utf-8") as f:
        calibration = json.load(f)

    model = build_inference_model(bundle_dir, bundle_config)
    state_dict = load_file(os.path.join(bundle_dir, "model.safetensors"), device="cpu")
    model.load_state_dict(state_dict, strict=True)
    model.to(device)
    model.eval()

    tokenizer_dir = os.path.join(bundle_dir, "tokenizer")
    if not os.path.isdir(tokenizer_dir):
        raise FileNotFoundError(f"Missing tokenizer directory: {tokenizer_dir}")
    tokenizer: Any = AutoTokenizer.from_pretrained(tokenizer_dir)

    return model, tokenizer, bundle_config, label_maps, calibration
