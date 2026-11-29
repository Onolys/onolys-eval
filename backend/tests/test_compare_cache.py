"""Projection cache shares one bound and recency order across run states."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from onolys_eval_backend.compare_cache import CompareCache


def test_active_and_terminal_entries_share_recency_and_capacity():
    now = [0.0]
    cache = CompareCache(max_entries=2, clock=lambda: now[0])
    cache.put("terminal", [], "done", "stable")
    cache.put("active", [], "running", "live")
    assert cache.get("terminal", [], "done") == "stable"
    cache.put("new", [], "running", "new")
    assert cache.get("active", [], "running") is None
    now[0] = 10
    assert cache.get("new", [], "running") is None
    assert cache.get("terminal", [], "done") == "stable"


def test_only_latest_generation_is_kept_and_status_mismatch_invalidates():
    cache = CompareCache(max_entries=2)
    old = [{"run_id": "old"}]
    new = [{"run_id": "new"}]
    cache.put("r", old, "running", "old")
    cache.put("r", new, "done", "new")
    assert cache.get("r", old, "running") is None
    assert cache.get("r", new, "done") == "new"
    assert cache.get("r", new, "partial") is None
    assert cache.get("r", new, "done") is None


@pytest.mark.parametrize("status", ["done", "partial", "failed", "cancelled"])
def test_terminal_projections_do_not_expire(status):
    now = [0.0]
    cache = CompareCache(clock=lambda: now[0])
    cache.put("r", [], status, "stable")
    now[0] = 1000000
    assert cache.get("r", [], status) == "stable"


def test_concurrent_readers_and_writers_keep_cache_usable():
    cache = CompareCache(max_entries=4)

    def exercise(worker):
        for generation in range(100):
            cells = [{"run_id": str(generation)}]
            cache.put(str(worker), cells, "done", generation)
            value = cache.get(str(worker), cells, "done")
            assert value is None or value == generation

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(exercise, range(8)))
    cache.put("last", [], "done", "available")
    assert cache.get("last", [], "done") == "available"
