"""Run status reads: live and final status, failures and retries."""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import LOW, detail, lean_report, make_run, put_run, scores, units_of
from helpers.runs import SEL2

pytestmark = pytest.mark.emulator


def test_live_status_then_final_status_without_any_earlier_get(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    sid = by["one"]
    run_id = put_run(services, rid, sid, LOW, status="running", stage="evaluating")
    live = units_of(detail(c, rid), engine="miti")[0]
    assert live["status"] == "running" and live["stage"] == "evaluating"
    # The worker finishes; the scheduler has not ticked: the group ref still says running.
    assert services.repository.finish_cell(run_id, "test-worker", 1, {
        "status": "done", "report": lean_report(scores(question=3)),
    })
    assert services.repository.get_run(rid)["sessions"][sid]["runs"][0]["status"] == "running"
    final = detail(c, rid)
    assert units_of(final, engine="miti")[0]["status"] == "done"
    assert units_of(final, engine="miti")[0]["scores"]["counts"]["question"] == 3


def test_created_but_not_started_unit_stays_queued_without_stage(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    sid = by["one"]
    put_run(services, rid, sid, LOW, status="pending", ref_status="running")
    unit = units_of(detail(c, rid), engine="miti")[0]
    assert unit["status"] == "queued" and "stage" not in unit


def test_run_detail_reports_running_and_queued_counts_and_flips_queued_group(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"], selection=SEL2)
    sid = by["one"]
    assert services.repository.get_run(rid)["status"] == "queued"  # scheduler has not ticked
    put_run(services, rid, sid, LOW, status="running")
    body = detail(c, rid)
    ai = units_of(body, engine="miti")
    assert [u["status"] for u in ai].count("running") == 1
    assert body["running_units"] == 1
    assert body["queued_units"] == len(ai) - 1
    assert body["status"] == "running"  # a unit is running: never "queued"


def test_scheduler_failed_cell_without_run_id_is_listed(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    sid = by["one"]
    doc = services.repository.get_run(rid)
    doc["sessions"][sid]["runs"].append({
        "run_id": None, "combo_key": LOW, "engine": "miti", "repeat": 0, "attempt": 0,
        "status": "failed", "error": "scheduler_error"})
    services.repository.update_run(rid, {"sessions": doc["sessions"]})
    (unit,) = units_of(detail(c, rid), engine="miti")
    assert unit["status"] == "failed" and unit["run_id"] is None
    assert unit["error"] == {"code": "scheduler_error"}


def test_done_run_with_unreadable_report_is_listed_without_scores(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    put_run(services, rid, by["one"], LOW, report={"behaviours": "broken"})
    body = detail(c, rid)
    assert units_of(body, engine="miti")[0]["status"] == "done"
    assert units_of(body, engine="miti")[0]["scores"] is None


def test_summary_exposes_cancel_requested(services):
    c = client(services=services)
    rid, _ = make_run(c)
    assert c.get("/v1/runs", headers=AUTH).json()["runs"][0]["cancel_requested"] is False
    services.repository.cancel_run(rid)
    assert detail(c, rid)["cancel_requested"] is True


def test_failed_run_exposes_error_code_in_summary_and_detail(services):
    c = client(services=services)
    rid, _ = make_run(c, engines=["miti"])
    services.repository.update_run(
        rid, {"status": "failed", "error": {"code": "enqueue_failed", "secret": "x"}}
    )
    (summary,) = c.get("/v1/runs", headers=AUTH).json()["runs"]
    assert summary["error"] == {"code": "enqueue_failed"}
    assert detail(c, rid)["error"] == {"code": "enqueue_failed"}


def test_enqueue_failure_logs_exception_message(services, caplog):
    import logging

    def boom(*args, **kwargs):
        raise PermissionError("403 queue denied")

    services.queue.enqueue = boom
    c = client(services=services)
    with caplog.at_level(logging.ERROR):
        rid, _ = make_run(c)
    assert detail(c, rid)["status"] == "failed"
    assert any("403 queue denied" in r.getMessage() for r in caplog.records)


def test_storage_retry_keeps_one_unit_and_exposes_native_attempt(services):
    c = client(services=services)
    rid, by = make_run(c, engines=["miti"])
    run_id = put_run(services, rid, by["one"], LOW, status="running")
    assert services.repository.retry_cell(run_id, "test-worker", 1)
    now = datetime.now(UTC)
    assert services.repository.claim_cell(run_id, "retry-worker", now,
                                          now + timedelta(minutes=15)) == "claimed"
    assert services.repository.finish_cell(run_id, "retry-worker", 2, {
        "status": "done", "report": lean_report(scores(question=2)),
    })
    [unit] = units_of(detail(c, rid), engine="miti")
    assert unit["unit_id"] == run_id and unit["attempt"] == 1 and unit["final"] is True
    assert unit["scores"]["counts"]["question"] == 2
