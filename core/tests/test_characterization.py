"""Frozen converter output: the English converters must keep producing these exact bytes.

Each case builds a tiny synthetic raw cache (the same sample content the per-converter tests
use, under the real dataset id), runs the converter, and compares every written
transcript, gold file, status and warning line with the files under ``characterization/``.
No dataset text is involved. Set ``WRITE_CHARACTERIZATION=1`` to rewrite the frozen files.
"""
import contextlib
import csv
import io
import json
import os
import shutil
from pathlib import Path

import pytest
import test_annomi
import test_annosum
import test_automisc
import test_convert
import test_hlqc
import test_mitags
import test_phac
import test_welivita
import yaml
from onolys_eval import annomi, annosum, automisc, convert, hlqc, mitags, phac, welivita
from onolys_eval.manifest import DatasetManifest
from test_contracts import manifest_data

FROZEN = Path(__file__).parent / "characterization"
RETRIEVED = "2026-11-24T00:00:00+00:00"


def provenance(raw: Path, dataset_id: str, files: dict[str, tuple[str, str]]) -> None:
    """Write raw/fetch.json; ``files`` maps file name to (url, sha256)."""
    (raw / "fetch.json").write_text(json.dumps({"dataset_id": dataset_id, "files": {
        name: {"url": url, "sha256": sha, "retrieved_at": RETRIEVED}
        for name, (url, sha) in files.items()}}))


def raw_dir(cache: Path, dataset_id: str) -> Path:
    raw = cache / dataset_id / "raw"
    raw.mkdir(parents=True)
    return raw


def manifest(dataset_id, source_format, source_files, sessions, **extra) -> DatasetManifest:
    return DatasetManifest.model_validate({
        "dataset_id": dataset_id, "title": "t", "license_note": "l",
        "source_page": "https://example.org", "miti_version": None,
        "source_media": ["video", "transcript"], "source_format": source_format,
        "source_files": source_files, "sessions": sessions, **extra})


def session(session_id, labels, **extra) -> dict:
    return {"session_id": session_id, "title": f"Synthetic {session_id}", "clinician_labels": labels,
            "code_header": None, "change_goal": "x", "change_goal_source": "curated",
            "coded_span": None, "notes": "", **extra}


def run_annomi(cache, monkeypatch):
    raw = raw_dir(cache, "annomi")
    rows = test_annomi.basic() + [
        test_annomi.row(0, "therapist", "Synthetic other question?", tid="6", quality="low",
                        question="closed"),
        test_annomi.row(1, "client", "Synthetic other answer", tid="6", quality="low")]
    out = io.StringIO()
    writer = csv.DictWriter(out, test_annomi.HEADER)
    writer.writeheader()
    writer.writerows(rows)
    (raw / "AnnoMI-full.csv").write_text(out.getvalue())
    provenance(raw, "annomi", {"AnnoMI-full.csv": ("https://example.org/AnnoMI-full.csv", "b" * 64)})
    spec = manifest("annomi", "annomi_csv", ["https://example.org/AnnoMI-full.csv"],
                    [session("transcript-5", ["therapist"], change_goal_source="header"),
                     session("transcript-6", ["therapist"], change_goal_source="header")])
    return annomi.convert_annomi_dataset(spec, cache, None)


def run_annosum(cache, monkeypatch):
    raw = raw_dir(cache, "annosum-mi")
    test_annosum._write(raw / "train_dataset_MI_sessions.csv", test_annosum.TRAIN, test_annosum.basic())
    other = [{**r, "transcript_id": "7", "mi_quality": "low"} for r in test_annosum.basic()[:3]]
    test_annosum._write(raw / "test_dataset_MI_sessions.csv", test_annosum.TEST, other)
    rating = {"transcript_id": "5", "mi_quality": "high", "Evocation": "1", "Collaboration": "2",
              "Autonomy": "", "Direction": "4", "Empathy": "5", "Non-Judgmental Attitude": "3",
              "Competence": "3", "Ethical Behavior": "3", "Reflectiveness": "2"}
    test_annosum._write(raw / "train_data_MI_annotated.csv", test_annosum.RATE_TRAIN, [rating])
    test_annosum._write(raw / "test_data_MI_annotated.csv", test_annosum.RATE_TEST,
                        [{**rating, "transcript_id": "7", "mi_quality": "low", "Empathy": "2"}])
    names = ["train_dataset_MI_sessions.csv", "test_dataset_MI_sessions.csv",
             "train_data_MI_annotated.csv", "test_data_MI_annotated.csv"]
    provenance(raw, "annosum-mi", {n: (f"https://example.org/{n}", "b" * 64) for n in names})
    spec = manifest("annosum-mi", "annosum_csv", [f"https://example.org/{n}" for n in names],
                    [session("transcript-5", ["therapist"]), session("transcript-7", ["therapist"])])
    return annosum.convert_annosum_dataset(spec, cache, None)


def run_automisc(cache, monkeypatch):
    raw = raw_dir(cache, "automisc-human")
    warn = test_automisc.rows("abc123", [("counsellor", "SR"), ("client", "SR"), ("counsellor", "ZZ")])
    test_automisc._archive(raw, test_automisc.rows("high_001", test_automisc.LABELS), warn)
    provenance(raw, "automisc-human", {"main.zip": ("https://example.org/main.zip", "d" * 64)})
    spec = manifest("automisc-human", "automisc_zip", ["https://example.org/main.zip"],
                    [session("hlqc-high-001", ["counsellor"]),
                     session("smoking-abc123", ["counsellor"])])
    return automisc.convert_automisc_dataset(spec, cache, None)


def run_hlqc(cache, monkeypatch):
    raw = raw_dir(cache, "hlqc")
    orphan = test_hlqc.TEXT + "orphan:\tSynthetic continuation\n"
    test_hlqc.make_zip(raw, {"high_001": test_hlqc.TEXT, "low_002": test_hlqc.TEXT,
                             "high_003": orphan},
                       {"high_001": "high", "low_002": "low", "high_003": "high"})
    provenance(raw, "hlqc", {"HighLowQualityCounseling.zip": (
        "https://example.org/HighLowQualityCounseling.zip", "c" * 64)})
    spec = manifest("hlqc", "hlqc_zip", ["https://example.org/HighLowQualityCounseling.zip"],
                    [session("high-001", ["T"]), session("low-002", ["T"]),
                     session("high-003", ["T"])])
    return hlqc.convert_hlqc_dataset(spec, cache, None)


def run_mitags(cache, monkeypatch):
    raw = raw_dir(cache, "mi-tags-sample")
    mystery = test_mitags.global_row(title="Mystery Video", tagged="T: [Mystery] a\nC: [Whatever] b",
                                     plain="T: a\nC: different")
    (raw / "sample_global_mitis.csv").write_text(test_mitags.to_csv(
        test_mitags.GLOBAL_HEADER,
        [list(test_mitags.global_row().values()), list(mystery.values())]))
    (raw / "sample_utterances.csv").write_text(test_mitags.to_csv(test_mitags.UTT_HEADER, [
        ["1", "Other video", "2", "C", "answer", "Neutral", "A1", "0.5"],
        ["2", "Other video", "1", "T", "question?", "Question", "A1", "0.1"],
        ["3", "Other video", "3", "T", "reflect", "Simple Reflection", "A1", "0.9"]]))
    provenance(raw, "mi-tags-sample", {
        "sample_global_mitis.csv": ("https://example.org/g.csv", "b" * 64),
        "sample_utterances.csv": ("https://example.org/u.csv", "c" * 64)})
    spec = manifest("mi-tags-sample", "mitags_csv",
                    ["https://example.org/g.csv", "https://example.org/u.csv"],
                    [session("synthetic-video", ["T"], title="Synthetic Video"),
                     session("mystery-video", ["T"], title="Mystery Video"),
                     session("other-video", ["T"], title="Other video")],
                    miti_version="4.2")
    return mitags.convert_mitags_dataset(spec, cache)


def run_welivita(cache, monkeypatch):
    raw = raw_dir(cache, "welivita-mi")
    unknown = test_welivita.dialogue(test_welivita.RED)
    unknown[1] = test_welivita.sentence(test_welivita.RED, 2, "listener", "Synthetic odd.", "Mystery")
    (raw / "MI Dataset.csv").write_text(
        test_welivita._csv_text(test_welivita.dialogue(test_welivita.CC) + unknown),
        encoding="utf-8")
    provenance(raw, "welivita-mi", {"MI Dataset.csv": (
        "https://example.org/MI%20Dataset.csv", "e" * 64)})
    spec = manifest("welivita-mi", "welivita_csv", ["https://example.org/MI%20Dataset.csv"], [],
                    source_media=["transcript"], sessions_from_source=True)
    return welivita.convert_welivita_dataset(spec, cache, None)


def run_phac(cache, monkeypatch):
    raw = raw_dir(cache, "phac-en")
    base = "https://www.canada.ca/en/public-health/services/chronic-diseases/videos-on-supporting-behaviour-change/"
    loose = test_phac.EN.replace("<p>Production", "<p>Loose synthetic line.</p><p>Production")
    pages = {"motivational-interviewing-alcohol.html": test_phac.EN,
             "motivational-interviewing-smoking.html": loose}
    for name, page in pages.items():
        (raw / name).write_text(page, encoding="utf-8")
    provenance(raw, "phac-en", {name: (base + name, "e" * 64) for name in pages})
    spec = manifest("phac-en", "phac_html", [base + name for name in pages],
                    [session("alcohol", ["DOCTOR"]), session("smoking", ["DOCTOR"])])
    return phac.convert_phac_dataset(spec, cache, None)


def run_casaa_pdf(cache, monkeypatch):
    dataset_id = "casaa-miti-practice"
    data = manifest_data()
    data["dataset_id"] = dataset_id
    template = data["sessions"][0]
    names = ("clean", "unknown", "noglobals")
    data["sessions"] = [{**template, "session_id": name, "title": name} for name in names]
    manifest_path = cache / "manifest.yaml"
    manifest_path.write_text(yaml.safe_dump(data))
    monkeypatch.setattr(convert, "manifest_path_for", lambda _: manifest_path)
    raw = cache / dataset_id / "raw"
    bodies = {
        "clean": [(75, [(70, "Utt."), (100, "I"), (125, "Content"), (440, "Code")]),
                  (110, [(70, "1"), (100, "I"), (125, "Synthetic speech"), (440, "Q")]),
                  (140, [(70, "2"), (100, "C"), (125, "Synthetic answer")]),
                  (160, [(70, "CCT = 4 SST = 3 PAR = 5 EMP = 5")])],
        "unknown": [(75, [(70, "Utt."), (100, "I"), (125, "Content"), (440, "Code")]),
                    (110, [(70, "1"), (100, "I"), (125, "Synthetic speech"), (440, "Unknown")]),
                    (160, [(70, "CCT = 4 SST = 3 PAR = 5 EMP = 5")])],
        "noglobals": [(75, [(70, "Utt."), (100, "I"), (125, "Content"), (440, "Code")]),
                      (110, [(70, "1"), (100, "I"), (125, "Synthetic speech"), (440, "SR")]),
                      (160, [(70, "CCT = 4 SST = 3 PAR = 5")])]}
    files = {}
    for name, body in bodies.items():
        (raw / name).mkdir(parents=True)
        uncoded = [(y, [(x, t) for x, t in cells if x < 440]) for y, cells in body]
        test_convert.write_pdf(raw / name / "coded.pdf", body)
        test_convert.write_pdf(raw / name / "uncoded.pdf", uncoded)
        files[f"{name}/coded.pdf"] = ("https://example.org/coded.pdf", "a" * 64)
    provenance(raw, dataset_id, files)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = convert.convert_dataset(dataset_id, cache, None, allow_warnings=True)
    return status, out.getvalue().splitlines()


CASES = {
    "annomi": run_annomi, "annosum-mi": run_annosum, "automisc-human": run_automisc,
    "hlqc": run_hlqc, "mi-tags-sample": run_mitags, "welivita-mi": run_welivita,
    "phac-en": run_phac, "casaa-miti-practice": run_casaa_pdf,
}


def collect(cache: Path, dataset_id: str, status: int, report: list[str]) -> dict[str, str]:
    """File name to text: run.json plus <session>.transcript.json / <session>.gold.json."""
    files = {"run.json": json.dumps({"status": status, "report": report}, indent=2) + "\n"}
    for folder in sorted((cache / dataset_id).iterdir()):
        if folder.name == "raw" or not folder.is_dir():
            continue
        for kind in ("transcript", "gold"):
            path = folder / f"{kind}.json"
            if path.exists():
                files[f"{folder.name}.{kind}.json"] = path.read_text()
    return files


@pytest.mark.parametrize("dataset_id", sorted(CASES))
def test_converter_output_matches_frozen_set(dataset_id, tmp_path, monkeypatch):
    status, report = CASES[dataset_id](tmp_path, monkeypatch)
    actual = collect(tmp_path, dataset_id, status, report)
    target = FROZEN / dataset_id
    if os.environ.get("WRITE_CHARACTERIZATION") == "1":
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        for name, text in actual.items():
            (target / name).write_text(text)
    frozen = {path.name: path.read_text() for path in sorted(target.iterdir())}
    assert sorted(actual) == sorted(frozen)
    for name, text in frozen.items():
        assert actual[name] == text, name


def test_frozen_set_covers_exactly_the_english_converters():
    assert sorted(path.name for path in FROZEN.iterdir()) == sorted(CASES)
