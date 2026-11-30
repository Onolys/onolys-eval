---
status: approved
summary: New eval-only evaluation `miti-parts` (segment.parts + llm.code_batches in part mode, frontier LLM codes numbered parts as {id, code}); engine PR extends the existing step, adds the combos row and fixes `split_on_reflection` for null-coded instances, eval PR registers the id, extends the line-output gate and bumps the engine pin.
date: 2026-11-29
---
# PRD: 05c `miti-parts` evaluation

Repo/branch: Onolys/onolys `feat/miti-parts` (engine, off main after SP05b) then Onolys/onolys-eval `feat/miti-parts-eval` (after the engine PR merges; needs SP05a) · Depends on: 05b (`segment.parts`, `Part`, combos table, `segment-parts.md` draft), 05a (slot metric, `turn_id` requirement), 02 (`reports/miti.yaml` `evaluations:`), 03 (evaluation type = run field), 01 (CHANGELOG rule) · Owns: onolys `engine/src/onolys_engine/{steps/llm_code.py, steps/llm_tips.py (empty rationale -> quote only), steps/replies.py, steps/segment.py (`split_on_reflection` null-code fix only), combos/combos.yaml (append row) + segment-parts.md, evaluations/miti-parts/*, evaluations/miti/pipeline.yaml + oneshot-split/pipeline.yaml (batch syntax only), id-form few-shot generation at load}`, CHANGELOG, pyproject minor + root `uv.lock` relock; eval `core/.../constants.py`, `core/.../metrics/lines.py` (gate), `backend/.../reports/miti.yaml` (one list entry), pin in `pyproject.toml` + eval `uv.lock` relock, tests. Does not own: splitter (05b), slot metric (05a), Jev (05d), product api/web.

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in [owner-actions.md](../owner-actions.md) are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.

## Blocked on
| Needs | From SP | What exactly (interface/file/merged state) | Can start before it? (which requirements can be built first) | Blocks at |
|---|---|---|---|---|
| `segment.parts`, `Part`, combos table, `Combo` row, public exports | 05b | Engine PR merged to onolys main (or its branch as base while open); `segment-parts.md` and the parts row are created here, not in 05b | Yes against the `Part` shape fixed in 05b R2: R2 `batch` mapping + parsing, R4 reply model + decoder, R3 render, R5 instance builder can be built and unit-tested with hand-built `Part`s | R6 (`miti-parts` pipeline loads through the combos row 05c appends) and engine PR merge |
| Engine version rule, CHANGELOG | 01 | Merged (already required by 05b) | Yes | R7 entry only |
| Slot metric, `turn_id` requirement | 05a | Merged to eval main (`metrics/slots.py`, 05a R6 handoff on `LINE_EVALUATIONS`); SP04 defines `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` up front | Yes: whole engine PR needs nothing from 05a | Eval PR (R8) |
| `reports/miti.yaml` `evaluations:`, run-level evaluation type | 02, 03 | Merged to eval main | Yes: whole engine PR | Eval PR (R8) |
| Engine PR merged (the pin target) | 05c engine PR itself | Merge sha on onolys main | n/a | Eval PR pin bump |
| Eval cleanup merged first | 06b | 06b merged to eval main (owner decision 2026-11-29; both edit `pyproject.toml`/`uv.lock` pin, `constants.py`, backend tests) | Yes: engine PR and the eval code can be written; open the eval PR only after 06b merged, then rebase on it | Eval PR merge (06b before 05c eval PR) |

## TL;DR
`miti-parts` = `miti` with the volley coder swapped for a part coder: the model sees a transcript whose clinician parts carry ids (`p12.3`) and returns `{id, code}` per part. No quotes to locate, so no drop rate; wrong ids retry then fail the whole session. After coding, everything is the existing MITI machinery (`split_on_reflection`, `rules.apply`, `score.count`, globals, tips, `report.build`). Eval gets one new evaluation id; line view and the per-slot metric work because every counted instance keeps `turn_id`.

## Problem
- No evaluation uses parts; 05b ships the splitter and a table with volley rows only. [verified: 05b PRD R4]
- `split_on_reflection` picks, per turn, the instance with the greatest offsets as the "final" one, null-coded instances included (`steps/segment.py` ~97-103). A part coder emits a null-coded instance for every uncoded part, so a trailing null part would shadow a coded reflection earlier in the same turn and suppress the volley split. Volley mode also creates null-coded instances (`llm_code.py` ~169, `coded = u.code is not None`), so the fix must be proven not to move `miti` goldens.
- `llm.code_batches` is quote/volley shaped: reply `volleys[].utterances[{quote,code,rationale}]`, batch = int|`all` volleys. [verified: `steps/llm_code.py` `code_batches`, `replies.py:make_code_response_model`]
- Eval hardcodes the id list and the line gate: `EVALUATION_IDS = (miti, oneshot-single, oneshot-split)`; `no_line_output` treats every engine `!= DEFAULT_EVALUATION` as no line output. [verified: `constants.py:4`, `metrics/lines.py:81-85`]

## Goals / Non-Goals
Goals: run `miti-parts` from the launch form; compare per human-coded turn (existing `line_*`) and per slot (05a) against `miti`; fail clearly when ids are wrong.
Non-goals: Jev (05d); run-level override of `batch` (YAML-only setting); quote fallback; reasons per part (see O1); any product change; migration of old runs.

## Requirements
**R1 Extend `llm.code_batches`, no new step.** Mode comes from the load-checked combo (`segment.parts` present => part mode), not from a new YAML key (single source: 05b R5). Shared: warm-first-batch + fan-out, prompt-cache prefixes, context turns, `send_cached`, `BAD_OUTPUT_RETRIES`, halving, `StepFailed`, `apply_codes`. Mode-specific: batch building, `_render_batch`, response model, decoder. `reads` gains `parts`.
**R2 `batch` setting is a mapping in both modes** (rule 16: bare `25` / `all` removed):
| Value | Meaning | Allowed in |
|---|---|---|
| `{volleys: N}` / `{volleys: all}` | N consecutive volleys per call (part mode: all their parts) | volley, part |
| `{parts: N}` | N consecutive parts per call (`{parts: 1}` = one call per part) | part |
Exactly one key, positive int (`all` only under `volleys`), else `ConfigError`. `miti` becomes `{volleys: 25}`, `oneshot-split` `{volleys: all}` (YAML only; request hashes unchanged). `miti-parts` default `{volleys: 25}`. Batches may cut a volley (`{parts: N}`), so `apply_codes` must extend, not overwrite, per-volley lists (`by_volley.update` today).
**R3 Prompt render (part mode).** Same `{context, turns}` JSON. Clinician turns holding batch parts render as `parts: [{id?, text}]` in conversation order; a part of that turn outside the batch has text but no `id` (read-only); other turns stay `{speaker, text}`. Context turns before the first batch turn as today (`context_turns: 6`). Prefix = `code.md` + the `segment-parts.md` add-on named by the pipeline's `with.addon` (05b R6) + few-shot examples in id form, generated at load from the existing `fewshot/code.json`: each quoted example is mapped to part ids by the same splitter, so there is no `code-parts.json` copy (rule 11, one source). The pipeline keeps `fewshot: fewshot/code.json`; part mode converts. 05c creates `combos/segment-parts.md` (add-on text, first version: no quotes, one entry per listed id, `code: null` when no code, ids without `id` are context).
**R4 Reply + validation.** `make_part_response_model(codes)` -> `{parts: [{id: str, code: <count id>|null}]}` (static schema, so the cached prefix is stable; ids are not enum-ed). Decoder: returned ids must equal the batch ids as a multiset; missing, unknown or duplicate => `LLMBadOutput` (existing path: halve the batch, retry each half once; single part: retry once; then `StepFailed`). The same-text rule of the volley decoder does not apply: ids are exact, nothing is "dropped", so `max_drop_rate` is rejected in part mode (`ConfigError`) and required in volley mode. A failed batch fails the run, hence the session/cell, after LiteLLM transport retries: owner rule. [verified: brainstorm PR group 5 "Failure"; `_Pass.batch`/`_once`]
**R5 Instances.** Each part -> `Instance(turn_id=part.turn_id, start/end/quote from Part, volley_id=part.volley_id, code, counted=code is not None, uncounted_reason=UNCODED if null, rationale="")`. Order = transcript order. Everything downstream is unchanged and shared: `split_on_reflection` (offsets-based, so the last coded part of a turn is the "final reflection"), `rules.apply` (per-volley once-per-code, CR beats SR, one persuasion slot), `score.count`, `aggregate.runs`, `llm.tips`, `report.build`. `coverage` stays informational. `llm.tips` input: the evidence quote for each counted instance is the instance's `quote` (= the part's own text); no rationale is required, so `steps/llm_tips.py` (around `:138`) must tolerate an empty rationale (owner-approved O1).
**R6 Pipeline** `evaluations/miti-parts/pipeline.yaml`: copy of `miti` (same checks, same globals/tips/report via `../miti/...` like `oneshot-split`) with `segment.parts` after `segment.volleys` and `llm.code_batches {prompt: ../miti/prompts/code.md, addon: segment-parts.md, fewshot: ../miti/fewshot/code.json (converted to id form at load), batch: {volleys: 25}, context_turns: 6}`. The pipeline names its add-on; the combos table only checks it. 05c APPENDS the `combos.yaml` row `parts + llm.code_batches | segment-parts.md` (05b ships no such row); a test asserts the triple loads and that dropping or changing `addon:` fails load. 05d later adds the model-kind column.
**R6b `split_on_reflection` ignores null-coded instances.** In `steps/segment.py` build `last` only from instances with `code is not None`, so a trailing null part (or null-coded volley utterance) cannot shadow an earlier coded reflection in the same turn. Unit test: reflection part, then a null part in the same turn, then a client reply -> the volley splits after the turn. Golden proof: `tests/test_golden.py` and `tests/test_equivalence.py` run unchanged; the builder also scans every recorded `miti` fixture for a turn whose last-offset instance has `code: null` after an earlier coded reflection followed by a client reply. If any exists the split would change: stop, record it, and handle as a deliberate `[Engine]` behaviour change with re-recorded goldens (rule 11) instead of hiding it.
**R7 Engine release.** Version = the next engine version at merge time (engine-v(N+1), pyproject `0.(N+1).0`; rebase if another engine PR lands first); CHANGELOG `[Engine]`: part mode in `llm.code_batches`, `batch` mapping, `miti-parts` evaluation; `[Protocol]`: part add-on wording (`segment-parts.md`) and id-form few-shot generation; `[Engine]` also: `split_on_reflection` ignores null-coded instances. Relock root `uv.lock` (engine member version). `miti` output/hashes unchanged (goldens pass untouched; R6b proof).
**R8 Eval PR (after engine merge).** `constants.py`: `EVALUATION_IDS += "miti-parts"`; new `LINE_EVALUATIONS = (DEFAULT_EVALUATION, "miti-parts")`; `no_line_output` tests `engine not in LINE_EVALUATIONS` (05a R6 handoff). `reports/miti.yaml` `evaluations:` += `miti-parts` (02's boot check requires every id claimed). Bump both pins (`onolys-engine`, `onolys-api`, same SHA, comment in `pyproject.toml`) + relock eval `uv.lock`. Backend `/options`, `eval_cells` Literal, `create_run` and web launch form read `EVALUATION_IDS`, so no further code. [verified: grep `EVALUATION_IDS` → `catalog.py:115`, `eval_cells.py:36`, `runs/create.py:56`; web has no id list outside tests]
**R9 Line view.** Unchanged: it is per turn; a turn's code set is the union over its parts' instances; popup lists each instance with its part text as the quote. The "no reasons" display is SP04's: it defines `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` up front, so 05c does NOT append to it; one rule: a quote-only line (the part text), no reason text. 05c only adds eval tests asserting that display for a `miti-parts` fixture. Tips and reasons shown to the user quote the part text itself.

## Architecture
```
miti-parts: prepare/checks -> segment.volleys -> segment.parts
  repeat n_runs: parallel[ llm.code_batches (part mode) | llm.rate_globals ]
     -> split_on_reflection -> globals.cap -> rules.apply -> score.count -> formulas
  -> aggregate.runs -> llm.tips -> report.build
part mode: Part[] -> batches ({volleys:N}|{parts:N}) -> render ids -> {parts:[{id,code}]}
           -> ids == batch ids ? Instance per part : halve/retry -> StepFailed
eval: EVALUATION_IDS + LINE_EVALUATIONS; parse_report unchanged (instances carry turn_id)
```
Product never loads it: api resolves only `MITI_EVALUATION="miti"` `[verified: api/src/onolys_api/pipeline/engine.py:60]`; `Engine.evaluations()` is used only in tests. The folder ships in the wheel but is unreachable from api routes.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Step | Extend `llm.code_batches` | New `llm.code_parts` | Rule 17/no duplication: batching, warm-up, cache, retry, halving identical |
| 2 | Mode source | Derived from segmentation via combo | `unit:` YAML key | One source of truth; a key could contradict the table |
| 3 | Batch | Mapping `{volleys:N}` / `{parts:N}`, bare forms removed | Keep int/`all` plus mapping | Rule 16; brainstorm wording |
| 4 | Ids vs drop rate | Exact id check; no `max_drop_rate` in part mode | Tolerate missing ids up to a rate | Owner: failed part fails session; nothing to locate |
| 5 | Reply | `{id, code}` only | + `rationale` | Locked brainstorm shape; cheaper (see O1) |
| 6 | Few-shot | Id-form examples generated at load from `code.json` | New `code-parts.json` copy; quote-form examples | One source (rule 11); quote-shaped examples contradict the id schema |
| 10 | Null-coded instances | `split_on_reflection` ignores them | Filter parts before merge | Shared step stays one implementation; a null part carries no code to shadow |
| 7 | Rules/merge | Reuse `split_on_reflection`/`rules.apply` as-is | Re-merge in eval | Rule 17; identical MITI maths as `miti` |
| 8 | Line gate | `LINE_EVALUATIONS` tuple | `!= oneshot-*` check | Explicit allow-list; 05d decides its own membership |
| 9 | `batch` override per run | None; edit YAML + version | Run field | Brainstorm calls it a pipeline setting; avoids a new run key and dedupe field |

## Risks / Open Questions
- [RESOLVED: no rationale needed - tips/reasons cite the part's own text as the quote (owner)] O1: the part text IS the quote the code refers to; `llm.tips` input passes the part text as the evidence quote (rationale stays empty). Reply stays `{id, code}`. `llm_tips.py:138` input is updated: quote = `Instance.quote` (= part text), no rationale field required.
- [RESOLVED: default - covered by unit tests only; edit the YAML + version bump when wanted] O2: `{parts: 1}` is never exercised by a shipped evaluation.
- [RESOLVED: default - accept] O3: part order vs `context_turns` when `{parts: 1}`: context counts turns, so a long turn's earlier parts are read-only text, not extra context.
- [RESOLVED: no-op] Persuade double-counting across parts: `rules.apply` already enforces one persuasion slot per volley.
- [RESOLVED: n/a] Product exposure: see Architecture.
- [DEFERRED] Recorded live goldens for `miti-parts` (tests use scripted `FixtureClient` replies).
- [DEFERRED] Engine tag `engine-v(N+1)` after merge (agent, per 01).

## Acceptance Criteria
Engine (`engine/tests/...`):
- `batch` parsing: `{volleys: 25}`, `{volleys: all}`, `{parts: 1}` ok in part mode; `{parts: 1}` and bare `25` rejected in volley mode; two keys, `0`, `{parts: all}` raise `ConfigError`; `max_drop_rate` rejected in part mode, required in volley mode.
- Render: part batch shows ids only on batch parts; a batch cutting a turn shows its other parts without ids; context turns precede.
- Decoder: exact ids -> one Instance per part with correct `turn_id/start/end/volley_id`, null code -> uncounted; missing, unknown and duplicate id each -> `LLMBadOutput`; scripted bad reply then good halves/retries; persistent bad id -> `StepFailed`; `{parts: 2}` splitting a volley merges both batches' instances under that volley (extend test).
- `split_on_reflection`: reflection part, null part in the same turn, client reply -> splits; `miti` golden/equivalence tests unchanged (R6b proof recorded in the PR).
- Pipeline test with `FixtureClient(replies=fn)`: `miti-parts` loads (row active), runs end to end, counts obey once-per-code / CR-beats-SR / one persuasion slot across parts of one volley; report validates against `report.schema.json` with empty rationales.
- `miti`, `oneshot-single`, `oneshot-split` golden and equivalence tests pass unchanged; CHANGELOG test passes with the newest entry engine-v(N+1) == pyproject `0.(N+1).0`.
Eval:
- Combos: `parts + llm.code_batches + segment-parts.md` loads (pipeline `addon:` matches the row, add-on resolved); id-form few-shot generated from `code.json`, no `code-parts.json` file exists.
- `EVALUATION_IDS` contains `miti-parts`; `EVALUATIONS_WITHOUT_REASONS` not modified by this PR (test only: a `miti-parts` lane shows the quote-only line, no reason text); `no_line_output` false for `miti-parts`, true for `oneshot-*`; slot and line metrics return numbers for a `miti-parts` fixture combo; boot report-claim check passes; pins and eval `uv.lock` point at one SHA containing the engine PR.
- Launch form lists `miti-parts`; after deploy the agent starts a run on one staged session through the eval API and confirms it completes (no owner click-through).
