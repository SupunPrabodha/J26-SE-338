# Provisional automatic annotation checkpoint

2026-12-02; parent `a692339e2387873d6fe988300de3c234aa640cdf`.
Scope: active demo annotation integration, centralized additive contracts,
provisioning, presentation, tests and documentation. No detector, Language ID,
normalization, tokenization, human vocabulary/storage or release-policy change.

## Configuration and limits

See [method, provenance and known failures](c2-automatic-annotation-v1.md).
Model `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli`, revision
`0a71e92a985b6e1ad1828cf67ce9c459639c1dca`; local safetensors weight SHA-256
`91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b`.
Method `c2-auto-nli-v1.1-status`: independent binary entailment scoring, .65 cutoff,
.10 single-label margin, unchanged hypotheses and provisional vocabulary v1.
English and unvalidated Sinhala transfer execute; Romanized/code-mixed/uncertain
inputs abstain. Quality/privacy-ineligible inputs skip without model inference.
Only normalized anonymized text enters inference. No human records are rewritten.

Pipeline's global default remains Regex with automatic annotation disabled.
Only existing development demo calls opt in. GLiNER retains its experimental
release blocker; human approval, agreement/adjudication, dataset validation and
controlled release remain pending. The automatic card is not an approved gold set.
Shared optional response additions require affected-member review; no migration.

## Exact selection verification

The isolated checkout is `.local/auto-checkpoint-20261202`: archived parent plus
only explicitly selected files, with its own Git index/HEAD. Excluded local study
edits and the locally reduced text-processing fixture list are absent. Dependencies
are linked from existing installations; workspace package links point to the
isolated checkout. No environment files, account credentials or saved database
were copied. Tests use disposable synthetic databases.

Newly executed on this selection:

- Python: 214 passed, one pre-existing expected failure, zero failures/errors.
  The expected failure is Hybrid overmasking of `mge nama neluni`; the original
  protected expectation and xfail reason were retained, not weakened.
- Frontend: 95 tests passed across automatic annotation, demo, validation and
  grouped submissions; full repository frontend lint and workspace typechecks pass.
- Scoped Ruff check/format pass; Schema/OpenAPI drift, TypeScript drift and
  contract compatibility tests pass. Repository candidate-file/frontend privacy
  checks and CI structure/pinned-action checks pass; no hosted CI run was executed.
- Dashboard production webpack build passes. Initial Turbopack build could not
  resolve dependencies linked outside the isolated root. Webpack reports 27
  external dependency files omitted from standalone tracing: this linked checkout
  output is not a deployable standalone package. No runtime configuration was
  changed to hide this. Existing Next.js security advisory remains unresolved.
- The exact selected Docker dashboard build subsequently passes with the normal
  Turbopack Dockerfile, producing a complete standalone image
  `j26-c2-auto-checkpoint-dashboard:20261202`. A network-disabled first attempt
  failed in npm ci (`Exit handler never called!`); a normal-network retry used
  the existing dependency cache and passed. No dependency version was changed.
  A disposable, network-isolated container returns demo HTTP 200 and both retired
  aliases redirect 307 to the shared expert page. The initial HTTP probe omitted
  Compose's PORT=3001; supplying that existing setting made the probe pass.
- Actual pinned-model inference from the isolated source reproduces all three
  saved API examples: identical input hashes, labels, field/overall states and
  binary scores (tolerance 1e-5). This is parity, not measured accuracy. First call
  14,022 ms; subsequent calls 40 and 49 ms. Local versions: torch 2.6.0+cpu,
  Transformers 4.57.3, tokenizers 0.22.1, safetensors 0.8.0. Unsupported languages
  abstain; blocked inputs skip; absent local model returns UNAVAILABLE, no fallback.
- A disposable Linux container with the exact selected source mounted read-only,
  existing pinned models and **network disabled** reproduces all three saved
  annotation results. Actual GLiNER plus email/phone/student-ID/name masking,
  normalized text, token offsets, language/quality/privacy outputs and release
  blockers match the annotation-disabled run. The custom-demo response validates
  against the selected contract. An empty record remains blocked with annotation
  SKIPPED_BLOCKED. Existing GLiNER tokenizer warnings remain; no model setting was
  adjusted. Containers have no database access and are removed after checking.

The first sandbox test attempts failed with Vite `spawn EPERM` and pytest
`WinError 5` temporary-directory access. Fresh permitted runs produced the results
above. Starlette's existing deprecation warning remains.

Docker initially returned the missing `dockerDesktopLinuxEngine` pipe; Desktop
was already starting and became available without a restart command. Live C2
services then reported healthy. No live service was rebuilt/recreated and no
database volume, model file, account, assignment, draft or final was changed.

Previously recorded, not newly executed: 2026-11-28 Docker builds/health and
authenticated API/browser checks, including desktop 1366px/mobile 390px, input/
Reset clearing, pending release, and blocked/missing-model states. See the dated
method report. These records do not establish annotation correctness or current
service availability. No broad model evaluation was repeated.

## Reproduction

Run from the selected checkout, using an existing provisioned environment:

```text
python scripts/run.py pytest tests/unit/test_c2_automatic_annotation.py tests/unit/test_c2_pipeline.py tests/unit/test_c2_privacy_gate.py tests/unit/test_c2_residual_privacy.py tests/unit/test_c2_text_processing.py tests/integration/test_c2_demo.py tests/integration/test_c2_annotation.py tests/integration/test_c2_submissions.py tests/contract -q --tb=short -p no:cacheprovider --basetemp=<fresh-disposable-path> --junitxml=<fresh-result-path>
node node_modules/vitest/vitest.mjs run tests/frontend/c2-automatic-annotation.test.tsx tests/frontend/c2-demo.test.tsx tests/frontend/c2-validation.test.tsx tests/frontend/c2-submissions.test.tsx
npm run lint
npm run typecheck
npm run build --workspace @j26/counsellor-dashboard -- --webpack
python scripts/run.py scripts.generate_contracts --check
npm run contracts:check
python scripts/check_repository.py
python scripts/check_ci.py
docker build --progress=plain --build-arg APP=counsellor-dashboard -f infrastructure/docker/frontend.Dockerfile -t j26-c2-auto-checkpoint-dashboard:20261202 .
```

Model provisioning and Docker commands are in the method report. The small
`scripts/c2_automatic_annotation_evaluate.py` contains the original 12 disposable
diagnostic controls; reruns must use a new output path. They are not independent
reference labels. Completed offline scoring studies, their candidates, generated
results and environments are deliberately excluded. No participant data is used.
