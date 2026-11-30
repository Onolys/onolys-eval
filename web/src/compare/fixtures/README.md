# Compare response fixtures

These files record responses from the actual `/v1/compare` endpoints and the shipped
`reports/miti.yaml`, with the synthetic `fixtures/compare/lines.json` scenario seeded
into the Firestore emulator. Each request selects two saved runs using `runs=`.

- `report-overview.json`, `report-deep-dive.json`, `report-analysis.json` (the `more-analysis` tab) and
  `reasoning.json` select the two MITI runs.
- `lines.json` and `turn.json` select a MITI run and a oneshot run to cover a lane without line-level output.

Set `UPDATE_WEB_FIXTURES=1` and run `pytest backend/tests/test_web_fixtures.py` under the
Firestore emulator to refresh them. The same test verifies the committed responses when
the variable is unset.
