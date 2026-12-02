# C2 provisional automatic annotation v1

2026-11-28; parent a692339. Human annotation persistence and pilot snapshots are unchanged.

## Current checkpoint status (2026-12-02)

The active method is **`c2-auto-nli-v1.1-status`**, retaining the model, hypotheses,
binary scoring and cutoffs below. Per-field states are SUGGESTED or ABSTAINED;
terminal states are SKIPPED_BLOCKED, UNAVAILABLE and FAILED with empty label
arrays. Overall COMPLETED means both fields suggest labels, PARTIAL means one
field does, and ABSTAINED means neither does. Processing completion does not
establish label correctness. The earlier execution counts below describe v1,
before this status clarification; they are not a new v1.1 evaluation.

Known incorrect suggestions remain active, explicitly provisional:

| Saved synthetic diagnostic | Actual retained suggestions | Limitation |
|---|---|---|
| `My name is [PERSON].` | PARTIAL; emotion sadness, anger, worry-or-fear; wellbeing abstains | Unsupported emotion labels on an introduction; not fixed |
| `I feel worried about my exams today.` | COMPLETED; sadness, worry-or-fear, anger; academic-pressure | Extra emotion labels are not justified by the proposed reference |
| Introduction followed by worry and inability to sleep (saved API case 3) | COMPLETED; sadness, worry-or-fear, anger; academic-pressure, concentration-or-motivation, coping-or-support, social-connection | Sleep missed and unsupported extra indicators retained |
| `development-sinhala-1` (saved development study) | worry-or-fear, sadness, **joy**, anger; social-connection | The no-emotion proposed reference does not justify these labels; Sinhala transfer is unreliable |
| Supplied Romanized / code-mixed controls | ABSTAINED; empty labels | Support not established; abstention is not correct positive detection |

The completed 44-case synthetic development study recorded emotion TP/FP/FN
10/37/10 (precision .213, recall .500, F1 .299) and wellbeing 8/14/9 (.364/.471/.410)
for the retained selection. References were AI-authored development proposals,
not independent human gold or expert-approved vocabulary. Sixteen reserved cases
were not inferred. The rejected scoring candidates and their runners remain
offline and outside this checkpoint. No fresh comparison, tuning or training was
performed for the commit. Original evidence remains locally under
`artifacts/c2-evidence/automatic-annotation-scoring-v2/` (`development.json`,
`frozen.json`, `api-after.json`, `api-parity.json`); generated evidence is ignored.

The checkpoint preserves binary selected labels; it does not promote a rejected
full-softmax, dominance or alternate-hypothesis candidate. NLI neutral is separate
from the emotion label neutral. Diagnostic probabilities remain expandable, not
accepted labels. See [checkpoint verification](c2-automatic-annotation-checkpoint.md).

## Method selection and predeclared policy

Local zero-shot NLI using `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli`,
revision `0a71e92a985b6e1ad1828cf67ce9c459639c1dca`, MIT, safetensors.
Publisher card: https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli
The six-layer model is selected for CPU/memory practicality and documented NLI /
zero-shot use, not demonstrated superiority for these labels. GLiNER is not used
as an emotion classifier. No training or hosted inference occurs.

The publisher describes multilingual pretraining and MNLI/XNLI fine-tuning;
Sinhala has no task-specific result on that card. English suggestions are
provisional; Sinhala suggestions are explicitly unvalidated transfer. Romanized,
code-mixed, unknown and uncertain evidence abstain without inference. No
translation/transliteration is used. Language ID is reused unchanged, not a
guarantee of supported semantic understanding. Detailed code-mixing is NOT_INFERRED.

Frozen before control inference: existing vocabulary v1; fixed English hypotheses
in `automatic_annotation.py`; independent entailment-vs-contradiction softmax per
hypothesis; score >= .65 and single-label margin >= .10. Negative and positive
labels selected together abstain for that dimension. Multiple positive labels
are retained as suggestions. Both dimensions selected -> COMPLETED; otherwise
ABSTAINED, retaining any supported dimension. These are engineering cutoffs, not
calibrated confidence, measured accuracy or expert-approved taxonomy. No threshold
tuning on control results is authorized by this increment.

Only the immutable derived normalized anonymized string enters the model, after
tokenization, quality and supported privacy eligibility. Its UTF-8 SHA-256 is
returned. Quality REVIEW/REJECT or privacy failure/review skips annotation.
GLiNER's experimental *release* blocker does not prevent a synthetic suggestion;
it remains intact. No signal is not proof of anonymity. Annotation never changes
release readiness, human labels, agreement or final dataset validation.

Inputs over 400 model tokens abstain; no silent truncation. Missing files/packages,
unsafe model artifacts and inference errors never become neutral/no-indicator.
Only pinned local artifacts load; provenance records file hashes; runtime has no
automatic downloads. No model fixture text is logged or persisted by annotation.

## Startup

Prerequisite: the existing GLiNER overlay must already be provisioned as described
in [the GLiNER deployment report](c2-gliner-demo-v4.md). On a fresh local setup,
build the base `orchestrator` image before running
`scripts/c2_prepare_gliner_environment.py`; that existing tool installs the pinned
CPU torch wheel and `infrastructure/docker/c2-gliner-requirements.txt`. It refuses
to overwrite an existing environment. Inspect before using its `--resume` option.
The annotation model preparation below downloads only pinned public model files,
never application text. No weights or isolated environments are committed.

```powershell
.venv\Scripts\python.exe scripts/c2_prepare_annotation_model.py
docker compose -f docker-compose.yml -f docker-compose.c2-gliner.yml build orchestrator
docker compose -f docker-compose.yml -f docker-compose.c2-gliner.yml build preprocessing counsellor-dashboard
docker compose -f docker-compose.yml -f docker-compose.c2-gliner.yml up -d --no-deps --wait preprocessing orchestrator counsellor-dashboard
```

Model files remain ignored in `.local/c2-annotation-model`, mounted read-only at
`/models/annotation`. Existing GLiNER environment supplies torch/Transformers;
no dependency/model changes to GLiNER. Never rewrite old annotation snapshots.
The optional shared record field preserves old payloads; all generated contracts
must be reviewed by affected members. No migration is needed.

Demo: http://localhost:3001/c2-demo ; optional expert workflow:
http://localhost:3001/c2-demo/annotation . Old annotator aliases redirect to this
shared page; account/session still determine identity. Validation checks are
policy/integrity diagnostics; dataset preparation/release remain pending.

## Actual execution and limitations (2026-11-28)

Publisher LFS artifact verified: 427,997,022 bytes, SHA-256
`91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b`.
The first transfer ended early at 393,869,487 bytes; actual safetensors loading
rejected it. The retained partial was continued only with a validated HTTP 206
and exact Content-Range; full publisher size/hash now pass. No TLS override.
The preparation tool now refuses incomplete/mismatched artifacts. Runtime pins
that weight hash separately from the downloaded manifest. An initial isolated
Windows invocation lacked pydantic-settings; the adapter no longer imports C1
settings to perform local offline inference, while routes retain development/auth
guards and the loader checks ENVIRONMENT. These failed attempts remain in local
evidence; they are not successful model inference.

Real local inference: 12 fixed diagnostic controls in
`scripts/c2_automatic_annotation_evaluate.py`, run without changing hypotheses or
thresholds after observations. Outcomes: **3 COMPLETED, 8 ABSTAINED, 1
SKIPPED_BLOCKED**. The controls include English/Sinhala negation, ambiguity,
ordinary text, multiple indicators, Romanized/code-mixed, unsupported/insufficient
content and a privacy hold. Diagnostic intentions are AI-authored synthetic
proposals, not independently reviewed gold. Accuracy is NOT_MEASURED.

Observed failures, preserved rather than tuned away:

- English worry also selects sadness and anger. Multiple-indicator text misses
  the sleep indicator while selecting academic pressure, social connection and
  support. Ordinary English abstains rather than establishing a verified negative.
- English negation abstains. Sinhala negation still emits misleading emotion
  suggestions while abstaining on the overall result. A Sinhala worry example
  adds unsupported support/anger suggestions. Sinhala semantic support is not
  demonstrated by merely returning scores.
- Romanized and code-mixed abstain by the declared support policy. Unsupported
  or weak Language ID evidence also abstains. No detailed mixing pattern is made up.
- Scores use entailment-versus-contradiction normalization, omitting NLI neutral;
  this can overstate suggestive evidence. It is a model-scoring convention, not
  calibrated confidence or an appropriate clinical decision rule.

First local load+inference 12,955 ms, subsequent supported calls 38–57 ms; total
13,251 ms for the 12 controls on one pass. No controlled memory/load benchmark.
Linux live dependencies: torch 2.6.0+cpu, Transformers 4.57.3, tokenizers 0.22.1,
safetensors 0.8.0; supplied by the unchanged experimental environment.

Real authenticated dashboard proxy: six synthetic requests (English, Sinhala,
Romanized, mixed, empty/blocked, and introduced name/email), all HTTP 200 with
actual annotation states. Each annotation hash matches normalized_text. Empty
is SKIPPED_BLOCKED; Romanized/mixed ABSTAINED; supported inputs execute the model.
Name/email masking remains actual, not substituted. All six retain release_ready
false and the experimental blocker. Warm requests 0.28–0.88 s. An isolated Docker
child with a missing model returns UNAVAILABLE and empty labels, with no fallback.

Actual Edge browser PASS: authentic sign-in, real GLiNER and automatic output,
edit/Reset clearing, unsupported/blocked API outcomes, pending dataset preparation,
and desktop 1366px/mobile 390px at scale 1 without page overflow. Both screenshots
were visually inspected. The existing validation table scrolls within its region
on mobile. No human annotation saves/finals were created or altered. The final
browser report is `.local/c2-demo-browser-3be6ec57-3c54-433f-9d09-e1ad162d106a/report.json`.
The screenshot's Validation stage remains pending for dataset validation; existing
Automated checks continue separately and do not complete dataset preparation.

## Checks and reproduction

```powershell
.local/c2-gliner-cpu-env/Scripts/python.exe -u scripts/run.py scripts.c2_automatic_annotation_evaluate --output artifacts/c2-evidence/automatic-annotation-v1/new-replay.json
.venv/Scripts/python.exe scripts/run.py pytest tests/unit/test_c2_automatic_annotation.py tests/unit/test_c2_pipeline.py tests/unit/test_c2_privacy_gate.py tests/unit/test_c2_residual_privacy.py tests/integration/test_c2_demo.py tests/integration/test_c2_annotation.py tests/integration/test_c2_submissions.py tests/contract -q --tb=short -p no:cacheprovider --basetemp=.local/c2-auto-final --junitxml=.local/c2-auto-final.xml --maxfail=2
npx vitest run tests/frontend/c2-automatic-annotation.test.tsx tests/frontend/c2-demo.test.tsx tests/frontend/c2-validation.test.tsx tests/frontend/c2-submissions.test.tsx
npm run typecheck
npm run lint
.venv/Scripts/python.exe scripts/run.py scripts.generate_contracts --check
npm run contracts:check
git diff --check
```

Actual results: **145 affected Python tests passed** (zero failures/errors/skips),
**87 frontend tests passed**, lint/typecheck, generated Schema/OpenAPI/TypeScript
drift/compatibility, scoped Ruff/format, Docker builds/health and whitespace checks
passed. First sandbox attempts hit WinError 5 / Vite spawn EPERM; permitted
disposable reruns passed. An old frontend stage-name assertion was updated for
Dataset preparation while preserving its Pending/no-release-success checks.
No full unrelated suites, training or broad evaluations were run. Existing
Starlette deprecation, GLiNER tokenizer warnings and Next.js security advisory
remain unresolved; no dependency upgrade or weakened check is claimed.

Local ignored evidence: `artifacts/c2-evidence/automatic-annotation-v1/`
contains failed configuration attempts, `development-verified-artifact.json`
and `api.json`. Earlier detector reports and saved human records are unchanged.
This is an operational experimental suggestion backend, **not validated dataset
annotation**. Expert vocabulary/guideline review, independent reference annotation,
agreement, adjudication, final dataset validation and controlled release remain
pending. Do not train C3 on these suggestions as verified gold.
