import hashlib
from types import SimpleNamespace

import pytest
from preprocessing import automatic_annotation as module
from preprocessing.pipeline import PipelineInput, run_preprocessing_pipeline


def language(value="english", uncertain=False):
    return SimpleNamespace(language=value, uncertain=uncertain)


def scores():
    result = {key: dict.fromkeys(values, 0.05) for key, values in module.HYPOTHESES.items()}
    result["emotion"]["worry-or-fear"] = 0.8
    result["wellbeing"]["academic-pressure"] = 0.9
    return result


@pytest.mark.parametrize("category", ["english", "sinhala"])
def test_real_adapter_selection_and_hash(monkeypatch, category):
    calls = []
    monkeypatch.setattr(module, "infer", lambda text: calls.append(text) or scores())
    text = "I feel worried about exams. [PERSON] 🙂"
    result = module.annotate(text, language(category), eligible=True)
    assert calls == [text]
    assert result["status"] == "COMPLETED"
    assert result["emotion"] == ["worry-or-fear"]
    assert result["input_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert result["human_reviewed"] is False
    assert result["code_mixing"] == "NOT_INFERRED"


@pytest.mark.parametrize(
    "category,eligible,status",
    [
        ("english", False, "SKIPPED_BLOCKED"),
        ("romanized-si", True, "ABSTAINED"),
        ("code-mixed", True, "ABSTAINED"),
        ("unknown", True, "ABSTAINED"),
    ],
)
def test_skips_do_not_invoke_model(monkeypatch, category, eligible, status):
    monkeypatch.setattr(module, "infer", lambda _: pytest.fail("Must not invoke model"))
    assert module.annotate("fictional", language(category), eligible=eligible)["status"] == status


@pytest.mark.parametrize(
    "error,status",
    [(OSError("private path"), "UNAVAILABLE"), (RuntimeError("private text"), "FAILED")],
)
def test_failures_are_safe_and_never_neutral(monkeypatch, error, status):
    def fail(_):
        raise error

    monkeypatch.setattr(module, "infer", fail)
    result = module.annotate("fictional", language(), eligible=True)
    assert result["status"] == status
    assert result["emotion"] == result["wellbeing"] == []
    assert "private" not in str(result)


def test_contradictory_and_weak_predictions_abstain(monkeypatch):
    value = scores()
    value["emotion"]["neutral"] = 0.81
    value["wellbeing"] = dict.fromkeys(value["wellbeing"], 0.2)
    monkeypatch.setattr(module, "infer", lambda _: value)
    result = module.annotate("fictional", language(), eligible=True)
    assert result["status"] == "ABSTAINED"
    assert not result["emotion"] and not result["wellbeing"]
    assert result["field_statuses"] == {"emotion": "ABSTAINED", "wellbeing": "ABSTAINED"}


@pytest.mark.parametrize("suggested", ["emotion", "wellbeing"])
def test_per_field_abstention_is_partial_without_losing_positive_labels(monkeypatch, suggested):
    value = scores()
    other = "wellbeing" if suggested == "emotion" else "emotion"
    value[other] = dict.fromkeys(value[other], 0.1)
    monkeypatch.setattr(module, "infer", lambda _: value)
    result = module.annotate("fictional", language(), eligible=True)
    assert result["status"] == "PARTIAL"
    assert result[suggested]
    assert result[other] == []
    assert result["field_statuses"] == {suggested: "SUGGESTED", other: "ABSTAINED"}


def test_nli_neutral_is_diagnostic_not_emotion_neutral(monkeypatch):
    value = scores()
    value["_nli_probabilities"] = {
        "emotion": {"sadness": {"neutral": 0.8, "entailment": 0.15, "contradiction": 0.05}}
    }
    monkeypatch.setattr(module, "infer", lambda _: value)
    result = module.annotate("fictional", language(), eligible=True)
    assert "neutral" not in result["emotion"]
    assert result["nli_probabilities"] == value["_nli_probabilities"]
    assert "_nli_probabilities" not in result["scores"]


def test_nli_mapping_checks_both_directions_and_permuted_indices():
    labels = {"entailment": 2, "neutral": 0, "contradiction": 1}
    config = SimpleNamespace(id2label={v: k for k, v in labels.items()}, label2id=labels)
    assert module.nli_mapping(config) == labels
    config.label2id = {"entailment": 1, "neutral": 0, "contradiction": 2}
    with pytest.raises(RuntimeError, match="Unsupported NLI labels"):
        module.nli_mapping(config)


@pytest.mark.parametrize("state", ["FAILED", "UNAVAILABLE", "SKIPPED_BLOCKED"])
def test_terminal_field_states_cannot_return_accepted_candidates(state):
    result = module.field_outcomes(
        {"status": state, "emotion": ["anger"], "wellbeing": ["academic-pressure"]}
    )
    assert not result["emotion"] and not result["wellbeing"]
    assert set(result["field_statuses"].values()) == {state}


def test_pipeline_only_passes_derived_text_and_preserves_gates(monkeypatch):
    seen = []
    monkeypatch.setattr(module, "infer", lambda text: seen.append(text) or scores())
    source = "My name is Jane Miller. I feel worried about exams."
    baseline = run_preprocessing_pipeline([PipelineInput("synthetic", source)])
    actual = run_preprocessing_pipeline(
        [PipelineInput("synthetic", source)], automatic_annotation=True
    )
    assert seen == [actual.records[0].normalized_text]
    assert "Jane Miller" not in seen[0]
    assert actual.release_ready == baseline.release_ready
    assert actual.blocking_reasons == baseline.blocking_reasons
    assert actual.records[0].anonymized_text == baseline.records[0].anonymized_text
    assert baseline.records[0].automatic_annotation is None


def test_blocked_pipeline_record_does_not_infer(monkeypatch):
    monkeypatch.setattr(module, "infer", lambda _: pytest.fail("Blocked"))
    result = run_preprocessing_pipeline([PipelineInput("synthetic", "")], automatic_annotation=True)
    assert result.records[0].automatic_annotation["status"] == "SKIPPED_BLOCKED"
    assert not result.release_ready
