"""Projection cache shares one bound and recency order across run states."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from onolys_eval_backend.compare.cache import CompareCache


def test_active_and_terminal_entries_share_recency_and_capacity():
    now = [0.0]
    cache = CompareCache(max_entries=2, clock=lambda: now[0])
    terminal = {"a": "done"}
    active = {"b": "running", "c": "done"}
    successor = {"d": "running"}
    cache.put(terminal, [], "stable")
    cache.put(active, [], "live")
    assert cache.get(terminal, []) == "stable"
    cache.put(successor, [], "new")
    assert cache.get(active, []) is None
    now[0] = 10
    assert cache.get(successor, []) is None
    assert cache.get(terminal, []) == "stable"


def cell(run_id):
    return {"run_id": run_id, "combo_key": "r", "sid": "s", "repeat": 0,
            "attempt": 0, "status": "done"}


def test_only_latest_generation_is_kept_and_status_mismatch_invalidates():
    cache = CompareCache(max_entries=2)
    old = [cell("old")]
    new = [cell("new")]
    cache.put({"r": "running"}, old, "old")
    cache.put({"r": "done"}, new, "new")
    assert cache.get({"r": "running"}, old) is None
    assert cache.get({"r": "done"}, new) == "new"
    assert cache.get({"r": "partial"}, new) is None
    assert cache.get({"r": "done"}, old) is None


@pytest.mark.parametrize("status", ["done", "partial", "failed", "cancelled"])
def test_terminal_projections_do_not_expire(status):
    now = [0.0]
    cache = CompareCache(clock=lambda: now[0])
    statuses = {"r": status}
    cache.put(statuses, [], "stable")
    now[0] = 1000000
    assert cache.get(statuses, []) == "stable"


def test_concurrent_readers_and_writers_keep_cache_usable():
    cache = CompareCache(max_entries=4)

    def exercise(worker):
        statuses = {str(worker): "done"}
        for generation in range(100):
            cells = [{**cell(str(generation)), "combo_key": str(worker)}]
            cache.put(statuses, cells, generation)
            value = cache.get(statuses, cells)
            assert value is None or value == generation

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(exercise, range(8)))
    cache.put({"last": "done"}, [], "available")
    assert cache.get({"last": "done"}, []) == "available"
