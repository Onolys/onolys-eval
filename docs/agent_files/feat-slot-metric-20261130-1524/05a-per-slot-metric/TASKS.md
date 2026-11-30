---
status: draft
summary: 6 tasks - eval pin bump, slot core (volleys, merge, P/R/F1), session/repeat aggregation, data.slot_result + metric registration, miti.yaml section + leaderboard columns, snapshots/fixtures/grep gate.
date: 2026-11-29
---
# Tasks: 05a Per-slot metric
Source of truth: 05a-per-slot-metric/PRD.md. Repo is eval (Onolys/onolys-eval, branch `feat/slot-metric`, off main after 02, 03 and 05b merged). Eval-only: no engine change, no change to existing metric maths. CI already exists (`.github/workflows/ci.yml` runs tests on push/PR), so no CI task. Rule 16: no legacy, aliases or shims. Tests are written first in each task. Tasks 2-3 can be built against injected volley map and merge before the pin bump lands.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Eval pin bump to engine with public exports | 05b merged | done |
| 2 | `slots.py` core: volleys, merge, per-code P/R/F1 | 1 | done |
| 3 | Aggregation: aligned volleys, repeats, sessions, n/a | 2 | done |
| 4 | `data.slot_result` and the three registered metrics | 3 | done |
| 5 | `reports/miti.yaml`: leaderboard columns and "Slot-level agreement" section | 4, 02, 03 | done |
| 6 | Snapshots, fixtures, `miti`-vs-`miti-parts` fixture, grep gate | 5 | done |

## Task 1 — Eval pin bump to engine with public exports
What it is / what it means: Blocked-on table, Decision 3, R2/R3. Eval may only use `onolys_engine.{build_volleys, merge_codes, segment_params}` from the public surface.
What changes at a high level: bump `onolys-engine` and `onolys-api` `rev` in `pyproject.toml` to an onolys main sha at or after the 05b merge, then `uv lock`. No new dependency beyond the existing engine dep. Confirm the three names import from `onolys_engine` and read the public candidate type `merge_codes` accepts.
Done when: a smoke import test of the three names passes; lock is consistent; `core/pyproject.toml` has no new dependency.

## Task 2 — `slots.py` core: volleys, merge, per-code P/R/F1
What it is / what it means: R1, R2, R3, Decisions 1, 2, 3, 5. A slot is (volley, code) for code in the labeled universe L, on fixed pre-split volleys.
What changes at a high level: new `core/src/onolys_eval/metrics/slots.py`. Wrap each session's `TurnView`s as the public engine turn type, build `{turn_id: volley_id}` once with `build_volleys` and `segment_params("miti")` (read once at module load). For human codes and for each repeat's `ParsedRun.turn_codes`: mask to L, make one candidate per (turn, code) tagged with its volley id, run `merge_codes`, take surviving (volley, code) as positive slots. Per-code P/R/F1 over slots. `LineSession` unchanged. No `turn_id` fuzzy matching.
Done when: `core/tests/metrics/test_slots.py` proves: (a) two SR in one volley give one slot; (b) SR+CR give only CR; (c) persuade + persuade_permission give permission only; (d) identical human/model tags give F1 1.0 for present codes; (e) parts-style tags (several codes on one turn, one volley) merge to the same slots as the equivalent volley-style tags. A volley wrapper test checks boundaries equal `build_volleys` output for a transcript with a client question reply and a facilitative short client turn.

## Task 3 — Aggregation: aligned volleys, repeats, sessions, n/a
What it is / what it means: R4, R5, Decision 7. Same cohort and conventions as `line_*`.
What changes at a high level: a volley is scored only if every clinician turn in it has a gold row; other volleys are dropped and counted as `skipped_volleys`. Per session, each repeat is scored alone, repeats averaged, sessions weighted equally, None skipped. Compute `slot_accuracy` (aligned volleys whose merged set equals the human's, negatives count) and macro F1 over L. n/a reasons reuse the `lines.py` strings (no human line labels, `NO_LINE_OUTPUT`, no aligned volleys). No per-cell accuracy.
Done when: tests in `test_slots.py` prove: (f) an unlabeled clinician turn drops its volley and increments `skipped_volleys`; (g) repeats averaged and sessions balanced; (h) a no-line-output engine gives n/a with `NO_LINE_OUTPUT`; (i) no gold line labels gives n/a.

## Task 4 — `data.slot_result` and the three registered metrics
What it is / what it means: R5, R6, R8, Decision 6. Metrics register like `line_*`, `better: higher`, and take opaque combo keys so run-id keys from 03 need no extra code.
What changes at a high level: add `data.slot_result` in `report_metrics.py` (cached like `line_result`, nothing else touched there) and register `slot_accuracy`, `slot_macro_f1`, `slot_detail`. `slot_detail` value = `slot_accuracy`, with `extra` exactly mirroring `line_detail.extra`: `per_code`, `macro_f1`, `aligned`, `skipped_volleys`, `lane`, `codes_labeled`, `missing`. Cohort reuses `data.line_sessions`. Line metrics unchanged (R6 needs no new code).
Done when: `test_registry.py` lists the three new ids with `better: higher`; a test shows `slot_detail.extra` keys equal `line_detail.extra` keys; a two-combo test with opaque run-id keys returns per-combo values.

The implementation uses the seven fields listed for `slot_detail.extra`. The existing `line_detail.extra` includes `confusion` and `multi`, and the ranked table reads only `per_code`. The integration test asserts the exact slot payload and matching `per_code` shape and values for both metrics.

## Task 5 — `reports/miti.yaml`: leaderboard columns and "Slot-level agreement" section
What it is / what it means: R7, Decision 4/6. Lives in 02's nested YAML on 03's routes.
What changes at a high level: Overview leaderboard gains `slot_accuracy`, `slot_macro_f1` after `macro_f1`. Deep dive gets section `slots` right after `lines`, titled "Slot-level agreement", with the PRD caption (one code position per volley; volleys fixed from the transcript so volley and parts coders compare on the same slots; coarser than the engine's final split volleys), `metrics: [slot_detail]`, `chart: {use: table.ranked, with: {per: per_code}}`. No heatmap, no web changes; "Show data" uses `ComboValueTable` unchanged.
Done when: loader test shows `reports/miti.yaml` loads with the new section and columns in the expected order; the report endpoint test returns the section and per-code rows with no web code change.

## Task 6 — Snapshots, fixtures, `miti`-vs-`miti-parts` fixture, grep gate
What it is / what it means: Acceptance criteria; closes the PRD's snapshot and boundary checks.
What changes at a high level: regenerate backend report snapshots and any web `report-*.json` fixtures deliberately; diff-check that existing metric rows are unchanged and only `slot_*` rows/section are added. Add a style fixture with two combos (volley-grain vs parts-grain tags, same slots) built on 03's run-id keys. Run the grep gate over `core` and `backend` for engine private imports in slot code.
Done when: snapshot diff shows additions only; the two-combo fixture test shows equal slot scores for both; `grep -rn "onolys_engine\.\(steps\|state\|pipeline\)\|apply_rules\|\.pipeline\.raw" core backend` returns nothing from slot code; touched sets pass (`test_slots.py`, `test_registry.py`, backend `test_reports*.py`, affected web fixtures tests); full suites run only at ship.

## Owner-only steps (not tasks)
None apply to 05a (owner-actions.md assigns no OA to SP05a; OA3/OA4 belong to 05d and prod deploys). Pin bump, snapshots and any deploy are agent work.
