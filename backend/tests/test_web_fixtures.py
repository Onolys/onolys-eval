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


def test_miti_parts_report_and_web_fixture(native_services):
    scenario = builder.Scenario("miti-parts", "synthetic-miti-parts", engines=("miti-parts",))
    counts = dict.fromkeys(builder.COUNT_IDS, 0) | {"question": 1, "affirm": 1}
    quotes = {"question": "What has helped?", "affirm": "You have worked hard."}
    labels = [("t1", list(quotes)), *((f"t{i}", []) for i in range(3, 10, 2))]
    scenario.add_session(1, n_turns=10, counts=counts, utt=labels)
    text = " ".join(quotes.values())
    scenario.sessions[1]["transcript"]["turns"][0]["text"] = text
    scenario.add_run(1, "A", counts=counts, globals_=dict.fromkeys(builder.GLOBAL_IDS, 3),
                     lines={code: ["t1"] for code in quotes})
    for item in scenario.cells[0]["report"]["behaviours"]:
        if item["item_id"] in quotes:
            quote = quotes[item["item_id"]]
            start = text.index(quote)
            item["instances"][0].update(quote=quote, start=start, end=start + len(quote), rationale="")

    seeded = seed(native_services, scenario.to_dict())
    key = seeded.key("miti-parts", "A")
    report = seeded.services.repository.get_report(seeded.cell_id(0, "miti-parts", "A"))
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
        metrics = {"line_accuracy", "macro_f1", "slot_accuracy", "slot_macro_f1"}
        scores = {row["metric"]: (row["value"], row["na"]) for row in leaderboard
                  if row["combo"] == key and row["metric"] in metrics}
        assert scores == dict.fromkeys(metrics, (1.0, None))
        sections = get("reports/deep-dive")["sections"]
        for section_id, metric in (("lines", "line_detail"), ("slots", "slot_detail")):
            [row] = next(section["rows"] for section in sections if section["id"] == section_id)
            assert (row["metric"], row["combo"], row["value"], row["na"]) == (metric, key, 1.0, None)
        lines = get("lines", session=seeded.items[0])
        turn = get("turn", session=seeded.items[0], turn_id="t1")

    lane = lines["lanes"][key]
    assert lane["supports_reasons"] is False
    assert lane["turns"]["t1"] == [["affirm", "question"]]
    assert lane["reasons"]["t1"] == [[{"code": code, "quote": quote} for code, quote in quotes.items()]]
    assert [(snippet["quote"], snippet["quote_verified"])
            for snippet in turn["combos"][key]["rationales"]] == [(quote, True) for quote in quotes.values()]
    # Keep the report fields used by Compare, excluding engine and request metadata.
    check_fixture(REPORTS / "miti-parts-report.json", {
        "behaviours": [{field: item[field] for field in ("item_id", "onolys_count", "instances")}
                       for item in report["behaviours"]],
        "globals": [{"item_id": item["item_id"], "onolys": item["onolys"]}
                    for item in report["globals"]],
        "tips": report["tips"],
    })
    check_fixture(FIXTURES / "miti-parts.json", {"lines": lines, "turn": turn})
