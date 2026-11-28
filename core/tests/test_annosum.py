"""AnnoSUM-MI conversion with tiny synthetic fixtures (no dataset text)."""
import csv
import io
from pathlib import Path

import pytest
from helpers.converters import manifest, provenance, raw_dir, session, written
from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.annosum import AnnosumConverter, empathy_of, repair_text
from onolys_eval.gold import Gold
from onolys_eval.manifest import load_manifest

TRAIN = ["transcript_id", "mi_quality", "topic_new", "utterance_id", "interlocutor",
         "utterance_text", "main_therapist_behaviour", "client_talk_type", "", ""]
TEST = ["transcript_id", "mi_quality", "utterance_id", "interlocutor", "utterance_text",
        "main_therapist_behaviour", "client_talk_type"]
RATE_TRAIN = ["transcript_id", "mi_quality", "Evocation", "Collaboration", "Autonomy", "Direction",
              "Empathy", "Non-Judgmental Attitude", "Competence", "Ethical Behavior",
              "Reflectiveness"]
RATE_TEST = RATE_TRAIN[:8]


def row(utt, who, text, main="", tid="5", quality="high"):
    return {"transcript_id": tid, "mi_quality": quality, "topic_new": "topic x",
            "utterance_id": str(utt), "interlocutor": who, "utterance_text": text,
            "main_therapist_behaviour": main, "client_talk_type": "neutral" if who == "client" else ""}


def basic():
    return [
        row(1, "therapist", "Synthetic open question?", "question"),
        row(0, "client", ""),
        row(2, "client", "Synthetic client one"),
        row(3, "therapist", "Synthetic reflection", "reflection"),
        row(4, "therapist", "Synthetic question two?", "question"),
        row(5, "therapist", "Synthetic input", "therapist_input"),
        row(6, "therapist", "Synthetic chat", "other"),
    ]


def _write(path, header, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, header, delimiter=";", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text("﻿" + out.getvalue(), encoding="utf-8")


def _raw(cache, rows=None, ratings=None):
    raw = raw_dir(cache, "annosum-mi")
    _write(raw / "train_dataset_MI_sessions.csv", TRAIN, rows or basic())
    other = [{**r, "transcript_id": "7", "mi_quality": "low"} for r in basic()[:3]]
    _write(raw / "test_dataset_MI_sessions.csv", TEST, other)
    rating = {"transcript_id": "5", "mi_quality": "high", "Evocation": "1", "Collaboration": "2",
              "Autonomy": "", "Direction": "4", "Empathy": "5", "Non-Judgmental Attitude": "3",
              "Competence": "3", "Ethical Behavior": "3", "Reflectiveness": "2"}
    _write(raw / "train_data_MI_annotated.csv", RATE_TRAIN, ratings or [rating])
    _write(raw / "test_data_MI_annotated.csv", RATE_TEST,
           [{**rating, "transcript_id": "7", "mi_quality": "low", "Empathy": "2"}])
    names = ["train_dataset_MI_sessions.csv", "test_dataset_MI_sessions.csv",
             "train_data_MI_annotated.csv", "test_data_MI_annotated.csv"]
    provenance(raw, "annosum-mi", {n: (f"https://example.org/{n}", "b" * 64) for n in names})
    return [f"https://example.org/{n}" for n in names]


def convert(cache, sessions=("transcript-5",), rows=None, ratings=None, **session_extra):
    urls = _raw(cache, rows, ratings)
    spec = manifest("annosum-mi", "annosum_csv", urls,
                    [session(s, ["therapist"], **session_extra) for s in sessions])
    return AnnosumConverter().convert(spec, cache)


def test_registered_under_its_source_format():
    assert CONVERTERS["annosum_csv"] is AnnosumConverter


def test_turns_are_ordered_skip_blank_text_and_map_roles(tmp_path):
    assert convert(tmp_path) == (0, ["1 sessions processed"])
    transcript, data = written(tmp_path, "annosum-mi", "transcript-5")
    turns = transcript["turns"]
    assert [t["id"] for t in turns] == [f"t{i}" for i in range(1, 7)]
    assert turns[0]["role"] == "clinician" and turns[1]["role"] == "client"
    assert turns[0]["text"] == "Synthetic open question?"
    assert transcript["language"] == "en"
    assert all(set(t) == {"id", "speaker", "role", "text"} for t in turns)
    assert [u["codes"] for u in data["utterance_codes"]] == [
        ["question"], [], [], ["question"], [], []]


def test_mojibake_is_repaired_and_plain_text_untouched():
    original = "caf\u00e9 \u2014 yes\u2026"
    broken = original.encode("utf-8").decode("mac_roman")
    assert broken != original
    assert repair_text(broken) == original
    assert repair_text("plain ASCII, ok") == "plain ASCII, ok"
    assert repair_text(original) == original


def test_gold_labels_only_question_plus_empathy_and_quality(tmp_path):
    convert(tmp_path)
    _, data = written(tmp_path, "annosum-mi", "transcript-5")
    assert data["counts"] == {k: None for k in data["counts"]} | {"question": 2}
    assert data["globals"] == {"empathy": 5} and data["quality_label"] == "high"
    assert data["summaries"] is None and data["label_source"].startswith("AnnoSUM-MI")
    assert data["label_scheme"] == "AnnoSUM-MI: AnnoMI question label and expert empathy rating (partial)"
    Gold.model_validate(data)


def test_missing_empathy_leaves_globals_null(tmp_path):
    convert(tmp_path, ratings=[{"transcript_id": "5", "mi_quality": "high", "Empathy": ""}])
    assert written(tmp_path, "annosum-mi", "transcript-5")[1]["globals"] is None


def test_coded_span_limits_counts(tmp_path):
    convert(tmp_path, coded_span={"start_turn": 0, "end_turn": 3})
    _, data = written(tmp_path, "annosum-mi", "transcript-5")
    assert data["counts"]["question"] == 1
    assert data["coded_span"] == {"start_turn": 0, "end_turn": 3}


def test_unknown_values_fail_loudly(tmp_path):
    bad = basic()
    bad[0]["interlocutor"] = "nurse"
    with pytest.raises(ValueError, match="speaker"):
        convert(tmp_path / "a", rows=bad)
    bad = basic()
    bad[0]["main_therapist_behaviour"] = "weird"
    with pytest.raises(ValueError, match="main_therapist_behaviour"):
        convert(tmp_path / "b", rows=bad)


def test_empathy_parsing():
    assert empathy_of({"Empathy": "5"}) == 5
    assert empathy_of({"Empathy": ""}) is None
    for value in ("0", "6", "x"):
        with pytest.raises(ValueError, match="Empathy"):
            empathy_of({"Empathy": value})


def test_train_and_test_sessions_read_their_own_files(tmp_path):
    assert convert(tmp_path, ("transcript-5", "transcript-7"))[0] == 0
    gold = written(tmp_path, "annosum-mi", "transcript-5")[1]
    assert gold["source"]["coded_url"].endswith("train_dataset_MI_sessions.csv")
    other = written(tmp_path, "annosum-mi", "transcript-7")[1]
    assert other["quality_label"] == "low" and other["globals"] == {"empathy": 2}
    assert other["source"]["coded_url"].endswith("test_dataset_MI_sessions.csv")


def test_quality_mismatch_between_files_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="mi_quality"):
        convert(tmp_path, ratings=[{"transcript_id": "5", "mi_quality": "low", "Empathy": "4"}])


def test_committed_manifest_is_valid():
    manifest = load_manifest(Path(__file__).resolve().parents[2] / "datasets/annosum-mi/manifest.yaml")
    assert manifest.source_format == "annosum_csv" and manifest.miti_version is None
    assert manifest.transcript_origin == "human" and len(manifest.sessions) == 131
    assert manifest.overlaps_with[0].dataset_id == "annomi"
    assert "licence request sent to authors" in manifest.license_note
