"""Table tests for selection validation, plan_units and the request/run wiring."""
# ruff: noqa: F811, F401

import json
from pathlib import Path

import pytest
from helpers.app import client
from helpers.runs import eval_routes, queued, services, start

from onolys_eval_backend.matrix import RunTooLarge, SelectionError, plan_units, validate_selection

FIXTURE = json.loads(
    (Path(__file__).parents[2] / "fixtures" / "selection_cases.json").read_text()
)
KEYS = lambda items: [f"{c['model']}/{c['tier']}/{c['effort']}" for c in items]  # noqa: E731


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_table(case):
    expect = case["expect"]
    sessions = [{"session_id": f"s{i}"} for i in range(case["sessions"])]

    def run():
        combos, dropped = validate_selection(FIXTURE["models"], case["selection"])
        return combos, dropped, plan_units(sessions, case["engines"], combos, case["repeats"])

    if "error" in expect:
        with pytest.raises((SelectionError, RunTooLarge)) as err:
            run()
        assert str(err.value) == expect["error"]
        return
    combos, dropped, units = run()
    assert KEYS(combos) == expect["combos"] and KEYS(dropped) == expect["dropped"]
    assert len(units) == expect["units"]


def test_plan_units_shape():
    combo = {"model": "claude", "tier": "t", "effort": "low"}
    units = plan_units([{"session_id": "a"}], ["miti"], [combo], 3)
    assert [(u["session_id"], u["engine"], u["repeat"]) for u in units] == [
        ("a", "miti", 0), ("a", "miti", 1), ("a", "miti", 2),
    ]
    assert units[0]["combo_key"] == "claude/t/low" and units[0]["combo"] == combo


def test_specific_422_message_and_no_writes(services):
    c = client(services=services)
    bad = {"models": ["claude"], "tiers": [], "efforts": ["low"]}
    response = start(c, engines=["miti"], selection=bad)
    assert response.status_code == 422
    assert response.json()["detail"] == "Model 'claude' has no selected tier."
    assert services.repository.list_runs() == {} and queued(services) == []


def test_openai_full_matrix_pins_routes_and_drops_only_sol_none(services):
    selection = {
        "models": ["openai"], "tiers": ["gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna"],
        "efforts": ["none", "low", "medium", "high", "xhigh", "max"],
    }
    response = start(client(services=services), selection=selection)
    assert response.status_code == 200, response.text
    rows = response.json()["runs"]
    assert len(rows) == 17
    assert "openai/gpt-6.1-sol/none" not in {row["combo_key"] for row in rows}
    for row in rows:
        doc = services.repository.get_run(row["run_id"])
        assert doc["combo"]["model"] == "openai"
        route = doc["route_snapshot"]["route"]
        assert route["litellm_id"].startswith("openai/gpt-6")
        assert route["context_tokens"] == 1050000
        assert route["extra_params"]["reasoning_effort"] == doc["combo"]["effort"]
