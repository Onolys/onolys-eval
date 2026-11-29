# Original tab measurements

`original_tabs.json.gz` losslessly stores measurements from the **original tab responses**, independently
of the report snapshots in `../__snapshots__/test_reports/`. The gzip header has a fixed
mtime and no filename. `original_tabs.sha256` verifies the decompressed bytes against
the original committed JSON (SHA-256 `2073118bef23a3a27cac93a63a2695ea0aa8854b0a432135e9164821959418e9`).
The loader checks this hash before decoding; compression changes no measurements. Normal tests and Syrupy's
`--snapshot-update` never write this reference. Do not regenerate it from live report output.

Source: `d7e337d329f30aec20e99a71486b15ae842ef2ad`, committed
2026-11-28 at 15:32:06 UTC (the original characterization commit, before metrics/report
replacement). The source paths are
`backend/tests/__snapshots__/test_compare_goldens/test_payload_matches_golden[<tab>-<scenario>].json`.
Each of the 10 actually captured scenarios has all three tabs: 24 successful payloads and
6 error payloads (`running` and `no_completed`). The PRD's proposed 14 scenarios were not
all captured; this reference makes no claim about uncaptured cases or real eval runs.

The test-only projections in `../helpers/report_tab_values.py` map the historical and
report shapes to the same measurements. The decompressed JSON keeps all old measured fields
used by these views, rather than duplicating presentation text, layout and headers in every
tab. It includes:

- Overview: count error, quality, cost/time/failure details and best flags, item misses,
  observed ranges, global miss buckets and within-one shares, human values, verdict claims.
- Deep dive: count/global cells, paired human counts, bias percentages, every session's
  repeated count totals and global ratings (including empty observations), full line
  accuracy/F1/per-code precision/recall/F1/confusion/multi-label values, rationale counts.
  Both sections that reuse global/line measurements are checked independently.
- Analysis: count error, cost frontier membership and prices, reliability levels/repeats
  and operations, pairwise wins/ties, interview errors/ranges, session lengths and baseline.
- Every applicable `n`, `of`, repeat count, code coverage, item cohort, exclusion and N/A
  reason; run coverage and the overview header remain checked too. Report item cohorts
  must also agree with the response metadata.

Only ordering and the effective skipped-combo N/A representation are normalized. The old
analysis tab omitted redundant Count-error fields for skipped combos; the canonical cell
retains its `off: null`, `n: 0` and exact reason. Old skipped reliability rows carried one
combo-wide reason plus unmeasured level/repeat placeholders. Reports expose the combo-wide
reason directly, so those placeholders are omitted on both sides; observed failure/time
values remain checked. The oneshot engine id is renamed (`oneshot:synthetic` is now `oneshot-single`), and oneshot runs now save counted instances like every evaluation, so their line lane, rationale counts and line repeat agreement are newly measured; `align_with_original` in `../helpers/report_tab_values.py` applies that rename and drops only those values for oneshot combos from both sides. Fields newly introduced by reports (for example the computed mean
on individual global-rating rows), display wording and layout are covered by the separate
report snapshots, not by an old-value equivalence claim. Floats use the original nine-place
snapshot precision.

To reproduce the unpacked reference from the historical snapshots, run from the repo root
(the generated JSON is an untracked verification file, not a replacement oracle):

```sh
.venv/bin/python - <<'PY'
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, 'backend/tests')
from helpers.report_tab_values import old_values

source = 'd7e337d329f30aec20e99a71486b15ae842ef2ad'
reference = {}
for report in ('overview', 'deep-dive', 'analysis'):
    for fixture in sorted(Path('fixtures/compare').glob('*.json')):
        name = fixture.stem
        path = ('backend/tests/__snapshots__/test_compare_goldens/'
                f'test_payload_matches_golden[{report}-{name}].json')
        payload = json.loads(subprocess.check_output(['git', 'show', f'{source}:{path}']))
        reference[f'{report}-{name}'] = old_values(payload, report)
Path('backend/tests/reference/original_tabs.json').write_text(
    json.dumps(reference, sort_keys=True, separators=(',', ':')) + '\n')
PY
```

Report snapshots use `CompactJSONSnapshotExtension`, which delegates filtering and
float matching to Syrupy before removing JSON whitespace. Their initial conversion
was checked value-for-value against the previous snapshot files; no snapshot values
were refreshed during this storage-format change.
