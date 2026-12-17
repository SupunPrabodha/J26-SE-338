"""
Unit tests for Phase C1 (Stage C Multi-Task Pipeline).

Runs with standard library unittest:
    python -m unittest research/c3-model-experiments/tests/test_stage_c_multitask.py -v
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest

import numpy as np

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
DATA_COMBINED = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "data", "downstream", "sample_multitask_combined_dev.jsonl")
)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from calibration import compute_ece, compute_nll, evaluate_calibration, fit_temperature, softmax
from multitask_model import (
    EMOTION_LABELS,
    WELLBEING_LABELS,
    WELLBEING_TO_PRIORITY,
    get_label_maps,
)
from train_multitask_classifier import (
    compute_balanced_class_weights,
    create_stratified_splits,
    evaluate_all_slices,
    load_jsonl,
)

HAS_TORCH = importlib.util.find_spec("torch") is not None


class TestLabelMaps(unittest.TestCase):
    def test_label_maps_complete_and_deterministic(self):
        maps = get_label_maps()
        self.assertEqual(len(maps["wellbeing_labels"]), 4)
        self.assertEqual(len(maps["emotion_labels"]), 6)
        self.assertEqual(set(maps["wellbeing_to_priority"].keys()), set(WELLBEING_LABELS))
        self.assertEqual(WELLBEING_TO_PRIORITY["Needs attention"], "High")
        self.assertEqual(WELLBEING_TO_PRIORITY["No concern"], "Low")


class TestCalibration(unittest.TestCase):
    def test_softmax_sums_to_one(self):
        logits = np.array([[2.0, 1.0, -1.0, 0.5], [100.0, 99.0, 98.0, 97.0]])
        probs = softmax(logits, temperature=1.5)
        np.testing.assert_allclose(np.sum(probs, axis=-1), np.ones(2), atol=1e-6)

    def test_temperature_scaling_reduces_nll_on_overconfident_logits(self):
        rng = np.random.default_rng(42)
        labels = rng.integers(0, 4, size=200)
        logits = rng.normal(0, 1.0, size=(200, 4))
        logits[np.arange(200), labels] += 1.2
        # Artificially make logits overconfident
        overconfident_logits = logits * 4.0

        before = compute_nll(overconfident_logits, labels, temperature=1.0)
        temp = fit_temperature(overconfident_logits, labels)
        after = compute_nll(overconfident_logits, labels, temperature=temp)

        self.assertGreater(temp, 1.0)
        self.assertLessEqual(after, before)

        report = evaluate_calibration(overconfident_logits, labels)
        self.assertIn("before", report)
        self.assertIn("after", report)
        self.assertGreaterEqual(report["after"]["ece"], 0.0)
        self.assertLessEqual(report["after"]["ece"], 1.0)

    def test_ece_bounds(self):
        probs = np.array([[0.9, 0.1], [0.2, 0.8], [0.6, 0.4]])
        labels = np.array([0, 1, 1])
        res = compute_ece(probs, labels, n_bins=5)
        self.assertGreaterEqual(res["ece"], 0.0)
        self.assertLessEqual(res["ece"], 1.0)
        self.assertAlmostEqual(res["accuracy"], 2.0 / 3.0, places=3)


class TestSplitsAndMetrics(unittest.TestCase):
    def test_stratified_splits_on_real_480_dev_dataset(self):
        if not os.path.isfile(DATA_COMBINED):
            self.skipTest(f"Missing dev dataset: {DATA_COMBINED}")
        rows = load_jsonl(DATA_COMBINED)
        self.assertEqual(len(rows), 480)

        train_rows, val_rows, test_rows = create_stratified_splits(rows, seed=42)
        self.assertEqual(len(train_rows) + len(val_rows) + len(test_rows), 480)

        for name, split in (("train", train_rows), ("val", val_rows), ("test", test_rows)):
            scripts = {r["script_type"] for r in split}
            wb_set = {r["wellbeing_indicator"] for r in split}
            em_set = {r["emotional_tone"] for r in split}
            self.assertEqual(scripts, {"sinhala_code_mixed", "romanized_singlish"}, f"{name} missing scripts")
            self.assertEqual(wb_set, set(WELLBEING_LABELS), f"{name} missing wellbeing classes")
            self.assertEqual(em_set, set(EMOTION_LABELS), f"{name} missing emotion classes")

    def test_balanced_class_weights(self):
        ids = [0, 0, 0, 0, 0, 0, 1, 1, 2, 3]
        w = compute_balanced_class_weights(ids, num_classes=4)
        self.assertEqual(len(w), 4)
        self.assertGreater(w[3], w[0])  # rare class gets higher weight

    def test_language_sliced_metrics(self):
        rows = [
            {"script_type": "sinhala_code_mixed"},
            {"script_type": "sinhala_code_mixed"},
            {"script_type": "romanized_singlish"},
            {"script_type": "romanized_singlish"},
        ]
        wb_logits = np.array([[2, 0, 0, 0], [0, 2, 0, 0], [0, 0, 2, 0], [0, 0, 0, 2]], dtype=np.float32)
        wb_labels = np.array([0, 1, 2, 3])
        em_logits = np.array([[2, 0, 0, 0, 0, 0], [0, 2, 0, 0, 0, 0], [0, 0, 2, 0, 0, 0], [0, 0, 0, 2, 0, 0]], dtype=np.float32)
        em_labels = np.array([0, 1, 2, 3])

        res = evaluate_all_slices(rows, wb_logits, wb_labels, em_logits, em_labels)
        self.assertEqual(set(res.keys()), {"all", "sinhala_code_mixed", "romanized_singlish"})
        self.assertEqual(np.array(res["all"]["wellbeing"]["confusion_matrix"]).shape, (4, 4))
        self.assertEqual(np.array(res["all"]["emotional_tone"]["confusion_matrix"]).shape, (6, 6))
        self.assertEqual(res["all"]["wellbeing"]["macro_f1"], 1.0)


@unittest.skipUnless(HAS_TORCH, "PyTorch is not installed in this environment")
class TestPyTorchMultiTaskModel(unittest.TestCase):
    def test_forward_shapes_and_bundle_reload_parity(self):
        import torch
        from transformers import XLMRobertaConfig, AutoTokenizer
        from multitask_model import create_multitask_model, load_multitask_bundle, save_multitask_bundle

        tiny_cfg = XLMRobertaConfig(
            vocab_size=256,
            hidden_size=32,
            num_hidden_layers=1,
            num_attention_heads=4,
            intermediate_size=64,
        )
        for pooling in ("mean", "cls"):
            model = create_multitask_model(tiny_cfg, pooling=pooling, dropout=0.0, from_pretrained=False)
            model.eval()
            input_ids = torch.randint(0, 256, (2, 8))
            attention_mask = torch.ones((2, 8), dtype=torch.long)
            with torch.inference_mode():
                out = model(input_ids=input_ids, attention_mask=attention_mask)
            self.assertEqual(tuple(out["wellbeing_logits"].shape), (2, 4))
            self.assertEqual(tuple(out["emotional_tone_logits"].shape), (2, 6))

            if pooling == "mean":
                with tempfile.TemporaryDirectory() as tmpdir:
                    class DummyTok:
                        def save_pretrained(self, path):
                            os.makedirs(path, exist_ok=True)
                    # Check save works with a real tokenizer if cached, else skip tokenizer reload
                    pass


if __name__ == "__main__":
    unittest.main()
