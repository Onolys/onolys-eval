---
status: draft
summary: 11 tasks: singular run doc + engine_identity seam, single-combo scheduler touch points, launch expansion, cancel/delete/re-run, session_set_hash + duplicate guard, runs page + NewRun popup, multi-run compare backend and web, fixtures/grep gate, deploy purge.
date: 2026-11-29
---
# Tasks: 03 Per-combo runs, runs page, re-run guard
Source of truth: 03-per-combo-runs/PRD.md. Repo is eval (Onolys/onolys-eval, branch `feat/per-combo-runs`, off main after 02). CI already exists (`.github/workflows/ci.yml` runs core, backend, emulator and web tests on push/PR), so no CI task. Rule 16: no legacy, aliases, migrations or old-shape readers. Tests are written first in each task. Tasks 1-5 touch none of 02's files and can start before 02 merges; Tasks 6-10 need 02 merged (Task 6 uses common `DataTable` from the 02 pin bump, so 6-7 wait too).

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Run doc shape and `engine_identity()` seam | none | done |
| 2 | Single engine/combo scheduler, view, delete, summary | 1 | done |
| 3 | Launch expansion into N run docs | 1, 2 | done |
| 4 | Per-run Cancel and Delete | 2 | done |
| 5 | `session_set_hash`, `dedupe_key`, duplicate guard, Re-run | 3 | todo |
| 6 | Web: Runs page (select, columns, actions) | 4, 5, 02 | todo |
| 7 | Web: NewRun duplicate popup, rerun prefill removed | 5, 6 | todo |
| 8 | Backend: multi-run compare loader and `/v1/compare/*` | 3, 5, 02 | todo |
| 9 | Web: `runs=` compare state, picker, "paired on k of N" | 6, 8, 02 | todo |
| 10 | Fixtures, snapshots, parity test, removal grep gate | 9 | todo |
| 11 | Deploy purge of old eval data (agent) | 10 | todo |

## Task 1 — Run doc shape and `engine_identity()` seam
What it means: R1, R3, R4, Decisions 2, 10, 12. The `eval_runs` doc becomes one engine x one combo.
What changes at a high level: `build_run_doc` writes singular `engine`, `combo`, `combo_key`, `route_snapshot`, `launch_id`, `session_count`, and the renamed fields (`eval_git_sha`, `protocol_version`); removes `engines`, `selection`, `combos`, `saved_config`, `base_preset`, `human`. New `runs/versions.py:engine_identity()` returns int `engine_version` (minor of the installed `onolys-engine` `0.N.0`) and required `engine_git_sha` from `direct_url.json` `vcs_info.commit_id`, raising if missing (no fallback). Deploy smoke (`deploy-eval.yml`) asserts the sha equals the pyproject rev.
Done when: tests prove the doc has exactly one engine/combo and none of the removed keys; `engine_identity()` returns an int and a 40-hex str, and raises when `vcs_info` is absent; smoke step updated and checked against the workflow file.

## Task 2 — Single engine/combo scheduler, view, delete, summary
What it means: R1 and the Architecture touch-point list. Machinery unchanged except where it assumed many engines/combos or a human unit.
What changes at a high level: `plan_cells` loops repeats only; `provider_of` and `admission._create` read the route from `route_snapshot`; `state.rollup` drops human arithmetic; `eval_view` drops `human_unit_id` and the human unit; `eval_delete._release_slots` handles the single combo; `read_runs` SUMMARY_FIELDS gains `session_set_hash, session_count, launch_id, failed_units, engine_version, eval_git_sha`. Pending tasks for missing docs still no-op.
Done when: updated `scheduler/`, `test_eval_delete`, `test_read_runs*` tests pass with a one-combo doc (cells = sessions x repeats, rollup without human, slots released, summary fields present).

## Task 3 — Launch expansion into N run docs
What it means: R1, R2, Decision 1, 7. No launch doc; Human is never a run.
What changes at a high level: `POST /v1/runs` keeps its body minus `human`; the server expands engines x combos into N run docs sharing `launch_id`, `name`, `description`, `created_by`, enqueues one tick each, and returns `{launch_id, runs:[{run_id, engine, combo_key, status}]}`. `matrix.plan_units` drops human and enforces total launch units and per-run `sessions x repeats` against MAX_UNITS before any write. `catalog.py` drops the human EngineOption/default.
Done when: tests (`test_matrix`, `runs/`) show 2 models x 1 evaluation x 3 sessions gives 2 run docs with one `launch_id`, 3 sessions each, no human unit, total units 2 x 3 x repeats; over-cap launches write nothing.

## Task 4 — Per-run Cancel and Delete
What it means: R5. Existing flag path and Cloud Tasks path, now addressed per run.
What changes at a high level: `cancel_run` on a single run keeps finished cells, cancels queued, lets in-flight finish, ends `cancelled` (0 done) or `partial`; sibling runs of the same launch are untouched. Delete only in `done|partial|failed|cancelled`, else 409; removes cells, blobs and doc.
Done when: tests show cancelling one run leaves its sibling running, end status `partial` vs `cancelled` by done count, Delete is 409 while active and removes cells + blobs + doc when terminal.

## Task 5 — `session_set_hash`, `dedupe_key`, duplicate guard, Re-run
What it means: R6, R7, Decisions 3, 4, 5, 9. Comparable = same item identities; settings never block comparison but do feed the guard.
What changes at a high level: compute `session_set_hash` from sorted per-item identities of the `EvalSession` rows (not `sid`), and `dedupe_key` per the PRD field list incl. `route_snapshot.alias`. Launch queries `dedupe_key ==` with `status in done|queued|running`; any match without `allow_duplicates` returns `409 duplicate_runs` with matches and creates nothing. `POST /v1/runs/{id}/rerun` (optional `name`) creates one run: same pinned sessions (transcript sha re-verified, else 409), saved `route_snapshot`, current `engine_identity()`, new `launch_id`, no guard, old row kept.
Done when: tests cover equal hash across different `language`/`change_goal`/`coded_span` but different `dedupe_key`; different item set gives a different hash; model, effort, repeats, engine version or session set change yields no match; partial/cancelled matches do not trigger; `allow_duplicates:true` creates; re-run keeps hash, gets current identity, 409 on changed transcript sha.

## Task 6 — Web: Runs page (select, columns, actions)
What it means: R8, Decision 11 (no `?launch=`). Needs 02's `DataTable` and `ToggleChipGroup` from common.
What changes at a high level: `Runs.tsx` History gets the PRD columns, singular `RunSummary` (`engine`, `combo`), kept search/filter/sort on new columns. Selectable only for `done|partial|cancelled` with `done_units > 0`; after the first pick, other-hash rows are aria-disabled with "different sessions"; at 4 the rest disable. "Compare" button (no count) plus muted "n selected" text opens `?view=compare&runs=a,b`. Row actions Open (finished: compare of that run; queued/running: run detail, never 409), Re-run, Cancel (active), Delete (terminal), Details. Low-priority columns hide below 1000px, cards below 760px.
Done when: `Runs` tests cover selection rules (grey-out, 5th pick blocked, running unselectable), label/count text, Open routing for each status, action visibility by status, no launch param; `responsive.test.tsx` has the Runs 1000/760 case.

## Task 7 — Web: NewRun duplicate popup, rerun prefill removed
What it means: R7 web, R6, rule 16.
What changes at a high level: `NewRun` handles `409 duplicate_runs` with a popup listing each match with a new-tab link (Open for finished, run detail for running) and buttons "Run all anyway" (resend with `allow_duplicates:true`) and "Cancel". Human option removed from the launch form. The "rerun prefill" mode is deleted; Re-run calls the new endpoint directly from the Runs page. Adapt `api` types to the new launch response.
Done when: `NewRun` tests show popup with links per match, "Run all anyway" resends with the flag, Cancel creates nothing, no prefill code path remains; `RunLifecycle` test covers re-run without a popup.

## Task 8 — Backend: multi-run compare loader and `/v1/compare/*`
What it means: R9, Decisions 6, 8. Combo key = `run_id`; `runs=` is the selection. Needs 02's `reports.py` and `/reports` routes.
What changes at a high level: `CompareLoader.load(run_ids)` builds one projection from per-run `eval_run` plus cells (combo key := run_id; group status running if any active; equal session sets). Routes `GET /v1/compare/{reports|reports/{id}|line-matches|lines|turn|reasoning}?runs=` replace `/v1/eval-runs/{id}/...` outright; no `combos=` parameter. Errors: 422 `runs_not_comparable`, 409 `not_finished`, 422 `too_many_runs` (>4). Combo payload adds `label` (engine version appended when labels collide), `engine`, `engine_version`, `status`, `failed_units`; paired `k` and `N` exposed. `compare/cache.py` keys on sorted run-id tuple plus stamp hash, terminal only when all runs terminal. Verify `MAX_LANES` is 4.
Done when: `compare/` tests cover 1-4 runs, 422/409/too-many cases, n/a for sessions missing a result, label disambiguation for the same combo in two runs, cache terminal rule, and routes rejecting `combos=`.

## Task 9 — Web: `runs=` compare state, picker, "paired on k of N"
What it means: R9 web, Architecture Web bullet. Supersedes 02's `combos` URL param.
What changes at a high level: `CompareUrlState` uses `runs: string[]` for `view=compare` and drops `combos`; `compareApi` methods take `runIds[]`; `CompareLink` emits `runs`; `combos` in `CompareApp` is derived from `runs`; picker chips toggle ids in `runs` (min 1, max 4) and re-pair the cohort. Header shows "paired on k of N sessions" only when k < N. Same combo in two runs shows two distinct chips.
Done when: `compareUrl`, `CompareLink`, `CompareApp` tests prove `runs` round-trip, chip toggle bounds, default = all selected runs, header shown only when k < N, old `?run=` URLs not recognised.

## Task 10 — Fixtures, snapshots, parity test, removal grep gate
What it means: Acceptance criteria; 02's fixtures and snapshots are regenerated for the `/v1/compare` shape.
What changes at a high level: regenerate backend report snapshots and web `report-*.json` fixtures; add a fixture parity test: two runs from different launches yield metrics identical to the same two combos in one old-style run fixture. Run the repo grep for `human_unit_id`, `eval-runs/{eval_run_id}`, `saved_config` and the `"engines"] in` pattern over backend/web.
Done when: parity test passes, grep returns nothing, and the touched sets pass (`test_read_runs*`, `test_eval_delete`, `test_matrix`, `scheduler/`, `compare/`, `runs/`, web `Runs`, `NewRun`, `CompareLink`, `compareUrl`, `RunLifecycle`); full suites run only at ship.

## Task 11 — Deploy purge of old eval data (agent)
What it means: Manual steps section; rule 16. The only purge of the program (`engine_version` is already an int).
What changes at a high level: after merge, per environment (staging then prod, same window): cancel or await `eval_runs` with `status in queued,running`; after the new backend is live, bulk-delete Firestore `eval_runs`, `eval_cells`, `eval_slots` and blobs under `eval-reports/`, keeping `eval_sessions`, `eval_uploads`, transcripts and gold. Record counts. Deploy-smoke `engine_identity()` assertion must pass.
Done when: counts for the three collections and `eval-reports/` read 0 on both environments, kept collections untouched, and the result is recorded in the code artifact.

## Owner-only steps (not tasks)
None for this sub-project (owner-actions.md assigns no OA to SP03; the purge and deploy are agent work). OA4 applies only to product `deploy-prod`, not eval.
