"""Compare route contract and privacy tests over synthetic scenarios in the real stores."""
from copy import deepcopy

import pytest
from compare.builder import Scenario, combo_key
from compare.data import load_scenario
from helpers.app import AUTH, client
from helpers.compare_edits import (
    RecordingSource,
    add_attempt,
    change_transcript,
    drop_cost_and_price,
    edit_group,
    edit_report,
)
from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.summary import run_report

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

        def get(path, *, params=None, headers=AUTH):
            return c.get(path, params={"runs": ",".join(seeded.keys[:4]), **(params or {})},
                         headers=headers)

        return seeded, source, get, "/v1/compare"
    return make


def reports(base):
    return base + "/reports"


@pytest.mark.parametrize("name,code", [("running", "not_finished"), ("no_completed", "no_completed_runs")])
def test_status_errors(routes, name, code):
    _, _, c, base = routes(name)
    response = c(reports(base) + "/overview", headers=AUTH)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == code


def test_missing_group_and_session_are_404(routes):
    _, _, c, base = routes()
    assert c(base + "/lines", params={"session": "outside"}).status_code == 404
    assert c(reports(base) + "/overview", params={"runs": "no-such-run"}).status_code == 404


def test_no_human_keeps_operational_results(routes):
    _, _, c, base = routes(with_gold=False)
    data = c(reports(base) + "/overview", headers=AUTH).json()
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
    page = c(base + "/reasoning", headers=AUTH).json()
    snippets = [x for g in page["groups"] for x in g["snippets"]]
    assert len(snippets) == 50
    assert page["next_cursor"]
    assert any(x["rationale"] == "" and x["withheld"] for x in snippets)
    second = c(base + "/reasoning", params={"cursor": page["next_cursor"]}, headers=AUTH)
    assert second.status_code == 200
    assert second.json() != page
    assert c(base + "/reasoning", params={"cursor": "bad"}).status_code == 422
    filtered = c(base + "/reasoning", params={"code": "question"}).json()
    assert all(g["code"] == "question" for g in filtered["groups"])


def test_line_table_requires_auth_and_valid_runs():
    http = client()
    route = "/v1/compare/line-table"
    assert http.get(route).status_code == 401
    response = http.get(route, params={"runs": "a,a"}, headers=AUTH)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_runs"


def test_line_table_missing_without_human_line_labels(routes):
    _, _, c, base = routes("lines", with_gold=False)
    response = c(base + "/line-table")
    assert response.status_code == 200, response.text
    assert response.json() == {"rows": [], "missing": "human"}


def test_line_table_all_matches_overview_across_the_miti_family(routes):
    seeded, source, c, base = routes("lines", record=True)
    response = c(base + "/line-table")
    assert response.status_code == 200, response.text
    all_row = response.json()["rows"][-1]
    assert {call[1] for call in source.calls if call[0] == "report"} == set(seeded.sids)
    overview = c(reports(base) + "/overview").json()
    expected = {row["combo"]: row["value"] for section in overview["sections"]
                for row in section["rows"] if row["metric"] == "line_accuracy"}
    assert len(expected) == 4
    assert {key: cell["value"] for key, cell in all_row["runs"].items()} == expected
    deep_dive = c(reports(base) + "/deep-dive").json()
    line_detail = next(section for section in deep_dive["sections"] if section["id"] == "lines")
    assert {key: cell["aligned"] for key, cell in all_row["runs"].items()} == {
        row["combo"]: row["extra"]["aligned"] for row in line_detail["rows"]
    }


@pytest.fixture
def slot_styles():
    """Two MITI runs with the same volley slots and different turn tags."""
    scenario = Scenario("slot-styles", "casaa-miti421-video2013", combos=("A", "B"),
                        engines=("miti",))
    counts = {code: int(code in {"gi", "cr"}) for code in COUNT_IDS}
    globals_ = dict.fromkeys(GLOBAL_IDS, 4)
    # Later neutral volleys meet the engine's minimum input length and have no gold labels.
    scenario.add_session(1, n_turns=10, counts=counts, globals_=globals_,
                         utt=[("t1", ["gi"]), ("t3", ["cr"])])
    turns = scenario.sessions[1]["transcript"]["turns"]
    turns[0]["text"] = "The group meets on Mondays."
    turns[1]["text"] = "Mm-hm."
    reflection, information = "You have a plan.", "They meet at noon."
    turns[2]["text"] = f"{reflection} {information}"
    turns[3]["text"] = "I will ask my friend whether she can come with me next Monday."
    scenario.add_run(1, "A", counts=counts, globals_=globals_, lines={"gi": ["t1"], "cr": ["t3"]})
    scenario.add_run(1, "B", counts=counts, globals_=globals_, lines={"gi": ["t3"], "cr": ["t3"]})
    parts = {row["item_id"]: row["instances"] for row in scenario.cells[-1]["report"]["behaviours"]}
    parts["cr"][0].update(end=len(reflection), quote=reflection)
    parts["gi"][0].update(start=len(reflection) + 1, quote=information)
    return scenario.to_dict()


def test_slot_report_compares_volley_and_parts_styles_by_saved_run_id(routes, slot_styles):
    seeded, _, get, base = routes(scenario=slot_styles)
    volley_key, parts_key = seeded.keys
    overview = get(reports(base) + "/overview")
    assert overview.status_code == 200, overview.text
    leaderboard = overview.json()["sections"][0]
    rows = {(row["metric"], row["combo"]): row["value"] for row in leaderboard["rows"]}
    assert rows["line_accuracy", volley_key] == 1.0
    assert rows["line_accuracy", parts_key] < 1.0
    for key in (volley_key, parts_key):
        assert rows["slot_accuracy", key] == rows["slot_macro_f1", key] == 1.0

    deep_dive = get(reports(base) + "/deep-dive")
    assert deep_dive.status_code == 200, deep_dive.text
    section = next(section for section in deep_dive.json()["sections"] if section["id"] == "slots")
    details = {row["combo"]: row["extra"] for row in section["rows"]}
    assert set(details) == {volley_key, parts_key}
    assert details[volley_key] == details[parts_key]
    assert details[volley_key]["aligned"] == 1
    for code in ("cr", "gi"):
        assert details[volley_key]["per_code"][code] == {"p": 1.0, "r": 1.0, "f1": 1.0}


def test_lines_popup_safe_projections_and_fresh_hash(routes):
    seeded, _, c, base = routes("lines", own=True)
    params = {"session": seeded.items[0]}
    response = c(base + "/lines", params=params)
    assert response.status_code == 200
    data = response.json()
    assert data["turns"]
    tid = data["turns"][0]["id"]
    popup = c(base + "/turn", params={**params, "turn_id": tid}).json()
    assert popup["text"] == data["turns"][0]["text"]
    assert "human" in popup and "combos" in popup
    assert c(base + "/turn", params={**params, "turn_id": "outside"}).status_code == 404
    change_transcript(seeded, 0)
    for path, opts in [("/lines", params), ("/turn", {**params, "turn_id": tid})]:
        response = c(base + path, params=opts)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "transcript_changed"


def test_inline_reasons_keep_repeats_and_sessions_separate_and_popup_keeps_its_shape(routes):
    seeded, _, c, base = routes("lines", own=True)
    key = seeded.key("miti", "A")
    rationale_by_session = ("First session, first repeat.", "Second session, first repeat.")

    def set_reason(report, quote, rationale):
        question = next(b for b in report["behaviours"] if b["item_id"] == "question")
        question["instances"][0].update(turn_id="t3", quote=quote, rationale=rationale)

    for session, rationale in enumerate(rationale_by_session):
        edit_report(seeded, seeded.cell_id(session, "miti", "A", repeat=0),
                    lambda report, rationale=rationale: set_reason(report, "clinician", rationale))
        edit_report(seeded, seeded.cell_id(session, "miti", "A", repeat=1),
                    lambda report: set_reason(report, "wrong quote", ""))

    response = c(base + "/lines", params={"runs": key, "session": "all"})
    assert response.status_code == 200
    for sid, rationale, session in zip(seeded.items, rationale_by_session,
                                       response.json()["sessions"], strict=True):
        assert session["session_id"] == sid
        groups = session["lanes"][key]["reasons"]["t3"]
        assert [[entry for entry in group if entry["code"] == "question"] for group in groups[:2]] == [
            [{"code": "question", "quote": "clinician", "rationale": rationale, "withheld": False}],
            [{"code": "question", "quote": None, "rationale": "", "withheld": True}],
        ]
        popup = c(base + "/turn", params={"runs": key, "session": sid, "turn_id": "t3"})
        assert popup.status_code == 200
        assert {"session_id": sid, "combo_key": key, "repeat": 1, "turn_id": "t3",
                "quote": None, "quote_verified": False, "rationale": "", "withheld": True
                } in popup.json()["combos"][key]["rationales"]


@pytest.fixture
def repeat_gap(routes):
    scenario = load_scenario("lines")
    first_session = scenario["sessions"][0]["dataset_session_id"]
    first_combo = combo_key("A")
    first, second = [cell for cell in scenario["cells"]
                     if cell["session"] == first_session and cell["combo"] == first_combo]
    third = deepcopy(second)
    third["repeat"] = 2
    scenario["repeats"] = 3
    scenario["cells"].extend([{**deepcopy(cell), "repeat": 2} for cell in scenario["cells"]
                              if cell["repeat"] == 1 and cell is not second] + [third])
    first.update(status="failed", error="synthetic_failure", report=None)
    for repeat, cell in enumerate((second, third), start=2):
        report = cell["report"]
        question = next(row for row in report["behaviours"] if row["item_id"] == "question")
        question["instances"][0].update(turn_id="t3", rationale=f"Line reason for repeat {repeat}.")
        cct = next(row["onolys"] for row in report["globals"] if row["item_id"] == "cct")
        cct.update(score=repeat, reason=f"Global reason for repeat {repeat}.", evidence=[
            {"turn_id": "t3", "quote": ("Synthetic" if repeat == 2 else "clinician")},
        ])

    seeded, _, get, base = routes(scenario=scenario)
    key, other = seeded.key("miti", "A"), seeded.key("miti", "B")
    repository = seeded.services.repository
    saved = repository.get_run(key)
    saved["sessions"][seeded.sids[0]]["runs"].append({
        "repeat": 3, "engine": "miti", "combo_key": first_combo, "attempt": 0,
        "status": "cancelled", "error": "cancelled", "run_id": None,
    })
    repository.update_run(key, {"repeats": 5, "sessions": saved["sessions"]})
    repository.update_run(other, {"repeats": 2})
    params = {"runs": f"{key},{other}", "session": seeded.items[0]}
    return get, base, params, key, other


def test_inline_reasons_use_the_saved_repeat_indices(repeat_gap):
    get, base, params, key, _ = repeat_gap
    response = get(base + "/lines", params=params)
    assert response.status_code == 200, response.text
    lane = response.json()["lanes"][key]
    assert lane["repeats"] == 2
    assert lane["repeat_indices"] == [1, 2]
    assert [next(reason["rationale"] for reason in group if reason["code"] == "question")
            for group in lane["reasons"]["t3"]] == [
        "Line reason for repeat 2.", "Line reason for repeat 3.",
    ]


def test_globals_show_all_configured_repeat_slots_for_each_run(repeat_gap):
    get, base, params, key, other = repeat_gap
    response = get(base + "/globals", params={**params, "globals": "cct"})
    assert response.status_code == 200, response.text
    row, = response.json()["sessions"]
    repeats = row["runs"][key]
    assert [entry["repeat"] for entry in repeats] == [0, 1, 2, 3, 4]
    assert [entry["repeat"] for entry in row["runs"][other]] == [0, 1]
    assert [entry["globals"] for entry in repeats] == [{}, {"cct": 2}, {"cct": 3}, {}, {}]
    assert [entry.get("na", {}).get("reason") for entry in repeats] == [
        "Run failed", None, None, "Run cancelled", "No saved output",
    ]
    for entry, quote in zip(repeats[1:3], ("Synthetic", "clinician"), strict=True):
        assert entry["reasons"]["cct"] == {
            "reason": f"Global reason for repeat {entry['repeat'] + 1}.",
            "withheld": False, "evidence": [{"turn_id": "t3", "quote": quote}],
        }


@pytest.mark.parametrize("name,with_gold", [
    ("lines", True), ("lines", False), ("twelve_sessions", True),
])
@pytest.mark.parametrize("selected", [False, True])
def test_all_lines_matches_every_session_payload(routes, name, with_gold, selected):
    seeded, _, c, base = routes(name, with_gold=with_gold)
    params = {"runs": seeded.keys[-1]} if selected else {}
    response = c(base + "/lines", params=params, headers=AUTH)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"sessions"}
    assert [session["session_id"] for session in payload["sessions"]] == seeded.items
    for session in payload["sessions"]:
        sibling = c(base + "/lines", params={**params, "session": session["session_id"]})
        assert sibling.status_code == 200, sibling.text
        assert session == sibling.json()
        expected_keys = [seeded.keys[-1]] if selected else seeded.keys[:4]
        assert [combo["combo_key"] for combo in session["combos"]] == expected_keys
        assert set(session["lanes"]) == (
            set(expected_keys) | {"human"} if session["missing"] is None else set())


def test_all_lines_errors_match_session_lines(routes):
    seeded, _, c, base = routes("lines", own=True)
    for params in ({}, {"session": seeded.items[0]}):
        assert c(base + "/lines", params=params, headers={}).status_code == 401
        response = c(base + "/lines", params={**params, "combos": "unknown"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_combos"
    for params in ({}, {"session": "outside"}):
        response = c(base + "/lines", params={**params, "runs": "no-such-run"})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    # A terminal cache hit must still detect a change in any session's transcript.
    assert c(base + "/lines", headers=AUTH).status_code == 200
    change_transcript(seeded, 1)
    response = c(base + "/lines", params={"session": seeded.items[1]})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "transcript_changed"
    # "All" skips the changed session instead of failing the whole response.
    response = c(base + "/lines", headers=AUTH)
    assert response.status_code == 200
    assert [s["session_id"] for s in response.json()["sessions"]] == [
        sid for i, sid in enumerate(seeded.items) if i != 1]


@pytest.mark.parametrize("limit", ["max_runs", "max_attempts"])
def test_all_lines_preserves_compare_read_limits(routes, monkeypatch, limit):
    seeded, _, c, base = routes("lines")
    monkeypatch.setattr(compare_request, "ServiceEvalRunSource", lambda services:
                        ServiceEvalRunSource(services, **{limit: 1}))
    for params in ({}, {"session": seeded.items[0]}):
        response = c(base + "/lines", params=params)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "compare_limit_exceeded"

def test_unparseable_latest_attempt_excluded_and_not_replaced_by_earlier_done(routes):
    seeded, _, c, base = routes(own=True)
    add_attempt(seeded, 0, "miti", "A", {})
    data = c(reports(base) + "/overview", headers=AUTH).json()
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
    first, second = seeded.items
    edit_group(seeded, {"done_units": 11, "total_units": 15})
    change_transcript(seeded, 1)
    header = c(reports(base) + "/overview", headers=AUTH).json()["meta"]["header"]
    assert header["progress"] == {"done_units": 29, "total_units": 33}
    assert header["line_sessions"] == [
        {"session_id": first, "matched_lines": 5},
        {"session_id": second, "matched_lines": None}]
    assert header["coverage"]["runs_total"] == 24


def test_line_session_choices_without_gold_are_zero(routes):
    _, _, c, base = routes("lines", with_gold=False)
    header = c(reports(base) + "/overview", headers=AUTH).json()["meta"]["header"]
    assert all(row["matched_lines"] == 0 for row in header["line_sessions"])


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
    sid = seeded.items[0]
    notes, cursor = [], None
    while True:
        params = {"code": "question", **({"cursor": cursor} if cursor else {})}
        page = c(base + "/reasoning", params=params, headers=AUTH).json()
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
    filtered = c(base + "/reasoning", params={"combo": seeded.key("miti", "A")},
                     headers=AUTH).json()
    assert all(not g.get("human_notes") for g in filtered["groups"])


def test_reasoning_global_session_filter_and_cursor_scope(routes):
    seeded, _, c, base = routes("lines")
    sid = seeded.items[0]
    params = {"session": sid, "kind": "global"}
    response = c(base + "/reasoning", params=params, headers=AUTH)
    assert response.status_code == 200
    page = response.json()
    assert page["groups"]
    for group in page["groups"]:
        assert group["code"] in {"cct", "sst", "partnership", "empathy"}
        assert not group.get("human_notes")
        assert all(snippet["session_id"] == sid and "evidence" in snippet
                   for snippet in group["snippets"])
    assert c(base + "/reasoning", params={"session": "outside"},
                 headers=AUTH).status_code == 404
    assert c(base + "/reasoning", params={"kind": "unknown"},
                 headers=AUTH).status_code == 422
    seeded, _, c, base = routes()
    sid = seeded.items[0]
    first = c(base + "/reasoning", headers=AUTH).json()
    assert first["next_cursor"]
    assert c(base + "/reasoning", params={"session": sid, "kind": "global",
                 "cursor": first["next_cursor"]},
                 headers=AUTH).status_code == 422


def test_every_projection_carries_dataset_session_labels(routes):
    seeded, _, c, base = routes()
    assert all(label != sid for sid, label in seeded.labels.items())
    response = c(base + "/reasoning", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json()["session_labels"] == seeded.labels


def test_report_meta_carries_dataset_session_labels(routes):
    seeded, _, c, base = routes()
    response = c(reports(base) + "/overview", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json()["meta"]["session_labels"] == seeded.labels


def test_unpriced_and_no_usage_are_na_cost(routes):
    seeded, _, c, base = routes(own=True)
    for cell in seeded.services.repository.list_cells(seeded.eval_run_id):
        if cell.engine == "miti":
            drop_cost_and_price(seeded, cell.cell_id)
    data = c(reports(base) + "/overview", headers=AUTH).json()
    row = next(r for section in data["sections"] for r in section["rows"]
               if r["metric"] == "ops_cost" and r["combo"] == seeded.key("miti", "A"))
    assert row["extra"]["cell"]["na"]


TIP = {
    "rank": 1, "title": "Ask an open question", "item_id": "question",
    "observation": "The clinician asked a closed question.",
    "quote": {"turn_id": "t3", "start": 0, "end": 9, "text": "Synthetic"},
    "alternative": "What do you want to change?",
    "why_it_matters": "An open question invites the client to elaborate.",
}


@pytest.mark.parametrize("count", [1, 4])
def test_globals_route_matches_line_scores(routes, count):
    seeded, _, get, base = routes("lines")
    keys = seeded.keys[:count]
    params = {"runs": ",".join(keys), "session": "all", "globals": ",".join(GLOBAL_IDS)}
    response = get(base + "/globals", params=params)
    assert response.status_code == 200, response.text
    sessions = response.json()["sessions"]
    assert [row["session_id"] for row in sessions] == seeded.items
    for row in sessions:
        selected = {**params, "session": row["session_id"]}
        line_scores = get(base + "/lines", params=selected).json()["globals"]
        assert set(row["human"]) == set(GLOBAL_IDS)
        assert row["human"] == line_scores["human"]
        assert list(row["runs"]) == keys
        for key, repeats in row["runs"].items():
            assert [repeat["repeat"] for repeat in repeats] == [0, 1, 2]
            assert [repeat["globals"] for repeat in repeats] == line_scores["combos"][key]
        one = get(base + "/globals", params=selected)
        assert one.status_code == 200, one.text
        assert one.json() == {"sessions": [row]}


def test_globals_filters_saved_reasons_and_scores_but_keeps_complete_tips(routes):
    seeded, _, get, base = routes("lines", own=True)
    key = seeded.key("miti", "A")

    def edit(report, score, reason):
        cct = next(row["onolys"] for row in report["globals"] if row["item_id"] == "cct")
        cct.update(score=score, reason=reason, evidence=[
            {"turn_id": "t3", "quote": "clinician"},
            {"turn_id": "t2", "quote": "clinician"},
            {"turn_id": "t1", "quote": "clinician"},
            {"turn_id": "t3", "quote": ""},
            {"turn_id": "t3", "quote": "CLINICIAN"},
            {"turn_id": "missing", "quote": "clinician"},
        ])
        report["tips"] = [TIP]

    edit_report(seeded, seeded.cell_id(0, "miti", "A", repeat=0),
                lambda report: edit(report, 3, "Saved reason."))
    edit_report(seeded, seeded.cell_id(0, "miti", "A", repeat=1),
                lambda report: edit(report, 4, ""))
    selected = {"runs": key, "session": seeded.items[0], "globals": "cct"}
    response = get(base + "/globals", params=selected)
    assert response.status_code == 200, response.text
    row, = response.json()["sessions"]
    assert row["human"] == {"cct": 4}
    repeats = row["runs"][key]
    assert [repeat["globals"] for repeat in repeats[:2]] == [{"cct": 3}, {"cct": 4}]
    for repeat, reason, withheld in zip(repeats[:2], ("Saved reason.", ""), (False, True), strict=True):
        assert repeat["reasons"] == {"cct": {
            "reason": reason, "withheld": withheld,
            "evidence": [{"turn_id": "t3", "quote": "clinician"}],
        }}
        assert repeat["tips"] == [TIP]


def test_globals_can_show_null_scores_for_a_selection_with_no_parseable_repeats(routes):
    seeded, _, get, base = routes("lines", own=True)
    key = seeded.key("miti", "A")

    def null_score(report):
        report["globals"][0]["onolys"]["score"] = None
        report["tips"] = [TIP]

    for session in range(2):
        for repeat in range(3):
            edit_report(seeded, seeded.cell_id(session, "miti", "A", repeat=repeat), null_score)
    assert get(reports(base), params={"runs": key}).status_code == 200
    overview = get(reports(base) + "/overview", params={"runs": key})
    assert overview.status_code == 200, overview.text
    data = overview.json()
    assert data["meta"]["pairing"] == {"paired": 0, "of": 2}
    assert data["meta"]["coverage"]["runs_done"] == 0
    assert data["meta"]["coverage"]["runs_total"] == 6
    assert [entry["reason"] for entry in data["meta"]["excluded"]] == ["unparseable"] * 6
    count_error, = [row for section in data["sections"] for row in section["rows"]
                    if row["metric"] == "count_error" and row["combo"] == key
                    and section["id"] == "leaderboard"]
    assert count_error["value"] is None and count_error["na"]

    response = get(base + "/globals", params={"runs": key, "globals": "cct"})
    assert response.status_code == 200, response.text
    rows = response.json()["sessions"]
    assert [row["session_id"] for row in rows] == seeded.items
    for row in rows:
        assert row["runs"][key] == [
            {"repeat": repeat, "globals": {}, "reasons": {}, "tips": [TIP],
             "na": {"reason": "null_global"}}
            for repeat in (0, 1, 2)
        ]


@pytest.mark.parametrize("invalid_quote", [
    {"turn_id": "outside", "start": 0, "end": 9, "text": "Synthetic"},
    {"turn_id": "t1", "start": 0, "end": 9, "text": "Synthetic"},
    {"turn_id": "t2", "start": 0, "end": 9, "text": "Synthetic"},
    {"turn_id": "t3", "start": 1, "end": 10, "text": "Synthetic"},
    {"turn_id": "t3", "start": 0, "end": 100, "text": "Synthetic clinician turn 3."},
    {"turn_id": "t3", "start": 0, "end": 0, "text": ""},
])
def test_globals_rejects_the_full_report_when_a_tip_has_no_valid_quote(routes, invalid_quote):
    seeded, _, get, base = routes("lines", own=True)
    key = seeded.key("miti", "A")
    cell = seeded.cell_id(0, "miti", "A", repeat=0)
    bad_tip = {**TIP, "rank": 2, "quote": invalid_quote, "observation": "Redacted input."}
    edit_report(seeded, cell, lambda report: report.update(tips=[TIP, bad_tip]))

    params = {"runs": key, "session": seeded.items[0]}
    overview = get(reports(base) + "/overview", params=params)
    assert overview.status_code == 200, overview.text
    assert {"session_id": seeded.items[0], "combo_key": key, "repeat": 0,
            "reason": "unparseable"} in overview.json()["meta"]["excluded"]
    response = get(base + "/globals", params=params)
    assert response.status_code == 200, response.text
    failed, *others = response.json()["sessions"][0]["runs"][key]
    assert failed == {"repeat": 0, "globals": {}, "reasons": {}, "tips": [],
                      "na": {"reason": f"Run {cell} has an invalid tip[1]"}}
    assert all(other["globals"] for other in others)


@pytest.mark.parametrize("tips,context", [
    ({"observation": "Redacted input."}, "tips container"),
    ([{"observation": "Redacted input."}], "tip[0]"),
])
def test_globals_surfaces_safe_context_for_malformed_tips(routes, tips, context):
    seeded, _, get, base = routes("lines", own=True)
    key = seeded.key("miti", "A")
    cell = seeded.cell_id(0, "miti", "A", repeat=0)
    edit_report(seeded, cell, lambda report: report.update(tips=tips))

    response = get(base + "/globals", params={"runs": key, "session": seeded.items[0]})
    assert response.status_code == 200, response.text
    failed = response.json()["sessions"][0]["runs"][key][0]
    assert failed == {"repeat": 0, "globals": {}, "reasons": {}, "tips": [],
                      "na": {"reason": f"Run {cell} has an invalid {context}"}}


def test_globals_omits_quote_only_reasons_and_marks_unavailable_modes(routes, monkeypatch):
    seeded, _, get, base = routes("lines", own=True)
    key = seeded.key("miti", "A")
    # The reason rule applies when these future evaluation IDs have parsed global records.
    monkeypatch.setattr(run_report, "EVALUATION_IDS", (*run_report.EVALUATION_IDS, "miti-parts"))
    engines = {seeded.cell_id(0, "miti", "A", repeat=0): "miti-parts",
               seeded.cell_id(0, "miti", "A", repeat=1): "miti-jev"}
    run_doc = ServiceEvalRunSource.run_doc

    def document(source, sid, run_id):
        doc = run_doc(source, sid, run_id)
        return {**doc, "engine": engines.get(run_id, doc["engine"])}

    monkeypatch.setattr(ServiceEvalRunSource, "run_doc", document)
    response = get(base + "/globals", params={
        "runs": key, "session": seeded.items[0], "globals": "cct",
    })
    assert response.status_code == 200, response.text
    quote_only, unavailable, _ = response.json()["sessions"][0]["runs"][key]
    assert quote_only["reasons"] == {"cct": {"evidence": [
        {"turn_id": "t2", "quote": "Synthetic client turn 2."},
        {"turn_id": "t3", "quote": "Synthetic clinician turn 3."},
    ]}}
    assert unavailable == {"repeat": 1, "globals": {}, "reasons": {}, "tips": [],
                           "na": {"reason": "unknown_engine"}}


def test_globals_checks_auth_filters_and_transcripts_on_cached_reads(routes):
    seeded, _, get, base = routes("lines", own=True)
    path = base + "/globals"
    assert get(path, headers={}).status_code == 401
    for filters in ("cct,question", ",cct", "cct,,sst"):
        response = get(path, params={"globals": filters})
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "invalid_filter"
    assert get(path, params={"session": "outside"}).status_code == 404
    assert get(path).status_code == 200
    blobs = seeded.services.blobs
    ref = seeded.services.repository.get_session(seeded.sids[0]).transcript_ref
    original = blobs.get_bytes(ref.path)
    change_transcript(seeded, 0)
    one = get(path, params={"session": seeded.items[0]})
    assert one.status_code == 409
    assert one.json()["error"]["code"] == "transcript_changed"
    response = get(path)
    assert response.status_code == 200, response.text
    assert [row["session_id"] for row in response.json()["sessions"]] == seeded.items[1:]

    # A projection cached during the mismatch must use fresh evidence after restoration.
    fresh = client(services=seeded.services)
    params = {"runs": seeded.keys[0], "session": seeded.items[0]}
    assert fresh.get(path, params=params, headers=AUTH).status_code == 409
    blobs.put_bytes(ref.path, original, "application/json")
    restored = fresh.get(path, params=params, headers=AUTH)
    assert restored.status_code == 200, restored.text
    row, = restored.json()["sessions"]
    assert row["runs"][seeded.keys[0]][0]["reasons"]["cct"]["evidence"]


def test_globals_validates_tips_only_after_a_changed_transcript_is_restored(routes, caplog):
    seeded, _, get, base = routes("lines", own=True)
    key = seeded.key("miti", "A")
    cell = seeded.cell_id(0, "miti", "A", repeat=0)
    bad_tip = {**TIP, "quote": {**TIP["quote"], "text": "Unverified"}}
    edit_report(seeded, cell, lambda report: report.update(tips=[bad_tip]))
    blobs = seeded.services.blobs
    ref = seeded.services.repository.get_session(seeded.sids[0]).transcript_ref
    original = blobs.get_bytes(ref.path)
    change_transcript(seeded, 0)

    params = {"runs": key, "session": seeded.items[0]}
    response = get(base + "/globals", params=params)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "transcript_changed"
    assert all(cell not in record.message for record in caplog.records)
    blobs.put_bytes(ref.path, original, "application/json")
    restored = get(base + "/globals", params=params)
    assert restored.status_code == 200, restored.text
    failed = restored.json()["sessions"][0]["runs"][key][0]
    assert failed == {"repeat": 0, "globals": {}, "reasons": {}, "tips": [],
                      "na": {"reason": f"Run {cell} has an invalid tip[0]"}}
