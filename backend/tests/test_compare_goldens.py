"""Snapshot goldens: the compare payloads served today, on every saved synthetic scenario.

Numbers must not move while the metric code is reorganised. Each payload below is what the
endpoint returns; floats are rounded to a fixed number of places and dict keys are sorted by
the snapshot library, so the files are stable. Refresh deliberately with `--snapshot-update`.
"""
import json
from types import SimpleNamespace

import pytest
from syrupy.extensions.json import JSONSnapshotExtension
from syrupy.matchers import path_type
from test_app import AUTH, client
from test_compare_load import FIXTURES, fakes

from onolys_eval_backend import compare_routes
from onolys_eval_backend.costs import PriceBook

SCENARIOS = fakes.SCENARIOS
FLOAT_PLACES = 9
round_floats = path_type(types=(float,), replacer=lambda data, _: round(data, FLOAT_PLACES))


@pytest.fixture
def snap(snapshot):
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.fixture
def served(monkeypatch):
    """GET helper over one scenario, plus the scenario's session ids in saved order."""
    def make(name):
        scenario = json.loads((FIXTURES / f"{name}.json").read_text())
        source = fakes.FakeEvalRunSource(scenario)
        monkeypatch.setattr(compare_routes, "ServiceEvalRunSource", lambda services: source)
        c = client(services=SimpleNamespace(prices=PriceBook(scenario["prices"])))
        base = f'/v1/eval-runs/{scenario["eval_run"]["eval_run_id"]}/compare'

        def get(path):
            response = c.get(base + path, headers=AUTH)
            return {"status": response.status_code, "body": response.json()}

        sids = [s["session_id"] for s in scenario["eval_run"]["sessions"]]
        return get, sids
    return make


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("endpoint", ["overview", "deep-dive", "analysis"])
def test_payload_matches_golden(served, snap, name, endpoint):
    get, _ = served(name)
    assert get("/" + endpoint) == snap(matcher=round_floats)


@pytest.mark.parametrize("name", SCENARIOS)
def test_session_lines_match_golden(served, snap, name):
    get, sids = served(name)
    lines = {sid: get(f"/sessions/{sid}/lines") for sid in sids}
    assert lines == snap(matcher=round_floats)
