"""Welivita & Pu MI dataset with tiny synthetic fixtures (no dataset text)."""
import csv
import io
from pathlib import Path

import pytest
from helpers.converters import manifest, provenance, raw_dir, session, written
from onolys_eval.convert import CONVERTERS, resolve_sessions
from onolys_eval.convert.welivita import WelivitaConverter, session_id_for
from onolys_eval.manifest import DatasetManifest, load_manifest

URL = "https://example.org/MI%20Dataset.csv"
COLUMNS = ["dialog_id", "turn_count", "turn", "author", "text", "ann1", "ann2",
          "stage I agreed label", "judge 1 annotation", "stage II agreed label",
          "judge 2 annotation", "final agreed label"]
CC = "counsel_chat |\xa07"
RED = "RED |\xa0123 - SomeSub"


def sentence(dialog, turn, author, text, label="N/A"):
    return dict(zip(COLUMNS, [dialog, "2", str(turn), author, text, "x", "y", "x", "-", "x", "-", label]))


def dialogue(dialog=CC):
    return [
        sentence(dialog, 1, "speaker", "Synthetic seeker text.\n  More text."),
        sentence(dialog, 2, "listener", "Synthetic one.", "Open Question"),
        sentence(dialog, 2, "listener", "Synthetic two.", "Closed Question"),
        sentence(dialog, 2, "listener", "Synthetic three.", "Advise without Permission"),
        sentence(dialog, 2, "listener", "Synthetic four.", "Advise with Permission"),
        sentence(dialog, 2, "listener", "Synthetic five.", "Support"),
        sentence(dialog, 2, "listener", "Synthetic six.", "-"),
        sentence(dialog, 3, "speaker", "Synthetic reply."),
        sentence(dialog, 4, "listener", "Synthetic seven.", "Complex Reflection"),
        sentence(dialog, 4, "listener", "Synthetic eight.", "Complex Reflection"),
        sentence(dialog, 4, "listener", "Synthetic nine.", "Give Information"),
        sentence(dialog, 4, "listener", "Synthetic ten.", "Warn"),
        sentence(dialog, 4, "listener", "Synthetic eleven.", "Direct"),
    ]


def _csv_text(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def convert(cache, rows, sessions=None):
    """Convert synthetic dialogue rows; sessions are derived from the source when not listed."""
    raw = raw_dir(cache, "welivita-mi")
    (raw / "MI Dataset.csv").write_text(_csv_text(rows), encoding="utf-8")
    provenance(raw, "welivita-mi", {"MI Dataset.csv": (URL, "e" * 64)})
    if sessions is None:
        spec = _generated_manifest()
    else:
        spec = manifest("welivita-mi", "welivita_csv", [URL],
                        [session(s, ["helper"]) for s in sessions], source_media=["transcript"])
    return WelivitaConverter().convert(spec, cache)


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
    manifest = load_manifest(Path(__file__).resolve().parents[2] / "datasets/welivita-mi/manifest.yaml")
    assert manifest.source_format == "welivita_csv" and manifest.transcript_origin == "human"
    assert manifest.source_media == ["transcript"] and "CC BY-NC-SA" in manifest.license_note
    assert manifest.sessions_from_source and manifest.sessions == []


def _generated_manifest(**changes):
    data = {"dataset_id": "welivita-mi", "title": "t", "license_note": "l", "source_page": "https://example.org",
            "miti_version": None, "source_media": ["transcript"], "source_format": "welivita_csv",
            "source_files": ["https://example.org/MI%20Dataset.csv"], "sessions": []}
    return DatasetManifest.model_validate({**data, "sessions_from_source": True, **changes})


def test_generated_sessions_resolve_from_source_and_are_not_flagged(tmp_path):
    raw = tmp_path / "welivita-mi" / "raw"
    raw.mkdir(parents=True)
    (raw / "MI Dataset.csv").write_text(_csv_text(dialogue(CC) + dialogue(RED)), encoding="utf-8")
    manifest = _generated_manifest()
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
        _generated_manifest(sessions_from_source=False)
    with pytest.raises(ValueError, match="no listed sessions"):
        _generated_manifest(sessions=[{"session_id": "a", "title": "a", "clinician_labels": ["x"],
                                       "code_header": None, "change_goal": "x",
                                       "change_goal_source": "curated", "coded_span": None,
                                       "notes": ""}])
