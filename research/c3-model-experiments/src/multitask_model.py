"""
Multi-Task Two-Head XLM-RoBERTa Classifier for Component 3 (C3).

Architecture:
  - Shared encoder initialized from a frozen DAPT MLM checkpoint (or vanilla XLM-R),
    discarding the MLM prediction head.
  - Masked mean pooling (default) or [CLS] pooling -> 768-dim representation.
  - Head 1 (wellbeing_indicator): Dropout -> Linear(hidden_size, 4)
  - Head 2 (emotional_tone):      Dropout -> Linear(hidden_size, 6)

Bundle Format (self-contained, consumed by Stage D `services/nlp`):
  <bundle_dir>/
    config.json            # HF backbone config
    bundle_config.json     # architecture & versioning metadata
    model.safetensors      # shared encoder + head weights
    label_maps.json        # label lists, id2label/label2id, review priority map
    calibration.json       # T_wellbeing, T_emotion, calibrated flag
    tokenizer/             # tokenizer files
    metrics.json           # (optional) evaluation metrics
    training_manifest.json # (optional) training provenance
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

WELLBEING_LABELS: List[str] = [
    "No concern",
    "Mild strain",
    "Significant strain",
    "Needs attention",
]

EMOTION_LABELS: List[str] = [
    "Happy",
    "Calm",
    "Sad",
    "Anxious",
    "Angry",
    "Neutral",
]

WELLBEING_TO_PRIORITY: Dict[str, str] = {
    "No concern": "Low",
    "Mild strain": "Medium-low",
    "Significant strain": "Medium-high",
    "Needs attention": "High",
}

WELLBEING_LABEL2ID: Dict[str, int] = {label: idx for idx, label in enumerate(WELLBEING_LABELS)}
WELLBEING_ID2LABEL: Dict[int, str] = {idx: label for idx, label in enumerate(WELLBEING_LABELS)}

EMOTION_LABEL2ID: Dict[str, int] = {label: idx for idx, label in enumerate(EMOTION_LABELS)}
EMOTION_ID2LABEL: Dict[int, str] = {idx: label for idx, label in enumerate(EMOTION_LABELS)}


def get_label_maps() -> Dict[str, Any]:
    """Returns canonical label mapping dictionary for saving into label_maps.json."""
    return {
        "wellbeing_labels": WELLBEING_LABELS,
        "emotion_labels": EMOTION_LABELS,
        "wellbeing_to_priority": WELLBEING_TO_PRIORITY,
        "wellbeing_label2id": WELLBEING_LABEL2ID,
        "wellbeing_id2label": {str(k): v for k, v in WELLBEING_ID2LABEL.items()},
        "emotion_label2id": EMOTION_LABEL2ID,
        "emotion_id2label": {str(k): v for k, v in EMOTION_ID2LABEL.items()},
    }


def _require_torch():
    try:
        import torch
        import torch.nn as nn
    except ImportError as exc:
        raise ImportError(
            "PyTorch (`torch`) is required to instantiate or train XLMRobertaMultiHeadClassifier."
        ) from exc
    return torch, nn


def create_multitask_model(
    backbone_config_or_path: Any,
    pooling: str = "mean",
    dropout: float = 0.2,
    num_wellbeing_labels: int = len(WELLBEING_LABELS),
    num_emotion_labels: int = len(EMOTION_LABELS),
    from_pretrained: bool = True,
):
    """
    Factory constructing an XLMRobertaMultiHeadClassifier instance.
    Keeping torch/transformers imports lazy allows label maps and metadata helpers
    to be imported cleanly in lightweight environments.
    """
    if pooling not in {"mean", "cls"}:
        raise ValueError(f"Unsupported pooling mode '{pooling}'. Choose 'mean' or 'cls'.")

    torch, nn = _require_torch()
    from transformers import AutoConfig, AutoModel

    class XLMRobertaMultiHeadClassifier(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            if from_pretrained:
                self.encoder = AutoModel.from_pretrained(backbone_config_or_path)
                self.config = self.encoder.config
            else:
                if isinstance(backbone_config_or_path, str):
                    self.config = AutoConfig.from_pretrained(backbone_config_or_path)
                else:
                    self.config = backbone_config_or_path
                self.encoder = AutoModel.from_config(self.config)

            hidden_size = int(self.config.hidden_size)
            self.pooling = pooling
            self.dropout_rate = float(dropout)
            self.num_wellbeing_labels = int(num_wellbeing_labels)
            self.num_emotion_labels = int(num_emotion_labels)

            self.dropout = nn.Dropout(p=self.dropout_rate)
            self.wellbeing_head = nn.Linear(hidden_size, self.num_wellbeing_labels)
            self.emotional_tone_head = nn.Linear(hidden_size, self.num_emotion_labels)

        def _pool(self, last_hidden_state, attention_mask):
            if self.pooling == "cls":
                return last_hidden_state[:, 0, :]
            # Masked mean pooling over non-padding tokens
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

    return XLMRobertaMultiHeadClassifier()


def save_multitask_bundle(
    model: Any,
    tokenizer: Any,
    output_dir: str,
    model_version: str,
    dataset_version: str,
    max_seq_length: int,
    calibration: Optional[Dict[str, Any]] = None,
    metrics: Optional[Dict[str, Any]] = None,
    training_manifest: Optional[Dict[str, Any]] = None,
    synthetic: bool = True,
) -> str:
    """
    Saves a self-contained, versioned inference bundle to `output_dir`.
    Uses safetensors for weights and JSON for all metadata.
    """
    from safetensors.torch import save_file

    os.makedirs(output_dir, exist_ok=True)

    # 1. Backbone HF config
    model.config.save_pretrained(output_dir)

    # 2. Bundle config (exact architecture parameters for Stage D loader)
    bundle_config = {
        "architecture": "XLMRobertaMultiHeadClassifier",
        "model_version": model_version,
        "dataset_version": dataset_version,
        "pooling": model.pooling,
        "dropout": model.dropout_rate,
        "hidden_size": int(model.config.hidden_size),
        "num_wellbeing_labels": model.num_wellbeing_labels,
        "num_emotion_labels": model.num_emotion_labels,
        "max_seq_length": int(max_seq_length),
        "synthetic": bool(synthetic),
    }
    with open(os.path.join(output_dir, "bundle_config.json"), "w", encoding="utf-8") as f:
        json.dump(bundle_config, f, indent=2, ensure_ascii=False)

    # 3. Weights (safetensors, contiguous tensors on CPU)
    state_dict = {k: v.detach().cpu().contiguous() for k, v in model.state_dict().items()}
    save_file(state_dict, os.path.join(output_dir, "model.safetensors"))

    # 4. Label maps
    with open(os.path.join(output_dir, "label_maps.json"), "w", encoding="utf-8") as f:
        json.dump(get_label_maps(), f, indent=2, ensure_ascii=False)

    # 5. Calibration config
    cal_payload = calibration or {
        "T_wellbeing": 1.0,
        "T_emotion": 1.0,
        "calibrated": False,
    }
    with open(os.path.join(output_dir, "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(cal_payload, f, indent=2, ensure_ascii=False)

    # 6. Tokenizer
    tokenizer_dir = os.path.join(output_dir, "tokenizer")
    os.makedirs(tokenizer_dir, exist_ok=True)
    tokenizer.save_pretrained(tokenizer_dir)

    # 7. Optional metrics & manifest
    if metrics is not None:
        with open(os.path.join(output_dir, "metrics.json"), "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2, ensure_ascii=False)

    if training_manifest is not None:
        with open(os.path.join(output_dir, "training_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(training_manifest, f, indent=2, ensure_ascii=False)

    return output_dir


def load_multitask_bundle(bundle_dir: str, device: str = "cpu") -> Tuple[Any, Any, Dict[str, Any]]:
    """
    Loads a saved multi-task inference bundle from disk.
    Returns (model, tokenizer, metadata_dict).
    """
    from safetensors.torch import load_file
    from transformers import AutoTokenizer

    bundle_config_path = os.path.join(bundle_dir, "bundle_config.json")
    with open(bundle_config_path, "r", encoding="utf-8") as f:
        bundle_config = json.load(f)

    with open(os.path.join(bundle_dir, "label_maps.json"), "r", encoding="utf-8") as f:
        label_maps = json.load(f)

    with open(os.path.join(bundle_dir, "calibration.json"), "r", encoding="utf-8") as f:
        calibration = json.load(f)

    model = create_multitask_model(
        backbone_config_or_path=bundle_dir,
        pooling=bundle_config["pooling"],
        dropout=bundle_config["dropout"],
        num_wellbeing_labels=bundle_config["num_wellbeing_labels"],
        num_emotion_labels=bundle_config["num_emotion_labels"],
        from_pretrained=False,
    )

    state_dict = load_file(os.path.join(bundle_dir, "model.safetensors"), device="cpu")
    model.load_state_dict(state_dict, strict=True)
    model.to(device)
    model.eval()

    tokenizer_dir = os.path.join(bundle_dir, "tokenizer")
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_dir)

    metadata = {
        "bundle_config": bundle_config,
        "label_maps": label_maps,
        "calibration": calibration,
    }
    return model, tokenizer, metadata
