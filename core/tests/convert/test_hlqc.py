"""HLQC conversion with tiny synthetic fixtures (no dataset text)."""
import zipfile
from pathlib import Path

import pytest
from helpers.converters import manifest, provenance, raw_dir, session, written
from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.hlqc import HlqcConverter
from onolys_eval.manifest import load_manifest

PREFIX = "HighLowQualityCounseling/"
TEXT = "\ufeffT:\tSynthetic hello\nC:\tSynthetic reply\nT: \tSynthetic spaced tag\nC\tSynthetic no colon\n"


def make_zip(tmp_path, transcripts, labels):
    path = tmp_path / "HighLowQualityCounseling.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(PREFIX + "labels.csv", "id,label\n" + "".join(f"{k},{v}\n" for k, v in labels.items()))
        for name, text in transcripts.items():
            z.writestr(PREFIX + "transcripts/" + name, text)
        z.writestr("__MACOSX/" + PREFIX + "transcripts/._" + next(iter(transcripts)), "junk")
    return path


def convert(cache, transcripts, labels, ids=None):
    """Convert synthetic archive transcripts; sessions default to every transcript."""
    raw = raw_dir(cache, "hlqc")
    make_zip(raw, transcripts, labels)
    provenance(raw, "hlqc", {"HighLowQualityCounseling.zip": (
        "https://example.org/HighLowQualityCounseling.zip", "c" * 64)})
    spec = manifest("hlqc", "hlqc_zip", ["https://example.org/HighLowQualityCounseling.zip"],
                    [session(i.replace("_", "-"), ["T"]) for i in ids or transcripts])
    return HlqcConverter().convert(spec, cache)


def turns_of(cache, text):
    status, report = convert(cache, {"high_001": text}, {"high_001": "high"})
    return written(cache, "hlqc", "high-001")[0]["turns"], status, report


def test_registered_under_its_source_format():
    assert CONVERTERS["hlqc_zip"] is HlqcConverter


def test_parse_transcript_handles_bom_tag_variants_and_continuations(tmp_path):
    turns, _, report = turns_of(tmp_path, TEXT + "orphan:\tSynthetic continuation\n\n")
    assert [(t["speaker"], t["role"]) for t in turns] == [
        ("T", "clinician"), ("C", "client"), ("T", "clinician"), ("C", "client")]
    assert turns[2]["text"] == "Synthetic spaced tag"
    assert turns[3]["text"] == "Synthetic no colon orphan: Synthetic continuation"
    assert report[0] == "high-001: 1 unlabeled line(s) appended to the previous turn"


def test_parse_accepts_space_separated_tags(tmp_path):
    turns, status, report = turns_of(tmp_path, "T: Synthetic one\nC: Synthetic two\n")
    assert [t["text"] for t in turns] == ["Synthetic one", "Synthetic two"]
    assert (status, report) == (0, ["1 sessions processed"])


def test_parse_rejects_text_before_any_speaker_tag(tmp_path):
    with pytest.raises(ValueError, match="before the first speaker"):
        turns_of(tmp_path, "loose text\nT:\tSynthetic\n")


def test_session_gold_is_quality_only(tmp_path):
    convert(tmp_path, {"low_007": TEXT}, {"low_007": "low"})
    transcript, data = written(tmp_path, "hlqc", "low-007")
    assert data["quality_label"] == "low" and set(data["counts"].values()) == {None}
    assert data["globals"] is None and data["utterance_codes"] is None
    assert data["label_scheme"] == "Session quality label (high/low) only"
    assert data["parse"]["warnings"] == []
    assert transcript["turns"][0] == {"id": "t1", "speaker": "T", "role": "clinician",
                                      "text": "Synthetic hello"}


def test_macos_junk_is_skipped_and_missing_transcripts_are_not_sessions(tmp_path):
    status, report = convert(tmp_path, {"high_001": TEXT, "low_002": TEXT},
                             {"high_001": "high", "low_002": "low", "high_003": "high"})
    assert (status, report) == (0, ["2 sessions processed"])
    assert (tmp_path / "hlqc" / "low-002" / "gold.json").is_file()
    assert written(tmp_path, "hlqc", "low-002")[1]["source"]["sha256"] == "c" * 64


def test_label_must_match_file_name_prefix(tmp_path):
    with pytest.raises(ValueError, match="does not match"):
        convert(tmp_path, {"high_001": TEXT}, {"high_001": "low"})


def test_committed_manifest_is_valid():
    manifest = load_manifest(Path(__file__).resolve().parents[2] / "datasets/hlqc/manifest.yaml")
    assert manifest.transcript_origin == "auto_captions" and manifest.miti_version is None
    assert len(manifest.sessions) == 258
    assert {m.dataset_id for m in manifest.overlaps_with} >= {"automisc-human"}
