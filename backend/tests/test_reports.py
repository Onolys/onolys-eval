"""Report YAML: load checks, evaluation, and the shipped reports against the snapshot goldens.

The goldens are the old tab payloads. Each shipped report must carry every one of their numbers,
value for value, through its sections' rows.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_app import AUTH, client
from test_compare_goldens import FLOAT_PLACES, SCENARIOS
from test_compare_load import FIXTURES, fakes

from onolys_eval_backend import compare_routes
from onolys_eval_backend.costs import PriceBook
from onolys_eval_backend.reports import REPORTS_DIR, load_reports

GOLDENS = Path(__file__).parent / "__snapshots__" / "test_compare_goldens"


def norm(x):
    """Round floats like the goldens so exact comparison is stable."""
    if isinstance(x, float):
        return round(x, FLOAT_PLACES)
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [norm(v) for v in x]
    return x


@pytest.fixture
def served(monkeypatch):
    def make(name):
        scenario = json.loads((FIXTURES / f"{name}.json").read_text())
        source = fakes.FakeEvalRunSource(scenario)
        monkeypatch.setattr(compare_routes, "ServiceEvalRunSource", lambda services: source)
        c = client(services=SimpleNamespace(prices=PriceBook(scenario["prices"])))
        base = f'/v1/eval-runs/{scenario["eval_run"]["eval_run_id"]}/reports'
        return lambda path="", **kw: c.get(base + path, headers=AUTH, **kw), c, base
    return make


def golden(endpoint, name):
    return json.loads((GOLDENS / f"test_payload_matches_golden[{endpoint}-{name}].json").read_text())


# ---- loader ---------------------------------------------------------------------------------

def write(tmp_path, name, text):
    (tmp_path / f"{name}.yaml").write_text(text)
    return tmp_path


MINIMAL = """
report: {id}
title: Mine
sections:
  - id: a
    title: A
    metrics: [{metrics}]
    chart: {{use: table.ranked}}
"""


def test_shipped_reports_load():
    assert sorted(load_reports()) == ["analysis", "deep-dive", "overview"]
    assert REPORTS_DIR.is_dir()


def test_unknown_metric_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(id="mine", metrics="no_such_metric"))
    with pytest.raises(ValueError, match="unknown metric 'no_such_metric'"):
        load_reports(tmp_path)


def test_duplicate_section_ids_are_a_load_error(tmp_path):
    text = MINIMAL.format(id="mine", metrics="count_error") + """
  - id: a
    title: Again
    metrics: [count_error]
    chart: {use: table.ranked}
"""
    write(tmp_path, "mine", text)
    with pytest.raises(ValueError, match="duplicate section ids"):
        load_reports(tmp_path)


def test_report_id_must_match_file_name(tmp_path):
    write(tmp_path, "one", MINIMAL.format(id="two", metrics="count_error"))
    with pytest.raises(ValueError, match="must match the file name"):
        load_reports(tmp_path)


def test_unknown_key_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(id="mine", metrics="count_error") + "extra: 1\n")
    with pytest.raises(ValueError):
        load_reports(tmp_path)


def test_new_report_is_one_yaml_with_no_code(tmp_path, served):
    write(tmp_path, "mine", MINIMAL.format(id="mine", metrics="count_error, ops_cost"))
    from onolys_eval_backend.compare_load import (
        CompareLoader,
        ServiceEvalRunSource,
        load_compare_data,
    )
    from onolys_eval_backend.reports import evaluate

    scenario = json.loads((FIXTURES / "counts_golden.json").read_text())
    source = fakes.FakeEvalRunSource(scenario)
    prices = PriceBook(scenario["prices"])
    data = load_compare_data(CompareLoader(source, prices), prices,
                             scenario["eval_run"]["eval_run_id"], None)
    out = evaluate(load_reports(tmp_path)["mine"], data, data.keys)
    assert out["title"] == "Mine"
    [section] = out["sections"]
    assert {r["metric"] for r in section["rows"]} == {"count_error", "ops_cost"}
    assert {r["combo"] for r in section["rows"]} == set(data.keys)
    assert ServiceEvalRunSource  # imported for parity with the routes


# ---- endpoints ------------------------------------------------------------------------------

def test_list_and_get_report(served):
    get, c, base = served("lines")
    assert c.get(base).status_code == 401
    listed = get().json()["reports"]
    assert [r["id"] for r in listed] == ["analysis", "deep-dive", "overview"]
    body = get("/overview").json()
    assert body["title"] == "Overview"
    section = body["sections"][0]
    assert set(section) == {"id", "title", "caption", "chart", "collapsed", "rows", "cohort", "notes"}
    assert section["chart"] == {"use": "table.ranked", "with": {"sort": "count_error", "order": "asc"}}


def test_unknown_report_and_bad_combos(served):
    get, _, _ = served("lines")
    assert get("/nope").status_code == 404
    assert get("/overview", params={"combos": "unknown"}).status_code == 422


def test_combos_param_limits_rows(served):
    get, _, _ = served("lines")
    full = get("/overview").json()
    one = full["sections"][0]["rows"][0]["combo"]
    only = get("/overview", params={"combos": one}).json()
    assert {r["combo"] for s in only["sections"] for r in s["rows"]} == {one}


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "analysis"])
def test_error_status_matches_golden(served, name, report):
    get, _, _ = served(name)
    expected = golden(report, name)
    response = get("/" + report)
    assert response.status_code == expected["status"]
    if expected["status"] != 200:
        assert response.json() == expected["body"]


# ---- goldens, value for value ---------------------------------------------------------------

def rows_of(body, section, metric):
    [sec] = [s for s in body["sections"] if s["id"] == section]
    return [r for r in sec["rows"] if r["metric"] == metric]


def index(rows, *keys):
    return {tuple(r[k] for k in keys): r for r in rows}


LIFTED = {"off": "value", "n": "n", "of": "of", "repeats": "repeats", "na": "na", "best": "best"}


def check_cell(row, cell):
    """A legacy cell equals the row: lifted fields on the row, the rest in `extra`."""
    expected = {k: v for k, v in cell.items() if k not in LIFTED}
    if "value" in expected:
        expected["mean"] = expected.pop("value")
    for old, new in LIFTED.items():
        if old in cell:
            assert norm(row[new]) == norm(cell[old]), (old, row, cell)
    assert norm({k: row["extra"].get(k) for k in expected}) == norm(expected)


def check_simple(row, cell):
    """Cells that carry value/n/na/repeats/best straight across."""
    for key in ("value", "n", "na", "repeats", "best"):
        if key in cell:
            assert norm(row[key]) == norm(cell[key]), (key, row, cell)


def served_pair(served, name, report):
    get, _, _ = served(name)
    expected = golden(report, name)
    if expected["status"] != 200:
        pytest.skip("error scenario")
    response = get("/" + report)
    assert response.status_code == 200
    return response.json(), expected["body"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_overview_matches_golden(served, name):
    body, g = served_pair(served, name, "overview")
    count_error = index(rows_of(body, "leaderboard", "count_error"), "combo")
    within = index(rows_of(body, "leaderboard", "globals_within_1"), "combo")
    accuracy = index(rows_of(body, "leaderboard", "line_accuracy"), "combo")
    f1 = index(rows_of(body, "leaderboard", "macro_f1"), "combo")
    ops = {m: index(rows_of(body, "leaderboard", f"ops_{m}"), "combo")
           for m in ("cost", "time", "failures")}
    for entry in g["leaderboard"]:
        key = (entry["combo_key"],)
        check_cell(count_error[key], g["count_error"][entry["combo_key"]])
        for rows, name_ in ((within, "globals_within_1"), (accuracy, "line_accuracy"),
                            (f1, "macro_f1")):
            check_simple(rows[key], entry[name_])
        for m in ("cost", "time", "failures"):
            assert norm(ops[m][key]["extra"]["cell"]) == norm(entry[m])
            assert ops[m][key]["best"] == entry["operational_best"][m]
    clauses = [{"text": r["extra"]["text"], "claims": r["extra"]["claims"]}
               for r in rows_of(body, "verdict", "verdict")]
    assert norm(clauses) == norm(g["verdict"])
    heat = index(rows_of(body, "heatmap", "item_miss"), "item", "combo")
    for item in g["heatmap"]["cells"]:
        for combo, cell in g["heatmap"]["cells"][item].items():
            row = heat[(item, combo)]
            check_cell(row, cell)
            assert norm(row["extra"]["human"]) == norm(g["heatmap"]["human"][item])
            assert row["extra"]["cohort"] == g["cohorts"][item]
    assert {item for item, _ in heat} == {r["id"] for r in g["heatmap"]["rows"]}
    assert all(row["extra"]["kind"] == k["kind"] for k in g["heatmap"]["rows"]
               for row in [heat[(k["id"], combo)] for combo in g["count_error"]])
    assert g["footnotes"][0] == body["sections"][0]["caption"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_deep_dive_matches_golden(served, name):
    body, g = served_pair(served, name, "deep-dive")
    glob = index(rows_of(body, "globals", "item_miss"), "item", "combo")
    for item, cells in g["globals"]["cells"].items():
        for combo, cell in cells.items():
            check_cell(glob[(item, combo)], cell)
    dots = index(rows_of(body, "globals", "global_ratings"), "session", "combo", "item")
    assert len(dots) == len(g["globals"]["dots"])
    for dot in g["globals"]["dots"]:
        row = dots[(dot["session_id"], dot["combo_key"], dot["metric"])]
        assert norm((row["extra"]["human"], row["extra"]["values"], row["n"], row["repeats"])) == (
            norm((dot["human"], dot["values"], dot["n"], dot["repeats"])))
    counts = index(rows_of(body, "counts", "item_miss"), "item", "combo")
    for item, cells in g["counts"]["cells"].items():
        for combo, cell in cells.items():
            check_cell(counts[(item, combo)], cell)
            assert norm(counts[(item, combo)]["extra"]["paired_human"]) == norm(
                g["counts"]["human"][item])
    bias = index(rows_of(body, "counts", "count_bias"), "item", "combo")
    for item, cells in g["counts"]["bias_pct"].items():
        for combo, cell in cells.items():
            check_simple(bias[(item, combo)], cell)
    totals = index(rows_of(body, "counts", "count_totals"), "session", "combo")
    assert len(totals) == len(g["counts"]["totals"])
    for total in g["counts"]["totals"]:
        row = totals[(total["session_id"], total["combo_key"])]
        assert norm((row["extra"]["human"], row["extra"]["values"], row["n"], row["repeats"])) == (
            norm((total["human"], total["values"], total["n"], total["repeats"])))
    lines = index(rows_of(body, "lines", "line_detail"), "combo")
    [section] = [s for s in body["sections"] if s["id"] == "lines"]
    assert section["notes"] == g["lines"]["dataset_notes"]
    for combo, line in g["lines"]["combos"].items():
        row = lines[(combo,)]
        assert norm((row["n"], row["repeats"], row["value"])) == norm(
            (line["n"], line["repeats"], line["line_accuracy"]))
        for key in ("lane", "aligned", "per_code", "macro_f1", "confusion", "multi"):
            assert norm(row["extra"][key]) == norm(line[key])
        assert row["extra"]["missing"] == g["lines"]["missing"]
        assert row["extra"]["codes_labeled"] == g["lines"]["codes_labeled"]
    rationale = {}
    for row in rows_of(body, "rationales", "rationale_count"):
        rationale.setdefault(row["item"], {})[row["combo"]] = row["value"]
    assert rationale == g["rationale_counts"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_analysis_matches_golden(served, name):
    body, g = served_pair(served, name, "analysis")
    errors = index(rows_of(body, "frontier", "count_error"), "combo")
    for combo, cell in g["count_error"].items():
        row = errors[(combo,)]
        assert norm((row["value"], row["n"], row["na"])) == norm((cell["off"], cell["n"], cell["na"]))
    status = {}
    for row in rows_of(body, "frontier", "frontier"):
        status.setdefault(row["extra"]["status"], {})[row["combo"]] = row
    for legacy, new in (("points", "points"), ("dominated", "dominated"),
                        ("unpriced", "unpriced"), ("unavailable", "unavailable")):
        assert set(status.get(new, {})) == {p["combo_key"] for p in g["frontier"][legacy]}
        for p in g["frontier"][legacy]:
            row = status[new][p["combo_key"]]
            assert norm((row["value"], row["n"], row["na"], row["extra"]["count_error"])) == norm(
                (p.get("cost_per_run_usd"), p["n"], p.get("na"), p.get("count_error")))
    [baseline] = rows_of(body, "baseline", "baseline")
    assert (baseline["value"], baseline["n"], baseline["na"]) == (
        g["baseline"]["value"], g["baseline"]["n"], g["baseline"]["na"])  # constants, no floats
    levels = index(rows_of(body, "reliability", "level_agreement"), "combo", "item")
    repeats = index(rows_of(body, "reliability", "repeat_agreement"), "combo", "item")
    failures = index(rows_of(body, "reliability", "ops_failures"), "combo")
    times = index(rows_of(body, "reliability", "ops_time"), "combo")
    for combo, rel in g["reliability"].items():
        if rel["na"]:
            assert levels[(combo, None)]["na"] == rel["na"]
            continue
        for item, cell in rel["levels"].items():
            row = levels[(combo, item)]
            assert norm((row["value"], row["n"], row["extra"]["observed"], row["na"])) == norm(
                (cell["value"], cell["n"], cell["observed"], cell["na"]))
        for item, cell in rel["repeat_agreement"].items():
            row = repeats[(combo, item)]
            assert norm((row["value"], row["n"], row["extra"]["agree"], row["na"])) == norm(
                (cell["value"], cell["n"], cell["agree"], cell["na"]))
        if "failures" in rel:
            assert failures[(combo,)]["extra"]["cell"] == rel["failures"]
            assert norm(times[(combo,)]["extra"]["cell"]) == norm(rel["time"])
    h2h = index(rows_of(body, "head-to-head", "head_to_head"), "combo", "item")
    assert len(h2h) == len(g["head_to_head"])
    for p in g["head_to_head"]:
        row = h2h[(p["a"], p["b"])]
        assert (row["value"], row["extra"]["b_closer"], row["extra"]["ties"], row["n"],
                row["na"]) == (p["a_closer"], p["b_closer"], p["ties"], p["n"], p["na"])
    grid = index(rows_of(body, "grid", "interview_miss"), "session", "combo")
    assert len(grid) == sum(len(r["cells"]) for r in g["grid"])
    for entry in g["grid"]:
        for combo, cell in entry["cells"].items():
            row = grid[(entry["session_id"], combo)]
            assert norm((row["value"], row["n"], row["repeats"], row["na"],
                         row["extra"]["codes_labeled"], row["extra"]["observed"])) == norm(
                (cell["off"], cell["n"], cell["repeats"], cell["na"], cell["codes_labeled"],
                 cell["observed"]))
    length = index(rows_of(body, "error-vs-length", "error_vs_length"), "session", "combo")
    assert len(length) == len(g["error_vs_length"])
    for p in g["error_vs_length"]:
        row = length[(p["session_id"], p["combo_key"])]
        assert norm((row["value"], row["n"], row["repeats"], row["extra"]["turns"],
                     row["extra"]["words"])) == norm(
            (p["off"], p["n"], p["repeats"], p["turns"], p["words"]))
    clauses = [{"text": r["extra"]["text"], "claims": r["extra"]["claims"]}
               for r in rows_of(body, "verdict", "verdict")]
    assert norm(clauses) == norm(g["verdict"])


# ---- meta: the tab envelope the web shell still needs ---------------------------------------

ENVELOPE = ("eval_run_id", "has_human", "combos", "coverage", "session_labels", "excluded",
            "header")


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "analysis"])
def test_meta_equals_old_tab_envelope(served, name, report):
    get, c, base = served(name)
    old = c.get(base.removesuffix("/reports") + "/compare/overview", headers=AUTH)
    if old.status_code != 200:
        pytest.skip("error scenario")
    body = get("/" + report).json()
    legacy = old.json()
    assert body["meta"] == {**{k: legacy[k] for k in ENVELOPE},
                            "skipped_combos": body["meta"]["skipped_combos"],
                            "cohorts": legacy["cohorts"]}
    assert set(body["meta"]) == {*ENVELOPE, "skipped_combos", "cohorts"}
