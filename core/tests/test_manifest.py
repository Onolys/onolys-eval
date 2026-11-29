"""Dataset manifest contract: ids, spans, media, MITI versions, committed manifests."""
from copy import deepcopy

import pytest
from helpers.contract_data import ROOT, gold_data, manifest_data
from pydantic import ValidationError

from onolys_eval.gold import Gold
from onolys_eval.manifest import DatasetManifest, load_manifest


def test_valid_manifest_loads(tmp_path):
    import yaml
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(manifest_data()))
    assert load_manifest(path).sessions[0].session_id == "one"


@pytest.mark.parametrize("change", [
    lambda d: d.update(dataset_id="../escape"),
    lambda d: d.update(unknown="x"),
    lambda d: d.pop("source_media"),
    lambda d: d.update(source_media=[]),
    lambda d: d.update(source_media=["pdf"]),
    lambda d: d.update(source_media=["audio", "audio"]),
    lambda d: d.update(transcript_origin="guess"),
    lambda d: d.update(overlaps_with=[{"dataset_id": "x"}]),
    lambda d: d["sessions"][0].update(source_media=["gif"]),
    lambda d: d["sessions"][0].update(unknown="x"),
    lambda d: d["sessions"][0].update(session_id="bad/id"),
    lambda d: d["sessions"][0].update(change_goal=""),
    lambda d: d["sessions"][0].update(clinician_labels=[]),
    lambda d: d["sessions"].append(deepcopy(d["sessions"][0])),
    lambda d: d["sessions"][0].update(coded_span={"start_ms": 5, "end_ms": 2}),
])
def test_manifest_rejects_bad_ids_keys_duplicates_and_spans(change):
    data = manifest_data()
    change(data)
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(data)


def test_committed_casaa_manifest_lists_eight_verified_sessions():
    manifest = load_manifest(ROOT / "datasets/casaa-miti421-video2013/manifest.yaml")
    assert len(manifest.sessions) == 8
    assert {s.session_id for s in manifest.sessions} == {
        "confirmed-smoker", "rounder", "my-father-also-hit-me", "overuse-of-directing",
        "overuse-of-following", "suspiscious-smoker", "living-with-diabetes",
        "orientation-to-a-parenting-class"}
    assert all(s.audio_url is None and s.coded_span is None for s in manifest.sessions)
    assert next(s for s in manifest.sessions if s.session_id == "rounder").change_goal_source == "curated"


def test_manifest_optional_audio_and_both_coded_span_shapes():
    data = manifest_data()
    data["sessions"][0].update(audio_url="https://example.org/test.mp3",
                               code_header=None, coded_span={"start_ms": 0, "end_ms": 1000})
    assert DatasetManifest.model_validate(data).sessions[0].coded_span.end_ms == 1000
    data["sessions"][0]["coded_span"] = {"start_turn": 0, "end_turn": 2}
    assert DatasetManifest.model_validate(data).sessions[0].coded_span.start_turn == 0


@pytest.mark.parametrize("span", [
    {"start_turn": "t1", "end_turn": "t9"},
    {"start_turn": "0", "end_turn": "2"},
    {"start_turn": -1, "end_turn": 2},
    {"start_turn": 0, "end_turn": -1},
    {"start_turn": 0, "end_turn": 0},
    {"start_turn": 2, "end_turn": 1},
    {"start_turn": 0, "end_turn": 2, "start_ms": 0, "end_ms": 10},
    {"start_turn": 0, "end_ms": 10},
])
def test_coded_span_rejects_invalid_turn_ranges_in_both_contracts(span):
    manifest = manifest_data()
    manifest["sessions"][0]["coded_span"] = span
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(manifest)
    gold = gold_data()
    gold["coded_span"] = span
    with pytest.raises(ValidationError):
        Gold.model_validate(gold)


def test_manifest_source_media_and_optional_fields():
    data = manifest_data()
    data.update(source_media=["video", "audio", "transcript"], transcript_origin="auto_captions",
                labels_summary="MITI counts", overlaps_with=[{"dataset_id": "other", "note": "Shared"}])
    data["sessions"][0]["source_media"] = ["transcript"]
    m = DatasetManifest.model_validate(data)
    assert m.source_media == ["video", "audio", "transcript"]
    assert m.transcript_origin == "auto_captions" and m.overlaps_with[0].dataset_id == "other"
    assert m.sessions[0].source_media == ["transcript"]
    base = DatasetManifest.model_validate(manifest_data())
    assert base.transcript_origin is None and base.labels_summary is None and base.overlaps_with == []


def test_committed_casaa_manifest_source_media():
    m = load_manifest(ROOT / "datasets/casaa-miti421-video2013/manifest.yaml")
    assert m.source_media == ["video", "transcript"] and m.transcript_origin == "human"
    assert "MITI 4.2.1" in m.labels_summary


@pytest.mark.parametrize("version", ["4.2.1", "4.2", "4.0", None])
def test_manifest_accepts_miti_versions_and_label_scheme(version):
    data = manifest_data()
    data.update(miti_version=version, label_scheme="MISC 2.5 mapped to MITI")
    m = DatasetManifest.model_validate(data)
    assert m.miti_version == version and m.label_scheme == "MISC 2.5 mapped to MITI"
    assert DatasetManifest.model_validate(manifest_data()).label_scheme is None


@pytest.mark.parametrize("bad", ["3.1", "4", "", 4.2])
def test_manifest_rejects_unknown_miti_version(bad):
    data = manifest_data()
    data["miti_version"] = bad
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(data)


def test_manifest_requires_explicit_miti_version_key():
    data = manifest_data()
    del data["miti_version"]
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(data)


def test_committed_casaa_practice_manifest_and_overrides():
    import yaml

    from onolys_eval.convert.pdf import Overrides
    base = ROOT / "datasets/casaa-miti-practice"
    m = load_manifest(base / "manifest.yaml")
    assert len(m.sessions) == 12 and m.miti_version == "4.0" and "MITI 4" in m.label_scheme
    assert m.source_media == ["audio", "transcript"] and m.transcript_origin == "human"
    emmy = next(s for s in m.sessions if s.session_id == "emmys-first-encounter")
    assert emmy.source_media == ["video", "transcript"]
    assert all(s.audio_url is None and s.clinician_labels == ["P"] for s in m.sessions)
    ids = {s.session_id for s in m.sessions}
    for path in (base / "overrides").glob("*.yaml"):
        assert path.stem in ids
        Overrides.model_validate(yaml.safe_load(path.read_text()))
