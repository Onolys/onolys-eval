"""Offline projection-loader/cache checks using the saved synthetic compare fixture."""
import importlib.util
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from onolys_eval.summary.transcript_view import TranscriptChanged

from onolys_eval_backend.compare_cache import CompareCache
from onolys_eval_backend.compare_load import CompareLoader, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.costs import PriceBook, estimate_route_cost

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "compare"
spec = importlib.util.spec_from_file_location("compare_fixture_fakes", FIXTURES / "fakes.py")
fakes = importlib.util.module_from_spec(spec)
# Dataclasses look up their module while importing.

sys.modules[spec.name] = fakes
spec.loader.exec_module(fakes)


@pytest.fixture
def setup():
    scenario = json.loads((FIXTURES / "counts_golden.json").read_text())
    source = fakes.FakeEvalRunSource(scenario)
    return scenario, source, CompareLoader(source, PriceBook(scenario["prices"]))


def test_load_projects_and_bounds_reads_and_hits_cache(setup):
    scenario, source, loader = setup
    rid = scenario["eval_run"]["eval_run_id"]
    loaded = loader.load(rid)
    assert len(loaded.runs) == 12  # earlier failed attempt is retained only in attempts
    assert len(loaded.attempts) == 13
    assert len(loaded.sessions) == 2
    assert all(r.parsed.status == "ok" for r in loaded.runs)
    assert all("source" not in s.gold.to_dict() for s in loaded.sessions.values())
    assert sum(c[0] == "transcript" for c in source.calls) == 2
    before = len(source.calls)
    assert loader.load(rid) is loaded
    assert [c[0] for c in source.calls[before:]] == ["eval_run", "cells"]


def test_gold_hash_reverified(setup):
    scenario, _, loader = setup
    next(iter(scenario["gold"].values()))["counts"]["question"] += 1
    with pytest.raises(GoldHashMismatch):
        loader.load(scenario["eval_run"]["eval_run_id"])


def test_transcript_change_is_explicit_and_does_not_block_saved_counts(setup):
    scenario, _, loader = setup
    sid = next(iter(scenario["transcripts"]))
    scenario["transcripts"][sid]["sha256"] = "changed"
    loaded = loader.load(scenario["eval_run"]["eval_run_id"])
    assert loaded.runs[0].parsed.counts
    with pytest.raises(TranscriptChanged):
        loaded.sessions[sid].require_turns()


def test_reject_oversized_source_before_loading_documents(setup):
    scenario, source, loader = setup
    loader.max_runs = 1
    with pytest.raises(ReadLimitExceeded):
        loader.load(scenario["eval_run"]["eval_run_id"])
    assert not any(c[0] in {"report", "gold", "transcript", "run_doc"} for c in source.calls)


def test_cache_ttl_invalidation_order_and_lru():
    now = [0.0]
    cache = CompareCache(max_entries=2, clock=lambda: now[0])
    cells = [{"run_id": "a", "status": "running", "ended": None}]
    cache.put("r", cells, "running", "projection")
    now[0] = 9.9
    assert cache.get("r", cells, "running") == "projection"
    now[0] = 10.0
    assert cache.get("r", cells, "running") is None
    cache.put("r", cells, "done", "stable")
    now[0] = 100000
    assert cache.get("r", list(reversed(cells)), "done") == "stable"
    for field, value in [("status", "done"), ("ended", "later"), ("run_id", "b")]:
        changed = deepcopy(cells)
        changed[0][field] = value
        assert cache.get("r", changed, "done") is None
    assert cache.get("other", cells, "done") is None
    cache.put("second", cells, "done", 2)
    cache.get("r", cells, "done")
    cache.put("third", cells, "done", 3)
    assert cache.get("second", cells, "done") is None
    assert cache.get("r", cells, "partial") is None


def test_route_cost_uses_pinned_model_and_reported_zero():
    prices = PriceBook({"model/a": {"input_usd_per_million": 2, "output_usd_per_million": 4}})
    doc = {"route_snapshot": {"route": {"litellm_id": "model/a"}},
           "usage": {"input_tokens": 1000000, "output_tokens": 500000}}
    assert estimate_route_cost(prices, doc).cost_usd == 4
    doc["usage"]["cost_usd"] = 0
    doc["route_snapshot"]["route"]["litellm_id"] = "unknown"
    assert estimate_route_cost(prices, doc).cost_usd == 0
    del doc["usage"]["cost_usd"]
    assert estimate_route_cost(prices, doc).cost_usd is None


def test_loader_running_ttl_and_run_change_reload_saved_documents(setup):
    scenario, source, _ = setup
    clock = [0.0]
    loader = CompareLoader(source, PriceBook(scenario["prices"]),
                           CompareCache(clock=lambda: clock[0]))
    group = scenario["eval_run"]
    group["status"] = "running"
    first = loader.load(group["eval_run_id"])
    clock[0] = 9
    assert loader.load(group["eval_run_id"]) is first
    clock[0] = 10
    second = loader.load(group["eval_run_id"])
    assert second is not first
    scenario["cells"][0]["ended"] = "2026-11-21T10:32:10Z"
    assert loader.load(group["eval_run_id"]) is not second
    assert sum(c[0] == "gold" for c in source.calls) == 6


def test_lines_reverify_transcript_even_after_terminal_cache_hit(setup):
    scenario, _, loader = setup
    rid = scenario["eval_run"]["eval_run_id"]
    loaded = loader.load(rid)
    sid = next(iter(loaded.sessions))
    assert loader.session_turns(loaded, sid)
    scenario["transcripts"][sid]["sha256"] = "changed-after-cache"
    assert loader.load(rid) is loaded
    with pytest.raises(TranscriptChanged):
        loader.session_turns(loaded, sid)


def test_service_source_rejects_oversized_plan_before_reading_run_docs():
    from types import SimpleNamespace

    from onolys_eval_backend.compare_load import ServiceEvalRunSource

    doc = {"sessions": {"s": {}}, "combos": [{}], "engines": ["miti"], "repeats": 500}
    services = SimpleNamespace(repository=SimpleNamespace(get_run=lambda _: doc))
    with pytest.raises(ReadLimitExceeded):
        ServiceEvalRunSource(services).eval_run("r")


def test_service_source_normalizes_sp05_group_and_resolves_saved_gold(monkeypatch):
    from types import SimpleNamespace

    from onolys_eval_backend import compare_load

    sha = "a" * 64
    raw = {"name": "saved", "input": {"dataset_id": "annomi"}, "status": "done",
           "sessions": {"s": {"dataset_session_id": "ds", "transcript_sha256": "t"}},
           "combos": [{}], "engines": ["miti"], "repeats": 1,
           "saved_config": {"resolved_combos": {"ck": {"route": {"litellm_id": "provider/model"}}}},
           "done_units": 7, "total_units": 9, "skipped_units": 1}
    cell = {"sid": "s", "gold_ref": {"sha256": sha}, "run_id": "run"}
    monkeypatch.setattr(compare_load.eval_view, "list_cells", lambda *args: [cell])
    monkeypatch.setattr(compare_load, "plan_cells", lambda doc: [
        {"combo_key": "ck", "combo": {}, "engine": "miti"}])
    reads = []
    services = SimpleNamespace(
        config=SimpleNamespace(eval_owner_uid="owner"),
        repository=SimpleNamespace(get_run=lambda _: raw),
        blobs=SimpleNamespace(get_bytes=lambda path: reads.append(path) or b'{"counts": {}}'))
    source = compare_load.ServiceEvalRunSource(services)
    group = source.eval_run("r")
    assert group["dataset_id"] == "annomi"
    assert group["progress"] == {"done_units": 7, "total_units": 9, "skipped_units": 1}
    assert group["sessions"][0]["transcript_sha256"] == "t"
    assert group["combos"][0]["litellm_id"] == "provider/model"
    assert source.gold(sha) == {"counts": {}}
    assert reads == [f"gold/{sha}.json"]
    with pytest.raises(GoldHashMismatch):
        source.gold("../../outside")


def test_service_source_missing_blobs_are_source_not_found(tmp_path):
    from types import SimpleNamespace

    from onolys_api.data.local_blobs import LocalBlobStore
    from onolys_eval.summary.source import SourceNotFound

    from onolys_eval_backend.compare_load import ServiceEvalRunSource

    session = SimpleNamespace(transcript_ref=SimpleNamespace(path="transcripts/gone.json"))
    services = SimpleNamespace(blobs=LocalBlobStore(tmp_path / "blobs"),
                               repository=SimpleNamespace(get_session=lambda _: session))
    source = ServiceEvalRunSource(services)
    with pytest.raises(SourceNotFound):
        source.transcript("s")
    with pytest.raises(SourceNotFound):
        source.gold("a" * 64)


def test_service_source_separates_engine_cross_product(monkeypatch):
    from types import SimpleNamespace

    from onolys_eval_backend import compare_load

    raw = {"status": "done", "sessions": {"s": {}}, "repeats": 1,
           "combos": [{"model": "m", "tier": "t", "effort": "low"}],
           "engines": ["miti", "oneshot-single"],
           "saved_config": {"resolved_combos": {"m/t/low": {"route": {"litellm_id": "p/m"}}}}}
    monkeypatch.setattr(compare_load.eval_view, "list_cells", lambda *args: [
        {"sid": "s", "engine": e, "combo_key": "m/t/low", "repeat": 1, "attempt": 0,
         "run_id": e, "status": "done"} for e in raw["engines"]])
    services = SimpleNamespace(config=SimpleNamespace(eval_owner_uid="owner"),
                               repository=SimpleNamespace(get_run=lambda _: raw))
    source = compare_load.ServiceEvalRunSource(services)
    group = source.eval_run("r")
    assert len(group["combos"]) == 2
    assert len({c["combo_key"] for c in group["combos"]}) == 2
    from onolys_eval.metrics.operations import final_attempts
    assert len(final_attempts(source.cells("r"))) == 2


def _compare_data(name, combos=None):
    from onolys_eval_backend.compare_load import load_compare_data
    scenario = json.loads((FIXTURES / f"{name}.json").read_text())
    prices = PriceBook(scenario["prices"])
    loader = CompareLoader(fakes.FakeEvalRunSource(scenario), prices)
    return scenario, lambda c=combos: load_compare_data(
        loader, prices, scenario["eval_run"]["eval_run_id"], c)


def test_compare_data_selects_combos_and_builds_shared_parts():
    scenario, load = _compare_data("counts_golden")
    all_keys = [c["combo_key"] for c in scenario["eval_run"]["combos"]]
    data = load()
    assert data.keys == all_keys
    assert [c["combo_key"] for c in data.combos] == all_keys
    assert set(data.ops) == set(all_keys)
    assert data.common["eval_run_id"] == scenario["eval_run"]["eval_run_id"]
    assert data.common["has_human"] is True
    assert len(data.sessions) == 2
    one = load(all_keys[0] + "," + all_keys[0])  # repeated keys collapse
    assert one.keys == all_keys[:1]
    assert [c["combo_key"] for c in one.common["combos"]] == all_keys[:1]


@pytest.mark.parametrize("name,combos,status,code", [
    ("counts_golden", "unknown", 422, "invalid_combos"),
    ("running", None, 409, "not_finished"),
    ("no_completed", None, 409, "no_completed_runs"),
])
def test_compare_data_errors_carry_status_and_code(name, combos, status, code):
    from onolys_eval_backend.compare_load import CompareError
    _, load = _compare_data(name, combos)
    with pytest.raises(CompareError) as err:
        load()
    assert (err.value.status, err.value.code) == (status, code)


def test_compare_data_not_found_and_gold_changed():
    from onolys_eval.summary.source import SourceNotFound

    from onolys_eval_backend.compare_load import CompareError, load_compare_data
    scenario = json.loads((FIXTURES / "counts_golden.json").read_text())
    source = fakes.FakeEvalRunSource(scenario)
    prices = PriceBook(scenario["prices"])
    rid = scenario["eval_run"]["eval_run_id"]
    source.eval_run = lambda _rid: (_ for _ in ()).throw(SourceNotFound(_rid))
    with pytest.raises(CompareError) as err:
        load_compare_data(CompareLoader(source, prices), prices, rid, None)
    assert (err.value.status, err.value.code) == (404, "not_found")
    scenario = json.loads((FIXTURES / "counts_golden.json").read_text())
    next(iter(scenario["gold"].values()))["counts"]["question"] += 1
    source = fakes.FakeEvalRunSource(scenario)
    with pytest.raises(CompareError) as err:
        load_compare_data(CompareLoader(source, prices), prices, rid, None)
    assert (err.value.status, err.value.code) == (409, "gold_changed")


def test_compare_data_unmet_needs():
    _, load = _compare_data("counts_golden")
    data = load()
    assert data.unmet("human_counts") is None
    assert data.unmet("human_globals") is None
    with pytest.raises(ValueError, match="unknown need"):
        data.unmet("nope")
    _, load = _compare_data("no_labels_phac")
    data = load()
    assert data.unmet("human_counts") == "not labeled in this dataset"
    assert data.unmet("human_lines") == "no human line labels"


def test_compare_data_feeds_the_registry(monkeypatch):
    from onolys_eval.metrics import registry
    from onolys_eval.metrics.registry import MetricResult, Row, metric, run_metric
    monkeypatch.setattr(registry, "METRICS", {})

    @metric("human_total", better="higher", needs=("human_globals",))
    def human_total(data, combos):
        return MetricResult([Row("human_total", c, value=1) for c in combos])

    _, load = _compare_data("no_labels_phac")
    data = load()
    rows = run_metric("human_total", data, data.keys).rows
    assert [r.na for r in rows] == [{"reason": "not labeled in this dataset"}] * len(data.keys)
