---
status: approved
summary: Eval shows engine version (engine-vN + git sha) per run, a changelog popup when compared runs differ in version, a MITI Global view (human vs model scores, reasons, tips), a per-session line-agreement table, and each line's model reason inline; eval pin bumped to onolys main.
date: 2026-11-29
---
# PRD: 04 Engine version + changelog, Global view, per-line table, inline reasons

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in owner-actions.md are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.
- Reasons display: one rule (R8). For an evaluation in `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` show a quote-only line; never print "reason withheld" or a reason switch for it.

## Blocked on
| Needs | From SP | What exactly (interface/file/merged state) | Can start before it? (which requirements can be built first) | Blocks at |
|---|---|---|---|---|
| `engine_version()` (int) and `changelog()` public accessors, in-package `CHANGELOG.md` | 01 (merged to onolys main) | `onolys_engine.engine_version`, `onolys_engine.changelog`; eval pin must reach that merge sha | Yes: R6 tips parsing, R7 line-table maths, R8 inline reasons (UI + `session_lanes`), Global view UI and route shape (R5) | R1 (`engine_identity()` body + pin bump), R3 changelog dialog, R4 changelog route, deploy smoke assertion |
| Per-combo run docs, `runs/versions.py:engine_identity()` stub, `CompareLoader` / `?runs=` routes, run-id combo keys | 03 (merged to eval main) | `runs/versions.py`, `compare/*` loader, `GET /v1/compare/*?runs=` | Only pure parts: `run_report.py` tips parse (R6) and `line_drilldown` reasons dict (R8 core) | R1 (writes into 03's seam), R5/R7 routes (register on 03's loader), runs-page version cell |
| Shared combo picker, tabs-from-API, line "All", `MAX_LANES=4` | 02 (merged to eval main, transitively via 03) | `CompareApp.tsx` picker, `LineFilters.tsx` without lane checkboxes, `GET /compare/lines` | Same as above (core maths) | R5 Global tab wiring into `CompareApp`, R7 row click to `session=all` |

Repo/branch: Onolys/onolys-eval (`feat/version-global-perline`, off main after SP03) · Depends on: 01 (engine `engine_version()`/`changelog()`, merged to onolys main), 03 (run docs, `runs/versions.py` seam, `?runs=` compare), 02 (shared picker, tabs from API, line "All") · Owns: `pyproject.toml` + `uv.lock` pin, `backend/.../runs/versions.py`, new `backend/.../engine_changelog.py`, `reports_routes.py` (new routes + lane reasons only), `core/.../summary/run_report.py` (parse tips), `core/.../metrics/{line_table.py,line_drilldown.py}`, `web/src/compare/{GlobalView,LineTable,EngineChangesDialog}.tsx`, `line/{LaneTable,LineFilters}.tsx` (reason cells), `Runs.tsx` (version cell format only), `backend/.../constants.py` (`EVALUATIONS_WITHOUT_REASONS` only; defined here with both ids), `backend/Dockerfile`/`deploy-eval.yml` smoke line. Does not own: run doc shape/guard (SP03), report YAML (SP02), per-slot metric (SP05a).

## TL;DR
SP03 left a one-function seam for "which engine made this run". Fill it with the engine's own integer version (`engine-vN`) and the pinned git sha, bump the eval pin so the engine exposes a changelog, and show the accumulated changelog when selected runs differ. Add the Global view tab and a per-session agreement table (both reuse stored report data and existing line maths) and print each line's model reason in the line view. No metric maths changes.

## Problem
| Gap | Evidence |
|---|---|
| Run version is not an engine version; `engine_identity()` is a stub body | `[verified: SP03 PRD R4; today runs/create.py:136-137 stores protocol version + eval sha]` |
| Eval pins engine at 6d81bbb1, which has no `changelog()` (SP01 adds it) | `[verified: pyproject.toml:11-12; uv.lock "onolys-engine" 0.1.0]` |
| Global scores/reasons only reach UI via a 50-row paged `/reasoning` feed, no tips | `[verified: reports_routes.py:106-146; ParsedRun has no tips: summary/run_report.py:44-55]` |
| No per-session agreement overview; clicking into a session is blind | brainstorm PR 4 |
| Line reasons only in click popup | `[verified: web/src/compare/line/LinePopup.tsx (Snippets); LaneTable.tsx cells show codes only]` |

## Goals / Non-Goals
Goals: brainstorm PR 4 as locked. Non-goals: engine/metric maths, non-MITI Global/per-line (ADHD later), editing changelog from eval, showing human reasons/notes inline (popup keeps them), tips filtering by global, migration of old runs.

## Requirements
**R1 engine_identity + pin.** `runs/versions.py:engine_identity() -> {engine_version: int, engine_git_sha: str}`: SP04 changes only the `engine_version` body to `onolys_engine.engine_version()` (SP01); SP03 already returns an int (minor of `0.N.0`) and the sha (`vcs_info.commit_id` of the installed dist's `direct_url.json`, required `str`, no fallback). Called only at run creation/re-run (SP03 unchanged). Run docs already store the int, so no purge; web renders `engine-v{N}` and sha (short, full in tooltip/details). Bump both `rev`s (`onolys-engine`, `onolys-api`) from `6d81bbb1` to onolys main tip after SP01 merges, `uv lock --upgrade-package onolys-engine --upgrade-package onolys-api`; re-grep eval for `not_official_miti_coding|citation|reflection_before_client_speech` (SP01: none in code), run affected tests. Deploy smoke (`deploy-eval.yml:153`; the sha-equals-pyproject-rev assertion is SP03's) additionally asserts `engine_version() >= 2`.
**R2 Runs page.** SP03 R8 already has the "engine version" column; SP04 only formats it (`engine-vN`, sha tooltip). Compare labels disambiguate on `engine-vN` (SP03 R9 rule).
**R3 Changelog dialog.** In compare, when selected runs have >1 distinct `engine_version`, `ComparisonHeader` shows chip "Engine differs: engine-v1 to engine-vN" (example) + button "Show changes" opening `EngineChangesDialog`. Range = (min, max] over selected runs. Dialog: `Select` (from `@onolys/common`) listing each version in range newest first plus "All changes" (default); body = entries with `[Engine]`/`[Protocol]` tag chips, date, text. Same-version runs: no chip. Runs on a version missing from the installed engine's changelog (should not occur) show the entries found plus a note.
**R4 Changelog route.** `GET /v1/engine/changelog?after=a&upto=b` -> `{installed:N, entries:[{version,date,lines:[{tag,text}]}]}` from `onolys_engine.changelog()`, filter `a < v <= b`; 422 if `a>=b` or non-int. Auth like other routes.
**R5 Global view.** New tab `global` appended in web beside Line view (not YAML; bespoke like Line view). Controls: session select (`All` or one; shares URL `session` with Line view), runs = the shared picker (chips toggle ids in the URL `runs`, up to 4, no 3-cap; SP03: combo key = run id), global filter chips `cct, sst, partnership, empathy` (default all four; URL `globals`). Narrow screens (design rule 1): the session x globals score matrix and the Human + run score table use common `DataTable` (low-priority run columns hide <1000px, cards <760px, Human and the first run stay); per-run reasons/tips are stacked blocks that wrap, no side-by-side columns. Content per session: table of Human + one column per run (score per repeat, e.g. `3 / 4`), rows = chosen globals; under it per run: each chosen global's reason (+ verified evidence quotes) per repeat, then that run's tips (rank, title, item, observation, quote, alternative, why it matters). In "All": score matrix first (sessions x globals), per-session reasons/tips in collapsed sections. Non-MITI-global runs: n/a with reason. Route `GET /v1/compare/globals?runs=&session=<sid|all>&globals=` -> `{sessions:[{session_id, human:{gid:int}, runs:{run_key:[{repeat, globals:{gid:int}, reasons:{gid:{reason,withheld,evidence[]}}, tips:[...]}]}}]}`; unsupported key -> 422 `invalid_filter`; transcript-changed sessions skipped like `session_lines`.
**R6 Tips parsing.** `ParsedRun.tips: tuple[onolys_engine.Tip, ...]` filled in `_parse_common` with `Tip.model_validate(raw)` from `body["tips"]`, using the engine's public `Tip` [verified: `onolys_engine/public.py` imports and exports `Tip` from `.report.base`; fields title?, rank, item_id, observation, quote{turn_id,start,end,text}, alternative, why_it_matters] (rules 5, 17, 11: no eval copy of the shape). A malformed tip is a visible failure: the parse raises with the run id and tip index (run shown as unreadable in compare), never a silent drop or partial list. Web types for tips come from the route payload.
**R7 Per-line table.** Collapsible "Agreement by session" panel at the top of Line view. Rows: each session + `All`; columns Human | each selected run; cell = `line_accuracy` % and `n lines` (`aligned`), Human column = `n` human-coded clinician lines (reference). Click row -> `session=<sid>` (All row -> `session=all`, SP02 R7); current row highlighted. Narrow screens (design rule 1): the panel is common `DataTable` with Human + up to 4 run columns: session and the first run column stay, other run columns are low priority (hidden <1000px), cards <760px (each card lists every run's value). Route `GET /v1/compare/line-table?runs=` -> `{rows:[{session_id|"all", human:{aligned}, runs:{key:{value,aligned,na?}}}]}`. Per-session cell = `compute_line_metrics([session], combos, codes, dataset)` `.combos[key].line_accuracy/.aligned`; All row = existing `line_result(data)` (paired cohort, session-balanced, same number as Overview `line_accuracy`). No new maths; `metrics/line_table.py` is composition only. Runs without line output show `no line output`; no human labels -> panel hidden with the existing `missing` note. MITI only; code constant `LINE_TABLE_EVALUATION = DEFAULT_EVALUATION`, no YAML.
**R8 Inline reasons.** `session_lanes` gains `reasons[turn_id]` per combo: list per repeat of `[{code, rationale, quote, withheld}]` (from `run.parsed.instances` + `rationales`; reuses `_snippet` shape). `LaneTable` renders under each combo chip a muted line `code: reason` (repeat-prefixed `r1`, `r2` when repeats>1). ONE rule: `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` is defined here, up front, in eval `constants.py` (ids unknown to `EVALUATION_IDS` until SP05c/05d register them are harmless; SP05c/05d add only tests, no edits to the tuple). For a run whose evaluation is in it, a line shows a quote-only line: `code: "quote"` (for `miti-parts` the part text quote), with no "reason withheld" text and no empty reason slot; the Global view does the same (R5 `reasons` carry the quote only, `withheld` is not emitted). For every other evaluation an empty rationale prints "reason withheld". `LineFilters` gets a "Show reasons" switch (default on, local state); it is shown only when at least one selected run's evaluation is not in the tuple (no switch noise for quote-only runs). Popup unchanged. Flows through SP02's "All" payload because it uses the same builder.

## Architecture
```
engine_identity()  --run create--> run doc {engine_version:int, engine_git_sha}
GET /v1/engine/changelog -> onolys_engine.changelog()   (installed pin holds all older entries)
compare header: runs' engine_version set -> Dialog(range) -> /engine/changelog
GET /v1/compare/{globals,line-table}?runs=  -> CompareLoader (SP03) -> ParsedRun(+tips) / compute_line_metrics
LaneTable <- session_lanes(..., reasons)
```
New backend modules load through the SP03 compare loader (no new storage, no new indexes).

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Version storage | Int N (`engine-vN` on display) | String `0.N.0`; both | SP01 contract; ints range-compare trivially; one value |
| 2 | Changelog source | Backend route over installed `changelog()` | Bundle copy in web; read file | Engine owns format+parser (SP01 D6); no copy to drift; newest install has all history |
| 3 | Changelog UI | Dialog from header chip (`@onolys/common` Dialog+Select) | Docked side panel | Common has no sheet (rule 15); design rule 2 puts details in a popup |
| 4 | Range | (min, max] over all selected runs | Pairwise | One panel for 2-4 runs |
| 5 | Sha source | `direct_url.json` `vcs_info`, no fallback code, required `str` | Env `ENGINE_GIT_SHA` stamped at build | Rule 16; SP03's smoke assertion proves presence; if it fails fix the install |
| 12 | Tips type | Engine public `Tip.model_validate`; malformed tip fails the parse visibly | Eval dataclass; drop bad tips | Rules 5, 11, 17; silent drop hides engine/report drift |
| 13 | Reasonless evaluations | `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` defined now; quote-only line | `()` now, later appends | One rule in one place; 05c/05d add tests only |
| 6 | Global view data | Each run's stored report via new route | Reuse `/reasoning` | Needs scores+tips, not paged snippets |
| 7 | Global view models | Shared combo picker, no separate selector | Own multi-select | Owner: one picker everywhere (SP02 R5) |
| 8 | Tips | Shown whole per run, not filtered by global | Filter on `item_id` | Tips target behaviours too; filtering hides them |
| 9 | Per-line table home | Top of Line view | Own tab | Clicking a row lands in the view below it; no extra tab |
| 10 | All row | Existing paired-cohort `line_result` | Mean of rows | Matches Overview number; zero new maths |
| 11 | Inline reasons | On by default, switch to hide | Always on; clamp | Reasons are the point; hide for dense reading |

## Manual steps
None owner-only (see owner-actions.md; nothing assigned to SP04). Agent: after SP01 merges, take its merge sha as the pin. No purge at SP04 deploy: SP03 already stores `engine_version` as int. SP03 and SP04 may deploy separately.

## Risks / Open Questions
- [RESOLVED: smoke assertion in deploy (SP03); no `ENGINE_GIT_SHA` build-arg, no fallback code] `direct_url.json` `vcs_info` in the uv `--no-editable` Docker install. Evidence: uv git installs write it locally `[verified: onolys_engine dist-info in an eval venv]`.
- [RESOLVED: default — no cap, one request, collapsed render; revisit with real data] Size of Global "All" payload.
- [RESOLVED: default — bump to onolys main tip at coding time; extra entries just appear in changelog; fix eval fixtures only if tests break] Pin target.
- [RESOLVED: default — show every repeat, labelled; no averaging of reasons (scores show per repeat, no mean)] Repeats >1 in Global/line reasons.
- [RESOLVED: SP05c O1 (owner)] `miti-parts` has no rationale; its tips/reasons cite the part's own text as the quote, so no "reason withheld" (R8).
- [RESOLVED: SP03 R8] Runs-page version column already listed there; SP04 formats only.
- [DEFERRED] Non-MITI Global/per-line (ADHD); human reasons inline.

## Acceptance Criteria
- Pyproject + lock pin new rev for both onolys deps; `from onolys_engine import changelog, engine_version` works in eval venv; no code reads removed report fields.
- New run doc has `engine_version == onolys_engine.engine_version()` (int) and a 40-hex `engine_git_sha` (str, never null) equal to the pin; deploy smoke asserts it (sha: SP03, version >= 2: SP04).
- A tip with a missing/invalid field makes the run parse fail with a visible error naming run and tip (test); valid tips round-trip as `onolys_engine.Tip`.
- Global matrix, per-line table (4 run columns) and lane table with inline reasons: low-priority columns hide <1000px and cards <760px, no horizontal scroll (responsive test + `overflowGuard`).
- `GET /v1/engine/changelog?after=1&upto=3` returns v2 and v3 only; `after>=upto` -> 422.
- Compare of runs on v1 and v3: chip and dialog list v3 and v2 (not v1), tags shown, dropdown selects one; same-version runs: no chip.
- Global view: session `All` and single session, models 1-4, one or four globals; Human column and per-repeat scores match `session_lines.globals`; reasons and tips from stored report shown; run with null global -> n/a.
- Line table: per-session cell values equal `line_accuracy` of that session alone; `All` equals Overview `line_accuracy` for the same combos; row click sets `session` and shows lanes; no-line-output run shows the note.
- Line view: every combo cell with an instance shows its reason; empty rationale shows "reason withheld" only for evaluations not in `EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")` (those show the quote only, no withheld text, no switch when all selected runs are such; test with those ids); switch hides all reasons; popup still opens.
- Tests (changed code only): `test_versions`, changelog route, `run_report` tips parse, `line_table`, `session_lanes` reasons, globals route; web `EngineChangesDialog`, `GlobalView`, `LineTable`, `LaneTable`, `compareUrl` (`globals` key).
