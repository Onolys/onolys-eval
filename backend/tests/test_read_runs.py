"""Run detail reads: unit shape, outputs, cells and the compare split."""

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import (
    LOW,
    detail,
    done,
    gold_with,
    lean_report,
    make_run,
    put_run,
    scores,
    two_session_services,
    units_of,
)
from helpers.runs import SEL2
from helpers.uploads import gold

from onolys_eval_backend import eval_view

pytestmark = pytest.mark.emulator


def test_combo_run_summary_exposes_resolved_combos_and_base_preset(services):
    c = client(services=services)
    rid, _ = make_run(c)
    saved = services.repository.get_run(rid)
    assert saved["saved_config"]["resolved_combos"] and saved["base_preset"]
    summary = c.get("/v1/runs", headers=AUTH).json()["runs"][0]
    assert summary["resolved_combos"] == saved["saved_config"]["resolved_combos"]
    assert summary["base_preset"] == saved["base_preset"]
    assert detail(c, rid)["resolved_combos"] == saved["saved_config"]["resolved_combos"]


def test_unit_shape_ids_and_never_inline_output(services):
    c = client(services=services)
    rid, by = make_run(c)
    sid = by["one"]
    run_id = done(services, rid, sid, LOW, scores(question=2), usage={
        "input_tokens": 10, "output_tokens": 5, "calls": 1, "cost_usd": 0.25})
    body = detail(c, rid)
    human, ai = units_of(body, engine="human")[0], units_of(body, engine="miti")[0]
    assert human["unit_id"] == f"human-{sid}" and human["session_id"] == "one"
    assert human["status"] == "done" and human["combo_key"] is None
    assert ai["unit_id"] == run_id and ai["run_id"] == run_id and ai["prod_session_id"] == sid
    assert (ai["session_id"], ai["attempt"], ai["repeat"], ai["combo_key"]) == ("one", 0, 0, LOW)
    assert ai["status"] == "done" and ai["cost_usd_est"] == 0.25
    assert ai["run_info"]["usage"]["input_tokens"] == 10
    for unit in body["units"]:
        assert "output" not in unit and "output_ref" not in unit
    assert "runs/" not in str(body)


def test_output_is_served_from_the_report_doc_or_gold(services):
    c = client(services=services)
    rid, by = make_run(c)
    sid = by["one"]
    report = lean_report(scores(question=1))
    run_id = put_run(services, rid, sid, LOW, report=report)
    url = f"/v1/runs/{rid}/units/{{}}/output"
    assert c.get(url.format(run_id)).status_code == 401
    assert c.get(url.format(run_id), headers=AUTH).json() == report
    served = c.get(url.format(f"human-{sid}"), headers=AUTH)
    assert served.status_code == 200 and served.json()["session_id"] == "one"
    assert served.json()["counts"] == gold()["counts"]
    outsider = client(services=services, claims={"email": "o@example.com", "email_verified": True})
    assert outsider.get(url.format(run_id), headers=AUTH).status_code == 403


def test_large_report_is_resolved_through_its_blob_pointer(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    report = {**lean_report(scores()), "pad": "x" * 600_000}
    run_id = put_run(services, rid, by["one"], LOW, report=report)
    stored = services.repository.get_cell(run_id)
    assert stored.report_pointer is not None and stored.report is None
    assert c.get(f"/v1/runs/{rid}/units/{run_id}/output", headers=AUTH).json() == report


def test_output_rejects_unknown_foreign_and_malformed_units(services):
    c = client(services=services)
    rid, by = make_run(c)
    other_rid, other_by = make_run(c)
    foreign = put_run(services, other_rid, other_by["one"], LOW, report=lean_report(scores()))
    failed = put_run(services, rid, by["one"], LOW, status="failed", error="internal_error")
    for unit in [foreign, failed, "missing", "bad.id", "human-nope", f"human-{other_by['one']}x"]:
        assert c.get(f"/v1/runs/{rid}/units/{unit}/output", headers=AUTH).status_code == 404, unit
    for suffix in ["/missing", f"/{rid}/units/missing/output", "/bad.id"]:
        assert c.get("/v1/runs" + suffix, headers=AUTH).status_code == 404


def test_list_cells_shape_order_and_loaders(services):
    two_session_services(services)
    services.datasets.write_json("datasets/synthetic/two/gold.json", gold_with("two"))
    c = client(services=services)
    rid, by = make_run(
        c, input={"dataset_id": "synthetic", "session_ids": ["two", "one"]}, selection=SEL2)
    high = "claude/claude-sonnet-5-5/high"
    # created out of order on purpose; the listing is session -> plan -> attempt
    done(services, rid, by["one"], high, scores(), usage={
        "input_tokens": 1, "output_tokens": 2, "calls": 1, "cost_usd": 0.1})
    done(services, rid, by["two"], LOW, scores())
    svc = c.app.state.services
    cells = eval_view.list_cells(svc, rid)
    assert [(x["dataset_session_id"], x["combo_key"], x["status"]) for x in cells] == [
        ("two", LOW, "done"), ("two", high, "queued"), ("one", LOW, "queued"), ("one", high, "done")]
    cell = cells[3]
    assert set(cell) == {"sid", "dataset_session_id", "engine", "combo_key", "repeat", "attempt",
                         "run_id", "status", "started", "ended", "error", "run_info", "gold_ref"}
    assert cell["sid"] == by["one"] and cell["run_info"]["cost_usd_est"] == 0.1
    assert cell["run_info"]["usage"]["output_tokens"] == 2 and cell["error"] is None
    assert cell["gold_ref"]["path"].startswith("gold/") and cell["gold_ref"]["sha256"]
    assert cell["started"] is not None and cell["ended"] is not None
    assert eval_view.load_report(svc, cell)["behaviours"]
    assert eval_view.load_report(svc, cells[1]) is None  # not started: no report
    assert eval_view.load_gold(svc, by["one"])["counts"] == gold()["counts"]
    assert eval_view.load_gold(svc, "unknown") is None


def test_missing_gold_blob_makes_the_human_unit_gold_unavailable(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    (human,) = units_of(detail(c, rid), engine="human")
    assert human["status"] == "done" and human["error"] is None
    ref = services.repository.get_session(by["one"]).gold_ref
    assert services.blobs.delete(ref.path)
    assert eval_view.load_gold(services, by["one"]) is None
    (human,) = units_of(detail(c, rid), engine="human")
    assert human["status"] == "failed" and human["error"] == {"code": "gold_unavailable"}


def test_detail_defers_compare_to_dedicated_routes(services):
    c = client(services=services)
    rid, _ = make_run(c)
    assert "compare" not in detail(c, rid)
