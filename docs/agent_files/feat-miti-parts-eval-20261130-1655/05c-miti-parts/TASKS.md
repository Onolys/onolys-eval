---
status: draft
summary: 15 tasks - batch mapping, part mode + drop-rate rule, render + id-form few-shot, id reply/decoder, instances + apply_codes extend, tips empty rationale, split_on_reflection null fix, combos row + pipeline, e2e + regression guard, engine release, tag; then eval constants/gate, pin bump, eval tests, staging run.
date: 2026-11-29
---
# Tasks: 05c `miti-parts` evaluation
Source of truth: [PRD.md](PRD.md). Two repos, in order: onolys engine first (Tasks 1-11, branch `feat/miti-parts`, off main after 05b), then eval (Tasks 12-15, branch `feat/miti-parts-eval`, after the engine PR merges and 05a, 06b are on eval main). The combos table is a load-time check only; the pipeline YAML names its add-on via the coder's `with.addon`. CI already runs tests on push and PR in both repos (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat (rule 16); agents do every step. Owner actions: none apply (owner-actions.md has no 05c row; the old click-through is Task 15, done by the agent; OA3/OA4 belong to other sub-projects). Tests are written first in each task. Tasks 1-7 build against hand-made `Part`s, before the pipeline exists.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Engine: `batch` mapping parser, hard-cut bare forms | 05b merged | done |
| 2 | Engine: part mode from the combo, `max_drop_rate` rule | 1 | done |
| 3 | Engine: part-mode render and id-form few-shot at load | 2 | done |
| 4 | Engine: id reply model and exact-id decoder | 2 | done |
| 5 | Engine: part instances, `apply_codes` extends | 3, 4 | done |
| 6 | Engine: `llm.tips` accepts empty rationale | none | done |
| 7 | Engine: `split_on_reflection` ignores null-coded instances | none | done |
| 8 | Engine: combos row, `segment-parts.md`, `miti-parts` pipeline | 5, 6, 7 | done |
| 9 | Engine: end-to-end pipeline test and regression guard | 8 | done |
| 10 | Engine: version bump, CHANGELOG, relock | 9, 01 merged | done |
| 11 | After merge: tag the engine version | 10 | done |
| 12 | Eval: `EVALUATION_IDS`, `LINE_EVALUATIONS`, line gate, report claim | 11 | done |
| 13 | Eval: pin bump to the engine merge sha, relock | 11, 06b merged | done |
| 14 | Eval: `miti-parts` fixture tests (line, slot, no-reasons display) | 12, 13, 05a merged | done |
| 15 | Eval: staged-session run after deploy | 14 merged and deployed | skipped (owner direction) |

## Task 1 — Engine: `batch` mapping parser, hard-cut bare forms
Repo: onolys engine. What it is / what it means: R2, Decision 3. `batch` becomes a one-key mapping in both modes; bare `25` and `all` are removed (rule 16).
What changes at a high level: `llm.code_batches` parses `{volleys: N|all}` and `{parts: N}`; exactly one key, positive int, `all` only under `volleys`; anything else is a `ConfigError`. `{parts: N}` is accepted only in part mode (checked in Task 2). The `miti` and `oneshot-split` YAML change to `{volleys: 25}` and `{volleys: all}` in Task 8, YAML only.
Done when: tests in the llm_code test file cover ok `{volleys: 25}`, `{volleys: all}`, and `ConfigError` for bare `25`, two keys, `0`, and `{parts: all}`; request hashes in existing tests do not move.

## Task 2 — Engine: part mode from the combo, `max_drop_rate` rule
Repo: onolys engine. What it is / what it means: R1, R4, Decisions 1, 2, 4. One step, two modes; mode comes from the load-checked combo (`segment.parts` present), never a new YAML key.
What changes at a high level: the step reads `Pipeline.combo` to pick volley or part mode; `reads` gains `parts`. Part mode rejects `max_drop_rate` and `{parts: N}` is rejected in volley mode; volley mode still requires `max_drop_rate`. Batch building by volleys or by parts (a `{parts: N}` batch may cut a volley). Warm-first-batch, fan-out, cache prefixes, context turns, retries stay shared.
Done when: tests prove `{parts: 1}` ok in part mode, rejected in volley mode; `max_drop_rate` rejected in part mode and required in volley mode; batches of `{volleys: 2}` and `{parts: 2}` over hand-built `Part`s have the expected ids.

## Task 3 — Engine: part-mode render and id-form few-shot at load
Repo: onolys engine. What it is / what it means: R3, Decision 6. The model sees clinician parts with ids; example turns are shown in the same id form, from the one existing `code.json`.
What changes at a high level: `_render_batch` in part mode emits `parts: [{id?, text}]` for clinician turns holding batch parts, with no `id` for parts outside the batch; other turns stay `{speaker, text}`; context turns precede. At load, each quoted few-shot example is mapped to part ids with the same splitter, in memory. No `code-parts.json` is created. The prefix is the code prompt plus the pipeline's named add-on plus the converted examples.
Done when: tests prove ids appear only on batch parts, a batch cutting a turn shows its other parts without ids, context turns come first, the converted few-shot ids match the splitter output, and no `code-parts.json` file exists.

## Task 4 — Engine: id reply model and exact-id decoder
Repo: onolys engine. What it is / what it means: R4, Decisions 4, 5. Reply is `{parts: [{id, code}]}` and nothing else; a wrong id is a failure, not a drop.
What changes at a high level: `make_part_response_model(codes)` in `replies.py` (static schema, ids not enum-ed, code is a count id or null). The decoder requires returned ids to equal the batch ids as a multiset; missing, unknown or duplicate raises `LLMBadOutput`, which takes the existing path: halve, retry each half once, single part retried once, then `StepFailed`.
Done when: tests prove exact ids decode; missing, unknown and duplicate each raise `LLMBadOutput`; a scripted bad reply then a good one halves and retries; a persistent bad id ends in `StepFailed`; the model schema is identical across batches.

## Task 5 — Engine: part instances, `apply_codes` extends
Repo: onolys engine. What it is / what it means: R5, R2. Each part becomes one `Instance`; downstream steps stay shared.
What changes at a high level: part to `Instance` with the part's turn id, offsets, text as quote, volley id, `counted` true only for a non-null code, `UNCODED` reason for null, empty rationale, transcript order. `apply_codes` extends per-volley lists instead of overwriting, so a `{parts: N}` batch that cuts a volley merges both halves.
Done when: tests prove correct `turn_id/start/end/volley_id` per part, null code becomes uncounted, and `{parts: 2}` over a volley spanning two batches yields one merged instance list; existing volley-mode tests pass unchanged.

## Task 6 — Engine: `llm.tips` accepts empty rationale
Repo: onolys engine. What it is / what it means: R5, O1 (resolved). Part mode has no rationale; the evidence is the part's own text.
What changes at a high level: in `llm_tips.py` the evidence input uses the instance quote, and a rationale is optional (empty allowed). Volley-mode input is unchanged when a rationale exists.
Done when: a tips test with empty-rationale instances builds the input without error and shows quote-only evidence; the existing tips test passes unchanged.

## Task 7 — Engine: `split_on_reflection` ignores null-coded instances
Repo: onolys engine. What it is / what it means: R6b, Decision 10. A trailing null part must not shadow an earlier coded reflection in the same turn.
What changes at a high level: in `steps/segment.py` build `last` only from instances with `code is not None`. Then scan every recorded `miti` fixture for a turn whose last-offset instance is null after an earlier coded reflection followed by a client reply. If any exists, stop and record it (PRD R6b), and treat it as a deliberate `[Engine]` change with re-recorded goldens; do not hide it.
Done when: a unit test (reflection part, null part, client reply) splits the volley after the turn; `tests/test_golden.py` and `tests/test_equivalence.py` pass with no fixture diff; the fixture scan result is recorded in the PR description.

## Task 8 — Engine: combos row, `segment-parts.md`, `miti-parts` pipeline
Repo: onolys engine. What it is / what it means: R6, Decisions 2, 7. The evaluation is a copy of `miti` with parts coding; the table only validates it.
What changes at a high level: append row `parts + llm.code_batches | segment-parts.md` to `combos.yaml` (05b ships none); create `combos/segment-parts.md` (no quotes, one entry per listed id, `code: null` when none, ids absent are context). New `evaluations/miti-parts/pipeline.yaml`: checks, globals, tips, report via `../miti/...`; `segment.parts` after `segment.volleys`; coder with `prompt`, `addon: segment-parts.md`, `fewshot: ../miti/fewshot/code.json`, `batch: {volleys: 25}`, `context_turns: 6`. Update `miti` and `oneshot-split` `batch` to the mapping form.
Done when: tests prove `miti-parts` loads and exposes the add-on; dropping or changing `addon:` fails load naming the pair; the wheel contains `segment-parts.md`; `miti`, `oneshot-single`, `oneshot-split` still load.

## Task 9 — Engine: end-to-end pipeline test and regression guard
Repo: onolys engine. What it is / what it means: Acceptance criteria. Proves shared MITI maths holds across parts and nothing else moved.
What changes at a high level: no new feature; fix what the checks expose.
Done when: a `FixtureClient(replies=fn)` run of `miti-parts` finishes, counts obey once-per-code, CR beats SR and one persuasion slot across parts of one volley, and the report validates against `report.schema.json` with empty rationales; `tests/test_golden.py` and `tests/test_equivalence.py` pass with no fixture diff; grep for planning ids (`SP05`) in engine src, YAML and error text is empty.

## Task 10 — Engine: version bump, CHANGELOG, relock
Repo: onolys engine. What it is / what it means: R7. Engine and protocol change bumps the version in the same PR; needs 01's CHANGELOG file and parser.
What changes at a high level: rebase on main with 01 merged; take the next engine version N+1 (rebase again if another engine PR lands first); pyproject `0.(N+1).0`. CHANGELOG `[Engine]`: part mode in `llm.code_batches`, `batch` mapping, `miti-parts` evaluation, `split_on_reflection` ignores null-coded instances; `[Protocol]`: part add-on wording and id-form few-shot generation. Relock root `uv.lock`.
Done when: 01's CHANGELOG parser test passes with the newest entry equal to the pyproject minor; `engine_version() == N+1`; `uv lock --check` clean; CI green on the engine PR.

## Task 11 — After merge: tag the engine version
Repo: onolys engine. What it is / what it means: PRD Risks (deferred tag). Eval pins by sha, so the tag is navigation only.
What changes at a high level: after merge with green CI, tag the merge commit `engine-v(N+1)` and push; record the merge sha for the eval pin.
Done when: `git ls-remote --tags origin engine-v<N+1>` shows the merge sha; main CI on that sha is green.

Verified `engine-v5` points to `ac4df9c806cb1907537814af01c3f7ef86bb94ca`, the SHA for the eval pin. [Main CI run 46348392126](https://github.com/Onolys/onolys/actions/runs/46348392126) passed on that commit.

## Task 12 — Eval: `EVALUATION_IDS`, `LINE_EVALUATIONS`, line gate, report claim
Repo: eval. What it is / what it means: R8, Decision 8. Registers the id; backend `/options`, `eval_cells` Literal, `create_run` and the launch form already read `EVALUATION_IDS`, so no other code.
What changes at a high level: `constants.py`: add `miti-parts` to `EVALUATION_IDS`; new `LINE_EVALUATIONS = (DEFAULT_EVALUATION, "miti-parts")`. `metrics/lines.py`: `no_line_output` tests `engine not in LINE_EVALUATIONS`. `reports/miti.yaml`: one list entry `miti-parts` under `evaluations:`. Do not touch `EVALUATIONS_WITHOUT_REASONS` (04 owns it).
Done when: tests prove `EVALUATION_IDS` contains `miti-parts`; `no_line_output` is false for `miti-parts` and true for `oneshot-*`; the boot report-claim check passes; `/options` lists `miti-parts`.

## Task 13 — Eval: pin bump to the engine merge sha, relock
Repo: eval. What it is / what it means: R8. Eval uses the engine only through the pin.
What changes at a high level: bump `onolys-engine` and `onolys-api` `rev` in `pyproject.toml` to the Task 11 merge sha (same sha, with the comment), relock eval `uv.lock`. Rebase on 06b first since both edit the pin and `constants.py`.
Done when: `uv lock --check` clean; a smoke test imports the engine and finds `miti-parts` in `Engine.evaluations()`; both pins and the lock show one sha.

Verified after rebasing onto 06b. Both dependency pins and lock entries already resolve to `d5405ee08d359816fb5a3abaaf1a036d7e3198fa` (engine-v6). Git confirms this SHA descends from `engine-v5` (`ac4df9c806cb1907537814af01c3f7ef86bb94ca`) and the previously deployed v6 revision `b6740ab34b224dc4f0e1d21fdd21412afd5c3dcc`, so it includes both `miti-parts` and the reflection judge. `uv lock`, `uv lock --check`, and frozen sync passed. The lock was byte-identical to 06b, both installed packages reported the pinned SHA, and `Engine.evaluations()` listed `miti-parts`. `Engine.load("miti-parts")` loaded its report schema and `engine_version()` returned `6`. The targeted backend and scheduler tests passed (33), including all four evaluation types, and the line-drilldown tests passed (7).

## Task 14 — Eval: `miti-parts` fixture tests (line, slot, no-reasons display)
Repo: eval. What it is / what it means: R9, acceptance criteria. Proves 05a and the line view work on a parts run without new code.
What changes at a high level: add a `miti-parts` fixture report (instances carry `turn_id`, empty rationales) and tests only.
Done when: tests prove `line_*` and `slot_*` metrics return numbers for a `miti-parts` fixture combo; the line popup lists each instance with its part text as the quote and shows the quote-only line with no reason text for a `miti-parts` lane; `EVALUATIONS_WITHOUT_REASONS` is unmodified by the diff; `parse_report` needs no change; CI green on the eval PR.

The pinned engine produced two counted parts on the same `turn_id`, with empty rationales. The Compare reports returned numeric agreement scores for both lines and slots. R9 assumed the existing popup handled quote-only output, but its regression test found a `withheld` label for each part. The popup now uses the same saved lane capability as the transcript table to decide whether to show rationale text. Focused backend, core and web checks passed locally. PR CI is pending.

## Task 15 — Eval: staged-session run after deploy
Repo: eval. What it is / what it means: PRD acceptance (agent, no owner click-through; owner-actions "moved out" row).
What changes at a high level: after the eval PR merges and deploys, the agent starts a `miti-parts` run on one staged session through the eval API and watches it to completion; record the outcome in the PR thread. No code.
Done when: the run reaches done with usage recorded and the launch form lists `miti-parts`; a failure is reported with the run id and error rather than hidden.

The owner requested that the hosted staged-session run be skipped. The live run, usage, and authenticated launch options were therefore unverified.

Eval [PR #11](https://github.com/Onolys/onolys-eval/pull/11) squash-merged to `fa21b899da1c26b4548d3117f61a63520dbe1a0d`. All seven jobs passed on the [main push CI run](https://github.com/Onolys/onolys-eval/actions/runs/46483540499). The [automatic Eval deploy](https://github.com/Onolys/onolys-eval/actions/runs/46485688775) passed, including the standard deployment smoke.

Cloud Run showed both services ready and serving 100% of their traffic at that SHA. Worker revision `onolys-worker-eval-00024-75t` and backend revision `onolys-eval-backend-eval-00023-8m7` shared image digest `sha256:c117a58897fe7048d4a9bfb50011f3799101ef5b3693b8825ba104b1d9191925`.
