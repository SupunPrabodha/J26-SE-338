"""
Unit, language-slice, and API contract tests for services/nlp (Phase D1).

Run with .venv-c3:
    python -m unittest services/nlp/tests/test_nlp_service.py -v
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from uuid import uuid4

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
for rel in ("packages/contracts/src", "packages/python-common/src", "services"):
    p = os.path.join(REPO_ROOT, rel)
    if p not in sys.path:
        sys.path.insert(0, p)

from nlp.config import get_nlp_settings
from nlp.inference import run_inference
from nlp.loader import REGISTRY
from research_contracts import InferenceResponse

SMOKE_BUNDLE = os.path.join(
    REPO_ROOT, "research", "c3-model-experiments", "models", "smoke-test-multitask"
)
HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None


class TestNlpConfig(unittest.TestCase):
    def test_defaults_to_mock_mode(self):
        old = os.environ.pop("NLP_MODE", None)
        try:
            cfg = get_nlp_settings()
            self.assertEqual(cfg.nlp_mode, "mock")
        finally:
            if old is not None:
                os.environ["NLP_MODE"] = old

    def test_invalid_mode_raises(self):
        old = os.environ.get("NLP_MODE")
        os.environ["NLP_MODE"] = "invalid_mode"
        try:
            with self.assertRaises(ValueError):
                get_nlp_settings()
        finally:
            if old is None:
                os.environ.pop("NLP_MODE", None)
            else:
                os.environ["NLP_MODE"] = old


class TestNlpLoaderAndLanguageSlices(unittest.TestCase):
    def tearDown(self):
        REGISTRY.reset()

    def test_missing_bundle_fails_closed(self):
        with tempfile.TemporaryDirectory() as empty_dir:
            with self.assertRaises(FileNotFoundError):
                REGISTRY.load(empty_dir, device="cpu")
            self.assertFalse(REGISTRY.is_ready())
            self.assertIsNotNone(REGISTRY.error())

    def test_smoke_bundle_language_sliced_inference_and_option_c_schema(self):
        if not os.path.isdir(SMOKE_BUNDLE):
            self.skipTest(f"Smoke bundle not present: {SMOKE_BUNDLE}")

        bundle = REGISTRY.load(SMOKE_BUNDLE, device="cpu")
        self.assertTrue(REGISTRY.is_ready())

        with self.assertRaises(ValueError):
            run_inference("   ", bundle)

        samples = {
            "sinhala_code_mixed": "මට දැන් exam stress එක නිසා රෑට sleep එකක්වත් නෑ, හැමදාම බය හිතෙනවා.",
            "romanized_singlish": "mata dan me semester pressure eka handle karaganna ba wage, godak hopeless danenawa.",
        }

        for script_name, text in samples.items():
            out = run_inference(text, bundle)
            # Option C invariants
            self.assertEqual(out["confidence"], out["wellbeing_confidence"], msg=script_name)
            self.assertGreaterEqual(out["confidence"], 0.0)
            self.assertLessEqual(out["confidence"], 1.0)
            self.assertGreaterEqual(out["emotional_tone_confidence"], 0.0)
            self.assertLessEqual(out["emotional_tone_confidence"], 1.0)

            # Validate against official research_contracts.InferenceResponse (extra=forbid)
            ctx = {
                "case_id": uuid4(),
                "correlation_id": uuid4(),
                "idempotency_key": uuid4(),
            }
            resp = InferenceResponse(**ctx, **out)
            self.assertEqual(resp.service_name, "nlp")
            self.assertEqual(resp.confidence, resp.wellbeing_confidence)
            self.assertEqual(resp.stress_language_signals, [])


@unittest.skipUnless(HAS_FASTAPI, "FastAPI is not installed in this environment")
class TestNlpFastApiApp(unittest.TestCase):
    def test_mock_mode_app_creation(self):
        from nlp.config import NlpSettings
        from nlp.main import create_nlp_app

        app = create_nlp_app(
            NlpSettings(nlp_mode="mock", model_bundle_dir=SMOKE_BUNDLE, device="cpu", max_seq_length=None)
        )
        routes = {getattr(r, "path", None) for r in app.routes}
        self.assertIn("/internal/v1/infer", routes)
        self.assertIn("/health", routes)


if __name__ == "__main__":
    unittest.main()
