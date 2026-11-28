"""MI-TAGS CSV conversion with tiny synthetic fixtures (no dataset text)."""
import csv
import io

import pytest
from helpers.converters import manifest, provenance, raw_dir, session, written
from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.mitags import MitagsConverter
from onolys_eval.gold import Gold

GLOBAL_COLUMNS = ["id", "Video Title", "Annotator", "Empathy", "SofteningSustainTalk",
                 "CultivatingChangeTalk", "Partnership", "Only Text", "Tagged Text", "Only Tags"]
UTT_COLUMNS = ["id", "Video Title", "Turn", "Speaker", "Text", "Code", "Annotator", "Normalized Turn"]
TAGGED = ("T: [Question] Synthetic question?\nC: [Neutral] Synthetic answer\n"
          "T: [Structure Statement] Synthetic setup\nT: [Complex Reflection] Synthetic reflection\n"
          "C: [Change Talk] Synthetic change\nT: [Giving Information] Synthetic info\n"
          "T: [Affirm] Synthetic praise")
PLAIN = ("T: Synthetic question?\nC: Synthetic answer\nT: Synthetic setup\nT: Synthetic reflection\n"
         "C: Synthetic change\nT: Synthetic info\nT: Synthetic praise")


def to_csv(header, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def global_row(title="Synthetic Video", annotator="A1", scores=("3", "2", "4", "5"),
               tagged=TAGGED, plain=PLAIN):
    return dict(zip(GLOBAL_COLUMNS, ["1", title, annotator, *scores, plain, tagged, ""]))


def convert(cache, global_rows=(), utterance_rows=(), titles=("Synthetic Video",)):
    """Convert one session per title from synthetic sample files."""
    raw = raw_dir(cache, "mi-tags-sample")
    (raw / "sample_global_mitis.csv").write_text(
        to_csv(GLOBAL_COLUMNS, [list(r.values()) for r in global_rows]))
    (raw / "sample_utterances.csv").write_text(to_csv(UTT_COLUMNS, utterance_rows))
    provenance(raw, "mi-tags-sample", {
        "sample_global_mitis.csv": ("https://example.org/g.csv", "b" * 64),
        "sample_utterances.csv": ("https://example.org/u.csv", "c" * 64)})
    spec = manifest("mi-tags-sample", "mitags_csv",
                    ["https://example.org/g.csv", "https://example.org/u.csv"],
                    [session(t.lower().replace(" ", "-"), ["T"], title=t) for t in titles],
                    miti_version="4.2")
    return MitagsConverter().convert(spec, cache)


def gold_of(cache, title="Synthetic Video"):
    return written(cache, "mi-tags-sample", title.lower().replace(" ", "-"))


def test_registered_under_its_source_format():
    assert CONVERTERS["mitags_csv"] is MitagsConverter


def test_tagged_text_roles_codes_and_text(tmp_path):
    assert convert(tmp_path, [global_row()]) == (0, ["1 sessions processed"])
    transcript, _ = gold_of(tmp_path)
    assert [t["id"] for t in transcript["turns"]] == [f"t{i}" for i in range(1, 8)]
    assert transcript["turns"][0] == {"id": "t1", "speaker": "T", "role": "clinician",
                                      "text": "Synthetic question?"}
    assert transcript["turns"][1]["role"] == "client"


def test_session_gold_counts_mapping_globals_and_unlabeled_codes(tmp_path):
    convert(tmp_path, [global_row()])
    _, data = gold_of(tmp_path)
    assert data["counts"] == {"gi": 1, "persuade": 0, "persuade_permission": None, "question": 1,
                              "sr": 0, "cr": 1, "affirm": 1, "seek_collab": None,
                              "emphasize_autonomy": None, "confront": 0}
    assert data["globals"] == {"cct": 4, "sst": 2, "partnership": 5, "empathy": 3}
    assert data["label_scheme"] == "MITI 4.2" and data["source"]["coded_url"] == "https://example.org/g.csv"
    assert data["label_source"] == "MI-TAGS sample, annotator A1"
    assert (data["utterance_codes"][2]["turn_id"], data["utterance_codes"][2]["codes"]) == ("t3", [])
    assert data["utterance_codes"][3]["codes"] == ["cr"]
    Gold.model_validate(data)


def test_optional_codes_are_counted_when_present(tmp_path):
    tagged = "T: [Seeking Collaboration] a\nT: [Emphasize Autonomy] b\nT: [Persuade with Permission] c"
    convert(tmp_path, [global_row(tagged=tagged, plain="T: a\nT: b\nT: c")])
    counts = gold_of(tmp_path)[1]["counts"]
    assert (counts["seek_collab"], counts["emphasize_autonomy"],
            counts["persuade_permission"]) == (1, 1, 1)


def test_unknown_tags_and_text_mismatch_warn(tmp_path):
    tagged = "T: [Mystery] a\nC: [Whatever] b"
    status, report = convert(tmp_path, [global_row(tagged=tagged, plain="T: a\nC: different")])
    assert status == 1
    assert report[:3] == ["synthetic-video: text-mismatch: Only Text differs from Tagged Text",
                          "synthetic-video: unknown-code: t1: Mystery",
                          "synthetic-video: unknown-code: t2: Whatever"]
    assert [w.split(":")[0] for w in gold_of(tmp_path)[1]["parse"]["warnings"]] == [
        "text-mismatch", "unknown-code", "unknown-code"]


def test_wrapped_lines_join_the_previous_turn_with_a_warning(tmp_path):
    status, report = convert(tmp_path, [global_row(tagged="T: [Question] a\ncontinued", plain="T: a continued")])
    assert (status, report[0]) == (1, "synthetic-video: unparsed-line: appended to t1")
    assert gold_of(tmp_path)[0]["turns"][0]["text"] == "a continued"


def test_clinician_tag_on_a_client_turn_warns_and_is_not_counted(tmp_path):
    status, report = convert(tmp_path, [global_row(tagged="C: [Question] a", plain="C: a")])
    assert (status, report[0]) == (1, "synthetic-video: role-mismatch: t1: clinician code on client turn")
    assert gold_of(tmp_path)[1]["counts"]["question"] == 0


def test_bad_globals_give_no_gold(tmp_path):
    status, report = convert(tmp_path, [global_row(scores=("9", "2", "4", "5"))])
    assert (status, report[0]) == (1, "synthetic-video: globals-out-of-range: empathy=9")
    assert not (tmp_path / "mi-tags-sample" / "synthetic-video" / "gold.json").exists()


def test_utterance_rows_build_a_session_in_turn_order_without_globals(tmp_path):
    rows = [["9", "Vid", "2", "C", "answer", "Neutral", "A1", "0.5"],
            ["8", "Vid", "1", "T", "question?", "Question", "A1", "0.1"],
            ["7", "Vid", "3", "T", "reflect", "Simple Reflection", "A1", "0.9"]]
    assert convert(tmp_path, [], rows, titles=("Vid",))[0] == 0
    transcript, data = gold_of(tmp_path, "Vid")
    assert [t["text"] for t in transcript["turns"]] == ["question?", "answer", "reflect"]
    assert data["globals"] is None and data["counts"]["question"] == 1 and data["counts"]["sr"] == 1
    assert data["source"]["coded_url"] == "https://example.org/u.csv"
    assert data["source"]["sha256"] == "c" * 64


def test_duplicate_turns_or_annotators_are_rejected(tmp_path):
    rows = [["1", "Vid", "1", "T", "a", "Question", "A1", "0"],
            ["2", "Vid", "1", "T", "b", "Question", "A2", "0"]]
    with pytest.raises(ValueError, match="annotator"):
        convert(tmp_path / "a", [], rows, titles=("Vid",))
    with pytest.raises(ValueError, match="annotator"):
        convert(tmp_path / "b", [global_row(annotator=a) for a in ("A1", "A2")])
    same_turn = [["1", "Vid", "1", "T", "a", "Question", "A1", "0"],
                 ["2", "Vid", "1", "T", "b", "Question", "A1", "0"]]
    with pytest.raises(ValueError, match="Duplicate Turn"):
        convert(tmp_path / "c", [], same_turn, titles=("Vid",))


def test_unknown_speaker_and_unknown_title_are_errors(tmp_path):
    rows = [["1", "Vid", "1", "X", "a", "Question", "A1", "0"]]
    with pytest.raises(ValueError, match="Unknown speaker"):
        convert(tmp_path / "a", [], rows, titles=("Vid",))
    with pytest.raises(ValueError, match="not found"):
        convert(tmp_path / "b", [global_row()], titles=("Missing",))


def test_end_to_end_reports_leftover_sample_utterances(tmp_path):
    lonely = [["1", "Other video", "1", "T", "lonely", "Question", "A1", "0"]]
    status, report = convert(tmp_path, [global_row()], lonely, titles=("Synthetic Video",))
    assert (status, report) == (0, [
        "1 sessions processed",
        "1 utterance rows from 1 videos not converted (isolated sample utterances, not sessions)"])
    transcript, data = gold_of(tmp_path)
    assert transcript["language"] == "en" and len(transcript["turns"]) == 7
    assert data["source"]["sha256"] == "b" * 64


def test_committed_mi_tags_manifest():
    from onolys_eval.manifest import load_manifest
    from test_contracts import ROOT
    m = load_manifest(ROOT / "datasets/mi-tags-sample/manifest.yaml")
    assert m.miti_version == "4.2" and m.source_format == "mitags_csv" and len(m.source_files) == 2
    assert m.source_media == ["video", "transcript"]
    assert m.overlaps_with and m.overlaps_with[0].dataset_id == "casaa-miti421-video2013"
