import json
import re
from types import SimpleNamespace

import pytest

from onolys_eval_backend.eval_group import build_run_doc, session_entry
from onolys_eval_backend.runs import versions
from onolys_eval_backend.runs.versions import engine_identity


def _doc():
    combo = {"model": "m", "tier": "t", "effort": "low"}
    return build_run_doc(
        name="n", description=None, input={"upload_id": "u"}, created_by="a@example.com",
        created_at="2026-11-30T00:00:00+00:00", launch_id="L", engine="miti", combo=combo,
        combo_key="m/t/low", route_snapshot={"version": 1}, repeats=2, eval_git_sha="e" * 40,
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
    assert doc["route_snapshot"] == {"version": 1}
    assert doc["launch_id"] == "L"
    assert doc["session_count"] == 2
    assert doc["eval_git_sha"] == "e" * 40
    assert doc["protocol_version"] == "1"
    assert doc["status"] == "queued"
    assert set(doc) == {
        "name", "description", "input", "created_by", "created_at", "status", "cancel_requested",
        "cancelled_at", "launch_id", "engine", "combo", "combo_key", "route_snapshot", "repeats",
        "change_goal", "language", "coded_span", "eval_git_sha", "protocol_version",
        "engine_version", "engine_git_sha", "session_count", "total_units", "completed_units",
        "done_units", "failed_units", "cancelled_units", "usage", "cost_usd_est",
        "unpriced_units", "tick_seq", "last_tick_at", "cells_wait", "sessions",
    }


def _dist(version, direct_url):
    return SimpleNamespace(
        version=version,
        read_text=lambda name: direct_url if name == "direct_url.json" else None,
    )


def test_engine_identity_real_install():
    ident = engine_identity()
    assert isinstance(ident["engine_version"], int)
    assert re.fullmatch(r"[0-9a-f]{40}", ident["engine_git_sha"])


def test_engine_identity_parses_minor_and_sha(monkeypatch):
    raw = json.dumps({"vcs_info": {"vcs": "git", "commit_id": "b" * 40}})
    monkeypatch.setattr(versions.metadata, "distribution", lambda _n: _dist("0.7.0", raw))
    assert engine_identity() == {"engine_version": 7, "engine_git_sha": "b" * 40}


@pytest.mark.parametrize("raw", [json.dumps({"url": "file:///x"}), None, json.dumps({"vcs_info": {}})])
def test_engine_identity_raises_without_vcs_info(monkeypatch, raw):
    monkeypatch.setattr(versions.metadata, "distribution", lambda _n: _dist("0.1.0", raw))
    with pytest.raises(RuntimeError):
        engine_identity()
