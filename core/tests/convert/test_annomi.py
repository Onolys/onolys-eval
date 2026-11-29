"""AnnoMI conversion with tiny synthetic fixtures (no dataset text)."""
from pathlib import Path

import pytest
from helpers.converters import written
from helpers.raw_annomi import basic, convert, row

from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.annomi import AnnomiConverter
from onolys_eval.gold import Gold
from onolys_eval.manifest import load_manifest


def test_registered_under_its_source_format():
    assert CONVERTERS["annomi_csv"] is AnnomiConverter


def test_utterances_are_ordered_by_utterance_id_with_roles(tmp_path):
    assert convert(tmp_path, basic()) == (0, ["1 sessions processed"])
    transcript, _ = written(tmp_path, "annomi", "transcript-5")
    turns = transcript["turns"]
    assert [t["id"] for t in turns] == [f"t{i}" for i in range(1, 9)]
    assert turns[0]["role"] == "clinician" and turns[1]["role"] == "client"
    assert turns[0]["text"] == "Synthetic open question?"
    assert all(set(t) == {"id", "speaker", "role", "text"} for t in turns)


def test_counts_map_question_reflections_information_and_leave_the_rest_unlabeled(tmp_path):
    convert(tmp_path, basic())
    _, data = written(tmp_path, "annomi", "transcript-5")
    assert data["counts"] == {"gi": 1, "persuade": None, "persuade_permission": None, "question": 2,
                              "sr": 1, "cr": 1, "affirm": None, "seek_collab": None,
                              "emphasize_autonomy": None, "confront": None}
    assert data["globals"] is None and data["summaries"] is None
    assert data["label_scheme"] == "AnnoMI codes mapped to MITI counts (partial)"
    assert data["quality_label"] == "high"
    codes = {u["turn_id"]: u["codes"] for u in data["utterance_codes"]}
    assert codes["t1"] == ["question"] and codes["t5"] == ["gi", "question"] and codes["t7"] == []
    Gold.model_validate(data)


def test_unknown_quality_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        convert(tmp_path, [{**r, "mi_quality": "medium"} for r in basic()])


def test_multi_annotator_transcript_uses_strict_majority_per_code(tmp_path):
    rows = []
    for ann, ref in (("0", "simple"), ("1", "simple"), ("2", "complex")):
        rows.append(row(0, "therapist", "Synthetic reflect", ann=ann, reflection=ref))
        rows.append(row(1, "therapist", "Synthetic split", ann=ann,
                        question="open" if ann == "0" else None))
    convert(tmp_path, rows)
    transcript, data = written(tmp_path, "annomi", "transcript-5")
    assert len(transcript["turns"]) == 2
    assert [u["codes"] for u in data["utterance_codes"]] == [["sr"], []]


def test_multi_annotator_text_mismatch_is_an_error(tmp_path):
    rows = [row(0, "therapist", "Synthetic a", ann="0"), row(0, "therapist", "Synthetic b", ann="1")]
    with pytest.raises(ValueError, match="differs between annotators"):
        convert(tmp_path, rows)


def test_coded_span_limits_counts_and_utterance_codes(tmp_path):
    convert(tmp_path, basic(), coded_span={"start_turn": 0, "end_turn": 3})
    transcript, data = written(tmp_path, "annomi", "transcript-5")
    assert len(transcript["turns"]) == 8
    assert data["counts"]["question"] == 1 and data["counts"]["sr"] == 1 and data["counts"]["gi"] == 0
    assert [u["turn_id"] for u in data["utterance_codes"]] == ["t1", "t2", "t3"]
    assert data["coded_span"] == {"start_turn": 0, "end_turn": 3}


def test_unknown_interlocutor_and_subtype_fail_loudly(tmp_path):
    bad = basic()
    bad[0]["interlocutor"] = "nurse"
    with pytest.raises(ValueError, match="speaker"):
        convert(tmp_path / "a", bad)
    bad = basic()
    bad[2]["reflection_subtype"] = "weird"
    with pytest.raises(ValueError, match="reflection_subtype"):
        convert(tmp_path / "b", bad)


def test_committed_manifest_is_valid():
    manifest = load_manifest(Path(__file__).resolve().parents[3] / "datasets/annomi/manifest.yaml")
    assert manifest.source_format == "annomi_csv" and manifest.miti_version is None
    assert len(manifest.sessions) == 133
