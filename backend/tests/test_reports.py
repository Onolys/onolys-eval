"""Report YAML: load checks, evaluation, and the shipped reports against snapshots.

Refresh deliberately with `--snapshot-update`.
"""
import pytest
import yaml
from compare.data import SCENARIOS
from helpers.app import AUTH, client
from helpers.snapshots import CompactJSONSnapshotExtension, ignore_elapsed_s, round_floats
from onolys_engine import Engine
from onolys_eval.constants import EVALUATION_IDS
from onolys_eval.gold import COUNT_IDS

from onolys_eval_backend.reports import REPORTS_DIR, load_reports


@pytest.fixture
def served(compare_world):
    def make(name):
        seeded = compare_world.shared(name)
        c = client(services=seeded.services)
        base = "/v1/compare/reports"

        def get(path="", *, params=None):
            return c.get(base + path, headers=AUTH, params={
                "runs": ",".join(seeded.keys[:4]), **(params or {})})

        return get, c, base, seeded
    return make


# ---- loader ---------------------------------------------------------------------------------

def write(tmp_path, name, text):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / f"{name}.yaml").write_text(text)
    return tmp_path


MINIMAL = """
evaluations: [miti, oneshot-single, oneshot-split, miti-parts, miti-jev]
title: Mine
tabs:
  - id: mine
    title: Mine
    sections:
      - id: a
        title: A
        metrics: [{metrics}]
        chart: {{use: table.ranked}}
"""


def test_shipped_reports_load():
    reports = load_reports()
    assert set(reports) == set(EVALUATION_IDS)
    assert {r.id for r in reports.values()} == {"miti"}
    assert reports["miti-parts"] is reports["miti"]
    assert reports["miti-jev"] is reports["miti"]
    assert {p.stem for p in REPORTS_DIR.glob("*.yaml")} == {"miti"}
    assert [t.id for t in reports["miti"].tabs] == ["overview", "deep-dive", "more-analysis"]
    sections = {s.id: s for t in reports["miti"].tabs for s in t.sections}
    assert set(sections) == {
        "leaderboard", "verdict", "heatmap", "globals", "lines", "slots", "confusion", "rationales",
        "analysis-verdict", "frontier", "reliability", "grid", "error-vs-length", "baseline"}
    assert sections["globals"].chart.model_dump(by_alias=True) == {
        "use": "table.ranked", "with": {"per": "per_session"}}
    assert [m.use for m in sections["globals"].metrics] == ["global_ratings"]
    assert [m.use for m in sections["leaderboard"].metrics] == [
        "count_error", "globals_exact", "line_accuracy", "macro_f1",
        "slot_accuracy", "slot_macro_f1", "ops_cost", "ops_time", "ops_failures"]
    assert sections["leaderboard"].chart.with_["sort"] == "count_error"
    assert [s.id for s in reports["miti"].tabs[1].sections] == [
        "globals", "lines", "slots", "confusion", "rationales"]
    slots = sections["slots"]
    assert slots.title == "Slot-level agreement"
    assert [m.use for m in slots.metrics] == ["slot_detail"]
    assert slots.chart.model_dump(by_alias=True) == {
        "use": "table.ranked", "with": {"per": "per_code"}}


def test_unknown_metric_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(metrics="no_such_metric"))
    with pytest.raises(ValueError, match="unknown metric 'no_such_metric'"):
        load_reports(tmp_path)


@pytest.mark.parametrize("duplicate", ["tab", "section"])
def test_duplicate_ids_are_a_load_error(tmp_path, duplicate):
    doc = yaml.safe_load(MINIMAL.format(metrics="count_error"))
    tab = doc["tabs"][0]
    doc["tabs"].append({**tab, "id": tab["id"] if duplicate == "tab" else "other"})
    write(tmp_path, "mine", yaml.safe_dump(doc))
    with pytest.raises(ValueError, match=f"duplicate {duplicate} ids"):
        load_reports(tmp_path)


def test_unclaimed_evaluation_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(metrics="count_error").replace(
        "miti, oneshot-single, oneshot-split", "miti, oneshot-single"))
    with pytest.raises(ValueError, match="unclaimed.*oneshot-split"):
        load_reports(tmp_path)


def test_duplicate_evaluation_claim_is_a_load_error(tmp_path):
    for name in ("one", "two"):
        write(tmp_path, name, MINIMAL.format(metrics="count_error"))
    with pytest.raises(ValueError, match="claimed.*more than once"):
        load_reports(tmp_path)


def test_unknown_evaluation_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(metrics="count_error").replace(
        "miti-jev]", "miti-jev, unknown]"))
    with pytest.raises(ValueError, match="unknown evaluation"):
        load_reports(tmp_path)


def test_unknown_key_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(metrics="count_error") + "extra: 1\n")
    with pytest.raises(ValueError):
        load_reports(tmp_path)


def test_new_report_is_one_yaml_with_no_code(tmp_path, served, monkeypatch):
    from onolys_eval_backend import app
    write(tmp_path, "another-family", MINIMAL.format(metrics="count_error, ops_cost"))
    assert {r.id for r in load_reports(tmp_path).values()} == {"another-family"}
    monkeypatch.setattr(app, "load_reports", lambda: load_reports(tmp_path))
    get, _, _, seeded = served("counts_golden")
    assert get().json()["evaluation"] == "another-family"
    assert get().json()["tabs"] == [{"id": "mine", "title": "Mine"}]
    response = get("/mine")
    assert response.status_code == 200
    out = response.json()
    assert out["title"] == "Mine"
    [section] = out["sections"]
    assert {r["metric"] for r in section["rows"]} == {"count_error", "ops_cost"}
    assert {r["combo"] for r in section["rows"]} == set(seeded.keys)


# ---- endpoints ------------------------------------------------------------------------------

def test_list_and_get_report(served):
    get, c, base, _ = served("lines")
    assert c.get(base).status_code == 401
    listed = get().json()
    assert listed["evaluation"] == "miti"
    assert listed["tabs"] == [
        {"id": "overview", "title": "Overview"},
        {"id": "deep-dive", "title": "Deep dive"},
        {"id": "more-analysis", "title": "More analysis"}]
    expected = [{key: item[key] for key in ("id", "label", "definition")}
                for item in Engine.load("miti").protocol().data["items"] if item["kind"] == "count"]
    assert len(expected) == 10
    assert listed["codes"][:10] == expected
    assert {c["id"] for c in listed["codes"][10:]} == {"none", "multi"}
    assert all(c["label"] and c["definition"] for c in listed["codes"])
    assert get("/more-analysis").status_code == 200
    assert get("/analysis").status_code == 404
    body = get("/overview").json()
    assert body["title"] == "Overview"
    section = body["sections"][0]
    assert set(section) == {"id", "title", "caption", "chart", "collapsed", "rows", "cohort", "notes"}
    assert section["chart"] == {"use": "table.ranked", "with": {"sort": "count_error", "order": "asc"}}


def test_unknown_report_and_bad_combos(served):
    get, _, _, _ = served("lines")
    assert get("/nope").status_code == 404
    assert get("/overview", params={"combos": "unknown"}).status_code == 422


def test_run_selection_limits_rows(served):
    get, _, _, _ = served("lines")
    full = get("/overview").json()
    one = full["sections"][0]["rows"][0]["combo"]
    only = get("/overview", params={"runs": one}).json()
    assert {r["combo"] for s in only["sections"] for r in s["rows"]} == {one}


def test_report_serves_slot_agreement(served):
    get, _, _, seeded = served("lines")
    key = seeded.key("miti", "A")
    overview = get("/overview", params={"runs": key})
    assert overview.status_code == 200, overview.text
    leaderboard = overview.json()["sections"][0]
    assert [row["metric"] for row in leaderboard["rows"]] == [
        "count_error", "globals_exact", "line_accuracy", "macro_f1",
        "slot_accuracy", "slot_macro_f1", "ops_cost", "ops_time", "ops_failures"]

    deep_dive = get("/deep-dive", params={"runs": key})
    assert deep_dive.status_code == 200, deep_dive.text
    sections = deep_dive.json()["sections"]
    assert [section["id"] for section in sections] == [
        "globals", "lines", "slots", "confusion", "rationales"]
    slots = sections[2]
    assert slots["title"] == "Slot-level agreement"
    assert slots["chart"] == {"use": "table.ranked", "with": {"per": "per_code"}}
    [row] = slots["rows"]
    assert (row["metric"], row["combo"]) == ("slot_detail", key)
    values = {row["metric"]: row["value"] for row in leaderboard["rows"]}
    assert row["value"] == values["slot_accuracy"]
    assert row["extra"]["macro_f1"] == values["slot_macro_f1"]
    assert row["extra"]["per_code"].keys() == set(row["extra"]["codes_labeled"])
    assert set(row["extra"]["per_code"]["question"]) == {"p", "r", "f1"}
    assert row["extra"]["per_code"]["question"]["f1"] > 0


def test_rationales_section_carries_human_count_rows(served):
    """The reasoning roll-up shows each code's paired human count from `item_miss` rows."""
    get, _, _, _ = served("lines")
    section = next(s for s in get("/deep-dive").json()["sections"] if s["id"] == "rationales")
    rows = [r for r in section["rows"] if r["metric"] == "item_miss"]
    assert {r["item"] for r in rows} == set(COUNT_IDS)
    assert all(r["extra"]["paired_human"]["n"] >= 0 for r in rows)
    assert {r["metric"] for r in section["rows"]} == {"rationale_count", "item_miss"}


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "more-analysis"])
def test_report_matches_snapshot(served, snapshot, name, report):
    """Every shipped report on every saved scenario: status and body (numbers must not move).

    One snapshot file holds the status and everything outside the sections; each section has its
    own file, so no tracked file grows past the repository size cap."""
    get, _, _, _ = served(name)
    response = get("/" + report)
    snap = snapshot.use_extension(CompactJSONSnapshotExtension)
    body = response.json()
    sections = body.pop("sections", None)
    top = {"status": response.status_code, "body": body}
    if sections is not None:
        top["section_ids"] = [section["id"] for section in sections]
    assert top == snap(exclude=ignore_elapsed_s, matcher=round_floats, name="report")
    for section in sections or []:
        assert section == snap(exclude=ignore_elapsed_s, matcher=round_floats, name=section["id"])
