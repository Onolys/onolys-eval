"""The web fixtures record compare responses from synthetic scenarios.

Run under the Firestore emulator. Set UPDATE_WEB_FIXTURES=1 to deliberately refresh them.
"""
import json
import os
from pathlib import Path

import pytest
from compare import builder
from helpers.app import AUTH, client
from helpers.compare_seed import seed
from onolys_eval.metrics.lines import no_line_output
from onolys_eval.summary.run_report import parse_report

from onolys_eval_backend.costs import PriceBook

FIXTURES = Path(__file__).resolve().parents[2] / "web/src/compare/fixtures"
REPORTS = Path(__file__).resolve().parent / "compare/fixtures"
ENDPOINTS = {
    "report-overview": "reports/overview",
    "report-deep-dive": "reports/deep-dive",
    "report-analysis": "reports/more-analysis",
    "reasoning": "reasoning",
    "lines": "lines",
    "turn": "turn",
}


def check_fixture(path, body):
    if os.environ.get("UPDATE_WEB_FIXTURES"):
        path.write_text(json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    assert json.loads(path.read_text()) == body


@pytest.mark.parametrize("fixture,endpoint", ENDPOINTS.items())
def test_web_fixture_matches_backend(compare_world, fixture, endpoint):
    seeded = compare_world.shared("lines")
    run_ids = [seeded.key("miti", "A"), seeded.key("miti", "B")]
    params = {}
    if fixture in {"lines", "turn"}:
        run_ids[1] = seeded.key("oneshot-single", "B")
        params["session"] = seeded.items[0]
    if fixture == "turn":
        params["turn_id"] = "t3"

    response = client(services=seeded.services).get(
        f"/v1/compare/{endpoint}", params={**params, "runs": ",".join(run_ids)}, headers=AUTH)
    assert response.status_code == 200, response.text
    check_fixture(FIXTURES / f"{fixture}.json", response.json())


@pytest.mark.parametrize(("evaluation", "combo"), [("miti-parts", "A"), ("miti-jev", "J")])
def test_part_coding_report_and_web_fixture(native_services, evaluation, combo):
    is_jev = evaluation == "miti-jev"
    scenario = builder.Scenario(evaluation, f"synthetic-{evaluation}", engines=(evaluation,), combos=(combo,))
    counts = dict.fromkeys(builder.COUNT_IDS, 0) | {"question": 1, "affirm": 1}
    quotes = {"question": "What has helped?", "affirm": "You have worked hard."}
    labels = [("t1", list(quotes)), *((f"t{i}", []) for i in range(3, 10, 2))]
    scenario.add_session(1, n_turns=10, counts=counts, utt=labels)
    text = " ".join(quotes.values())
    scenario.sessions[1]["transcript"]["turns"][0]["text"] = text
    globals_ = dict(zip(builder.GLOBAL_IDS, (2, 3, 4, 5) if is_jev else (3, 3, 3, 3), strict=True))
    scenario.add_run(1, combo, counts=counts, globals_=globals_,
                     lines={code: ["t1"] for code in quotes})
    for item in scenario.cells[0]["report"]["behaviours"]:
        if item["item_id"] in quotes:
            quote = quotes[item["item_id"]]
            start = text.index(quote)
            item["instances"][0].update(quote=quote, start=start, end=start + len(quote), rationale="")

    spec = scenario.to_dict()
    if is_jev:
        spec["prices"] = PriceBook.from_yaml().models
    seeded = seed(native_services, spec, engine_version=None if is_jev else 1)
    key = seeded.key(evaluation, combo)
    cell_id = seeded.cell_id(0, evaluation, combo)
    report = seeded.services.repository.get_report(cell_id)
    parsed = parse_report(evaluation, {"report": report}, run_id=cell_id)
    assert parsed.status == "ok"
    assert not no_line_output([parsed], evaluation)
    instances = {item["item_id"]: [(entry["turn_id"], entry["quote"], entry["rationale"])
                                  for entry in item["instances"]]
                 for item in report["behaviours"] if item["instances"]}
    assert instances == {code: [("t1", quote, "")] for code, quote in quotes.items()}

    with client(services=seeded.services) as c:
        def get(endpoint, **params):
            response = c.get(f"/v1/compare/{endpoint}", params={"runs": key, **params}, headers=AUTH)
            assert response.status_code == 200, response.text
            return response.json()

        leaderboard = get("reports/overview")["sections"][0]["rows"]
        if is_jev:
            cell = seeded.services.repository.get_cell(cell_id)
            assert cell.route_snapshot.route.litellm_id == "typesafe/jev-1.14.0"
            assert cell.usage["cost_usd"] is None
            [cost] = [row for row in leaderboard if row["metric"] == "ops_cost" and row["combo"] == key]
            # The fixture records 10,100 input tokens. The bundled rate is $0.042 per million.
            assert cost["value"] == pytest.approx(0.0004242)
            assert cost["na"] is None
            globals_response = get("globals", session=seeded.items[0])
        reasoning = get("reasoning", session=seeded.items[0], kind="global")
        if is_jev:
            assert reasoning["groups"] == []
        else:
            assert {group["code"] for group in reasoning["groups"]} == set(globals_)
            for group in reasoning["groups"]:
                [snippet] = group["snippets"]
                assert snippet["rationale"] == ""
                assert snippet["withheld"] is False
                assert snippet["evidence"] == [
                    {"turn_id": "t1", "quote": text},
                    {"turn_id": "t2", "quote": "Synthetic client turn 2."},
                ]
        metrics = {"line_accuracy", "macro_f1", "slot_accuracy", "slot_macro_f1"}
        scores = {row["metric"]: (row["value"], row["na"]) for row in leaderboard
                  if row["combo"] == key and row["metric"] in metrics}
        assert scores == dict.fromkeys(metrics, (1.0, None))
        groups = get("reasoning", session=seeded.items[0], combo=key, code="question")["groups"]
        assert groups == [{"code": "question", "snippets": [{
            "session_id": seeded.items[0], "combo_key": key, "repeat": 0, "turn_id": "t1",
            "quote": quotes["question"], "quote_verified": True, "rationale": "", "withheld": False,
        }]}]
        sections = get("reports/deep-dive")["sections"]
        rationale_rows = next(section["rows"] for section in sections if section["id"] == "rationales")
        assert not any(row["metric"] == "rationale_count" for row in rationale_rows)
        for section_id, metric in (("lines", "line_detail"), ("slots", "slot_detail")):
            [row] = next(section["rows"] for section in sections if section["id"] == section_id)
            assert (row["metric"], row["combo"], row["value"], row["na"]) == (metric, key, 1.0, None)
        lines = get("lines", session=seeded.items[0])
        turn = get("turn", session=seeded.items[0], turn_id="t1")

    lane = lines["lanes"][key]
    assert lane["supports_reasons"] is False
    assert lane["turns"]["t1"] == [["affirm", "question"]]
    assert lane["reasons"]["t1"] == [[{"code": code, "quote": quote} for code, quote in quotes.items()]]
    assert [(snippet["quote"], snippet["quote_verified"], snippet["rationale"], snippet["withheld"])
            for snippet in turn["combos"][key]["rationales"]] == [
        (quote, True, "", False) for quote in quotes.values()]
    if is_jev:
        assert report["tips"] == []
        assert {item["item_id"]: (item["onolys"]["score"], item["onolys"]["reason"],
                                  item["onolys"]["evidence"]) for item in report["globals"]} == {
            name: (score, "", []) for name, score in globals_.items()
        }
        classifier = report["classifier"]
        assert [(part["turn_id"], part["label"]) for part in classifier["parts"]] == [
            ("t1", "question"), ("t1", "affirm"), *((turn_id, "none") for turn_id, _ in labels[1:]),
        ]
        for part in classifier["parts"]:
            alternative = "question" if part["label"] == "none" else "none"
            assert part["probabilities"] == {part["label"]: 0.8, alternative: 0.2}
        assert classifier["globals"] == {
            name: {"label": str(score), "probabilities": {str(score): 0.8, "1": 0.2}}
            for name, score in globals_.items()
        }
        [session] = globals_response["sessions"]
        [repeat] = session["runs"][key]
        assert repeat["globals"] == globals_
        assert repeat["reasons"] == {name: {"evidence": []} for name in globals_}
        assert repeat["tips"] == []
        check_fixture(REPORTS / "miti-jev-report.json", {**report, "created_at": builder.iso(builder.BASE)})
        check_fixture(FIXTURES / "miti-jev.json", {"lines": lines, "turn": turn,
                                                 "globals": globals_response, "global_reasoning": reasoning})
        return

    # Keep the report fields used by Compare, excluding engine and request metadata.
    check_fixture(REPORTS / "miti-parts-report.json", {
        "behaviours": [{field: item[field] for field in ("item_id", "onolys_count", "instances")}
                       for item in report["behaviours"]],
        "globals": [{"item_id": item["item_id"], "onolys": item["onolys"]}
                    for item in report["globals"]],
        "tips": report["tips"],
    })
    check_fixture(FIXTURES / "miti-parts.json", {"lines": lines, "turn": turn})
