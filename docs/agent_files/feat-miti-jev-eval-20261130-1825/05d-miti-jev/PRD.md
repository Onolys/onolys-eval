---
status: approved
summary: New eval-only evaluation `miti-jev`: `segment.parts` + `code.jev` (one TypeSafe Jev `choice` per part, 11 labels) + `jev.rate_globals` (one request, 4 five-level questions), called through LiteLLM's existing `decisions` API; adds `kind: chat | classifier` to models.yaml and the model-kind column + `check_kind` to the combos table, a `decide` seam on the LLM client, report `classifier` probabilities block, LiteLLM bump, and the eval wiring.
date: 2026-11-29
---
# PRD: 05d `miti-jev` evaluation

Repo/branch: Onolys/onolys `feat/miti-jev` (engine; off main after SP05c) then Onolys/onolys-eval `feat/miti-jev-eval` (after the engine PR merges) · Depends on: 05c (part mode, `Instance`-per-part builder, `LINE_EVALUATIONS`, report `evaluations:` list, engine pin bump), 05b (`segment.parts`, `combos.yaml` + load check), 05a (slot metric), 04 (Global/line views), 01 (version rule) · Owns: onolys `engine/pyproject.toml` + root `uv.lock` (litellm, engine member version), `engine/src/onolys_engine/{llm/{types,litellm_client,fixture_client,models,routes}.py, steps/jev.py (new, one file: `code.jev` + `jev.rate_globals`), combos/combos.yaml (add row + model-kind column), loader.py (kind rule + `Combo.check_kind`), report/model.py + schemas (classifier block), protocols/miti-4.2.1/{protocol.yaml (levels), definitions/*.md (Anchors sentence rendered from levels)}, evaluations/miti-jev/*}`, `web/src/api/report.d.ts` (generated) and the report schema, `docs/rules/coding-rules.md` (rule 5 exception line) + eval copy, `infra/models.yaml`, CHANGELOG, pyproject minor; eval `config/models.yaml`, `backend/prices.yaml`, `core/.../constants.py`, `backend/.../{catalog.py, runs/create.py, scheduler/routes.py, reports/miti.yaml (list entry)}`, `web/src/NewRun.tsx` + `matrix.ts` (kind filter + mixed-kind block), `infra/isolated-environment/variables.tf` (secret map), pin + eval `uv.lock`, tests (reason-less views). Does not define `EVALUATIONS_WITHOUT_REASONS` (SP04 does). Does not own: splitter (05b), part-mode llm coder (05c), product api/web.

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in [owner-actions.md](https://github.com/Onolys/onolys/blob/aa46fc243e3f94e41ad623eaea0f3891818e920c/docs/agent_files/post-revamp-followups-20261128-2057/owner-actions.md) are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.

## Blocked on
| Needs | From SP | What exactly (interface/file/merged state) | Can start before it? (which requirements can be built first) | Blocks at |
|---|---|---|---|---|
| Part mode, `Instance`-per-part builder, `LINE_EVALUATIONS`, `evaluations:` entry, pin bump pattern | 05c | Engine PR merged (builder importable from `steps/llm_code.py` or shared function; if still private, 05d extracts it) | Yes: R1 LiteLLM bump, R2 `kind` + `max_concurrency` in models.yaml, R3 `decide` seam + `FixtureClient.decide`, R6 protocol `levels`, R9 prices are independent | R4 `code.jev` (instance builder), R7 combos flip + pipeline, R12 eval wiring |
| `segment.parts`, `combos.yaml` + load check | 05b | Merged | Yes for R1-R3, R6; `code.jev` needs `Part` | R4, R7 |
| Slot metric / Global + line views files, `EVALUATIONS_WITHOUT_REASONS` | 05a, 04 | Merged to eval main (`GlobalView`, `LaneTable`, `LineFilters`, the constant) | Yes: all engine work | Eval PR (tests of reason-less views) |
| 05c eval PR (`LINE_EVALUATIONS`, `evaluations:` list, pin pattern), itself after 06b | 05c, 06b | 05c eval PR merged to eval main; it waits for 06b, so the order is 06b -> 05c eval PR -> 05d eval PR | Yes: the whole engine PR | Eval PR (R11/R12) |
| TypeSafe API key as `typesafe-api-key` | OA3 (owner) | Secret value in eval project Secret Manager | Yes: everything with `FixtureClient`; agent adds the `llm_secrets` map entry and secret shell first | Staging run/deploy check (last step) |

## TL;DR
LiteLLM already ships a TypeSafe/Jev route (`litellm.adecisions`, provider `typesafe`, choice answers with per-label probabilities), so no HTTP client is written (rule 17). We add one thin `decide` method beside `send`, two steps that build `choice` questions from `protocol.yaml`, a `kind` column so chat steps never meet Jev, and a `classifier` block in the report that keeps every probability. Everything after coding (merge per volley, rules, counts, formulas, report) is shared with `miti`/`miti-parts`. No reasons, no tips.

## Problem
| Gap | Evidence |
|---|---|
| No classifier path: client only does chat `send` with a JSON schema | `[verified: llm/types.py LLMClient.send; litellm_client.py _once -> litellm.acompletion]` |
| Models carry no kind; a Jev model would be selectable for chat stages | `[verified: llm/models.py Model has no kind; catalog.py /options lists all models]` |
| Global level text is prose inside `definitions/*.md`, not data | `[verified: definitions/cct.md "Anchors (manual pp. 5-6): 1 ... 5 ..."; protocol.yaml scale only min/max/default]` |
| Eval persists only the report, so probabilities need a report field | `[verified: cell_worker.py stores result.output + run_info; artifacts dropped]` |
| Combos table has no model-kind column yet | 05b R4 (kind handling was left to this PRD, added with its first use) |

## LiteLLM: what exists vs unverified
| Item | Status |
|---|---|
| `litellm.adecisions(model, input, questions, api_key, api_base, timeout, num_retries?)` + sync `decisions` | `[verified: litellm 1.111.0 site-packages litellm/decisions/main.py]` |
| TypeSafe provider: key env `TYPESAFE_API_KEY`, base `https://api.typesafe.ai`, input limits 65536 request / 32768 per question tokens | `[verified: llms/typesafe/decisions/transformation.py]` |
| Request: `input` str, `questions=[{type:"choice", name, instructions, choices:[{value, description}]}]` (2-255 choices) | `[verified: types/decisions.py OpenAIChoiceQuestion]` |
| Reply: `answers[i]` `{choice, probabilities:[{value, probability}], confidence}`; `usage.input_tokens/output_tokens`; cost from cost map | `[verified: types/decisions.py OpenAIChoiceAnswer/OpenAIDecisionUsage; cost_calculator.py:675]` |
| Cost map ids `typesafe/jev-1.13.0`, `jev-1.14.0` (newest, $0.042/1M in, 0 out), `jev-latest`, `jev-preview` | `[verified: model_prices_and_context_window_backup.json]` |
| Latest LiteLLM on PyPI | 1.111.1 `[verified: pypi.org/pypi/litellm/json 2026-11-29]`; eval locks 1.111.0, onolys 1.110.2 |
| Router `adecisions` with a deployment alias, `num_retries` honoured by `adecisions` | UNVERIFIED (no key, nothing run); see O1 |
| Real probabilities, latency, rate limits, accuracy on MI text | UNVERIFIED; first run is the test |

## Goals / Non-Goals
Goals: brainstorm 5d as locked; fail loudly on a bad part; keep probabilities. Non-goals: cascade, spike, reasons/tips, examples in labels, long-context headers, Jev in product, `score`-type questions (choice is locked), per-run override of context sizes, migration of old runs.

## Requirements
**R1 LiteLLM + Jev pin.** Loosen the engine constraint to `litellm>=1.111.0` (eval already locks 1.111.0 and has `adecisions`; no forced latest) and relock root `uv.lock`; run engine LLM tests. AC: product staging smoke/e2e passes after the relock (the product api imports the same engine and lock). Jev id = newest in the bundled cost map at build time (today `jev-1.14.0`; check docs.typesafe.ai/models; if newer than the map, bump LiteLLM again). Never `jev-latest`/`jev-preview` (moving target breaks the version rule).
**R2 `kind` in models.yaml.** `Model.kind: "chat" | "classifier"`, required, loader error otherwise; both yaml copies updated (they are byte-identical today `[verified: diff]`). New entry: `typesafe` / label `TypeSafe Jev` / provider `typesafe` / `api_key_env: TYPESAFE_API_KEY` / `kind: classifier` / `caching_mode: none` / `supports_temperature: false` / `context_tokens: 65536` / `max_output_tokens: 1024` (unused) / `max_concurrency: 25` / tier `jev-1.14.0: {efforts: [none], default_effort: none}`. `max_concurrency` is a new optional per-model field (any kind); `route_for_combo` applies it when set, and for `classifier` does not add `reasoning_effort`. `_llm_override` (LLM_PROVIDER/MODEL) rejects a classifier. `/options` returns `kind` per model.
**R3 Seam.** `LLMClient.decide(req: DecisionRequest, metrics) -> DecisionResult`. `DecisionRequest{model(route alias), input:str, questions:[{name, instructions, choices:[(value, description)]}], unit, deadline}`; `DecisionResult{answers:{name:{choice, probabilities:{label:p}}}, usage, latency_ms, model, attempts}`. `LiteLLMClient.decide` calls `litellm.adecisions` (via the shared Router when injected), passes `timeout` and `num_retries=route.max_retries` exactly like `_kwargs`, runs under the same per-route semaphore (`max_concurrency`) and run deadline, records `Usage` in `MetricsCollector`. Unlike `send` there is no output-schema retry: a reply missing the question, a label outside the asked set, or empty probabilities raises `LLMBadOutput` (retried once, then `StepFailed`). `FixtureClient.decide` answers from `replies(req)` (scripted tests, no recorded goldens). Usage: `input_tokens/output_tokens` from `usage`, cost from `litellm.completion_cost` else `None` (eval `prices.yaml` then prices it, R9).
**R4 `code.jev` step** (in `steps/jev.py`; `@step("code.jev", reads={"parts","turns","request"}, writes={"instances","classifier"})`, `with: {context_before: 4, context_after: 2}`). One `decide` per part, all started together (the route semaphore, 25, is the only parallelism gate; no second `parallel` key). Request per part: `input` = the selected-span turns from `context_before` turns before to `context_after` after the part's turn, both speakers counted, one line each `Clinician|Client: text`, the part wrapped `[[...]]` inside its turn; one `choice` question `code`; labels = the 10 count ids + `none`; descriptions = each item's `definition` text (examples NOT sent), `none` = fixed text in `evaluations/miti-jev/prompts/code.md` along with the question wording (template read through `read_prompt` so it is hashed into `run_info.prompt_hashes`). Winner = highest probability (ties: first in protocol order); `none` -> uncoded. One failed part (after LiteLLM retries and R3's one bad-output retry) raises `StepFailed`; sibling tasks are cancelled (TaskGroup): the whole session/cell fails, owner rule. Each part -> `Instance` via 05c's part-instance builder (imported, not copied; `rationale=""`).
**R5 `jev.rate_globals` step** (in `steps/jev.py`; writes `scores`, `poor_practice`, `classifier`). One `decide` with the whole selected-span transcript (`Speaker: text`, change goal prepended) and 4 `choice` questions named by global id; labels `"1".."5"`, descriptions from the single `levels` source (R6); instructions = the item's definition. Winner = highest-probability level. `GlobalScore(score=level, source="model", raw_score=level, reason="", evidence=[])`; `poor_practice[id]=False` (so `globals.cap` is omitted from the pipeline; no evidence quotes, so no `insufficient_evidence` warnings). Pipeline adds `checks.duration_max {minutes: 20, severity: error}` (stated bound; longer fails clearly instead of a TypeSafe 400).
**R6 Protocol `levels` (single source).** `protocol.yaml` gains ONE global `levels` block for the 4 globals (`levels: {<global id>: {1: ..., 5: ...}}`, text lifted from today's Anchors sentences). The Anchors sentence in the 4 definition files is no longer hand-written there: it is rendered from `levels` at definition load (same wording and layout, so the prompt bytes and request hashes of `miti` stay identical), or, if byte-identical rendering is not possible, the duplicate prose is stripped and rendered once, and the `miti` goldens are re-recorded in the same PR because the prompt hash moves (rule 11). No second copy, hence no sync test. `[Protocol]` changelog line.
**R7 Combos + load rules.** The pipeline names its segment, coder and (here no) add-on; `combos.yaml` is only the mandatory check. `combos.yaml` gains the `model_kind` column (`chat|classifier`; it is the engine-side twin of `kind` in models.yaml) and `Combo.check_kind(kind)` (exact match; unknown/`None` fails). Existing rows (`volley + llm.code_batches`, `volley + llm.oneshot`, `parts + llm.code_batches`) get `chat`; this PR appends `parts + code.jev | none | classifier` (the `miti-jev` pipeline names no `addon:`, i.e. `none`; the `miti-parts` pipeline keeps naming `segment-parts.md`, unchanged). New load rule: a pipeline whose row is `classifier` may contain `jev.*` but no `llm.*` step; a `chat` row may not contain `jev.*`. `steps/jev.py` holds both `code.jev` and `jev.rate_globals` (one file, rule 2). `evaluations/miti-jev/pipeline.yaml` = checks, `prepare.*`, `segment.volleys`, `segment.parts`, `code.jev`, `jev.rate_globals`, `segment.split_on_reflection`, `rules.apply`, `score.count`, `score.formulas`, `aggregate.runs`, `report.build` (layout `../miti/report.yaml`, no `llm.tips`; `report.build` already yields `tips: []` when none `[verified: steps/report.py:236]`, usage of the tips split is empty).
**R8 Report `classifier` block + missing text.** Owner-approved (2026-11-29): the eval-only `classifier` block stays in the shared product report schema, null in the product. Coding rule 5 gets a one-line allowed exception (R8b). `Report.classifier: {parts:[{id, turn_id, start, end, label, probabilities:{label:p}}], globals:{gid:{label, probabilities}}} | null`, built from the representative run (`miti-jev` uses `n_runs: 1`; eval repeats are separate cells). null for other evaluations. Regenerate `report.schema.json`, `web/src/api/report.d.ts` (`check:api`), and the SP01 fixture list (they gain `"classifier": null`). Missing text decisions:
| Consumer | With `rationale=""`, `reason=""`, `tips=[]` |
|---|---|
| `rules.apply`, `score.count`, `formulas`, `aggregate.runs` | never read text `[verified: steps/score.py]`; unchanged |
| `report.build`/`explain` | skip empty reason (`if reason:`); `tone.lint` skipped; no warnings `[verified: scoring/compare.py:83, report.py:104,122]` |
| Report schema | `rationale: str`, `reason: str|None` already allow empty; `tips: list` allows `[]`; no optionality change except new `classifier` |
| Eval `parse_report` | `rationales` "" and empty `tips`/reasons parse fine; no change in core |
| Eval views | SP04 already defines `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` and the no-reason display. 05d adds only tests: a `miti-jev` fixture shows codes and scores in lanes and the Global view with no reason UI and no tips |
**R8b Coding rule 5 exception.** Edit `docs/rules/coding-rules.md` rule 5 in onolys and the hand copy in `onolys-eval/docs/rules/coding-rules.md` (docs-only eval commit, with the eval PR): add one line under rule 5: "Allowed exception: eval-only optional fields in the shared report contract (e.g. `classifier`), which must be null in the product." No other rule text changes.
**R9 Cost/usage.** Each decision is one metrics record (`unit="jev-part"` / `"jev-globals"`), so `run_info.usage.calls` = parts + 1 and tokens/cost flow to the cell `usage` unchanged. Add `typesafe/jev-1.14.0` to eval `backend/prices.yaml` (input 0.042/M, output 0, source = LiteLLM cost map, dated). Cost estimate ~ session tokens x ~2k label text x parts, i.e. cents per session `[estimate]`.
**R10 Concurrency.** Per call chain: route `max_concurrency` 25 (R2) inside one cell; across cells the existing `EVAL_MAX_PER_PROVIDER` (default 2, provider = `typesafe`, own bucket `[verified: scheduler/plan.py provider_of]`) -> at most ~50 calls in flight. No new knob; TypeSafe rate limits unknown (O2).
**R11 Run-path kind check (`check_kind` wiring).** Eval `create_run` resolves each selected engine's combo (`Engine.load(name).combo`, small accessor) and calls `combo.check_kind(model.kind)` for every engine x selected model; any mismatch -> 422 `model_kind_mismatch` naming the pair (mixed chat+classifier launches are rejected, not silently dropped; compare across runs via SP03). `/options` adds per-engine `model_kind`. UI: `NewRun` filters/disables models of the wrong kind for the selected engines and DISABLES Start with a clear message when the selection mixes kinds (chat and classifier evaluations that would share one model), e.g. "A chat evaluation and a classifier evaluation cannot use the same model; start them as separate runs"; the 422 is only the backstop. Reruns use saved combos, same check.
**R12 Eval wiring (after engine merge).** `EVALUATION_IDS += "miti-jev"`, `LINE_EVALUATIONS += "miti-jev"` (rebased on the 05c eval PR), `reports/miti.yaml evaluations:` += `miti-jev`, pins bumped (eval `uv.lock` relocked), `TYPESAFE_API_KEY = "typesafe-api-key"` added to the `llm_secrets` map `[verified: infra/isolated-environment/variables.tf:57-61]`. Line/slot metrics already work (instances carry `turn_id`).
**R13 Release.** Engine version = the next engine version at merge time (engine-v(N+1), pyproject `0.(N+1).0`; rebase if another engine PR lands first). `[Engine]`: LiteLLM constraint loosened, `decide` seam, `kind`/`max_concurrency`, `code.jev`, `jev.rate_globals`, `miti-jev`, report `classifier`; `[Protocol]`: global `levels` source (definitions render Anchors from it). Relock root `uv.lock`. `miti`, `miti-parts`, `oneshot-*` request hashes unchanged.

## Architecture
```
miti-jev: prepare/checks(<=20min) -> segment.volleys -> segment.parts
  code.jev: per part -> decide(choice: 10 codes + none, ctx 4 before/2 after) x ~N parallel (route semaphore 25)
  jev.rate_globals: 1 decide(whole transcript, 4 choice questions 1-5)
  -> split_on_reflection -> rules.apply -> score.count -> formulas -> aggregate -> report.build(classifier block)
LLMClient: send (chat)   decide (classifier) -> litellm.adecisions -> TypeSafe
eval: models.kind + engine combo -> check_kind (422) ; EVALUATIONS_WITHOUT_REASONS gates reason UI
```

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Client | LiteLLM `adecisions`, thin `decide` seam | Own HTTP client; abuse `acompletion` | Rule 17; library has it, with probabilities and cost |
| 2 | Question style | `choice` (locked) | `score` type for globals | Owner locked; "highest-probability level wins" is a choice rule |
| 3 | Globals step name | `jev.rate_globals` | `code.jev_globals` | 05b R5 counts `code.*` steps as coders; two would fail load |
| 4 | Level text | One global `levels` source in protocol.yaml; Anchors sentence rendered from it | Hand-kept copy + sync test; parse prose; copy in eval | Rule 11 one source; hashes kept identical or goldens re-recorded |
| 5 | Probability storage | Report `classifier` block | Separate blob via eval; `Instance` field | Eval stores only the report; `none` parts have no instance; one doc, delete/compare unchanged |
| 6 | Parallelism | Route `max_concurrency` from models.yaml | `parallel` step key | One gate; step key would be a second, lower-bounded cap |
| 7 | Efforts | `[none]` | Make efforts optional | No loader/picker change; combo key `typesafe/jev-1.14.0/none` |
| 8 | Mixed kinds in one run | Reject 422 | Skip invalid pairs | No silent holes; SP03 compares across runs |
| 9 | No reasons UX | SP04's `EVALUATIONS_WITHOUT_REASONS` (not redefined here); tests only | Infer from empty text | Distinguishes by design from tone-withheld |
| 10 | Failure | Any part fails -> cell fails; re-run whole run | Partial/none-fill | Owner rule |
| 11 | LiteLLM constraint | `litellm>=1.111.0` | Force latest 1.111.1 | Eval already locks 1.111.0 with `adecisions`; forcing latest adds churn; staging smoke proves the relock |
| 12 | Jev steps file | One `steps/jev.py` | Two files | Rule 2 |

## Manual steps
See [owner-actions.md](https://github.com/Onolys/onolys/blob/aa46fc243e3f94e41ad623eaea0f3891818e920c/docs/agent_files/post-revamp-followups-20261128-2057/owner-actions.md): OA3 (TypeSafe account + key as `typesafe-api-key`). Agent creates the secret shell, wires the map, runs Terraform plan/apply, deploys, and runs the staging check itself.

## Risks / Open Questions
- [RESOLVED: default - call module-level `litellm.adecisions` directly with `api_key` from the route env and `num_retries`; use the shared Router only if a stub-transport test proves aliasing works] O1: Router/`num_retries` behaviour of `adecisions` is unverified.
- [RESOLVED: default - 25 per cell, 2 cells; lower `max_concurrency` in models.yaml after the first staging run if 429s appear (LiteLLM retries absorb them)] O2: TypeSafe rate limits and real latency.
- [RESOLVED (owner, 2026-11-29): keep the `classifier` block in the product report schema, null in the product; rule 5 exception added (R8b)] O3: regen schema + `report.d.ts` + fixtures (`"classifier": null`) and `check:api`.
- [RESOLVED: default - `miti-jev` pins `n_runs: 1`; larger values ignored for the block] O4: representative-run only when `n_runs>1`.
- [RESOLVED: default - ship, read numbers, then edit wording with a changelog bump] O5: Jev prompt wording (question text, `none` description) is a first draft; accuracy is unknown.
- [RESOLVED: SP05c builder] Part to `Instance` mapping reused; if 05c left it private, 05d extracts it to a shared function.
- [DEFERRED] Showing probabilities; Jev tips; cascades; `jev-latest`.

## Acceptance Criteria
Engine:
- `load_models` rejects missing/invalid `kind`; `typesafe` loads; `route_for_combo` gives the classifier route `max_concurrency 25` and no `reasoning_effort`; `LLM_PROVIDER=typesafe` rejected.
- `FixtureClient` scripted tests: `code.jev` makes one request per part with exactly 11 labels, no examples in descriptions, context 4 before/2 after across both speakers, part wrapped `[[ ]]`; picks max probability (tie rule); `none` -> uncounted; a missing/unknown label retries once then `StepFailed` and cancels siblings; failure fails the run.
- `jev.rate_globals`: one request, 4 questions, labels `1..5`, scores stored, no reason/evidence, no cap; the 4 definitions' Anchors sentences are rendered from `levels` (test: rendered text equals the `levels` values; `miti` request hashes unchanged, or goldens re-recorded in the same PR if the hash moved).
- `miti-jev` runs end to end: report validates, `tips == []`, reasons empty, `classifier.parts` has an entry for every part incl. `none`, probabilities sum ~1; usage records = parts + 1; >20 min session fails the check.
- Combos: `parts + code.jev` loads; `llm.*` step in a classifier pipeline, or `jev.*` in a chat pipeline, raises `ConfigError`; `check_kind` mismatches raise; `steps/jev.py` is the only new step file.
- `docs/rules/coding-rules.md` rule 5 in onolys and the eval copy both carry the eval-only-optional-field exception line (grep "eval-only optional").
- `litellm>=1.111.0` relocked; product staging smoke/e2e passes after the relock.
- `miti`, `oneshot-*`, `miti-parts` golden/equivalence tests pass except the documented `"classifier": null` fixture regen and the R6 hash note; `web/src/api/report.d.ts` regenerated, `check:api` clean; CHANGELOG test passes at the new engine-v(N+1).
Eval:
- Create run with `miti-jev` + chat model -> 422 `model_kind_mismatch`; `miti` + `typesafe` -> 422; `miti-jev` + `typesafe` accepted; `/options` shows kind; picker disables wrong-kind models and Start is disabled with the clear mixed-kind message (not only a 422).
- `miti-jev` fixture report: line and slot metrics return numbers, `no_line_output` false, lanes/Global view show codes and scores with no reason UI (tests against SP04's constant); cost estimate uses `prices.yaml`.
- After OA3 (key exists), the agent starts one `miti-jev` session run on staging through the eval API: it completes and usage shows `typesafe/jev-1.14.0` (no owner click-through).
