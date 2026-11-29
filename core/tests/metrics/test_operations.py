"""Selection, cost, time, coverage, excluded and status gating. Offline, pure."""
from helpers.compare_cells import view

from onolys_eval.metrics import operations as ops
from onolys_eval.metrics.prices import PriceBook
from onolys_eval.summary.run_report import ParsedRun


def scenario(name):
    eval_run, cells, prices = view(name)
    return eval_run, cells, PriceBook(prices)


def cell(combo="c", sid="s1", repeat=1, attempt=0, status="done", started="2026-01-01T00:00:00Z",
         ended="2026-01-01T00:01:00Z", error=None, usage=None):
    return {"sid": sid, "combo_key": combo, "repeat": repeat, "attempt": attempt, "status": status,
            "started": started, "ended": ended, "error": error, "run_id": f"r{attempt}",
            "run_info": {"usage": usage} if usage is not None else None}


def test_final_attempt_is_highest_per_cell():
    _, cells, _ = scenario("twelve_sessions")
    final = ops.final_attempts(cells)
    assert len(final) == 72  # 12 sessions x 3 combos x 2 engines x 1 repeat
    keys = {(c["sid"], c["combo_key"], c["repeat"]) for c in final}
    assert len(keys) == 72
    retried_done = [c for c in final if c["combo_key"].endswith("|openai/synthetic-mid/low")
                    and c["attempt"] == 1]
    assert len(retried_done) == 2 and {c["status"] for c in retried_done} == {"done"}
    failed = [c for c in final if c["status"] == "failed"]
    assert len(failed) == 2 and {c["attempt"] for c in failed} == {1}  # earlier failed attempt dropped


def test_done_cells_only_done_final():
    _, cells, _ = scenario("twelve_sessions")
    assert len(ops.done_cells(ops.final_attempts(cells))) == 70


def test_time_mean_and_retried_runs_footnote():
    cells = [cell(attempt=0, status="failed", ended="2026-01-01T00:00:10Z"),
             cell(attempt=1, ended="2026-01-01T00:01:00Z"),
             cell(sid="s2", ended="2026-01-01T00:03:00Z")]
    out = ops.operational(cells, [{"combo_key": "c", "litellm_id": "m"}], PriceBook({}))["c"]
    assert out["time"] == {"mean_seconds": 120.0, "n": 2, "retried_runs": 1}


def test_time_missing_timestamps_not_counted():
    cells = [cell(status="failed", ended=None), cell(sid="s2")]
    t = ops.operational(cells, [{"combo_key": "c", "litellm_id": "m"}], PriceBook({}))["c"]["time"]
    assert t["n"] == 1 and t["mean_seconds"] == 60.0
    none = ops.operational([cell(ended=None)], [{"combo_key": "c", "litellm_id": "m"}],
                           PriceBook({}))["c"]["time"]
    assert none["mean_seconds"] is None and none["n"] == 0


def test_unknown_model_cost_is_na_not_zero():
    eval_run, cells, prices = scenario("twelve_sessions")
    out = ops.operational(ops.final_attempts(cells), eval_run["combos"], prices)
    unpriced = out["miti|mistral/synthetic-unpriced/low"]["cost"]
    assert unpriced["total_usd"] is None
    assert unpriced["na"] == {"reason": "no price for mistral/synthetic-unpriced"}
    assert out["miti|claude/synthetic-large/low"]["cost"]["na"] is None
    assert out["miti|claude/synthetic-large/low"]["cost"]["total_usd"] > 0


def test_failed_runs_still_cost_and_reported_cost_wins():
    cells = [cell(usage={"input_tokens": 1_000_000, "output_tokens": 0}),
             cell(sid="s2", status="failed", error={"code": "invalid_output"},
                  usage={"input_tokens": 1_000_000, "output_tokens": 0}),
             cell(sid="s3", usage={"cost_usd": 0.5, "input_tokens": 9})]
    book = PriceBook({"m": {"input_usd_per_million": 2.0, "output_usd_per_million": 4.0}})
    out = ops.operational(cells, [{"combo_key": "c", "litellm_id": "m"}], book)["c"]
    assert out["cost"]["total_usd"] == 4.5 and out["cost"]["n"] == 3
    assert out["failures"] == [{"code": "invalid_output", "count": 1}]


def test_failures_include_unparseable():
    cells = [cell("a", sid="s1"), cell("b", sid="s1", status="failed", error={"code": "provider_error"}),
             cell("b", sid="s2", status="failed", error={"code": "provider_error"}),
             cell("b", sid="s3", status="queued", started=None, ended=None)]
    combos = [{"combo_key": "a", "litellm_id": "m"}, {"combo_key": "b", "litellm_id": "m"}]
    out = ops.operational(ops.final_attempts(cells), combos, PriceBook({}),
                          unparseable={("s1", "a", 1)})
    assert out["b"]["failures"] == [{"code": "provider_error", "count": 2}]
    assert out["a"]["failures"] == [{"code": "unparseable", "count": 1}]
    assert out["b"]["time"]["n"] == 2  # the queued cell has no time


def test_partial_cancelled_nothing_imputed():
    eval_run, cells, _ = scenario("cancelled_partial")
    final = ops.final_attempts(cells)
    done = ops.done_cells(final)
    assert len(done) == 14 and len({c["sid"] for c in done}) == 4
    cov = ops.coverage(eval_run, final)
    assert cov == {"eval_status": "partial", "cancelled_at": "2026-11-20T12:30:00Z", "runs_done": 14,
                   "runs_total": 48}
    ex = ops.excluded(final)
    assert len(ex) == 34 and {e["reason"] for e in ex} == {"cancelled"}
    assert set(ex[0]) == {"session_id", "combo_key", "repeat", "reason"}


def test_excluded_unparseable_not_started_and_missing_code():
    cells = [cell(sid="a"), cell(sid="b", status="queued", started=None, ended=None),
             cell(sid="c", status="running"), cell(sid="d", status="failed")]
    ex = ops.excluded(ops.final_attempts(cells), unparseable={("a", "c", 1)})
    assert [(e["session_id"], e["reason"]) for e in ex] == [
        ("a", "unparseable"), ("b", "not_started"), ("c", "not_started"), ("d", "failed:unknown")]


def test_split_parsed_groups_by_session_and_drops_unparseable():
    ok = ParsedRun(engine="miti", status="ok", reason=None)
    bad = ParsedRun(engine="miti", status="unparseable", reason="schema_mismatch")
    pairs = [(cell(sid="a", repeat=1), ok), (cell(sid="a", repeat=2), ok), (cell(sid="b"), bad)]
    runs, unparseable = ops.split_parsed(pairs)
    assert runs == {"a": {"c": [ok, ok]}}
    assert unparseable == {("b", "c", 1)}


def test_status_gating():
    for name, expected in [("running", "not_finished"), ("no_completed", "no_completed_runs"),
                           ("cancelled_partial", None), ("twelve_sessions", None)]:
        eval_run, cells, _ = scenario(name)
        assert ops.gate(eval_run, cells) == expected, name
    for status in ("queued", "running", "deleting"):
        assert ops.gate({"status": status}, []) == "not_finished"
    failed_only = [cell(status="cancelled"), cell(sid="b", status="failed")]
    assert ops.gate({"status": "partial"}, failed_only) == "no_completed_runs"
    assert ops.gate({"status": "done"}, [cell()]) is None


def _ops_data(ops_by_combo, attempts):
    from types import SimpleNamespace
    return SimpleNamespace(keys=list(ops_by_combo), ops=ops_by_combo,
                           projection=SimpleNamespace(attempts=attempts))


def _ops(failures, cost, seconds):
    return {"failures": [{"code": "x", "count": failures}] if failures else [],
            "cost": {"per_run_usd": cost, "n": int(cost is not None), "na": None},
            "time": {"mean_seconds": seconds, "n": int(seconds is not None)}}


def test_registered_operational_metrics_lowest_wins_with_ties_and_exclusions():
    from onolys_eval.metrics.registry import run_metric
    data = _ops_data(
        {"a": _ops(0, 0.5, 10.0), "b": _ops(0, 0.2, 10.0), "dead": _ops(2, None, None)},
        [cell("a"), cell("b"), cell("dead", status="failed")])
    best = {m: {r.combo: r.best for r in run_metric(m, data, data.keys).rows}
            for m in ("ops_failures", "ops_cost", "ops_time")}
    assert best["ops_failures"] == {"a": True, "b": True, "dead": False}
    assert best["ops_cost"] == {"a": False, "b": True, "dead": False}
    assert best["ops_time"] == {"a": True, "b": True, "dead": False}


def test_cost_cell_sums_means_and_goes_na_on_one_unpriced_run():
    assert ops.cost_cell([1.0, 3.0], "x") == {"total_usd": 4.0, "per_run_usd": 2.0, "n": 2,
                                              "na": None}
    assert ops.cost_cell([1.0, None], "no price for m") == {
        "total_usd": None, "per_run_usd": None, "n": 2, "na": {"reason": "no price for m"}}


def test_registered_cost_and_time_preserve_observed_counts_and_cost_na_reason():
    from onolys_eval.metrics.registry import run_metric
    measured = _ops(0, 0.5, 10.0)
    measured["cost"]["n"] = 3
    measured["time"]["n"] = 2
    unpriced = _ops(0, None, 20.0)
    unpriced["cost"] = ops.cost_cell([0.5, None], "no price for m")
    no_usage = _ops(0, None, None)
    no_usage["cost"]["na"] = {"reason": "no usage recorded"}
    data = _ops_data(
        {"a": measured, "unpriced": unpriced, "no_usage": no_usage, "dead": measured},
        [cell("a"), cell("unpriced"), cell("no_usage"), cell("dead", status="failed")])
    cost = {r.combo: r for r in run_metric("ops_cost", data, data.keys).rows}
    time = {r.combo: r for r in run_metric("ops_time", data, data.keys).rows}
    assert (cost["a"].value, cost["a"].n, cost["a"].best) == (0.5, 3, True)
    assert (time["a"].value, time["a"].n, time["a"].best) == (10.0, 2, True)
    assert (cost["unpriced"].value, cost["unpriced"].n, cost["unpriced"].best) == (None, 2, False)
    assert cost["unpriced"].na == {"reason": "no price for m"}
    assert (cost["no_usage"].value, cost["no_usage"].n) == (None, 0)
    assert cost["no_usage"].na == {"reason": "no usage recorded"}
    for rows in (cost, time):
        assert (rows["dead"].value, rows["dead"].n, rows["dead"].best) == (None, 0, False)
