# Backend integration fixtures

Run the compare and scheduler checks from the repo root with the Firebase CLI:

```bash
firebase emulators:exec --only firestore,auth --project demo-test \
  'uv run --no-sync --package onolys-eval-backend pytest backend/tests/compare backend/tests/scheduler --strict-markers'
```

Compare scenarios write dataset manifests, transcripts and gold to the local blob store. Run
creation imports and pins those inputs with `ensure_session`. Each queued run goes through the
scheduler and `CellWorker` with the installed engine and its public `FixtureClient`. The scripted
LLM replies carry synthetic evidence and usage. The worker and scheduler write the reports,
progress, cancellation and usage to the Firestore emulator.

The projected examples from `fixtures/compare` predate production run creation. The backend
adapter gives MITI enough turns and volleys to keep the intended counts scorable, and uses
distinct quotes for multiple codes on one turn. Two-repeat examples use three repeats, with
the second reply scripted again for the third. A historical failed-then-done attempt becomes
a transport retry of one cell. Terminal provider errors use the engine's typed LLM errors.
The engine determines actual call counts, quote locations, rationale rendering and any rule
caps. Snapshot checks omit the worker's monotonic `elapsed_s`, while the scenario dates still
exercise reported run duration.

The read-only compare tests share immutable seeds in a dedicated emulator project. Mutable
tests pin their own dataset inputs and run documents. Two interrupted scenarios control
provider capacity to cancel before admission. The running scenario stops its worker at the
LLM request and leaves the later cell queued.

Tests that intentionally inspect a state the current write path cannot produce still operate
on stored state after seeding:

- `compare_edits.add_attempt` adds a second terminal attempt with a malformed report.
- `repeat_gap` expands a three-repeat launch to a five-slot record with a cancelled and a
  missing slot, and trims the comparison run to two slots.
- Compare corruption tests edit saved reports, timestamps, pinned inputs, or counters to
  exercise malformed or stale reads.
- `helpers/read_runs.py` builds lean, orphaned or mismatched cells for read-path edge cases.
  `helpers/native.py` inserts individual cells for worker claim and fencing tests.
