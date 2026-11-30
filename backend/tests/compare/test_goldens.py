"""Snapshot goldens: the per-session line payloads served today, on every saved synthetic scenario.

Floats are rounded to a fixed number of places and dict keys are sorted by the snapshot library,
so the files are stable. Refresh deliberately with `--snapshot-update`.
"""
import pytest
from compare.data import SCENARIOS
from helpers.app import AUTH, client
from helpers.snapshots import ignore_elapsed_s, round_floats
from syrupy.extensions.json import JSONSnapshotExtension


@pytest.fixture
def snap(snapshot):
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.fixture
def served(compare_world):
    """GET helper over one scenario, plus its session ids in saved order."""
    def make(name):
        seeded = compare_world.shared(name)
        c = client(services=seeded.services)
        base = "/v1/compare"

        def get(sid):
            response = c.get(base + "/lines", headers=AUTH, params={
                "runs": ",".join(seeded.keys[:4]), "session": sid})
            return {"status": response.status_code, "body": response.json()}

        return get, seeded
    return make


@pytest.mark.parametrize("name", SCENARIOS)
def test_session_lines_match_golden(served, snap, name):
    get, seeded = served(name)
    lines = {label: get(sid) for sid, label in seeded.labels.items()}
    assert lines == snap(exclude=ignore_elapsed_s, matcher=round_floats)
