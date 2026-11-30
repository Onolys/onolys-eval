# Compare response fixtures

`reasoning.json`, `lines.json`, `turn.json` are actual `reports_routes.py` compare responses, generated offline from
`fixtures/compare/lines.json` using `backend/tests/test_reports_routes.py`'s `routes` fixture and its fake saved-document source.

`report-overview.json`, `report-deep-dive.json`, `report-analysis.json` (the `more-analysis` tab) are the matching
`GET /v1/eval-runs/{id}/reports/{tab}?combos=<the two MITI combos>` responses (`{title, sections, meta}`) from the same
scenario, served by the real reports endpoint and the shipped `reports/miti.yaml`. Regenerate them after changing a
report or a metric with `UPDATE_WEB_FIXTURES=1 pytest tests/test_web_fixtures.py` (backend, Firestore emulator);
without the variable that test fails when a fixture drifts. No external service or model was called; the text is synthetic.
