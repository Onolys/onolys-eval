"""AutoMISC human-coded subsets with tiny synthetic fixtures (no dataset text)."""
from pathlib import Path

import pytest
from helpers.converters import written
from helpers.raw_automisc import LABELS, convert, rows

from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.automisc import AutomiscConverter
from onolys_eval.manifest import load_manifest


def test_registered_under_its_source_format():
    assert CONVERTERS["automisc_zip"] is AutomiscConverter


def test_turns_preserve_order_and_roles(tmp_path):
    convert(tmp_path, rows("high_001", LABELS[:3][::-1]), rows("abc123", LABELS[:3]))
    transcript, _ = written(tmp_path, "automisc-human", "smoking-abc123")
    assert [t["id"] for t in transcript["turns"]] == ["t1", "t2", "t3"]
    assert [t["role"] for t in transcript["turns"]] == ["clinician", "client", "clinician"]
    assert transcript["turns"][0]["text"] == "Synthetic utterance 0"
    assert all(set(t) == {"id", "speaker", "role", "text"} for t in transcript["turns"])


def test_noncontiguous_or_unknown_speaker_is_an_error(tmp_path):
    bad = rows("abc123", LABELS[:3])
    bad[1]["conv_utt_idx"] = "5"
    with pytest.raises(ValueError, match="contiguous"):
        convert(tmp_path / "a", rows("high_001", LABELS[:2]), bad)
    bad = rows("abc123", LABELS[:2])
    bad[0]["speaker"] = "bot"
    with pytest.raises(ValueError, match="speaker"):
        convert(tmp_path / "b", rows("high_001", LABELS[:2]), bad)


def test_gold_maps_misc_codes_to_miti_counts(tmp_path):
    assert convert(tmp_path, rows("high_001", LABELS[:2]), rows("abc123", LABELS)) == (
        0, ["2 sessions processed"])
    _, gold = written(tmp_path, "automisc-human", "smoking-abc123")
    assert gold["counts"] == {"gi": 1, "persuade": 4, "persuade_permission": 1, "question": 2,
                              "sr": 1, "cr": 1, "affirm": 1, "seek_collab": None,
                              "emphasize_autonomy": 1, "confront": 1}
    codes = {u["turn_id"]: u["codes"] for u in gold["utterance_codes"]}
    assert codes["t1"] == ["question"] and codes["t2"] == [] and codes["t10"] == ["persuade"]
    assert codes["t18"] == ["persuade"] and codes["t19"] == ["persuade"]  # WA, DI
    assert gold.get("quality_label") is None
    assert gold["label_scheme"] == "MISC 2.5 (human) mapped to MITI counts"
    assert gold["parse"]["warnings"] == []


def test_quality_label_and_wrong_side_or_unknown_codes_warn(tmp_path):
    odd = rows("abc123", [("counsellor", "SR"), ("client", "SR"), ("counsellor", "ZZ")])
    status, report = convert(tmp_path, rows("high_001", LABELS[:4]), odd)
    assert status == 1
    assert report[:2] == ["smoking-abc123: role-mismatch: t2: counsellor code on client turn",
                          "smoking-abc123: unknown-code: t3: ZZ"]
    _, high = written(tmp_path, "automisc-human", "hlqc-high-001")
    assert high["quality_label"] == "high" and high["counts"]["question"] == 2
    _, gold = written(tmp_path, "automisc-human", "smoking-abc123")
    assert gold["counts"]["sr"] == 1
    assert [w.split(":")[0] for w in gold["parse"]["warnings"]] == ["role-mismatch", "unknown-code"]


def test_client_code_on_counsellor_turn_warns(tmp_path):
    odd = rows("abc123", [("counsellor", "N")])
    assert convert(tmp_path, rows("high_001", LABELS[:2]), odd)[1][0] == (
        "smoking-abc123: role-mismatch: t1: client code on counsellor turn")


def test_unexpected_hlqc_id_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="Unexpected HLQC id"):
        convert(tmp_path, rows("mid_001", LABELS[:2]), rows("abc123", LABELS[:2]))


def test_committed_manifest_is_valid():
    manifest = load_manifest(Path(__file__).resolve().parents[3] / "datasets/automisc-human/manifest.yaml")
    assert manifest.source_format == "automisc_zip" and len(manifest.sessions) == 20
    assert {s.session_id.split("-")[0] for s in manifest.sessions} == {"hlqc", "smoking"}
