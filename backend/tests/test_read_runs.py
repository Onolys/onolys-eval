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

from onolys_eval_backend import eval_view
from onolys_eval_backend.storage import write_json

pytestmark = pytest.mark.emulator


def test_run_summary_exposes_the_single_engine_combo_and_identity_fields(services):
    c = client(services=services)
    rid, _ = make_run(c)
    saved = services.repository.get_run(rid)
    summary = c.get("/v1/runs", headers=AUTH).json()["runs"][0]
    for field in ("engine", "combo", "combo_key", "launch_id", "session_count", "failed_units",
                  "engine_version", "engine_git_sha", "eval_git_sha"):
        assert field in summary and summary[field] == saved[field], field
    assert "session_set_hash" in summary
    for old in ("engines", "combos", "selection", "engine_versions", "resolved_combos",
                "base_preset", "combo_keys", "combo_labels"):
        assert old not in summary
    assert detail(c, rid)["combo_key"] == saved["combo_key"]


def test_unit_shape_ids_and_never_inline_output(services):
    c = client(services=services)
    rid, by = make_run(c)
    sid = by["one"]
    run_id = done(services, rid, sid, LOW, scores(question=2), usage={
        "input_tokens": 10, "output_tokens": 5, "calls": 1, "cost_usd": 0.25})
    body = detail(c, rid)
    (ai,) = body["units"]
    assert units_of(body, engine="human") == []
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
    assert c.get(url.format(f"human-{sid}"), headers=AUTH).status_code == 404
    outsider = client(services=services, claims={"email": "o@example.com", "email_verified": True})
    assert outsider.get(url.format(run_id), headers=AUTH).status_code == 403


def test_large_report_is_resolved_through_its_blob_pointer(services):
    c = client(services=services)
    rid, by = make_run(c)
    report = {**lean_report(scores()), "pad": "x" * 600_000}
    run_id = put_run(services, rid, by["one"], LOW, report=report)
    stored = services.repository.get_cell(run_id)
    assert stored.report_pointer is not None and stored.report is None
    assert c.get(f"/v1/runs/{rid}/units/{run_id}/output", headers=AUTH).json() == report


def test_output_rejects_unknown_foreign_and_malformed_units(services):
    c = client(services=services)
    rid, by = make_run(c)
    other_rid, other_by = make_run(c, allow_duplicates=True)
    foreign = put_run(services, other_rid, other_by["one"], LOW, report=lean_report(scores()))
    failed = put_run(services, rid, by["one"], LOW, status="failed", error="internal_error")
    for unit in [foreign, failed, "missing", "bad.id", "human-nope", f"human-{other_by['one']}x"]:
        assert c.get(f"/v1/runs/{rid}/units/{unit}/output", headers=AUTH).status_code == 404, unit
    for suffix in ["/missing", f"/{rid}/units/missing/output", "/bad.id"]:
        assert c.get("/v1/runs" + suffix, headers=AUTH).status_code == 404


def test_list_cells_shape_order_and_loaders(services):
    two_session_services(services)
    write_json(services.datasets, "datasets/synthetic/two/gold.json", gold_with("two"))
    c = client(services=services)
    rid, by = make_run(
        c, input={"dataset_id": "synthetic", "session_ids": ["two", "one"]}, repeats=3)
    # created out of order on purpose; the listing is session -> repeat -> attempt
    done(services, rid, by["one"], LOW, scores(), repeat=1, usage={
        "input_tokens": 1, "output_tokens": 2, "calls": 1, "cost_usd": 0.1})
    done(services, rid, by["two"], LOW, scores())
    svc = c.app.state.services
    cells = eval_view.list_cells(svc, rid)
    assert [(x["dataset_session_id"], x["repeat"], x["status"]) for x in cells] == [
        ("two", 0, "done"), ("two", 1, "queued"), ("two", 2, "queued"),
        ("one", 0, "queued"), ("one", 1, "done"), ("one", 2, "queued")]
    cell = cells[4]
    assert set(cell) == {"sid", "dataset_session_id", "engine", "combo_key", "repeat", "attempt",
                         "run_id", "status", "started", "ended", "error", "run_info", "gold_ref"}
    assert cell["sid"] == by["one"] and cell["run_info"]["cost_usd_est"] == 0.1
    assert cell["run_info"]["usage"]["output_tokens"] == 2 and cell["error"] is None
    assert cell["gold_ref"]["path"].startswith("gold/") and cell["gold_ref"]["sha256"]
    assert cell["started"] is not None and cell["ended"] is not None
    assert eval_view.load_report(svc, cell)["behaviours"]
    assert eval_view.load_report(svc, cells[1]) is None  # not started: no report


def test_detail_defers_compare_to_dedicated_routes(services):
    c = client(services=services)
    rid, _ = make_run(c)
    assert "compare" not in detail(c, rid)
