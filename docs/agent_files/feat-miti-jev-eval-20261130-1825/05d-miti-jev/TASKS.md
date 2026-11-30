---
status: draft
summary: 17 tasks - LiteLLM bump, model kind, decide seam, protocol levels, combos kind column, report classifier block + rule 5, code.jev, jev.rate_globals, pipeline + e2e, engine release, tag; then eval constants/prices/secret, kind check, picker UI, pin + rule copy, reason-less tests, staging run.
date: 2026-11-29
---
# Tasks: 05d `miti-jev` evaluation
Source of truth: [PRD.md](PRD.md). Two repos, in order: onolys engine first (Tasks 1-11, branch `feat/miti-jev`, off main after 05c), then eval (Tasks 12-17, branch `feat/miti-jev-eval`, after the engine PR merges and 05a, 05c eval, 06b, 04 are on eval main; eval merge order 06b -> 05c eval -> 05d eval). Owner decision kept: the report `classifier` block stays in the shared schema (null in product) with the rule 5 one-line exception (PRD R8b). The pipeline names no add-on (`none`); the combos table is only the load-time check. CI already runs tests on push and PR in both repos (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat (rule 16); agents do every step. Tests are written first in each task. Tasks 1-8 build against `FixtureClient` and hand-made `Part`s, with no TypeSafe key.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Engine: LiteLLM constraint loosened, relock | 05b, 05c merged | done |
| 2 | Engine: model `kind`, `max_concurrency`, `typesafe` entry | 1 | done |
| 3 | Engine: `decide` seam, `LiteLLMClient.decide`, `FixtureClient.decide` | 2 | done |
| 4 | Engine: protocol `levels` as single source | none | done |
| 5 | Engine: combos `model_kind` column, `check_kind`, load rules | 2 | done |
| 6 | Engine: report `classifier` block, schema, fixtures, rule 5 line | none | done |
| 7 | Engine: `code.jev` step | 3, 5, 6 | done |
| 8 | Engine: `jev.rate_globals` step | 3, 4, 6 | done |
| 9 | Engine: combos row, `miti-jev` pipeline, end-to-end test, regression guard | 7, 8 | done |
| 10 | Engine: version bump, CHANGELOG, relock, staging smoke | 9, 01 merged | done |
| 11 | After merge: tag the engine version | 10 | done |
| 12 | Eval: constants, report list entry, models.yaml copy, prices, secret map | 11, 05c eval merged | done |
| 13 | Eval: run-path kind check and `/options` kind | 12 | done |
| 14 | Eval: `NewRun` kind filter and mixed-kind block | 13 | done |
| 15 | Eval: pin bump, relock, rule 5 copy | 11, 06b and 05c eval merged | done |
| 16 | Eval: `miti-jev` fixture tests (line, slot, no-reasons views) | 12, 15, 05a, 04 merged | done |
| 17 | Eval: staging run after OA3 and deploy | 14, 16 merged and deployed, OA3 | todo |

## Task 1 — Engine: LiteLLM constraint loosened, relock
Repo: onolys engine. What it is / what it means: R1, Decision 11. The engine needs `litellm.adecisions`, which eval already has at 1.111.0; the product shares the same lock.
What changes at a high level: engine constraint becomes `litellm>=1.111.0`; relock root `uv.lock`. The Jev id used later is the newest in the bundled cost map (today `jev-1.14.0`), never `jev-latest` or `jev-preview`.
Done when: `uv lock --check` clean; the engine LLM tests pass on the new lock; `litellm.adecisions` is importable in a smoke test; the product staging smoke/e2e is run at Task 10 against this lock.

## Task 2 — Engine: model `kind`, `max_concurrency`, `typesafe` entry
Repo: onolys engine. What it is / what it means: R2, Decisions 6, 7. Models carry a kind so chat stages never meet Jev; concurrency is one per-model gate.
What changes at a high level: `Model.kind` (`chat|classifier`) required, loader error otherwise; optional `max_concurrency`; `route_for_combo` applies it and omits `reasoning_effort` for a classifier; `_llm_override` rejects a classifier. Add the `typesafe` entry (`jev-1.14.0`, efforts `[none]`, concurrency 25, no caching, no temperature) to `infra/models.yaml`. Eval Task 12 updates its copy and Eval Task 13 exposes `kind` in `/options`.
Done when: tests prove missing/invalid `kind` is rejected, `typesafe` loads, the classifier route has `max_concurrency` 25 and omits `reasoning_effort`, and `LLM_PROVIDER=typesafe` is rejected. Existing chat routes preserve their behavior.

## Task 3 — Engine: `decide` seam, `LiteLLMClient.decide`, `FixtureClient.decide`
Repo: onolys engine. What it is / what it means: R3, R9, Decision 1, O1 (resolved). A thin classifier call beside `send`, over LiteLLM's own `adecisions`; no HTTP client.
What changes at a high level: `DecisionRequest`/`DecisionResult` types and `LLMClient.decide`. `LiteLLMClient.decide` calls module-level `litellm.adecisions` with the route key, timeout and `num_retries` like `_kwargs`, under the route semaphore and run deadline, records usage and cost (cost `None` if unknown). A missing question, label outside the asked set, or empty probabilities raises `LLMBadOutput` (retried once, then `StepFailed`). `FixtureClient.decide` answers from scripted `replies`.
Done when: stub-transport tests prove a good reply maps to answers and usage, each bad-reply kind raises `LLMBadOutput`, the semaphore caps in-flight calls at `max_concurrency`, and one metrics record is written per decision; `FixtureClient.decide` tests pass; no `send` test changes.

The stub transport confirmed that LiteLLM 1.111.1 ignores the native retry setting for decisions. The engine handles transient decision retries with the route budget, provider backoff, and run deadline. Invalid answers receive one engine retry. See the [independent review](https://github.com/Onolys/onolys/blob/aa46fc243e3f94e41ad623eaea0f3891818e920c/docs/agent_files/post-revamp-followups-20261128-2057/05d-miti-jev/review-2026-11-30-1435.md) for provider verification.

## Task 4 — Engine: protocol `levels` as single source
Repo: onolys engine. What it is / what it means: R6, Decision 4. The 1-5 anchor text becomes data so `jev.rate_globals` can send it without a second copy.
What changes at a high level: `protocol.yaml` gains one global `levels` block for the 4 globals, text lifted from today's Anchors sentences. The Anchors sentence in the 4 definition files is rendered from `levels` at load, byte-identical if possible; otherwise strip the duplicate prose, render once, and re-record `miti` goldens in the same PR.
Done when: a test shows each rendered Anchors text equals the `levels` values; `miti` request hashes are unchanged, or goldens are re-recorded and the PR notes the hash move; `[Protocol]` changelog line drafted for Task 10.

Draft for Task 10: `[Protocol] Store global rating anchors in protocol levels and render them into the definitions.`

## Task 5 — Engine: combos `model_kind` column, `check_kind`, load rules
Repo: onolys engine. What it is / what it means: R7, Decision 8. The engine-side twin of `kind` in models.yaml, used for the run-path check and pipeline validation.
What changes at a high level: `combos.yaml` gains `model_kind`; existing rows become `chat`; `Combo.check_kind(kind)` is exact match, unknown/`None` fails. New load rule: a `classifier` pipeline may hold `jev.*` but no `llm.*`; a `chat` pipeline may not hold `jev.*`. The new row is appended in Task 9.
Done when: tests prove `check_kind` match, mismatch and `None` handling, and `ConfigError` for `llm.*` in a classifier pipeline and `jev.*` in a chat pipeline; `miti`, `miti-parts`, `oneshot-*` still load.

## Task 6 — Engine: report `classifier` block, schema, fixtures, rule 5 line
Repo: onolys engine. What it is / what it means: R8, R8b, O3, O4 (resolved by owner). Probabilities need a report field because eval stores only the report.
What changes at a high level: `Report.classifier` (parts with id, turn id, offsets, label, probabilities; globals with label and probabilities) or null, built from the representative run; regenerate `report.schema.json`, `web/src/api/report.d.ts`, and the report fixture list (`"classifier": null`). Add the one-line "Allowed exception: eval-only optional fields in the shared report contract (e.g. `classifier`), which must be null in the product." under rule 5 of `docs/rules/coding-rules.md`.
Done when: report validates with and without the block; other evaluations emit null; `check:api` is clean; golden/equivalence tests pass except the documented fixture regen; grep "eval-only optional" finds the rule line.

## Task 7 — Engine: `code.jev` step
Repo: onolys engine. What it is / what it means: R4, Decisions 3, 6, 10. One Jev choice per part, parallel, fail loudly.
What changes at a high level: new `steps/jev.py` with `code.jev` (`context_before: 4`, `context_after: 2`). Per part one `decide`: input is the span turns with the part wrapped `[[...]]`, one `choice` question, labels = 10 count ids plus `none`, descriptions from item definitions (no examples), `none` text and question wording in `evaluations/miti-jev/prompts/code.md` via `read_prompt` (hashed). Highest probability wins (ties: protocol order); `none` is uncoded. Instances come from 05c's part-instance builder, imported (extract to a shared function if still private); `rationale=""`. Probabilities go to the step's `classifier` output. One failed part raises `StepFailed` and cancels siblings.
Done when: `FixtureClient` tests prove one request per part with exactly 11 labels, no examples, context 4/2 across both speakers, `[[ ]]` wrap, max-probability and tie rule, `none` uncounted, bad label retried once then `StepFailed` cancelling siblings.

## Task 8 — Engine: `jev.rate_globals` step
Repo: onolys engine. What it is / what it means: R5, Decision 3. One request rates the 4 globals; named `jev.*` so 05b's one-coder rule is not tripped.
What changes at a high level: in `steps/jev.py`, one `decide` with the whole selected-span transcript (change goal prepended) and 4 `choice` questions named by global id, labels `1..5` described from `levels`, instructions = the definition. Highest probability wins; `GlobalScore` with `source="model"`, empty reason and evidence; `poor_practice` all false; probabilities to `classifier`.
Done when: tests prove one request, 4 questions, labels `1..5`, scores stored, no reason/evidence, no poor-practice cap, and a bad reply raises `StepFailed`.

## Task 9 — Engine: combos row, `miti-jev` pipeline, end-to-end test, regression guard
Repo: onolys engine. What it is / what it means: R7, R8, R9, acceptance criteria. The pipeline names its steps; the row only validates it.
What changes at a high level: append `parts + code.jev | none | classifier` to `combos.yaml`. New `evaluations/miti-jev/pipeline.yaml`: `checks.duration_max {minutes: 20, severity: error}`, `prepare.*`, `segment.volleys`, `segment.parts`, `code.jev`, `jev.rate_globals`, `segment.split_on_reflection`, `rules.apply`, `score.count`, `score.formulas`, `aggregate.runs` (`n_runs: 1`), `report.build` with layout `../miti/report.yaml`, no `llm.tips`, no `globals.cap`, no add-on. Fix what the checks expose; no other feature.
Done when: `miti-jev` loads; an end-to-end `FixtureClient` run validates against the schema with `tips == []`, empty reasons, `classifier.parts` covering every part including `none`, probabilities summing about 1, usage records = parts + 1; a session over 20 minutes fails the check; `miti`, `miti-parts`, `oneshot-*` golden/equivalence tests pass; grep for planning ids (`SP05`) in src, YAML and error text is empty; `steps/jev.py` is the only new step file.

## Task 10 — Engine: version bump, CHANGELOG, relock, staging smoke
Repo: onolys engine. What it is / what it means: R13, R1. Engine and protocol change bumps the version in the same PR.
What changes at a high level: rebase on main; take the next engine version N+1 (rebase again if another engine PR lands first); pyproject `0.(N+1).0`. CHANGELOG `[Engine]`: LiteLLM constraint, `decide` seam, `kind`/`max_concurrency`, `code.jev`, `jev.rate_globals`, `miti-jev`, report `classifier`; `[Protocol]`: global `levels` source. Relock root `uv.lock`. Run the product staging smoke/e2e on the relocked lock.
Done when: 01's CHANGELOG parser test passes with the newest entry equal to the pyproject minor; `engine_version() == N+1`; `uv lock --check` clean; product staging smoke/e2e passes; CI green on the engine PR.

The engine PR CI, main CI and live staging smoke passed. See [the engine release record](https://github.com/Onolys/onolys/blob/aa46fc243e3f94e41ad623eaea0f3891818e920c/docs/agent_files/post-revamp-followups-20261128-2057/05d-miti-jev/code-2026-11-30-0657.md) for the release lock and workflow evidence.

## Task 11 — After merge: tag the engine version
Repo: onolys engine. What it is / what it means: navigation tag; eval pins by sha.
What changes at a high level: after merge with green CI, tag the merge commit `engine-v(N+1)`, push, and record the merge sha for the eval pin.
Done when: `git ls-remote --tags origin engine-v<N+1>` shows the merge sha; main CI on that sha is green.

The remote lightweight tag `engine-v7` points to `b40cf8a8c6346a18a61fc32bc4de85500475bb58`, the merge commit for [PR #101](https://github.com/Onolys/onolys/pull/101). Use this SHA for both eval pins in Task 15. [Main CI](https://github.com/Onolys/onolys/actions/runs/46441790937) passed on that commit.

## Task 12 — Eval: constants, report list entry, models.yaml copy, prices, secret map
Repo: eval. What it is / what it means: R12, R9. Registers the id and the Jev model and prices the calls.
What changes at a high level: `EVALUATION_IDS` and `LINE_EVALUATIONS` gain `miti-jev` (rebased on 05c eval PR); `reports/miti.yaml evaluations:` gains `miti-jev`; `config/models.yaml` updated to match the engine copy; `backend/prices.yaml` gains `typesafe/jev-1.14.0` (0.042/M input, 0 output, dated source); `variables.tf` `llm_secrets` gains `TYPESAFE_API_KEY = "typesafe-api-key"`. Agent creates the secret shell via Terraform plan/apply.
Done when: tests prove `miti-jev` in both constants, `no_line_output` false for it, boot report-claim check passes, `/options` lists it and the `typesafe` model, a `typesafe` usage record is priced from `prices.yaml`; `terraform plan` shows only the new secret shell and map entry.

Verified locally with `onolys-engine` and `onolys-api` both installed from the `engine-v7` SHA in a disposable environment. Task 15 follows in a separate commit to update the checked-in package pins and lockfile.

The offline Terraform comparison showed the TypeSafe shell, worker secret-access grant, and worker environment reference. OA3 is complete and the existing shell has an enabled version. Terraform will adopt the shell and check the live plan during rollout after PR checks.

## Task 13 — Eval: run-path kind check and `/options` kind
Repo: eval. What it is / what it means: R11, Decision 8. Chat and classifier evaluations never share a model.
What changes at a high level: small accessor `Engine.load(name).combo`; `create_run` (and rerun from saved combos) calls `combo.check_kind(model.kind)` for every engine x selected model, 422 `model_kind_mismatch` naming the pair; `/options` returns `kind` per model and `model_kind` per engine; `catalog.py`, `runs/create.py`, `scheduler/routes.py` as needed.
Done when: tests prove `miti-jev` + chat model gives 422, `miti` + `typesafe` gives 422, `miti-jev` + `typesafe` is accepted, a mixed-kind selection is rejected, a rerun applies the same check, and `/options` shows both kinds.

## Task 14 — Eval: `NewRun` kind filter and mixed-kind block
Repo: eval. What it is / what it means: R11 UI half. The 422 is only the backstop; the form prevents the mistake.
What changes at a high level: `NewRun.tsx` and `matrix.ts` disable models of the wrong kind for the selected engines and disable Start with the message "A chat evaluation and a classifier evaluation cannot use the same model; start them as separate runs" when the selection mixes kinds. Follow `docs/rules/design-rules.md`.
Done when: component/matrix tests prove wrong-kind models are disabled, a mixed selection disables Start with the message, and a single-kind selection enables Start; web typecheck and lint pass.

## Task 15 — Eval: pin bump, relock, rule 5 copy
Repo: eval. What it is / what it means: R12, R8b, R13. Eval uses the engine only through the pin.
What changes at a high level: bump `onolys-engine` and `onolys-api` `rev` to the Task 11 merge sha (same sha for both), relock eval `uv.lock`; rebase on 06b and the 05c eval PR first. Add the same rule 5 exception line to `docs/rules/coding-rules.md` in eval (docs-only commit).
Done when: `uv lock --check` clean; a smoke test finds `miti-jev` in `Engine.evaluations()`; both pins and the lock show one sha; grep "eval-only optional" finds the line in the eval copy; `parse_report` accepts a report with a `classifier` block unchanged.

Verified Eval main contains #10 (`b891892`) and #11 (`fa21b89`), both ancestors of the task branch. The remote `engine-v7` tag, both declared and locked pins, and both installed distributions resolve to `b40cf8a8c6346a18a61fc32bc4de85500475bb58`. `uv lock --check` and the offline frozen workspace sync passed.

The installed engine reports version 7, lists and loads `miti-jev` with classifier model kind, and its rule 5 exception matches the Eval copy exactly. The existing Eval `parse_report` returned the same successful score projection for a synthetic Jev report before and after adding classifier probabilities. The focused common-report and summary-projection tests passed (43 tests).

## Task 16 — Eval: `miti-jev` fixture tests (line, slot, no-reasons views)
Repo: eval. What it is / what it means: R8 table, acceptance criteria. Proves 05a and 04 views work on a reason-less Jev run; no new view code.
What changes at a high level: add a `miti-jev` fixture report (instances carry `turn_id`, empty rationales and reasons, `tips: []`, `classifier` block) and tests only. `EVALUATIONS_WITHOUT_REASONS` is not redefined here.
Done when: tests prove `line_*` and `slot_*` metrics return numbers, `no_line_output` is false, lanes and the Global view show codes and scores with no reason UI and no tips (against 04's constant), and cost uses `prices.yaml`; the constant is unmodified by the diff; CI green on the eval PR.

The Firestore emulator fixture runs the pinned engine through the scheduler and
`CellWorker` with scripted classifier decisions. It verifies saved probabilities,
line and slot scores, and the estimate from `prices.yaml`. The fixture exposed
empty global reasons being sent as withheld to the Line view. The reasoning
endpoint now applies `EVALUATIONS_WITHOUT_REASONS` and preserves verified quotes.
The Line view renders those quotes without a withheld label.

Local verification passed with 10 emulator tests, 2 backend pricing and API
reference tests, 21 core tests, and 50 web tests. Web typecheck, ESLint and Ruff
passed. Eval PR CI is pending.

## Task 17 — Eval: staging run after OA3 and deploy
Repo: eval. What it is / what it means: PRD acceptance; agent, no owner click-through. Needs the TypeSafe key (OA3) and the deploy.
What changes at a high level: after the key exists (owner says "typesafe key added"), apply and deploy, then start one `miti-jev` run on a staged session through the eval API and watch it to completion; if 429s appear, lower `max_concurrency` in models.yaml per O2. Record the outcome in the PR thread. No code unless tuning.
Done when: the run reaches done, usage shows `typesafe/jev-1.14.0`, and the report holds `classifier` probabilities; a failure is reported with run id and error rather than hidden.

The user waived the hosted evaluation and its hosted authentication steps. Task 17 remains pending for infrastructure adoption, deployment, and read-only deployment metadata verification. Read-only preflight confirmed enabled TypeSafe secret version 1. The simulated adoption plan showed the existing TypeSafe shell, its provider label, the worker-only secret access grant and environment reference, and zero deletions.

## Owner-only steps (not tasks)
- OA3: create the TypeSafe account and API key; paste it as secret `typesafe-api-key` in the eval project after the agent creates the secret shell (Task 12) and gives the project id. Blocks Task 17 and the eval deploy check only; Tasks 1-16 run on `FixtureClient`.
- No other owner-actions.md row applies (OA4 prod approval is for prod deploys of other sub-projects; the old click-through is Task 17, done by the agent).
