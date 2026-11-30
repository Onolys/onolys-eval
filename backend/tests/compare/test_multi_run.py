import pytest
from compare.data import load_scenario
from helpers.app import AUTH, client
from helpers.compare_seed import seed

from onolys_eval_backend.compare.cache import CompareCache


def selections(services, count, *, omit_last=False):
    runs = []
    for i in range(count):
        scenario = load_scenario("lines")
        scenario["engines"] = ["miti"]
        scenario["combos"] = scenario["combos"][:1]
        scenario["change_goal"] += f" {i}"
        if i == 1:
            scenario["sessions"][0]["coded_span"] = {"start_turn": 2, "end_turn": 4}
        if omit_last and i == 1:
            scenario["status"] = "partial"
            last = scenario["sessions"][-1]["dataset_session_id"]
            scenario["cells"] = [cell for cell in scenario["cells"] if cell["session"] != last]
        runs.append(seed(services, scenario, eval_run_id=f"compare-test-{i}", engine_version=i + 1))
    return runs


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_compares_same_items_across_launch_settings(native_services, count):
    runs = selections(native_services, count, omit_last=True)
    assert count == 1 or runs[0].sids != runs[1].sids
    ids = [run.eval_run_id for run in runs]
    http = client(services=native_services)
    params = {"runs": ",".join(reversed(ids))}
    report = http.get("/v1/compare/reports/overview", params=params, headers=AUTH)
    assert report.status_code == 200, report.text
    meta = report.json()["meta"]
    assert meta["run_ids"] == list(reversed(ids))
    assert [combo["combo_key"] for combo in meta["combos"]] == meta["run_ids"]
    assert meta["pairing"] == {"paired": 2 if count == 1 else 1, "of": 2}
    assert meta["header"]["pairing"] == meta["pairing"]
    assert len({combo["label"] for combo in meta["combos"]}) == count
    assert all(combo["engine"] == "miti" and "failed_units" in combo for combo in meta["combos"])
    if count > 1:
        assert all(f"v{combo['engine_version']}" in combo["label"] for combo in meta["combos"])
        assert next(combo for combo in meta["combos"] if combo["combo_key"] == ids[1])[
            "status"] == "partial"

    matches = http.get("/v1/compare/line-matches", params=params, headers=AUTH)
    assert matches.json()["sessions"] == meta["header"]["line_sessions"]
    lines = http.get("/v1/compare/lines", params={**params, "session": "all"}, headers=AUTH)
    both = lines.json()["sessions"]
    assert [s["session_id"] for s in both] == runs[0].sids
    last = both[-1]
    if count > 1:
        assert last["lanes"][ids[1]] == {"missing": "no result", "n": 0, "repeats": 0, "turns": {}}
    params["session"] = last["session_id"]
    one = http.get("/v1/compare/lines", params=params, headers=AUTH)
    assert one.json() == last
    params["turn_id"] = last["turns"][0]["id"]
    turn = http.get("/v1/compare/turn", params=params, headers=AUTH)
    assert turn.status_code == 200, turn.text
    assert set(turn.json()["combos"]) == set(ids)
    if count > 1:
        assert turn.json()["combos"][ids[1]]["missing"] == "no result"


def test_line_comparison_uses_common_span_and_distinguishes_same_version_runs(native_services):
    first, second = selections(native_services, 2)
    repository = native_services.repository
    repository.update_run(second.eval_run_id, {"engine_version": 1})
    ids = [first.eval_run_id, second.eval_run_id]
    http = client(services=native_services)
    response = http.get("/v1/compare/lines", params={
        "runs": ",".join(ids), "session": first.sids[0],
    }, headers=AUTH)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [turn["id"] for turn in payload["turns"]] == ["t3", "t4"]
    assert len({combo["label"] for combo in payload["combos"]}) == 2
    assert all(f"(v1) · {combo['combo_key']}" in combo["label"] for combo in payload["combos"])


def test_compare_rejects_invalid_selection(native_services):
    first, second = selections(native_services, 2)
    ids = f"{first.eval_run_id},{second.eval_run_id}"
    http = client(services=native_services)
    path = "/v1/compare/reports"

    def error(params, status, code):
        response = http.get(path, params=params, headers=AUTH)
        assert response.status_code == status, response.text
        assert response.json()["error"]["code"] == code

    error({"runs": "a,b,c,d,e"}, 422, "too_many_runs")
    error({"runs": ""}, 422, "invalid_runs")
    error({"runs": "a,a"}, 422, "invalid_runs")
    error({"runs": "a,,b"}, 422, "invalid_runs")
    error({"runs": "missing"}, 404, "not_found")
    repository = native_services.repository
    saved_hash = repository.get_run(second.eval_run_id)["session_set_hash"]
    repository.update_run(second.eval_run_id, {"session_set_hash": "different"})
    error({"runs": ids}, 422, "runs_not_comparable")
    for status in ("queued", "running", "deleting"):
        repository.update_run(second.eval_run_id, {"status": status, "session_set_hash": saved_hash})
        error({"runs": ids}, 409, "not_finished")
    for endpoint in ("reports", "reports/overview", "line-matches", "lines", "turn", "reasoning"):
        response = http.get(f"/v1/compare/{endpoint}",
                            params={"runs": ids, "combos": ""}, headers=AUTH)
        assert response.status_code == 422, response.text


@pytest.mark.parametrize("run_id", [".", "..", "__reserved__", "a/b", "a b", "é", "a\x00", "a" * 1024])
def test_compare_rejects_malformed_ids_before_repository_lookup(native_services, monkeypatch, run_id):
    def unexpected_lookup(run_id):
        pytest.fail(f"Unexpected repository lookup for {run_id!r}")

    monkeypatch.setattr(native_services.repository, "get_run", unexpected_lookup)
    http = client(services=native_services)
    response = http.get("/v1/compare/reports", params={"runs": f"a,{run_id}"}, headers=AUTH)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_runs"


def test_cache_uses_unordered_run_ids_and_expires_if_any_run_is_active():
    clock = [0.0]
    cache = CompareCache(clock=lambda: clock[0])
    cells = [{"run_id": "cell-a", "combo_key": "a", "sid": "item", "repeat": 0,
              "attempt": 0, "status": "done"}]
    active = {"b": "running", "a": "done"}
    cache.put(active, cells, "active projection")
    assert cache.get({"a": "done", "b": "running"}, cells) == "active projection"
    clock[0] = 10.0
    assert cache.get(active, cells) is None
    finished = {"b": "partial", "a": "done"}
    cache.put(finished, cells, "terminal projection")
    clock[0] = 1000.0
    assert cache.get(finished, cells) == "terminal projection"
    assert cache.get({"a": "partial", "b": "done"}, cells) is None
