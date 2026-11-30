---
status: draft
summary: 12 tasks: common-package components (own PR + pin bump), nested miti.yaml + routes, cuts, globals_exact, ComboValueTable, shared combo picker, engine-protocol legend, line view "All".
date: 2026-11-29
---
# Tasks: 02 Eval UI cleanup
Source of truth: 02-eval-ui-cleanup/PRD.md. Repo is eval (Onolys/onolys-eval, branch `feat/eval-ui-cleanup`) except Tasks 1-2 (onolys-common, checkout at /root/projects/onolys/onolys-ui, remote Onolys/onolys-common). CI already exists in eval (`.github/workflows/ci.yml` runs core, backend, emulator and web tests on push/PR) and in onolys-common (`ci.yml`), so no CI task. Backend/core tasks do not wait on the common PR. Follow rule 16 (no legacy, no aliases). Tests are written first in each task.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Common: ToggleChipGroup, Disclosure, DataTable | none | done |
| 2 | Common: release and eval pin bump | 1 | done |
| 3 | Core: `globals_exact`, metric removals | none | done |
| 4 | Nested `reports/miti.yaml`, loader, routes, legend codes | 3 | done |
| 5 | Web: tabs from API, shared picker state | 4 | done |
| 6 | Web: ComboValueTable and "Show data" restyle | 2, 4 | done |
| 7 | Web: Global ratings table, chart/mode removals | 4, 6 | done |
| 8 | Web: picker everywhere, Line view lanes | 2, 5 | done |
| 9 | Web: CodeLegend, drop `LINE_CODES` | 4, 8 | done |
| 10 | Backend: `GET /compare/lines` | 4 | done |
| 11 | Web: Line view "All" | 8, 9, 10 | done |
| 12 | Snapshots, fixtures, removal grep gate | 7, 11 | done |

## Task 1 — Common: ToggleChipGroup, Disclosure, DataTable
Repo: onolys-common (/root/projects/onolys/onolys-ui), own branch and PR (rule 15, Decision 8).
What it means: the three generic components do not exist in common; eval has local copies of DataTable/Disclosure.
What changes: add `ToggleChipGroup` (labelled role `group`, `aria-pressed` chips, per-chip `disabled`, children slot), `Disclosure` (moved from eval), and `DataTable` plus its table-state hook and `.ui-table` CSS (moved from eval). DataTable builds on common `Table` and `Badge`, with the scroll wrapper disabled; sort/search, `priority: "low"` hides below 1000px, card stack below 760px via `data-label`. Export from `src/index.ts`, CHANGELOG entry.
Done when: component tests prove chip aria-pressed/disabled/group label, Disclosure toggle, DataTable sort/search, low-priority class on a 4-combo-column case with 1000/760 breakpoint rules in shipped CSS; an overflow scan test shows DataTable renders no scroll container; common CI green.

## Task 2 — Common: release and eval pin bump
Repo: onolys-common, then eval.
What it means: eval consumes common by git tag pin (`web/package.json`, currently v0.4.1).
What changes: merge the Task 1 PR and cut the release tag per the common repo's release flow; bump the eval pin and lockfile on the eval branch.
Done when: eval `npm install` resolves the new tag, a smoke import of the three components compiles in eval typecheck, web tests still pass.

## Task 3 — Core: `globals_exact`, metric removals
What it means: Decisions 5; R2 core cuts. No maths change for kept metrics.
What changes: add `globals_exact` (session-balanced, `==` instead of `<= 1`) in the same code path as the removed metric. Delete `globals_within_1`, `head_to_head` and rows, `_bucket`/`buckets`/`within_1` in `agreement._cell`, `WithinOne` in `comparison.py` and its CLI line in `run.py`, and `count_bias`/`count_totals` if grep shows no remaining user. Delete their tests.
Done when: new core test for `globals_exact` (exact equality, repeat handling, n/a case); kept-metric tests unchanged and green; grep for removed names in core returns nothing.

## Task 4 — Nested `reports/miti.yaml`, loader, routes, legend codes
What it means: R1, R2 YAML cuts, R6 backend, Decisions 1, 2, 6, 7.
What changes: replace the three YAMLs with one `miti.yaml` (evaluations list, title, tabs `overview`, `deep-dive`, `more-analysis`). Remove `counts`, `miss-buckets`, `globals` dots, `head-to-head`, and the ±1 leaderboard column (replaced by `globals_exact`; sort stays `count_error`). Loader: file id = stem, every `EVALUATION_IDS` entry claimed once, unique tab/section ids, boot-time error. `GET /reports` returns evaluation, tabs and `codes` (id, label, definition from the engine protocol count items plus `none`/`multi`); `GET /reports/{tab_id}` picks the file from the run's combo engines.
Done when: loader tests fail on an unclaimed id or duplicate tab/section ids; route test returns the three tabs and all 10 protocol codes; the "new view is one YAML" test passes.

## Task 5 — Web: tabs from API, shared picker state
What it means: R1 web, R5 state, Decisions 3, 7.
What changes: `CompareApp` renders tabs from the `/reports` response; delete `reportTab` escaping, `reportOrder` and the built-in id map; URL tab ids `deep-dive`, `more-analysis`, no aliases. Hold one `combos: string[]` URL param shared across tabs, default all combos (max 4, ordered by `count_error` when more), driving every tab fetch. Remove bespoke Deep dive selector header; keep the reasoning footer keyed to `deep-dive`.
Done when: CompareApp tests show tabs from the API, selection surviving tab switches via URL, default selection capped at 4, old tab ids not recognised.

## Task 6 — Web: ComboValueTable and "Show data" restyle
What it means: R4, Decisions 4, 8, 9, owner-liked per-line-agreement style.
What changes: extract `ComboValueTable` from `TableRanked` `PerCode` (item column, one column per combo with value and inline bar, notes footer) on common `DataTable` and `Badge`. `ChartCard` uses it for every chart's data twin via a pivot spec; delete `flatColumns`. Priority columns per R4: item and first combo high; other combos and notes low. Switch `UnitTable`, `SessionRatings`, `TableRanked`, `ChartCard` to common DataTable/Disclosure; delete `ui/DataTable.tsx`, `ui/Disclosure.tsx`, the `ToggleSection` alias and moved CSS.
Done when: one test per chart type asserts `ComboValueTable` renders; `compare/responsive.test.tsx` has a 4-combo case (low columns, 1000/760 rules); `overflowGuard.test.ts` passes.

## Task 7 — Web: Global ratings table, chart/mode removals
What it means: R3, R2 web cuts.
What changes: Global ratings section becomes `table.ranked` per-session mode over `global_ratings` (session x 4 globals rows; Human plus a column per combo; repeat mean as number; n/a with reason) in ComboValueTable style. Delete `dots.per_item`, `DotsPerItem.tsx`, `dotPlotLayout.ts`, its test and CSS, registry entry; `bars.grouped` modes `counts`, `buckets`, `pairs`; `within_1`/`buckets` branches in `BarsGrouped`, `TableRanked` `PERCENT`, `helpers.tsx` labels (keep `items` if `rationales` uses it).
Done when: a test renders Global ratings as a table with Human and combo columns and no SVG dot plot; tests for removed charts deleted; grep gate for removed names is clean in web.

## Task 8 — Web: picker everywhere, Line view lanes
What it means: R5, Decisions 3, 8.
What changes: `ComboSelector` moves to `CompareApp` above the tab panel on all tabs incl. Line view and More analysis, built on common `ToggleChipGroup` with `ComboTag` children; chips show display label only (no ids); failed combos disabled, last one not deselectable. `ComboLegend` merged into chips. Delete `deep-toggle` buttons. `LineFilters` loses lane checkboxes and combo select; `MAX_LANES=4`: in Line view unselected chips disable at 4 and extra shared selections are trimmed with a visible note.
Done when: tests for picker (`aria-pressed`, disabled failed combo, last-chip guard), chips visible on all four tabs, Line view never exceeds 4 lanes and shows the trim note, no duplicate legend strip.

## Task 9 — Web: CodeLegend, drop `LINE_CODES`
What it means: R6 web, Decision 6.
What changes: one collapsible `CodeLegend` (common Disclosure) fed by `codes` from `/reports`, shown in Line view and above tab content; display is uppercase id plus label. `LineFilters` code selects/chips use the same list; delete `LINE_CODES`.
Done when: legend test renders from API data in tabs and Line view; filter options match the API list; grep for `LINE_CODES` returns nothing.

## Task 10 — Backend: `GET /compare/lines`
What it means: R7 backend; no cap beyond existing read limits (resolved).
What changes: new route returning the existing per-session lines payload for every session of the run, using the same builder as `session_lines`.
Done when: route test shows every session present with payloads equal to the per-session route output; unknown run and read-limit errors behave as the sibling route.

## Task 11 — Web: Line view "All"
What it means: R7 web.
What changes: `state.session = 'all'` option (default stays the top-matched session); renders one lane table per session under a session heading; code/prediction/only-disagree filters apply across all; a `line-matches` confusion-cell jump lands on "All"; popup per turn carries `session` + `turn` in the URL.
Done when: tests for LineView/LineFilters: All lists lines from every session, filter code=gi/prediction=none shows mismatches from all sessions, confusion-cell jump selects All, popup URL has session and turn.

## Task 12 — Snapshots, fixtures, removal grep gate
What it means: Acceptance criteria; Decision for deliberate regeneration.
What changes: regenerate `backend/tests/__snapshots__/test_reports` and web `report-*.json` fixtures; diff-check that every kept metric keeps identical `value/n/of/best/na`; removed sections/keys absent. Run the repo-wide grep for `within_1`, `head_to_head`, `globals_within`, `dots.per_item`, `miss-buckets` over core/backend/web.
Done when: diff check recorded and clean, grep returns nothing, and the touched test sets pass (backend `test_reports*`, core metric tests, web compare tests); full suites run only at ship.

## Owner-only steps (not tasks)
None for this sub-project (owner-actions.md has no OA for SP02). Common release tagging and merge are agent work.
