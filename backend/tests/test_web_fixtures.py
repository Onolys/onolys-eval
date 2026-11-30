"""The web fixtures record compare responses from the synthetic 'lines' scenario.

Run under the Firestore emulator. Set UPDATE_WEB_FIXTURES=1 to deliberately refresh them.
"""
import json
import os
from pathlib import Path

import pytest
from helpers.app import AUTH, client

FIXTURES = Path(__file__).resolve().parents[2] / "web/src/compare/fixtures"
ENDPOINTS = {
    "report-overview": "reports/overview",
    "report-deep-dive": "reports/deep-dive",
    "report-analysis": "reports/more-analysis",
    "reasoning": "reasoning",
    "lines": "lines",
    "turn": "turn",
}


@pytest.mark.parametrize("fixture,endpoint", ENDPOINTS.items())
def test_web_fixture_matches_backend(compare_world, fixture, endpoint):
    seeded = compare_world.shared("lines")
    run_ids = [seeded.key("miti", "A"), seeded.key("miti", "B")]
    params = {}
    if fixture in {"lines", "turn"}:
        run_ids[1] = seeded.key("oneshot-single", "B")
        params["session"] = seeded.items[0]
    if fixture == "turn":
        params["turn_id"] = "t3"

    response = client(services=seeded.services).get(
        f"/v1/compare/{endpoint}", params={**params, "runs": ",".join(run_ids)}, headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    path = FIXTURES / f"{fixture}.json"
    if os.environ.get("UPDATE_WEB_FIXTURES"):
        path.write_text(json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    assert json.loads(path.read_text()) == body
