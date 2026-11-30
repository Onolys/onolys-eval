"""Build session and cohort agreement cells from the shared line metrics."""
from types import SimpleNamespace

from onolys_eval.metrics.line_table import line_table
from onolys_eval.metrics.lines import NO_LINE_OUTPUT, LineSession, compute_line_metrics, line_result
from onolys_eval.metrics.registry import run_metric
from onolys_eval.summary.gold_view import GoldProjection, LineLabel
from onolys_eval.summary.projections import ParsedRun, TurnView


def session(sid, human_turns, runs):
    gold = GoldProjection(None, {"question": 1}, {}, None, None if human_turns is None else tuple(
        LineLabel(tid, ("question",), None) for tid in human_turns))
    turns = tuple(TurnView(f"t{i}", "A" if i % 2 else "B", bool(i % 2), "text", None, None)
                  for i in range(1, 7))
    return LineSession(sid, gold, turns, runs)


def run(*turns, has_lines=True):
    return ParsedRun("miti", "ok", None, has_lines=has_lines,
                     turn_codes={tid: frozenset(("question",)) for tid in turns})


def compare_data(sessions, *keys):
    data = SimpleNamespace(
        line_sessions=sessions, sessions=sessions, keys=keys,
        projection=SimpleNamespace(group={"dataset_id": "annomi"}),
    )
    data.line_result = line_result(data)
    return data


def test_session_rows_and_all_use_the_existing_metrics():
    sessions = [
        session("item:short", ["t1", "t2", "outside"],
                {"a": [run("t1"), run()], "b": [run("t1")]}),
        session("item:long", ["t1", "t3", "t5"], {"a": [run()], "b": [run("t3")]}),
        session("item:unpaired", ["t1"], {"a": [run("t1")]}),
    ]
    data = compare_data(sessions, "a", "b")
    *rows, all_row = line_table(data)["rows"]

    for row, s, expected_count in zip(rows, sessions, [1, 3, 1], strict=True):
        assert row["session_id"] == s.session_id
        assert row["human"] == {"aligned": expected_count}
        expected = compute_line_metrics([s], data.keys, ["question"], "annomi")
        for key in data.keys:
            assert row["runs"][key]["value"] == expected.combos[key].line_accuracy
            assert row["runs"][key]["aligned"] == expected.combos[key].aligned
    assert rows[-1]["runs"]["b"]["na"] == {"reason": "no result"}
    assert all_row["session_id"] == "all"
    assert all_row["human"] == {"aligned": 4}
    assert all_row["runs"]["a"] == {"value": 0.25, "aligned": 4}
    for overview in run_metric("line_accuracy", data, data.keys).rows:
        assert all_row["runs"][overview.combo]["value"] == overview.value


def test_run_without_line_output_has_a_reason_on_session_and_all_rows():
    data = compare_data([session("item:one", ["t1"], {"a": [run(has_lines=False)]})], "a")

    for row in line_table(data)["rows"]:
        assert row["human"] == {"aligned": 1}
        assert row["runs"]["a"] == {
            "value": None, "aligned": 0, "na": {"reason": NO_LINE_OUTPUT},
        }


def test_table_missing_when_dataset_has_no_human_line_labels():
    data = compare_data([session("item:unlabeled", None, {"a": [run()]})], "a")

    assert line_table(data) == {"rows": [], "missing": "human"}


def test_unpaired_labels_still_allow_session_rows():
    data = compare_data([session("item:one", ["t1"], {"a": [run("t1")]})], "a", "b")

    session_row, all_row = line_table(data)["rows"]
    assert session_row["runs"]["a"] == {"value": 1.0, "aligned": 1}
    assert all_row["human"] == {"aligned": 0}
    assert all(cell["value"] is None for cell in all_row["runs"].values())
