"""Welivita & Pu MI dataset with tiny synthetic fixtures (no dataset text)."""
from pathlib import Path

import pytest
from helpers.converters import written
from helpers.raw_welivita import CC, RED, convert, csv_text, dialogue, generated_manifest, sentence

from onolys_eval.convert import CONVERTERS, resolve_sessions
from onolys_eval.convert.welivita import WelivitaConverter, session_id_for
from onolys_eval.manifest import DatasetManifest, load_manifest


def test_registered_under_its_source_format():
    assert CONVERTERS["welivita_csv"] is WelivitaConverter


def test_session_ids_from_dialog_ids():
    assert session_id_for(CC) == "counsel-chat-7"
    assert session_id_for(RED) == "red-123-somesub"


def test_turns_join_sentences_and_map_roles(tmp_path):
    assert convert(tmp_path, dialogue(), ["counsel-chat-7"]) == (0, ["1 sessions processed"])
    transcript, _ = written(tmp_path, "welivita-mi", "counsel-chat-7")
    turns = transcript["turns"]
    assert [(t["id"], t["speaker"], t["role"]) for t in turns] == [
        ("t1", "seeker", "client"), ("t2", "helper", "clinician"), ("t3", "seeker", "client"),
        ("t4", "helper", "clinician")]
    assert turns[0]["text"] == "Synthetic seeker text. More text."
    assert turns[1]["text"].startswith("Synthetic one. Synthetic two.")
    assert all(set(t) == {"id", "speaker", "role", "text"} for t in turns)


def test_non_contiguous_turn_and_unknown_author_are_errors(tmp_path):
    rows = dialogue() + [sentence(CC, 1, "speaker", "Synthetic late.")]
    with pytest.raises(ValueError, match="not contiguous"):
        convert(tmp_path / "a", rows, ["counsel-chat-7"])
    with pytest.raises(ValueError, match="author"):
        convert(tmp_path / "b", [sentence(CC, 1, "bot", "x")], ["counsel-chat-7"])


def test_gold_maps_labels_and_skips_unmapped_and_unresolved(tmp_path):
    convert(tmp_path, dialogue(), ["counsel-chat-7"])
    _, gold = written(tmp_path, "welivita-mi", "counsel-chat-7")
    assert gold["counts"] == {"gi": 1, "persuade": 3, "persuade_permission": 1, "question": 2, "sr": 0,
                              "cr": 2, "affirm": 0, "seek_collab": None, "emphasize_autonomy": 0,
                              "confront": 0}
    codes = {u["turn_id"]: u["codes"] for u in gold["utterance_codes"]}
    assert codes["t2"] == ["question", "question", "persuade", "persuade_permission"]
    assert codes["t1"] == [] and codes["t4"] == ["cr", "cr", "gi", "persuade", "persuade"]
    assert gold["globals"] is None and gold["summaries"] is None and gold.get("quality_label") is None
    assert gold["parse"]["warnings"] == [] and gold["source"]["sha256"] == "e" * 64


def test_unknown_label_is_a_warning(tmp_path):
    rows = dialogue()
    rows[1]["final agreed label"] = "Brand New Label"
    status, report = convert(tmp_path, rows, ["counsel-chat-7"])
    assert (status, report[0]) == (1, "counsel-chat-7: unknown-label: t2: 'Brand New Label'")


def test_committed_manifest_is_valid():
    manifest = load_manifest(Path(__file__).resolve().parents[3] / "datasets/welivita-mi/manifest.yaml")
    assert manifest.source_format == "welivita_csv" and manifest.transcript_origin == "human"
    assert manifest.source_media == ["transcript"] and "CC BY-NC-SA" in manifest.license_note
    assert manifest.sessions_from_source and manifest.sessions == []


def test_generated_sessions_resolve_from_source_and_are_not_flagged(tmp_path):
    raw = tmp_path / "welivita-mi" / "raw"
    raw.mkdir(parents=True)
    (raw / "MI Dataset.csv").write_text(csv_text(dialogue(CC) + dialogue(RED)), encoding="utf-8")
    manifest = generated_manifest()
    assert manifest.sessions == []
    resolved = resolve_sessions(manifest, tmp_path)
    assert [s.session_id for s in resolved.sessions] == ["counsel-chat-7", "red-123-somesub"]
    assert resolved.sessions[0].title == "CounselChat thread 7"
    assert "9 mapped" in resolved.sessions[0].notes
    assert resolved.sessions_from_source is False
    assert "sessions_from_source" not in resolved.model_dump(mode="json")
    DatasetManifest.model_validate(resolved.model_dump(mode="json"))
    with pytest.raises(ValueError, match="fetch"):
        resolve_sessions(manifest, tmp_path / "empty")


def test_convert_resolves_generated_sessions(tmp_path):
    status, report = convert(tmp_path, dialogue(CC) + dialogue(RED))
    assert status == 0 and report[-1] == "2 sessions processed"
    assert (tmp_path / "welivita-mi" / "counsel-chat-7" / "gold.json").is_file()
    gold = written(tmp_path, "welivita-mi", "red-123-somesub")[1]
    assert gold["counts"]["question"] == 2 and gold["counts"]["seek_collab"] is None


def test_manifest_validation_of_generated_sessions():
    with pytest.raises(ValueError, match="at least one session"):
        generated_manifest(sessions_from_source=False)
    with pytest.raises(ValueError, match="no listed sessions"):
        generated_manifest(sessions=[{"session_id": "a", "title": "a", "clinician_labels": ["x"],
                                       "code_header": None, "change_goal": "x",
                                       "change_goal_source": "curated", "coded_span": None,
                                       "notes": ""}])
