---
status: draft
summary: 11 tasks - pin bump + engine_identity body, tips parsing, reason-less rule + inline reasons, per-line table, Global view, changelog route + dialog, responsive and removal gate.
date: 2026-11-29
---
# Tasks: 04 Engine version + changelog, Global view, per-line table, inline reasons
Source of truth: [PRD.md](PRD.md). Repo is eval (Onolys/onolys-eval, branch `feat/version-global-perline`, off main after 03). CI already exists (`.github/workflows/ci.yml` runs core, backend, emulator and web tests on push/PR), so no CI task. Rule 16: no legacy, aliases, migrations or fallbacks. Tests are written first in each task. Task 1 needs 01 merged to onolys main; 01's `engine_version()`/`changelog()` are consumed, not rebuilt. 03's `engine_identity()` seam, `?runs=` loader and 02's shared picker are used as they are.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Pin bump to onolys main, `engine_identity()` body, deploy smoke | none (01, 03 merged) | done |
| 2 | Parse tips with the engine's public `Tip` | 1 | done |
| 3 | `EVALUATIONS_WITHOUT_REASONS` + reasons in `session_lanes` | none | done |
| 4 | Web: inline reasons in `LaneTable` + "Show reasons" switch | 3 | done |
| 5 | Backend: per-line table and `/v1/compare/line-table` | none | done |
| 6 | Web: "Agreement by session" panel | 5 | done |
| 7 | Backend: `/v1/compare/globals` | 2, 3 | done |
| 8 | Web: Global view tab | 7 | done |
| 9 | Backend: engine changelog module and route | 1 | done |
| 10 | Web: version chip, changelog dialog, Runs version format | 9 | done |
| 11 | Responsive tests, removal grep, touched-set run | 4, 6, 8, 10 | todo |

## Task 1 — Pin bump to onolys main, `engine_identity()` body, deploy smoke
What it is / what it means: R1, Decisions 1, 5. 03 left `engine_identity()` returning an int from the package minor and the sha from `direct_url.json`; this makes the int come from the engine's own accessor.
What changes at a high level: bump both `rev`s (`onolys-engine`, `onolys-api`) in `pyproject.toml` from `6d81bbb1` to onolys main tip after 01 merged, then relock with `uv lock --upgrade-package` for both. Change only the `engine_version` body to `onolys_engine.engine_version()`; the sha path is unchanged and has no fallback. Re-grep eval for `not_official_miti_coding|citation|reflection_before_client_speech` and fix anything that breaks. Add `engine_version() >= 2` to the deploy smoke next to 03's sha assertion.
Done when: `test_versions` proves `engine_identity()` returns the int equal to `onolys_engine.engine_version()` and a 40-hex sha equal to the pin; `from onolys_engine import changelog, engine_version` imports in the eval venv; the removed-field grep is empty; the smoke line is verified against the workflow file; affected tests pass.

## Task 2 — Parse tips with the engine's public `Tip`
What it is / what it means: R6, Decision 12. The Global view needs tips and `ParsedRun` has none. No eval copy of the shape.
What changes at a high level: `ParsedRun` gets `tips`, filled in the common parse with `Tip.model_validate` over the stored report's tips. A malformed tip raises with the run id and tip index (the run then shows as unreadable in compare); no silent drop, no partial list.
Done when: `run_report` tests prove valid tips round-trip as `onolys_engine.Tip` (all fields incl. quote), and a tip with a missing or invalid field fails the parse with an error naming run and tip index.

## Task 3 — `EVALUATIONS_WITHOUT_REASONS` + reasons in `session_lanes`
What it is / what it means: R8 backend, Decision 13. One rule in one place; 05c/05d add tests only and never edit the tuple.
What changes at a high level: define `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` in eval `constants.py` (ids not yet in `EVALUATION_IDS` are harmless). `session_lanes` returns `reasons[turn_id]` per combo: a list per repeat of code, rationale, quote and `withheld`, built from the parsed instances and rationales with the existing `_snippet` shape. For a run in the tuple, entries are quote-only and carry no `withheld`. Flows through 02's "All" payload because it is the same builder.
Done when: `session_lanes` tests cover a normal run (reason present, empty rationale gives `withheld`), a run with an evaluation in the tuple (quote only, no `withheld`), repeats > 1 (one entry per repeat), and "All" carrying the same field.

## Task 4 — Web: inline reasons in `LaneTable` + "Show reasons" switch
What it is / what it means: R8 web, Decision 11. Reasons are the point of the line view, so on by default.
What changes at a high level: `LaneTable` prints a muted `code: reason` line under each combo chip, repeat-prefixed (`r1`, `r2`) when repeats > 1; for quote-only runs it prints `code: "quote"` with no "reason withheld" text and no empty slot; empty rationale elsewhere prints "reason withheld". `LineFilters` gets a "Show reasons" switch (default on, local state), shown only when at least one selected run's evaluation is outside the tuple. The popup is unchanged.
Done when: `LaneTable` tests cover reason line, repeat prefixes, "reason withheld" for a normal evaluation, quote-only for `miti-parts` and `miti-jev` ids, switch hides all reasons, switch absent when every selected run is quote-only, popup still opens.

## Task 5 — Backend: per-line table and `/v1/compare/line-table`
What it is / what it means: R7 backend, Decisions 9, 10. Composition of existing maths only; MITI only via `LINE_TABLE_EVALUATION = DEFAULT_EVALUATION`, no YAML.
What changes at a high level: new `metrics/line_table.py` builds rows per session via `compute_line_metrics([session], ...)` (`line_accuracy`, `aligned`) plus an `All` row from the existing `line_result` (paired cohort, session-balanced). Human column carries the count of human-coded clinician lines. Register `GET /v1/compare/line-table?runs=` on 03's loader. Runs without line output give `na`; no human labels gives the existing `missing` note.
Done when: `line_table` tests prove each per-session cell equals that session's `line_accuracy` alone, the `All` row equals Overview `line_accuracy` for the same runs, a no-line-output run is n/a, and no-human-labels yields the `missing` note; route test covers 1-4 runs.

## Task 6 — Web: "Agreement by session" panel
What it is / what it means: R7 web. Collapsible panel at the top of Line view; clicking a row is the way into the lanes below.
What changes at a high level: new `LineTable.tsx` on common `DataTable`: rows sessions + `All`, columns Human then one per selected run (`line_accuracy` % and `n lines`). Row click sets `session=<sid>` (All sets `session=all`); current row highlighted. Session and first run column stay; other run columns are low priority (hidden below 1000px), cards below 760px listing every run. Shows "no line output" cells and hides on `missing`.
Done when: `LineTable` tests cover rendering with 4 runs, row click updating `session`, All row, highlight, no-line-output cell, hidden-on-missing; a `responsive.test.tsx` case shows the 1000/760 behaviour.

## Task 7 — Backend: `/v1/compare/globals`
What it is / what it means: R5 route, Decisions 6, 8. Reads each run's stored report (scores, reasons, tips), not the paged `/reasoning` feed.
What changes at a high level: `GET /v1/compare/globals?runs=&session=<sid|all>&globals=` returns per session the human globals and, per run, a list per repeat of globals, reasons (reason, evidence quotes) and the whole tips list (not filtered by global). Unsupported global key gives 422 `invalid_filter`; transcript-changed sessions skipped as `session_lines` does; null global gives n/a with reason; quote-only runs emit no `withheld`. Repeats are listed, never averaged. No size cap.
Done when: `globals` route tests cover All and single session, 1 and 4 runs, one and four globals, scores matching `session_lines.globals`, null global, repeats > 1, tips present, quote-only run, 422 on a bad key, and a skipped changed-transcript session.

## Task 8 — Web: Global view tab
What it is / what it means: R5 web, Decision 7. Bespoke tab beside Line view, using the shared picker; no own model selector.
What changes at a high level: `GlobalView.tsx` appended in `CompareApp` (not YAML). Controls: session select (shares URL `session`), shared run chips (up to 4), global chips `cct, sst, partnership, empathy` (default all; URL `globals`). Session x globals matrix and Human + run score table use `DataTable` (Human and first run stay; run columns low priority). Under it, per run: reasons with evidence quotes per repeat, then tips as stacked wrapping blocks. In All: matrix first, per-session reasons/tips in collapsed sections. Non-MITI-global runs show n/a with reason. `compareUrl` gains the `globals` key.
Done when: `GlobalView` and `compareUrl` tests cover All and single session, 1-4 runs, global filter, per-repeat scores `3 / 4`, reasons and tips shown, n/a, collapsed All sections, `globals` round-trip.

## Task 9 — Backend: engine changelog module and route
What it is / what it means: R4, Decision 2. The installed engine owns the format and parser; eval adds no copy.
What changes at a high level: new `engine_changelog.py` over `onolys_engine.changelog()`; `GET /v1/engine/changelog?after=a&upto=b` returns `installed` and entries with `a < v <= b` (version, date, tagged lines). 422 when `a >= b` or non-int. Same auth as other routes.
Done when: route tests show `after=1&upto=3` returns v2 and v3 only with `[Engine]`/`[Protocol]` tags, `after>=upto` and non-int give 422, unauthenticated is rejected like sibling routes.

## Task 10 — Web: version chip, changelog dialog, Runs version format
What it is / what it means: R2, R3, Decisions 3, 4. Details live in a popup per design rule 2.
What changes at a high level: `ComparisonHeader` shows "Engine differs: engine-v1 to engine-vN" plus "Show changes" only when selected runs have more than one `engine_version`. New `EngineChangesDialog` (common Dialog + Select): range (min, max] over selected runs, versions newest first plus "All changes" (default), entries with tag chips, date, text; a missing version shows found entries plus a note. Runs page version cell formats `engine-vN` with short sha, full sha in tooltip; compare labels disambiguate on `engine-vN`.
Done when: `EngineChangesDialog` tests cover v1 vs v3 listing v3 and v2 but not v1, tag chips, select narrowing to one version, All default, missing-version note; header test shows no chip for same-version runs; `Runs` test covers the `engine-vN` and sha tooltip format.

## Task 11 — Responsive tests, removal grep, touched-set run
What it is / what it means: Acceptance criteria. Gate before the PR; full suites run only at ship (CI runs them).
What changes at a high level: extend `responsive.test.tsx` and `overflowGuard` for Global matrix, line table (4 run columns) and lane table with reasons (hidden <1000px, cards <760px, no horizontal scroll). Run the removed-field grep once more and confirm no `ENGINE_GIT_SHA` fallback or eval-side tip type exists.
Done when: the responsive and overflow tests pass; greps for `not_official_miti_coding|citation|reflection_before_client_speech|ENGINE_GIT_SHA` are empty in code; touched sets pass (`test_versions`, changelog route, `run_report`, `line_table`, `session_lanes`, globals route; web `EngineChangesDialog`, `GlobalView`, `LineTable`, `LaneTable`, `compareUrl`).

## Owner-only steps (not tasks)
None. owner-actions.md assigns no OA to SP04. No purge at SP04 deploy (03 already stores the int version).
