# Synthetic compare fixtures (SP06)

All data here is SYNTHETIC, invented for offline tests. No dataset transcript, quote, gold label,
audio or provider output is copied. Every transcript line reads "Synthetic clinician turn N." or
"Synthetic client turn N."; rationales, reasons and tips are placeholder sentences.

Regenerate: `uv run --no-sync --package onolys-eval python fixtures/compare/builder.py`
(a test fails if the committed `*.json` drift from `builder.py`).

Each `<scenario>.json` is the native engine x combo grid of one eval run: group fields (`eval_run_id`,
`name`, `dataset_id`, `status`, `cancelled_at`, `repeats`, `change_goal`, `language`), `engines`,
`combos` (model, tier, effort, litellm_id), `sessions` (title, coded span, transcript, gold),
`cells` (one recorded outcome each, with the `engines` that recorded it, report inline) and `prices`.
MITI reports are the minimal subset the compare code reads (behaviours, globals, instances), not
the full `report.schema.json`.

| Scenario | Covers |
|---|---|
| counts_golden | human question 10, repeats 8/10/12 (miss 1.33); second session miss 2 (off 1.67, n 2, 3 repeats); global buckets same/off1/off2plus; oneshot combo; retried attempt |
| annomi_partial | AnnoMI-style partial labels (question, sr, cr, gi), no globals; SR=3 CR=1 Q=2; repeat with Question 0; human Question 0; one code per line |
| lines | multi-code turns on both sides, repeat disagreement, turn outside coded span, withheld rationale, oneshot without lines |
| twelve_sessions | 12 sessions x 3 combos, one combo failed in one session (11 paired of 12), real zeros, retry, unpriced model |
| cancelled_partial | cancelled after 4 of 12 sessions, one combo missing in session 4; status partial |
| no_labels_hlqc / no_labels_phac | gold with no counts/globals/line labels (HLQC keeps a quality label) |
| no_completed | no done run (failed + cancelled) |
| running | not finished (done, running, queued) |

`builder.scale()` generates 498 runs in memory (not committed). The backend size/timing test
uses `builder.scale(n_sessions=499, combos=("A",))` for exactly 499 saved runs, checks the
overview stays below 1.5 MB without rationale text, verifies the projection cache hit, and
prints cold compute time against an advisory 5 second offline budget. Real cold loading
after deployment remains an owner measurement.
Backend tests seed each scenario into the real stores through `backend/tests/helpers/compare_seed.py`
(same functions as the scheduler and cell worker) and read it back through the real
`ServiceEvalRunSource`. Each scenario is an engine x combo grid: `engines` x `combos`, and each entry
of `cells` lists the `engines` that recorded it.
