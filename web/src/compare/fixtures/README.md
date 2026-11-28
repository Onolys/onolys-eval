# Compare response fixtures

`overview.json`, `deepDive.json`, `analysis.json`, `reasoning.json`, `lines.json`, `turn.json` are
actual `compare_routes.py` responses, generated offline from `fixtures/compare/lines.json` using
`backend/tests/test_compare_routes.py`'s `routes` fixture and its fake saved-document source.

`report-overview.json`, `report-deep-dive.json`, `report-analysis.json` are the matching
`GET /v1/eval-runs/{id}/reports/{report}` responses (`{title, sections, meta}`) from the same
scenario, served by the real reports endpoint and its shipped `reports/*.yaml`. Regenerate them
after changing a report or a metric. No external service or model was called; the text is synthetic.
