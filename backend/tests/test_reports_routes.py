"""Compare route contract and privacy tests over synthetic scenarios in the real stores."""
import pytest
from compare.data import load_scenario
from helpers.app import AUTH, client
from helpers.compare_edits import (
    RecordingSource,
    add_attempt,
    change_transcript,
    drop_cost_and_price,
    edit_cell,
    edit_group,
    edit_report,
)

from onolys_eval_backend.compare import request as compare_request
from onolys_eval_backend.compare.source import ServiceEvalRunSource


@pytest.fixture
def routes(compare_world, isolated_world, monkeypatch):
    """(seeded, source, client, compare base url). Tests that read only share one seeded copy;
    `own=True` or an edited `scenario` writes a fresh copy the test may change."""
    def make(name="counts_golden", *, own=False, with_gold=True, scenario=None, record=False):
        if own or scenario is not None:
            seeded = isolated_world.seed(scenario or load_scenario(name), with_gold=with_gold)
        else:
            seeded = compare_world.shared(name, with_gold=with_gold)
        source = RecordingSource(ServiceEvalRunSource(seeded.services))
        if record:
            monkeypatch.setattr(compare_request, "ServiceEvalRunSource", lambda services: source)
        c = client(services=seeded.services)
        return seeded, source, c, f"/v1/eval-runs/{seeded.eval_run_id}/compare"
    return make


def reports(base):
    return base.removesuffix("/compare") + "/reports"


@pytest.mark.parametrize("name,code", [("running", "not_finished"), ("no_completed", "no_completed_runs")])
def test_status_errors(routes, name, code):
    _, _, c, base = routes(name)
    response = c.get(reports(base) + "/overview", headers=AUTH)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == code


def test_missing_group_and_session_are_404(routes):
    _, _, c, base = routes()
    assert c.get(base + "/sessions/outside/lines", headers=AUTH).status_code == 404
    assert c.get("/v1/eval-runs/no-such-run/reports/overview", headers=AUTH).status_code == 404


def test_no_human_keeps_operational_results(routes):
    _, _, c, base = routes(with_gold=False)
    data = c.get(reports(base) + "/overview", headers=AUTH).json()
    assert data["meta"]["has_human"] is False
    costs = [row for section in data["sections"] for row in section["rows"] if row["metric"] == "ops_cost"]
    assert costs and all(row["extra"]["cell"]["per_run_usd"] is not None for row in costs)
    assert not [row for section in data["sections"] for row in section["rows"] if row["metric"] == "verdict"]


def test_reasoning_paged_filtered_verbatim_and_withheld(routes):
    seeded, _, c, base = routes(own=True)

    def withhold(report):
        instance = next(b for b in report["behaviours"] if b["instances"])["instances"][0]
        instance["rationale"] = ""

    edit_report(seeded, seeded.cell_id(0, "miti", "A"), withhold)
    page = c.get(base + "/reasoning", headers=AUTH).json()
    snippets = [x for g in page["groups"] for x in g["snippets"]]
    assert len(snippets) == 50
    assert page["next_cursor"]
    assert any(x["rationale"] == "" and x["withheld"] for x in snippets)
    second = c.get(base + "/reasoning", params={"cursor": page["next_cursor"]}, headers=AUTH)
    assert second.status_code == 200
    assert second.json() != page
    assert c.get(base + "/reasoning?cursor=bad", headers=AUTH).status_code == 422
    filtered = c.get(base + "/reasoning?code=question", headers=AUTH).json()
    assert all(g["code"] == "question" for g in filtered["groups"])


def test_lines_popup_safe_projections_and_fresh_hash(routes):
    seeded, _, c, base = routes("lines", own=True)
    path = base + f"/sessions/{seeded.sids[0]}/lines"
    response = c.get(path, headers=AUTH)
    assert response.status_code == 200
    data = response.json()
    assert data["turns"]
    assert '"rationale"' not in response.text
    tid = data["turns"][0]["id"]
    popup = c.get(path + f"/{tid}", headers=AUTH).json()
    assert popup["text"] == data["turns"][0]["text"]
    assert "human" in popup and "combos" in popup
    assert c.get(path + "/outside", headers=AUTH).status_code == 404
    change_transcript(seeded, 0)
    for suffix in ["", f"/{tid}"]:
        response = c.get(path + suffix, headers=AUTH)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "transcript_changed"



@pytest.mark.parametrize("name,with_gold", [
    ("lines", True), ("lines", False), ("twelve_sessions", True),
])
@pytest.mark.parametrize("selected", [False, True])
def test_all_lines_matches_every_session_payload(routes, name, with_gold, selected):
    seeded, _, c, base = routes(name, with_gold=with_gold)
    params = {"combos": seeded.keys[-1]} if selected else {}
    response = c.get(base + "/lines", params=params, headers=AUTH)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"sessions"}
    assert [session["session_id"] for session in payload["sessions"]] == seeded.sids
    for session in payload["sessions"]:
        sibling = c.get(base + f"/sessions/{session['session_id']}/lines",
                        params=params, headers=AUTH)
        assert sibling.status_code == 200, sibling.text
        assert session == sibling.json()
        expected_keys = [seeded.keys[-1]] if selected else seeded.keys
        assert [combo["combo_key"] for combo in session["combos"]] == expected_keys
        assert set(session["lanes"]) == (
            set(expected_keys) | {"human"} if session["missing"] is None else set())


def test_all_lines_errors_match_session_lines(routes):
    seeded, _, c, base = routes("lines", own=True)
    sibling = base + f"/sessions/{seeded.sids[0]}/lines"
    for path in (base + "/lines", sibling):
        assert c.get(path).status_code == 401
        response = c.get(path, params={"combos": "unknown"}, headers=AUTH)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_combos"
    missing = "/v1/eval-runs/no-such-run/compare"
    for path in (missing + "/lines", missing + "/sessions/outside/lines"):
        response = c.get(path, headers=AUTH)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    # A terminal cache hit must still detect a change in any session's transcript.
    assert c.get(base + "/lines", headers=AUTH).status_code == 200
    change_transcript(seeded, 1)
    for path in (base + "/lines", base + f"/sessions/{seeded.sids[1]}/lines"):
        response = c.get(path, headers=AUTH)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "transcript_changed"


@pytest.mark.parametrize("limit", ["max_runs", "max_attempts"])
def test_all_lines_preserves_compare_read_limits(routes, monkeypatch, limit):
    seeded, _, c, base = routes("lines")
    monkeypatch.setattr(compare_request, "ServiceEvalRunSource", lambda services:
                        ServiceEvalRunSource(services, **{limit: 1}))
    for path in (base + "/lines", base + f"/sessions/{seeded.sids[0]}/lines"):
        response = c.get(path, headers=AUTH)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "compare_limit_exceeded"

def test_unparseable_latest_attempt_excluded_and_not_replaced_by_earlier_done(routes):
    seeded, _, c, base = routes(own=True)
    add_attempt(seeded, 0, "miti", "A", {})
    data = c.get(reports(base) + "/overview", headers=AUTH).json()
    assert any(e["reason"] == "unparseable" for e in data["meta"]["excluded"])
    coverage = data["meta"]["coverage"]
    assert coverage["runs_done"] == coverage["runs_total"] - 1
    key = seeded.key("miti", "A")
    row = next(r for section in data["sections"] for r in section["rows"]
               if r["metric"] == "ops_failures" and r["combo"] == key)
    assert {"code": "unparseable", "count": 1} in row["extra"]["cell"]


def test_report_header_saved_progress_and_real_line_session_choices(routes):
    scenario = load_scenario("lines")
    # Non-clinician and out-of-span gold turns do not add matched lines.
    scenario["sessions"][0]["gold"]["utterance_codes"] += [
        {"turn_id": tid, "codes": [], "note": None} for tid in ("t2", "t1")]
    seeded, _, c, base = routes(scenario=scenario)
    first, second = seeded.sids
    edit_group(seeded, {"done_units": 11, "total_units": 15})
    change_transcript(seeded, 1)
    header = c.get(reports(base) + "/overview", headers=AUTH).json()["meta"]["header"]
    assert header["progress"] == {"done_units": 11, "total_units": 15}
    assert header["line_sessions"] == [
        {"session_id": first, "matched_lines": 5},
        {"session_id": second, "matched_lines": None}]
    # AI compare coverage stays separate: 2 sessions x 2 engines x 2 combos x 2 repeats.
    assert header["coverage"]["runs_total"] == 16


def test_line_session_choices_without_gold_are_zero(routes):
    _, _, c, base = routes("lines", with_gold=False)
    header = c.get(reports(base) + "/overview", headers=AUTH).json()["meta"]["header"]
    assert all(row["matched_lines"] == 0 for row in header["line_sessions"])


def test_line_matches_drill_uses_matrix_alignment_repeats_and_plan_order(routes):
    seeded, source, c, base = routes("lines", record=True)
    combo = seeded.key("miti", "A")
    deep = c.get(reports(base) + "/deep-dive", headers=AUTH).json()
    detail = next(r for section in deep["sections"] for r in section["rows"]
                  if r["metric"] == "line_detail" and r["combo"] == combo)
    before = len(source.calls)
    for human, columns in detail["extra"]["confusion"].items():
        for model, count in columns.items():
            response = c.get(base + "/line-matches", params={
                "combo": combo, "code": human, "metric": model}, headers=AUTH)
            assert response.status_code == 200
            ids = response.json()["session_ids"]
            assert bool(ids) == bool(count)
            assert ids == [sid for sid in seeded.sids if sid in ids]
            assert set(response.json()) == {"session_ids"}
    # Terminal projection is reused; no per-session reads or text are required.
    assert all(call[0] in {"eval_run", "cells"} for call in source.calls[before:])
    multi = c.get(base + "/line-matches", params={
        "combo": combo, "code": "multi", "metric": "multi"}, headers=AUTH).json()
    assert multi == {"session_ids": [seeded.sids[0]]}


def test_line_matches_validates_filters_and_serves_every_evaluation_lane(routes):
    seeded, _, c, base = routes("lines")
    combo = seeded.key("miti", "A")
    params = {"combo": combo, "code": "question", "metric": "question"}
    assert c.get(base + "/line-matches", params=params).status_code == 401
    for field in ("combo", "code", "metric"):
        assert c.get(base + "/line-matches", params={**params, field: "unknown"},
                     headers=AUTH).status_code == 422
    # Every evaluation saves counted instances, so the oneshot combo has a line lane too: only
    # session 1 has a model "question" line (t9) on a human "question" turn.
    params["combo"] = seeded.key("oneshot-single", "B")
    assert c.get(base + "/line-matches", params=params, headers=AUTH).json() == {
        "session_ids": [seeded.sids[0]]}
    # No line matches when gold rows are missing.
    _, _, c, base = routes("lines", with_gold=False)
    params["combo"] = combo
    assert c.get(base + "/line-matches", params=params, headers=AUTH).json() == {"session_ids": []}


def test_reasoning_human_notes_are_aligned_verbatim_filtered_and_bounded(routes):
    scenario = load_scenario("lines")
    spec = scenario["sessions"][0]
    gold = spec["gold"]
    gold["utterance_codes"][0]["note"] = "Saved human observation verbatim."
    # Notes outside the pinned span and on the client lane are never exposed.
    gold["utterance_codes"] += [{"turn_id": tid, "codes": ["question"], "note": "UNALIGNED"}
                               for tid in ("t1", "t2")]
    # Fill several pages with aligned notes without adding any report instances.
    turns = spec["transcript"]["turns"]
    for i in range(60):
        tid = f"note-{i}"
        turns.insert(2, {"id": tid, "speaker": "A", "role": "clinician", "text": "Synthetic.",
                         "start_ms": 20000, "end_ms": 21000})
        gold["utterance_codes"].append({"turn_id": tid, "codes": ["question"],
                                        "note": f"Human note {i}"})
    spec["coded_span"] = {"start_turn": 1, "end_turn": len(turns)}
    seeded, _, c, base = routes(scenario=scenario)
    sid = seeded.sids[0]
    notes, cursor = [], None
    while True:
        params = {"code": "question", **({"cursor": cursor} if cursor else {})}
        page = c.get(base + "/reasoning", params=params, headers=AUTH).json()
        assert sum(len(g["snippets"]) + len(g.get("human_notes", []))
                   for g in page["groups"]) <= 50
        notes += [note for group in page["groups"] for note in group.get("human_notes", [])]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(notes) == 61
    assert {"session_id": sid, "turn_id": "t3", "note": "Saved human observation verbatim."} in notes
    assert all(n["note"] != "UNALIGNED" and set(n) == {"session_id", "turn_id", "note"}
               for n in notes)
    filtered = c.get(base + "/reasoning", params={"combo": seeded.key("miti", "A")},
                     headers=AUTH).json()
    assert all(not g.get("human_notes") for g in filtered["groups"])


def test_reasoning_global_session_filter_and_cursor_scope(routes):
    seeded, _, c, base = routes("lines")
    sid = seeded.sids[0]
    params = {"session": sid, "kind": "global"}
    response = c.get(base + "/reasoning", params=params, headers=AUTH)
    assert response.status_code == 200
    page = response.json()
    assert page["groups"]
    for group in page["groups"]:
        assert group["code"] in {"cct", "sst", "partnership", "empathy"}
        assert not group.get("human_notes")
        assert all(snippet["session_id"] == sid and "evidence" in snippet
                   for snippet in group["snippets"])
    assert c.get(base + "/reasoning", params={"session": "outside"},
                 headers=AUTH).status_code == 404
    assert c.get(base + "/reasoning", params={"kind": "unknown"},
                 headers=AUTH).status_code == 422
    seeded, _, c, base = routes()
    sid = seeded.sids[0]
    first = c.get(base + "/reasoning", headers=AUTH).json()
    assert first["next_cursor"]
    assert c.get(base + "/reasoning", params={"session": sid, "kind": "global",
                 "cursor": first["next_cursor"]},
                 headers=AUTH).status_code == 422


def test_line_matches_uses_selected_cohort_and_omits_transcript_conflicts(routes):
    seeded, _, c, base = routes("lines", own=True)
    first, second = seeded.sids
    combo = seeded.key("miti", "A")
    # The first session misses every other combo, so it leaves the paired cohort of all combos.
    for cell in seeded.services.repository.list_cells(seeded.eval_run_id):
        if cell.sid == first and f"{cell.engine}|{cell.combo_key}" != combo:
            edit_cell(seeded, cell.cell_id, {"status": "cancelled"})
    params = {"combo": combo, "code": "question", "metric": "question"}
    assert c.get(base + "/line-matches", params=params, headers=AUTH).json() == {
        "session_ids": [second]}
    assert c.get(base + "/line-matches", params={**params, "combos": combo},
                 headers=AUTH).json() == {"session_ids": [first, second]}
    seeded, _, c, base = routes("lines", own=True)
    change_transcript(seeded, 0)
    assert c.get(base + "/line-matches", params=params, headers=AUTH).json() == {
        "session_ids": [seeded.sids[1]]}


def test_every_projection_carries_dataset_session_labels(routes):
    seeded, _, c, base = routes()
    assert all(label != sid for sid, label in seeded.labels.items())
    response = c.get(base + "/reasoning", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json()["session_labels"] == seeded.labels


def test_report_meta_carries_dataset_session_labels(routes):
    seeded, _, c, base = routes()
    response = c.get(reports(base) + "/overview", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json()["meta"]["session_labels"] == seeded.labels


def test_unpriced_and_no_usage_are_na_cost(routes):
    seeded, _, c, base = routes(own=True)
    for cell in seeded.services.repository.list_cells(seeded.eval_run_id):
        if cell.engine == "miti":
            drop_cost_and_price(seeded, cell.cell_id)
    data = c.get(reports(base) + "/overview", headers=AUTH).json()
    row = next(r for section in data["sections"] for r in section["rows"]
               if r["metric"] == "ops_cost" and r["combo"] == seeded.key("miti", "A"))
    assert row["extra"]["cell"]["na"]
