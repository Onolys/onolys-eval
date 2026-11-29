"""Snapshot goldens: the per-session line payloads served today, on every saved synthetic scenario.

Floats are rounded to a fixed number of places and dict keys are sorted by the snapshot library,
so the files are stable. Refresh deliberately with `--snapshot-update`. The original tab values
used by test_reports live in `reference/original_tabs.json.gz`; see `reference/README.md` for their
historical source and extraction procedure.
"""
import pytest
from compare.data import SCENARIOS
from syrupy.extensions.json import JSONSnapshotExtension
from syrupy.matchers import path_type
from test_app import AUTH, client

FLOAT_PLACES = 9
round_floats = path_type(types=(float,), replacer=lambda data, _: round(data, FLOAT_PLACES))


@pytest.fixture
def snap(snapshot):
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.fixture
def served(compare_world):
    """GET helper over one scenario, plus its session ids in saved order."""
    def make(name):
        seeded = compare_world.shared(name)
        c = client(services=seeded.services)
        base = f"/v1/eval-runs/{seeded.eval_run_id}/compare"

        def get(path):
            response = c.get(base + path, headers=AUTH)
            return {"status": response.status_code, "body": response.json()}

        return get, seeded
    return make


@pytest.mark.parametrize("name", SCENARIOS)
def test_session_lines_match_golden(served, snap, name):
    get, seeded = served(name)
    lines = {label: get(f"/sessions/{sid}/lines") for sid, label in seeded.labels.items()}
    assert lines == snap(matcher=round_floats)
