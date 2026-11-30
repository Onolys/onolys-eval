from onolys_eval_backend.eval_group import build_run_doc, session_entry


def _doc():
    combo = {"model": "m", "tier": "t", "effort": "low"}
    return build_run_doc(
        name="n", description=None, input={"upload_id": "u"}, created_by="a@example.com",
        created_at="2026-11-30T00:00:00+00:00", launch_id="L", engine="miti", combo=combo,
        combo_key="m/t/low", model_kind="chat", route_snapshot={"version": 1}, repeats=2,
        eval_git_sha="e" * 40,
        protocol_version="1", engine_version=1, engine_git_sha="a" * 40, change_goal="g",
        language="en", coded_span=None,
        sessions={"s1": session_entry("d1", 0, "x"), "s2": session_entry("d2", 1, "y")},
        total_units=4,
    )


def test_run_doc_is_one_engine_one_combo():
    doc = _doc()
    assert doc["engine"] == "miti"
    assert doc["combo"] == {"model": "m", "tier": "t", "effort": "low"}
    assert doc["combo_key"] == "m/t/low"
    assert doc["model_kind"] == "chat"
    assert doc["route_snapshot"] == {"version": 1}
    assert doc["launch_id"] == "L"
    assert doc["session_count"] == 2
    assert doc["eval_git_sha"] == "e" * 40
    assert doc["protocol_version"] == "1"
    assert doc["status"] == "queued"
    assert set(doc) == {
        "name", "description", "input", "created_by", "created_at", "status", "cancel_requested",
        "cancelled_at", "launch_id", "engine", "combo", "combo_key", "model_kind", "route_snapshot",
        "repeats",
        "change_goal", "language", "coded_span", "eval_git_sha", "protocol_version",
        "engine_version", "engine_git_sha", "session_count", "total_units", "completed_units",
        "done_units", "failed_units", "cancelled_units", "usage", "cost_usd_est",
        "unpriced_units", "tick_seq", "last_tick_at", "cells_wait", "sessions",
    }
