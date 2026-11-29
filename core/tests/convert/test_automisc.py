"""AutoMISC human-coded subsets with tiny synthetic fixtures (no dataset text)."""
import csv
import io
import zipfile
from pathlib import Path

import pytest
from helpers.converters import manifest, provenance, raw_dir, session, written
from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.automisc import AutomiscConverter
from onolys_eval.manifest import load_manifest

COLUMNS = ["corp_conv_idx", "conv_id", "speaker", "corp_vol_idx", "conv_vol_idx", "vol_text",
          "corp_utt_idx", "conv_utt_idx", "utt_text", "t1_label_GT", "t2_label_GT"]


def rows(conv, labels):
    """labels: list of (speaker, code); utterances numbered in order."""
    out = []
    for i, (speaker, code) in enumerate(labels):
        out.append(dict(zip(COLUMNS, ["0", conv, speaker, str(i), str(i), f"Synthetic volley {i}",
                                     str(i), str(i), f"Synthetic utterance {i}", "x", code])))
    return out


LABELS = [("counsellor", "OQ"), ("client", "N"), ("counsellor", "CQ"), ("client", "R+"),
          ("counsellor", "SR"), ("counsellor", "CR"), ("counsellor", "AF"), ("counsellor", "GI"),
          ("counsellor", "ADP"), ("counsellor", "ADW"), ("counsellor", "RCW"), ("counsellor", "EC"),
          ("counsellor", "CO"), ("counsellor", "FI"), ("counsellor", "ST"), ("counsellor", "SU"),
          ("counsellor", "RF"), ("counsellor", "WA"), ("counsellor", "DI"), ("counsellor", "FA")]


def _archive(tmp_path, hlqc_rows, smoking_rows):
    path = tmp_path / "main.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, data in (("HLQC_balanced_manual.csv", hlqc_rows), ("MIV6.3A_manual.csv", smoking_rows)):
            out = io.StringIO()
            writer = csv.DictWriter(out, COLUMNS)
            writer.writeheader()
            writer.writerows(data)
            z.writestr(f"AutoMISC-main/data/manual/{name}", "﻿" + out.getvalue())
    return path


def convert(cache, hlqc_rows, smoking_rows):
    """Convert hlqc-high-001 and smoking-abc123 from synthetic archives."""
    raw = raw_dir(cache, "automisc-human")
    _archive(raw, hlqc_rows, smoking_rows)
    provenance(raw, "automisc-human", {"main.zip": ("https://example.org/main.zip", "d" * 64)})
    spec = manifest("automisc-human", "automisc_zip", ["https://example.org/main.zip"],
                    [session("hlqc-high-001", ["counsellor"]),
                     session("smoking-abc123", ["counsellor"])])
    return AutomiscConverter().convert(spec, cache)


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
    manifest = load_manifest(Path(__file__).resolve().parents[2] / "datasets/automisc-human/manifest.yaml")
    assert manifest.source_format == "automisc_zip" and len(manifest.sessions) == 20
    assert {s.session_id.split("-")[0] for s in manifest.sessions} == {"hlqc", "smoking"}
