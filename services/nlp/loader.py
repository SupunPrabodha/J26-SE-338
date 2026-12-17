"""Singleton model bundle loader and readiness state for services/nlp."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional

from nlp.model import load_bundle_from_dir


@dataclass
class LoadedBundle:
    model: Any
    tokenizer: Any
    bundle_config: Dict[str, Any]
    label_maps: Dict[str, Any]
    calibration: Dict[str, Any]
    device: str


class ModelRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bundle: Optional[LoadedBundle] = None
        self._load_error: Optional[str] = None

    def load(self, bundle_dir: str, device: str = "cpu") -> LoadedBundle:
        with self._lock:
            try:
                resolved_device = device
                if device == "auto":
                    import torch

                    resolved_device = "cuda" if torch.cuda.is_available() else "cpu"

                model, tokenizer, bundle_cfg, label_maps, calibration = load_bundle_from_dir(
                    bundle_dir=bundle_dir,
                    device=resolved_device,
                )
                self._bundle = LoadedBundle(
                    model=model,
                    tokenizer=tokenizer,
                    bundle_config=bundle_cfg,
                    label_maps=label_maps,
                    calibration=calibration,
                    device=resolved_device,
                )
                self._load_error = None
                return self._bundle
            except Exception as exc:
                self._bundle = None
                self._load_error = str(exc)
                raise

    def get(self) -> Optional[LoadedBundle]:
        return self._bundle

    def is_ready(self) -> bool:
        return self._bundle is not None and self._load_error is None

    def error(self) -> Optional[str]:
        return self._load_error

    def reset(self) -> None:
        with self._lock:
            self._bundle = None
            self._load_error = None


REGISTRY = ModelRegistry()
