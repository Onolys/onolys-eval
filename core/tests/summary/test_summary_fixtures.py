"""Immutable synthetic fixtures validate public contracts without simulated storage."""
import re
import socket

import pytest
from compare import builder
from compare.data import HERE, SCENARIOS, load_scenario
from onolys_engine import Transcript

from onolys_eval.adapters import report_scores
from onolys_eval.gold import Gold
from onolys_eval.metrics.prices import PriceBook
from onolys_eval.summary.source import PriceLookup


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network access in an offline test")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture(params=SCENARIOS)
def scenario(request):
    return load_scenario(request.param)


def key(letter):
    return builder.combo_key(letter)


def finals(scn):
    """Last attempt of every (session label, combo key, repeat)."""
    out = {}
    for c in scn["cells"]:
        out[(c["session"], c["combo"], c["repeat"])] = c
    return out


def gold_of(scn, i):
    return Gold.model_validate(scn["sessions"][i - 1]["gold"])


def counts(scn, session, letter, repeat):
    return report_scores(finals(scn)[(session, key(letter), repeat)]["report"]).counts


def cost(scn, cell):
    litellm_id = next(c["litellm_id"] for c in scn["combos"]
                      if f"{c['model']}/{c['tier']}/{c['effort']}" == cell["combo"])
    return PriceBook(scn["prices"]).estimate(cell["usage"], litellm_id).cost_usd


def test_price_book_satisfies_metric_contract():
    assert isinstance(PriceBook({}), PriceLookup)


def test_every_scenario_validates_public_contracts(scenario):
    assert scenario["synthetic"] is True
    labels = {s["dataset_session_id"] for s in scenario["sessions"]}
    for session in scenario["sessions"]:
        Gold.model_validate(session["gold"])
        Transcript.model_validate(session["transcript"])
    combo_keys = {f"{c['model']}/{c['tier']}/{c['effort']}" for c in scenario["combos"]}
    for cell in scenario["cells"]:
        assert cell["session"] in labels and cell["combo"] in combo_keys
        assert set(cell["engines"]) <= set(scenario["engines"])
        if cell["status"] == "done":
            assert all(isinstance(v, (int, float)) for v in report_scores(cell["report"]).counts.values())
        else:
            assert cell["report"] is None


def test_all_text_is_plainly_synthetic(scenario):
    for session in scenario["sessions"]:
        *coded, closing = session["transcript"]["turns"]
        for turn in coded:
            assert re.fullmatch(r"Synthetic (clinician|client) turn \d+\.", turn["text"])
        assert closing["text"].startswith("Synthetic client turn ")
    for cell in scenario["cells"]:
        report = cell["report"] or {}
        for b in report.get("behaviours", []):
            for i in b["instances"]:
                assert i["rationale"] in ("", f"Synthetic rationale for {b['item_id']} at {i['turn_id']}.")
        for t in report.get("tips", []):
            assert t["observation"].startswith("Synthetic")
    assert "synthetic" in (HERE / "README.md").read_text().lower()
    assert HERE.joinpath(f"{scenario['scenario']}.json").stat().st_size < 400_000


def test_committed_files_match_builder(scenario):
    name = scenario["scenario"]
    assert (HERE / f"{name}.json").read_text() == builder.render(builder.build(name))


def test_every_engine_records_every_combo(scenario):
    assert scenario["engines"] and all(c["engines"] == scenario["engines"] for c in scenario["cells"])


def test_counts_golden_repeats_8_10_12():
    scn = load_scenario("counts_golden")
    assert [counts(scn, "syn-01", "A", r)["question"] for r in (0, 1, 2)] == [8, 10, 12]
    assert gold_of(scn, 1).counts["question"] == 10
    assert [counts(scn, "syn-02", "A", r)["question"] for r in (0, 1, 2)] == [8, 8, 8]
    assert gold_of(scn, 2).counts["question"] == 6
    assert scn["repeats"] == 3
    attempts = [c["attempt"] for c in scn["cells"]
                if c["session"] == "syn-02" and c["repeat"] == 1 and c["combo"] == key("B")]
    assert attempts == [0, 1]


def test_annomi_partial_labels_and_ratio_inputs():
    scn = load_scenario("annomi_partial")
    golds = [Gold.model_validate(s["gold"]) for s in scn["sessions"]]
    g1, _, g3 = golds
    assert (g1.counts["sr"], g1.counts["cr"], g1.counts["question"]) == (3, 1, 2)
    assert g1.summaries.reflection_question_ratio == 2.0 and g1.summaries.pct_cr == 0.25
    assert g1.globals is None and g1.summaries.technical is None
    assert len(g1.counts) == 5 and g1.counts["affirm"] is None
    assert g3.counts["question"] == 0 and g3.summaries.reflection_question_ratio is None
    assert counts(scn, "syn-02", "A", 1)["question"] == 0
    assert counts(scn, "syn-02", "A", 0)["question"] == 2
    assert all(row.codes == [] or len(row.codes) == 1 for g in golds for row in g.utterance_codes)


def test_lines_multi_code_oneshot_and_withheld():
    scn = load_scenario("lines")
    assert any(len(r.codes) > 1 for r in gold_of(scn, 1).utterance_codes)
    final = finals(scn)
    rep2 = final[("syn-01", key("A"), 1)]["report"]
    at_t7 = [x["item_id"] for x in rep2["behaviours"] for i in x["instances"] if i["turn_id"] == "t7"]
    assert sorted(at_t7) == ["affirm", "cr"]
    rep1 = final[("syn-01", key("A"), 0)]["report"]
    assert "" in [i["rationale"] for x in rep1["behaviours"] for i in x["instances"]]
    oneshot = final[("syn-01", key("B"), 0)]["report"]
    assert "behaviours" in oneshot and "globals" in oneshot
    assert report_scores(oneshot).counts and any(b["instances"] for b in oneshot["behaviours"])
    assert scn["sessions"][0]["coded_span"] == {"start_turn": 1, "end_turn": 12}


def test_twelve_sessions_failed_retried_zero_and_unpriced():
    scn = load_scenario("twelve_sessions")
    assert len(scn["sessions"]) == 12 and scn["status"] == "partial"
    a, b, u = key("A"), key("B"), key("U")
    final = finals(scn)
    assert final[("syn-05", a, 0)]["status"] == "failed" and final[("syn-05", a, 0)]["attempt"] == 1
    assert [c["status"] for c in scn["cells"] if c["session"] == "syn-03" and c["combo"] == b] == [
        "failed", "done"]
    assert len([c for c in final.values() if c["status"] == "done" and c["combo"] == a]) == 11
    zero_both = zero_ours = 0
    for i in range(1, 13):
        session = f"syn-{i:02d}"
        if final[(session, a, 0)]["status"] != "done":
            continue
        human = gold_of(scn, i).counts
        ours = counts(scn, session, "A", 0)
        zero_both += sum(human[k] == 0 == ours[k] for k in ours)
        zero_ours += sum(human[k] > 0 == ours[k] for k in ours)
    assert zero_both and zero_ours
    unpriced = [c for c in final.values() if c["combo"] == u]
    assert unpriced and all(cost(scn, c) is None for c in unpriced)
    assert all(cost(scn, c) is not None for c in final.values() if c["combo"] == b)
    assert any(c["usage"].get("cost_usd") is not None for c in final.values() if c["combo"] == a)
    assert all(c["usage"]["input_tokens"] > 0 for c in scn["cells"] if c["status"] == "failed")
    assert PriceBook(scn["prices"]).estimate({"input_tokens": 1}, "mistral/synthetic-unpriced").cost_usd is None


def test_cancelled_partial_cells_and_no_reports():
    scn = load_scenario("cancelled_partial")
    assert scn["status"] == "partial" and scn["cancelled_at"]
    statuses = [c["status"] for c in scn["cells"]]
    assert statuses.count("done") == 7 and statuses.count("cancelled") == 17
    assert all(c["report"] is None for c in scn["cells"] if c["status"] == "cancelled")
    assert sum(c["report"] is not None for c in scn["cells"]) == 7
    assert [c["status"] for c in scn["cells"] if c["session"] == "syn-04"] == ["done", "cancelled"]


@pytest.mark.parametrize("name,quality", [("no_labels_hlqc", ["high", "low"]), ("no_labels_phac", [None, None])])
def test_no_label_datasets(name, quality):
    scn = load_scenario(name)
    golds = [Gold.model_validate(s["gold"]) for s in scn["sessions"]]
    assert [g.quality_label for g in golds] == quality
    assert all(not g.counts and g.globals is None and g.utterance_codes is None for g in golds)
    assert any(c["status"] == "done" for c in scn["cells"])


def test_no_completed_and_running_statuses():
    nc = load_scenario("no_completed")
    assert nc["status"] == "cancelled"
    assert not any(c["status"] == "done" for c in nc["cells"])
    assert {c["status"] for c in nc["cells"]} == {"failed", "cancelled"}
    run = load_scenario("running")
    assert run["status"] == "running"
    assert {c["status"] for c in run["cells"]} == {"done", "running", "queued"}


def test_price_book_reported_cost_wins_and_unknown_is_none():
    book = PriceBook(builder.PRICES)
    assert book.estimate({"input_tokens": 1_000_000, "output_tokens": 0}, "openai/synthetic-mid").cost_usd == 1.0
    assert book.estimate({"cost_usd": 0.0, "input_tokens": 9}, "openai/synthetic-mid").cost_usd == 0.0
    assert book.estimate({"input_tokens": 5}, "nope/none").cost_usd is None


def test_scale_scenario_is_generated_in_memory_under_499_runs():
    scn = builder.scale().to_dict()
    assert len(scn["cells"]) == 498
    assert all(c["report"] is not None for c in scn["cells"])
