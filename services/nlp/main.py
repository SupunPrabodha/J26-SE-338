"""
Entrypoint for Component 3 (C3) NLP microservice (`services/nlp`).

Supports two modes via `NLP_MODE`:
  - `mock` (default): delegates to `mock_app("nlp")` so CI/bootstrap tests remain green.
  - `model`: loads the exported Stage C multi-task bundle and serves real Option C inference.
"""

from __future__ import annotations

from fastapi import Depends
from research_contracts import ErrorCode, InferenceRequest, InferenceResponse

from nlp.config import NlpSettings, get_nlp_settings
from nlp.inference import run_inference
from nlp.loader import REGISTRY
from research_common.mocks import context, mock_app
from research_common.service_auth import service_auth
from research_common.web import SafeError, create_app


def create_nlp_app(nlp_settings: NlpSettings | None = None):
    cfg = nlp_settings or get_nlp_settings()
    if cfg.nlp_mode == "mock":
        return mock_app("nlp")

    app = create_app("nlp")
    authorized = Depends(service_auth("nlp"))

    @app.on_event("startup")
    def load_model_on_startup() -> None:
        if not REGISTRY.is_ready():
            REGISTRY.load(bundle_dir=cfg.model_bundle_dir, device=cfg.device)

    @app.post(
        "/internal/v1/infer",
        response_model=InferenceResponse,
        dependencies=[authorized],
    )
    def infer(body: InferenceRequest) -> InferenceResponse:
        if context(body) != context(body.preprocessing):
            raise SafeError(ErrorCode.CONTRACT_INVALID, 422)

        bundle = REGISTRY.get()
        if bundle is None:
            try:
                bundle = REGISTRY.load(bundle_dir=cfg.model_bundle_dir, device=cfg.device)
            except Exception:
                raise SafeError(ErrorCode.DEPENDENCY_UNAVAILABLE, 503) from None

        text = body.preprocessing.normalized_text
        if not text or not text.strip():
            raise SafeError(ErrorCode.CONTRACT_INVALID, 422)

        try:
            result = run_inference(
                text=text,
                bundle=bundle,
                max_seq_length_override=cfg.max_seq_length,
            )
        except ValueError:
            raise SafeError(ErrorCode.CONTRACT_INVALID, 422) from None
        except Exception:
            raise SafeError(ErrorCode.INTERNAL_ERROR, 500) from None

        return InferenceResponse(**context(body), **result)

    return app


app = create_nlp_app()
