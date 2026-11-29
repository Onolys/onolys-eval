"""Projection loader, cache and compare-data checks over synthetic scenarios written to the
real stores (Firestore emulator and a local blob folder) and read with the real source."""
from copy import deepcopy
from datetime import UTC, datetime

import pytest
from compare.data import load_scenario
from helpers.compare_edits import (
    RecordingSource,
    change_gold,
    change_transcript,
    edit_cell,
    edit_group,
)
from onolys_eval.metrics.operations import final_attempts
from onolys_eval.summary.source import SourceNotFound
from onolys_eval.summary.transcript_view import TranscriptChanged

from onolys_eval_backend.compare.cache import CompareCache
from onolys_eval_backend.compare.data import load_compare_data
from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.compare.loader import CompareLoader
from onolys_eval_backend.compare.source import ServiceEvalRunSource
from onolys_eval_backend.costs import PriceBook, estimate_route_cost


def loader_over(seeded, cache=None):
    source = RecordingSource(ServiceEvalRunSource(seeded.services))
    return source, CompareLoader(source, seeded.services.prices, cache)


@pytest.fixture
def setup(compare_world):
    seeded = compare_world.shared("counts_golden")
    return (seeded, *loader_over(seeded))


@pytest.fixture
def mutable(isolated_world):
    seeded = isolated_world.seed(load_scenario("counts_golden"))
    return (seeded, *loader_over(seeded))


@pytest.mark.parametrize("name", [
    "counts_golden", "annomi_partial", "lines", "twelve_sessions", "cancelled_partial",
    "no_labels_hlqc", "no_labels_phac", "no_completed", "running"])
def test_every_scenario_is_a_native_engine_by_combo_grid(compare_world, name):
    seeded = compare_world.shared(name)
    source = ServiceEvalRunSource(seeded.services)
    group = source.eval_run(seeded.eval_run_id)
    scenario = seeded.scenario
    assert len(group["combos"]) == len(scenario["engines"]) * len(scenario["combos"])
    assert [c["combo_key"] for c in group["combos"]] == seeded.keys
    assert all(c["model"] and c["tier"] and c["engine"] in scenario["engines"]
               for c in group["combos"])
    cells = source.cells(seeded.eval_run_id)
    assert len(final_attempts(cells)) == len(seeded.sids) * len(seeded.plan)
    assert {c["combo_key"] for c in cells} == set(seeded.keys)


def test_load_projects_and_bounds_reads_and_hits_cache(setup):
    seeded, source, loader = setup
    rid = seeded.eval_run_id
    loaded = loader.load(rid)
    assert len(loaded.runs) == 24  # earlier failed attempts are retained only in attempts
    assert len(loaded.attempts) == 26
    assert len(loaded.sessions) == 2
    assert all(r.parsed.status == "ok" for r in loaded.runs)
    assert all("source" not in s.gold.to_dict() for s in loaded.sessions.values())
    assert sum(c[0] == "transcript" for c in source.calls) == 2
    before = len(source.calls)
    assert loader.load(rid) is loaded
    assert [c[0] for c in source.calls[before:]] == ["eval_run", "cells"]


def test_gold_hash_reverified(mutable):
    seeded, _, loader = mutable
    change_gold(seeded)
    with pytest.raises(GoldHashMismatch):
        loader.load(seeded.eval_run_id)


def test_transcript_change_is_explicit_and_does_not_block_saved_counts(mutable):
    seeded, _, loader = mutable
    change_transcript(seeded)
    loaded = loader.load(seeded.eval_run_id)
    assert loaded.runs[0].parsed.counts
    with pytest.raises(TranscriptChanged):
        loaded.sessions[seeded.sids[0]].require_turns()


def test_reject_oversized_source_before_loading_documents(setup):
    seeded, source, loader = setup
    loader.max_runs = 1
    with pytest.raises(ReadLimitExceeded):
        loader.load(seeded.eval_run_id)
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


def test_loader_running_ttl_and_run_change_reload_saved_documents(mutable):
    seeded, source, _ = mutable
    clock = [0.0]
    loader = CompareLoader(source, seeded.services.prices, CompareCache(clock=lambda: clock[0]))
    rid = seeded.eval_run_id
    edit_group(seeded, {"status": "running"})
    first = loader.load(rid)
    clock[0] = 9
    assert loader.load(rid) is first
    clock[0] = 10
    second = loader.load(rid)
    assert second is not first
    edit_cell(seeded, seeded.cell_id(0, "miti", "A"),
              {"ended": datetime(2026, 11, 21, 10, 32, 10, tzinfo=UTC)})
    assert loader.load(rid) is not second
    assert sum(c[0] == "gold" for c in source.calls) == 6


def test_lines_reverify_transcript_even_after_terminal_cache_hit(mutable):
    seeded, _, loader = mutable
    rid = seeded.eval_run_id
    loaded = loader.load(rid)
    sid = next(iter(loaded.sessions))
    assert loader.session_turns(loaded, sid)
    change_transcript(seeded, seeded.sids.index(sid))
    assert loader.load(rid) is loaded
    with pytest.raises(TranscriptChanged):
        loader.session_turns(loaded, sid)


def test_service_source_rejects_oversized_plan_before_reading_run_docs(mutable):
    seeded, _, _ = mutable
    edit_group(seeded, {"repeats": 500})
    with pytest.raises(ReadLimitExceeded):
        ServiceEvalRunSource(seeded.services).eval_run(seeded.eval_run_id)


def test_service_source_normalizes_group_and_resolves_saved_gold(setup):
    seeded, _, _ = setup
    source = ServiceEvalRunSource(seeded.services)
    group = source.eval_run(seeded.eval_run_id)
    assert group["dataset_id"] == seeded.scenario["dataset_id"]
    assert group["progress"] == {"done_units": 24, "total_units": 24}
    pinned = seeded.services.repository.get_session(seeded.sids[0]).transcript_ref.sha256
    assert group["sessions"][0]["transcript_sha256"] == pinned
    assert {c["litellm_id"] for c in group["combos"]} == {
        "claude/synthetic-large", "openai/synthetic-mid"}
    assert source.gold(group["sessions"][0]["gold_sha256"]) == seeded.scenario["sessions"][0]["gold"]
    with pytest.raises(GoldHashMismatch):
        source.gold("../../outside")


def test_service_source_missing_blobs_are_source_not_found(mutable):
    seeded, _, _ = mutable
    source = ServiceEvalRunSource(seeded.services)
    session = seeded.services.repository.get_session(seeded.sids[0])
    seeded.services.blobs.delete(session.transcript_ref.path)
    seeded.services.blobs.delete(session.gold_ref.path)
    with pytest.raises(SourceNotFound):
        source.transcript(seeded.sids[0])
    with pytest.raises(SourceNotFound):
        source.gold(session.gold_ref.sha256)


def _compare_data(seeded, combos=None):
    prices = seeded.services.prices
    loader = CompareLoader(ServiceEvalRunSource(seeded.services), prices)
    return lambda c=combos: load_compare_data(loader, prices, seeded.eval_run_id, c)


def test_compare_data_selects_combos_and_builds_shared_parts(compare_world):
    seeded = compare_world.shared("counts_golden")
    all_keys = seeded.keys
    assert len(all_keys) == 4
    load = _compare_data(seeded)
    data = load()
    assert data.keys == all_keys
    assert [c["combo_key"] for c in data.combos] == all_keys
    assert set(data.ops) == set(all_keys)
    assert data.common["eval_run_id"] == seeded.eval_run_id
    assert data.common["has_human"] is True
    assert len(data.sessions) == 2
    assert all(c["model"] and c["tier"] for c in data.common["combos"])
    one = load(all_keys[0] + "," + all_keys[0])  # repeated keys collapse
    assert one.keys == all_keys[:1]
    assert [c["combo_key"] for c in one.common["combos"]] == all_keys[:1]


@pytest.mark.parametrize("name,combos,status,code", [
    ("counts_golden", "unknown", 422, "invalid_combos"),
    ("running", None, 409, "not_finished"),
    ("no_completed", None, 409, "no_completed_runs"),
])
def test_compare_data_errors_carry_status_and_code(compare_world, name, combos, status, code):
    load = _compare_data(compare_world.shared(name), combos)
    with pytest.raises(CompareError) as err:
        load()
    assert (err.value.status, err.value.code) == (status, code)


def test_compare_data_not_found_and_gold_changed(isolated_world):
    seeded = isolated_world.seed(load_scenario("counts_golden"))
    prices = seeded.services.prices
    source = ServiceEvalRunSource(seeded.services)
    with pytest.raises(CompareError) as err:
        load_compare_data(CompareLoader(source, prices), prices, "no-such-run", None)
    assert (err.value.status, err.value.code) == (404, "not_found")
    change_gold(seeded)
    with pytest.raises(CompareError) as err:
        load_compare_data(CompareLoader(source, prices), prices, seeded.eval_run_id, None)
    assert (err.value.status, err.value.code) == (409, "gold_changed")


def test_compare_data_unmet_needs(compare_world):
    data = _compare_data(compare_world.shared("counts_golden"))()
    assert data.unmet("human_counts") is None
    assert data.unmet("human_globals") is None
    with pytest.raises(ValueError, match="unknown need"):
        data.unmet("nope")
    data = _compare_data(compare_world.shared("no_labels_phac"))()
    assert data.unmet("human_counts") == "not labeled in this dataset"
    assert data.unmet("human_lines") == "no human line labels"


def test_compare_data_feeds_the_registry(monkeypatch, compare_world):
    from onolys_eval.metrics import registry
    from onolys_eval.metrics.registry import MetricResult, Row, metric, run_metric
    monkeypatch.setattr(registry, "METRICS", {})

    @metric("human_total", better="higher", needs=("human_globals",))
    def human_total(data, combos):
        return MetricResult([Row("human_total", c, value=1) for c in combos])

    data = _compare_data(compare_world.shared("no_labels_phac"))()
    rows = run_metric("human_total", data, data.keys).rows
    assert [r.na for r in rows] == [{"reason": "not labeled in this dataset"}] * len(data.keys)
