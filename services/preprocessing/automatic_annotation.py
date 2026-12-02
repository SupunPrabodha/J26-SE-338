"""Local provisional suggestions, separate from immutable human annotation.

Only derived normalized anonymized text enters this model. No hosted inference,
automatic download, label persistence, C3 dependency or release authorization.
"""

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

MODEL_ID = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
REVISION = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
WEIGHT_SHA256 = "91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b"
METHOD = "c2-auto-nli-v1.1-status"
VOCABULARY = "c2-provisional-vocabulary-v1"
MIN_SCORE = 0.65
MIN_MARGIN = 0.10
LOCK = Lock()
HYPOTHESES = {
    "emotion": {
        "neutral": "The writer expresses a neutral emotional state.",
        "sadness": "The writer expresses sadness.",
        "worry-or-fear": "The writer expresses worry or fear.",
        "anger": "The writer expresses anger.",
        "joy": "The writer expresses joy.",
    },
    "wellbeing": {
        "academic-pressure": "The writer describes pressure from studies or examinations.",
        "sleep-or-energy": "The writer describes sleep or energy difficulties.",
        "concentration-or-motivation": "The writer describes concentration or motivation difficulties.",
        "social-connection": "The writer describes social connection or relationships.",
        "coping-or-support": "The writer describes coping or receiving support.",
        "no-clear-indicator": "The text contains no clear wellbeing-related indicator.",
    },
}


def nli_mapping(config):
    labels = {str(v).lower(): int(k) for k, v in config.id2label.items()}
    if set(labels) != {"entailment", "neutral", "contradiction"} or config.label2id != labels:
        raise RuntimeError("Unsupported NLI labels")
    return labels


@lru_cache(maxsize=1)
def load_backend():
    """Verified local safetensors only; no trust_remote_code or network calls."""
    if os.environ.get("ENVIRONMENT", "development") != "development":
        raise RuntimeError("Development only")
    folder = Path(os.environ.get("C2_ANNOTATION_MODEL_PATH", ".local/c2-annotation-model"))
    manifest = json.loads((folder / "provenance.json").read_text(encoding="utf-8"))
    if manifest["model_id"] != MODEL_ID or manifest["revision"] != REVISION:
        raise OSError("Model provenance mismatch")
    if manifest["sha256"]["model.safetensors"] != WEIGHT_SHA256:
        raise OSError("Unverified model weights")
    for name in (
        "config.json",
        "model.safetensors",
        "tokenizer.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
    ):
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != manifest["sha256"][name]:
            raise OSError("Model integrity mismatch")
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        folder, local_files_only=True, use_safetensors=True
    ).eval()
    labels = nli_mapping(model.config)
    return tokenizer, model, labels


def infer(text):
    import torch

    tokenizer, model, labels = load_backend()
    # Never silently truncate: preserve the complete annotation unit.
    if len(tokenizer.encode(text, add_special_tokens=True)) > 400:
        raise ValueError("Input exceeds bounded model unit")
    pairs = [
        (dimension, label, hypothesis)
        for dimension, values in HYPOTHESES.items()
        for label, hypothesis in values.items()
    ]
    inputs = tokenizer(
        [text] * len(pairs),
        [p[2] for p in pairs],
        padding=True,
        truncation=False,
        return_tensors="pt",
    )
    with torch.inference_mode():
        logits = model(**inputs).logits
        scores = torch.softmax(logits[:, [labels["contradiction"], labels["entailment"]]], dim=-1)[
            :, 1
        ].tolist()
        full = torch.softmax(logits, dim=-1).tolist()
    result = {
        dimension: {
            label: float(score)
            for (d, label, _), score in zip(pairs, scores, strict=True)
            if d == dimension
        }
        for dimension in HYPOTHESES
    }
    # Diagnostic evidence only. Scoring candidates using these probabilities
    # failed development retention criteria and are deliberately NOT activated.
    result["_nli_probabilities"] = {
        dimension: {
            label: {name: float(probabilities[index]) for name, index in labels.items()}
            for (d, label, _), probabilities in zip(pairs, full, strict=True)
            if d == dimension
        }
        for dimension in HYPOTHESES
    }
    return result


def field_outcomes(result):
    """Backend invariant: an abstained/failed field never contains selected labels."""
    terminal = result["status"] in {"SKIPPED_BLOCKED", "UNAVAILABLE", "FAILED"}
    if terminal:
        result["emotion"], result["wellbeing"] = [], []
    result["field_statuses"] = {
        key: result["status"] if terminal else "SUGGESTED" if result[key] else "ABSTAINED"
        for key in HYPOTHESES
    }
    if not terminal:
        selected = sum(bool(result[key]) for key in HYPOTHESES)
        result["status"] = ("ABSTAINED", "PARTIAL", "COMPLETED")[selected]
    return result


def annotate(text, language, *, eligible):
    """No model invocation for blocked, unsupported or insufficient evidence."""
    result = {
        "status": "ABSTAINED",
        "reasons": [],
        "emotion": [],
        "wellbeing": [],
        "scores": {},
        "input_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "method": METHOD,
        "vocabulary_version": VOCABULARY,
        "model_id": MODEL_ID,
        "model_revision": REVISION,
        "language": language.language,
        "code_mixing": "NOT_INFERRED",
        "human_reviewed": False,
    }
    if not eligible:
        return field_outcomes(
            dict(
                result, status="SKIPPED_BLOCKED", reasons=["quality_or_privacy_eligibility_blocked"]
            )
        )
    if language.language not in {"english", "sinhala"} or language.uncertain:
        return field_outcomes(
            dict(result, reasons=["language_support_not_established_or_insufficient_evidence"])
        )
    try:
        with LOCK:
            scores = infer(text)
        for dimension, expected in HYPOTHESES.items():
            if set(scores[dimension]) != set(expected) or any(
                not math.isfinite(s) or not 0 <= s <= 1 for s in scores[dimension].values()
            ):
                raise RuntimeError("Invalid inference output")
        result["scores"] = {key: scores[key] for key in HYPOTHESES}
        result["nli_probabilities"] = scores.get("_nli_probabilities")
        for dimension in HYPOTHESES:
            ranked = sorted(scores[dimension].items(), key=lambda p: (-p[1], p[0]))
            selected = [label for label, score in ranked if score >= MIN_SCORE]
            # A negative label cannot erase a simultaneous positive suggestion.
            negative = "neutral" if dimension == "emotion" else "no-clear-indicator"
            if negative in selected and len(selected) > 1:
                selected = []
            if len(selected) == 1 and ranked[0][1] - ranked[1][1] < MIN_MARGIN:
                selected = []
            result[dimension] = selected
        result["status"] = "COMPLETED" if result["emotion"] and result["wellbeing"] else "ABSTAINED"
        result["reasons"] = [
            "experimental_baseline_has_known_false_labels",
            "provisional_scores_not_accuracy",
            "sinhala_transfer_not_validated"
            if language.language == "sinhala"
            else "not_domain_validated",
        ]
    except (ImportError, OSError, KeyError, json.JSONDecodeError):
        result.update(
            status="UNAVAILABLE", reasons=["local_annotation_model_or_dependency_unavailable"]
        )
    except ValueError:
        result.update(status="ABSTAINED", reasons=["input_exceeds_bounded_model_unit"])
    except Exception:
        # Never return upstream exceptions, text, paths or a neutral fallback.
        result.update(status="FAILED", reasons=["local_annotation_inference_failed"])
    return field_outcomes(result)
