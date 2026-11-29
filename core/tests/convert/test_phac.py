"""PHAC HTML transcript conversion with tiny synthetic pages (no dataset text)."""
from pathlib import Path

import pytest
from helpers.converters import manifest, provenance, raw_dir, session, written
from onolys_eval.convert import CONVERTERS
from onolys_eval.convert.phac import PhacConverter
from onolys_eval.manifest import DatasetManifest, load_manifest

EN = """<html><h1>x</h1><div><h2>Transcript - Synthetic</h2>
<p>(Music playing.)</p>
<p><strong>Text on screen:</strong><br>Synthetic title</p>
<p>DR. SYNTH: Synthetic narrator explains that this is a reflection.</p>
<p><strong>Text on screen:</strong><br>Reflect</p>
<p>DOCTOR: Synthetic question &amp; more?</p>
<p>PATIENT:&nbsp;Synthetic answer.</p>
<p>DOCTOR:<br>
Synthetic wrapped body.</p>
<p>Production of this video was made possible by synthetic funders.</p>
</div><div>after</div></html>"""


BASE = "https://www.canada.ca/en/public-health/services/chronic-diseases/videos-on-supporting-behaviour-change/"


def convert(cache, pages, sessions=None):
    """Convert synthetic pages (file name to HTML); sessions default to the matching ids."""
    raw = raw_dir(cache, "phac-en")
    for name, page in pages.items():
        (raw / name).write_text(page, encoding="utf-8")
    provenance(raw, "phac-en", {name: (BASE + name, "e" * 64) for name in pages})
    ids = sessions or [n.removeprefix("motivational-interviewing-").removesuffix(".html")
                       for n in pages]
    spec = manifest("phac-en", "phac_html", [BASE + n for n in pages],
                    [session(i, ["DOCTOR"]) for i in ids])
    return PhacConverter().convert(spec, cache)


def smoking(cache, page=EN):
    status, report = convert(cache, {"motivational-interviewing-smoking.html": page})
    return status, report, written(cache, "phac-en", "smoking")


def test_registered_under_its_source_format():
    assert CONVERTERS["phac_html"] is PhacConverter


def test_en_roles_and_exclusions(tmp_path):
    status, report, (transcript, _) = smoking(tmp_path)
    turns = transcript["turns"]
    assert status == 0
    assert [(t["id"], t["speaker"], t["role"]) for t in turns] == [
        ("t1", "DOCTOR", "clinician"), ("t2", "PATIENT", "client"), ("t3", "DOCTOR", "clinician")]
    assert turns[0]["text"] == "Synthetic question & more?"
    assert turns[1]["text"] == "Synthetic answer." and turns[2]["text"] == "Synthetic wrapped body."
    assert report[0] == ("smoking: 3 turns; excluded 5 non-dialogue paragraphs "
                         "(1 credit, 1 narrator (DR. SYNTH), 2 on-screen cue, 1 stage direction)")
    assert report[1].startswith("smoking: excluded narrator (DR. SYNTH): DR. SYNTH: Synthetic narrator")
    # narrator / cue text never leaks into turns
    assert not any("narrator" in t["text"] or "Reflect" in t["text"] for t in turns)


def test_unlabeled_paragraph_is_reported_and_is_not_a_turn(tmp_path):
    page = EN.replace("<p>Production", "<p>Loose synthetic line.</p><p>Production")
    status, report, (transcript, gold) = smoking(tmp_path, page)
    assert status == 1 and "smoking: unlabeled-paragraph: Loose synthetic line." in report
    assert len(transcript["turns"]) == 3
    # The report and exit status carry parse warnings; gold stays warning-free.
    assert gold["parse"]["warnings"] == []


def test_errors_without_section_or_both_roles(tmp_path):
    with pytest.raises(ValueError, match="No transcript section"):
        smoking(tmp_path / "a", "<div><p>DOCTOR: x</p></div>")
    with pytest.raises(ValueError, match="lacks a clinician or a client"):
        smoking(tmp_path / "b", "<div><h2>Transcript</h2><p>DOCTOR: x</p></div>")
    with pytest.raises(ValueError, match="No speaker-labeled turns"):
        smoking(tmp_path / "c", "<div><h2>Transcript</h2><p>(Music)</p></div>")


def test_gold_is_empty_and_language_is_set(tmp_path):
    _, _, (transcript, data) = smoking(tmp_path)
    assert transcript["language"] == "en"
    assert data["counts"] == {} and data["globals"] is None and data["utterance_codes"] is None
    assert data["label_scheme"] == "none" and data["label_source"] == "no human labels"
    assert data["source"]["sha256"] == "e" * 64 and data["source"]["coded_url"].endswith(
        "/motivational-interviewing-smoking.html")


def test_session_ids_map_to_page_names(tmp_path):
    status, _ = convert(tmp_path, {"motivational-interviewing-unhealthy-eating.html": EN},
                        sessions=["eating"])
    assert status == 0 and (tmp_path / "phac-en" / "eating" / "gold.json").is_file()


def test_missing_page_asks_for_fetch(tmp_path):
    raw = raw_dir(tmp_path, "phac-en")
    provenance(raw, "phac-en", {})
    spec = manifest("phac-en", "phac_html", [BASE + "a.html"], [session("smoking", ["DOCTOR"])])
    with pytest.raises(ValueError, match="run fetch first"):
        PhacConverter().convert(spec, tmp_path)


def test_manifest_language_default_and_validation():
    base = {"dataset_id": "ds", "title": "t", "license_note": "l", "source_page": "https://e.org",
            "miti_version": None, "source_media": ["transcript"], "source_format": "phac_html",
            "source_files": ["https://e.org/a.html"],
            "sessions": [{"session_id": "s", "title": "a", "clinician_labels": ["x"],
                          "code_header": None, "change_goal": "x", "change_goal_source": "curated",
                          "coded_span": None, "notes": ""}]}
    assert DatasetManifest.model_validate(base).language == "en"
    assert DatasetManifest.model_validate({**base, "language": "pt-BR"}).language == "pt-BR"
    with pytest.raises(ValueError):
        DatasetManifest.model_validate({**base, "language": "French"})


def test_committed_manifest_is_valid():
    manifest = load_manifest(Path(__file__).resolve().parents[2] / "datasets/phac-en/manifest.yaml")
    assert manifest.language == "en" and manifest.label_scheme == "none"
    assert manifest.miti_version is None and manifest.transcript_origin == "human"
    assert manifest.source_media == ["video", "transcript"]
    assert manifest.labels_summary == "No human labels (transcript only)"
    assert [s.session_id for s in manifest.sessions] == [
        "alcohol", "eating", "physical-inactivity", "smoking"]
    assert "canada.ca/en/transparency/terms.html" in manifest.license_note
