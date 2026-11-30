"""The web report fixtures are the real `/reports/{tab}` responses for the `lines` scenario
(its two MITI combos).

`pytest tests/test_web_fixtures.py` fails when a fixture drifts from the backend;
`UPDATE_WEB_FIXTURES=1 pytest tests/test_web_fixtures.py` rewrites them (a deliberate refresh).
"""
import json
import os
from pathlib import Path

import pytest
from helpers.app import AUTH, client

FIXTURES = Path(__file__).resolve().parents[2] / "web/src/compare/fixtures"
# fixture file -> report tab id
# The two MITI combos keep the fixtures small; the scenario also holds two oneshot combos.
COMBOS = "miti|claude/synthetic-large/low,miti|openai/synthetic-mid/low"
TABS = {"report-overview": "overview", "report-deep-dive": "deep-dive",
        "report-analysis": "more-analysis"}


def dump(body):
    return json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


@pytest.mark.parametrize("fixture,tab", TABS.items())
def test_web_report_fixture_matches_backend(compare_world, fixture, tab):
    seeded = compare_world.shared("lines")
    response = client(services=seeded.services).get(
        f"/v1/eval-runs/{seeded.eval_run_id}/reports/{tab}", params={"combos": COMBOS}, headers=AUTH)
    assert response.status_code == 200
    path = FIXTURES / f"{fixture}.json"
    if os.environ.get("UPDATE_WEB_FIXTURES"):
        path.write_text(dump(response.json()))
    assert json.loads(path.read_text()) == json.loads(dump(response.json()))
