"""Largest-run payload and cold-compute regression over the real stores (emulator and local blobs)."""
from time import perf_counter

from compare import builder
from helpers.app import AUTH, client
from helpers.compare_edits import RecordingSource

from onolys_eval_backend.compare import request as compare_request
from onolys_eval_backend.compare.source import ServiceEvalRunSource


def test_499_runs_payload_cache_and_cold_timing(isolated_world, monkeypatch):
    scenario = builder.scale(n_sessions=499, combos=("A",)).to_dict()
    assert len(scenario["cells"]) == 499
    seeded = isolated_world.seed(scenario)
    source = RecordingSource(ServiceEvalRunSource(seeded.services))
    monkeypatch.setattr(compare_request, "ServiceEvalRunSource", lambda services: source)
    c = client(services=seeded.services)
    path = f"/v1/eval-runs/{seeded.eval_run_id}/reports/overview"
    started = perf_counter()
    response = c.get(path, headers=AUTH)
    elapsed = perf_counter() - started
    assert response.status_code == 200
    assert len(response.content) < 1_500_000
    assert '"rationale"' not in response.text
    assert response.json()["meta"]["coverage"]["runs_done"] == 499
    choices = response.json()["meta"]["header"]["line_sessions"]
    assert len(choices) == 499
    assert all(set(row) == {"session_id", "matched_lines"} for row in choices)
    before = len(source.calls)
    assert c.get(path, headers=AUTH).json() == response.json()
    assert [call[0] for call in source.calls[before:]] == ["eval_run", "cells"]
    combo = seeded.keys[0]
    matched = c.get(f"/v1/eval-runs/{seeded.eval_run_id}/compare/line-matches",
                    params={"combo": combo, "code": "question", "metric": "question"},
                    headers=AUTH)
    assert matched.status_code == 200
    assert len(matched.json()["session_ids"]) <= 499
    assert len(matched.content) < 30_000
    assert all(call[0] in {"eval_run", "cells"} for call in source.calls[before:])
    print(f"499-run cold compute: {elapsed:.3f}s; overview: {len(response.content):,} bytes")
    # Every document is read from the emulator here, so this budget is a sanity bound; real
    # cold loading after deployment remains an owner measurement.
    assert elapsed < 120, f"Cold compute over the emulator took {elapsed:.3f}s"
