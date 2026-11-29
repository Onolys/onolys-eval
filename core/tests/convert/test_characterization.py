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
import yaml
from helpers import (
    raw_annomi,
    raw_annosum,
    raw_automisc,
    raw_hlqc,
    raw_mitags,
    raw_phac,
    raw_welivita,
)
from helpers.contract_data import manifest_data
from helpers.converters import manifest, provenance, raw_dir, session
from helpers.pdf_pages import write_pdf

from onolys_eval import convert
from onolys_eval.convert import CONVERTERS

FROZEN = Path(__file__).parent / "characterization"


def run_annomi(cache, monkeypatch):
    raw = raw_dir(cache, "annomi")
    rows = raw_annomi.basic() + [
        raw_annomi.row(0, "therapist", "Synthetic other question?", tid="6", quality="low",
                        question="closed"),
        raw_annomi.row(1, "client", "Synthetic other answer", tid="6", quality="low")]
    out = io.StringIO()
    writer = csv.DictWriter(out, raw_annomi.COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    (raw / "AnnoMI-full.csv").write_text(out.getvalue())
    provenance(raw, "annomi", {"AnnoMI-full.csv": ("https://example.org/AnnoMI-full.csv", "b" * 64)})
    spec = manifest("annomi", "annomi_csv", ["https://example.org/AnnoMI-full.csv"],
                    [session("transcript-5", ["therapist"], change_goal_source="header"),
                     session("transcript-6", ["therapist"], change_goal_source="header")])
    return CONVERTERS["annomi_csv"]().convert(spec, cache)


def run_annosum(cache, monkeypatch):
    raw = raw_dir(cache, "annosum-mi")
    raw_annosum.write_csv(raw / "train_dataset_MI_sessions.csv", raw_annosum.TRAIN, raw_annosum.basic())
    other = [{**r, "transcript_id": "7", "mi_quality": "low"} for r in raw_annosum.basic()[:3]]
    raw_annosum.write_csv(raw / "test_dataset_MI_sessions.csv", raw_annosum.TEST, other)
    rating = {"transcript_id": "5", "mi_quality": "high", "Evocation": "1", "Collaboration": "2",
              "Autonomy": "", "Direction": "4", "Empathy": "5", "Non-Judgmental Attitude": "3",
              "Competence": "3", "Ethical Behavior": "3", "Reflectiveness": "2"}
    raw_annosum.write_csv(raw / "train_data_MI_annotated.csv", raw_annosum.RATE_TRAIN, [rating])
    raw_annosum.write_csv(raw / "test_data_MI_annotated.csv", raw_annosum.RATE_TEST,
                        [{**rating, "transcript_id": "7", "mi_quality": "low", "Empathy": "2"}])
    names = ["train_dataset_MI_sessions.csv", "test_dataset_MI_sessions.csv",
             "train_data_MI_annotated.csv", "test_data_MI_annotated.csv"]
    provenance(raw, "annosum-mi", {n: (f"https://example.org/{n}", "b" * 64) for n in names})
    spec = manifest("annosum-mi", "annosum_csv", [f"https://example.org/{n}" for n in names],
                    [session("transcript-5", ["therapist"]), session("transcript-7", ["therapist"])])
    return CONVERTERS["annosum_csv"]().convert(spec, cache)


def run_automisc(cache, monkeypatch):
    raw = raw_dir(cache, "automisc-human")
    warn = raw_automisc.rows("abc123", [("counsellor", "SR"), ("client", "SR"), ("counsellor", "ZZ")])
    raw_automisc.write_archive(raw, raw_automisc.rows("high_001", raw_automisc.LABELS), warn)
    provenance(raw, "automisc-human", {"main.zip": ("https://example.org/main.zip", "d" * 64)})
    spec = manifest("automisc-human", "automisc_zip", ["https://example.org/main.zip"],
                    [session("hlqc-high-001", ["counsellor"]),
                     session("smoking-abc123", ["counsellor"])])
    return CONVERTERS["automisc_zip"]().convert(spec, cache)


def run_hlqc(cache, monkeypatch):
    raw = raw_dir(cache, "hlqc")
    orphan = raw_hlqc.TEXT + "orphan:\tSynthetic continuation\n"
    raw_hlqc.make_zip(raw, {"high_001": raw_hlqc.TEXT, "low_002": raw_hlqc.TEXT,
                             "high_003": orphan},
                       {"high_001": "high", "low_002": "low", "high_003": "high"})
    provenance(raw, "hlqc", {"HighLowQualityCounseling.zip": (
        "https://example.org/HighLowQualityCounseling.zip", "c" * 64)})
    spec = manifest("hlqc", "hlqc_zip", ["https://example.org/HighLowQualityCounseling.zip"],
                    [session("high-001", ["T"]), session("low-002", ["T"]),
                     session("high-003", ["T"])])
    return CONVERTERS["hlqc_zip"]().convert(spec, cache)


def run_mitags(cache, monkeypatch):
    raw = raw_dir(cache, "mi-tags-sample")
    mystery = raw_mitags.global_row(title="Mystery Video", tagged="T: [Mystery] a\nC: [Whatever] b",
                                     plain="T: a\nC: different")
    (raw / "sample_global_mitis.csv").write_text(raw_mitags.to_csv(
        raw_mitags.GLOBAL_COLUMNS,
        [list(raw_mitags.global_row().values()), list(mystery.values())]))
    (raw / "sample_utterances.csv").write_text(raw_mitags.to_csv(raw_mitags.UTT_COLUMNS, [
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
    return CONVERTERS["mitags_csv"]().convert(spec, cache)


def run_welivita(cache, monkeypatch):
    raw = raw_dir(cache, "welivita-mi")
    unknown = raw_welivita.dialogue(raw_welivita.RED)
    unknown[1] = raw_welivita.sentence(raw_welivita.RED, 2, "listener", "Synthetic odd.", "Mystery")
    (raw / "MI Dataset.csv").write_text(
        raw_welivita.csv_text(raw_welivita.dialogue(raw_welivita.CC) + unknown),
        encoding="utf-8")
    provenance(raw, "welivita-mi", {"MI Dataset.csv": (
        "https://example.org/MI%20Dataset.csv", "e" * 64)})
    spec = manifest("welivita-mi", "welivita_csv", ["https://example.org/MI%20Dataset.csv"], [],
                    source_media=["transcript"], sessions_from_source=True)
    return CONVERTERS["welivita_csv"]().convert(spec, cache)


def run_phac(cache, monkeypatch):
    raw = raw_dir(cache, "phac-en")
    base = "https://www.canada.ca/en/public-health/services/chronic-diseases/videos-on-supporting-behaviour-change/"
    loose = raw_phac.EN.replace("<p>Production", "<p>Loose synthetic line.</p><p>Production")
    pages = {"motivational-interviewing-alcohol.html": raw_phac.EN,
             "motivational-interviewing-smoking.html": loose}
    for name, page in pages.items():
        (raw / name).write_text(page, encoding="utf-8")
    provenance(raw, "phac-en", {name: (base + name, "e" * 64) for name in pages})
    spec = manifest("phac-en", "phac_html", [base + name for name in pages],
                    [session("alcohol", ["DOCTOR"]), session("smoking", ["DOCTOR"])])
    return CONVERTERS["phac_html"]().convert(spec, cache)


def run_casaa_pdf(cache, monkeypatch):
    dataset_id = "casaa-miti-practice"
    data = manifest_data()
    data["dataset_id"] = dataset_id
    template = data["sessions"][0]
    names = ("clean", "unknown", "noglobals")
    data["sessions"] = [{**template, "session_id": name, "title": name} for name in names]
    manifest_path = cache / "datasets" / dataset_id / "manifest.yaml"
    manifest_path.parent.mkdir(parents=True)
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
        write_pdf(raw / name / "coded.pdf", body)
        write_pdf(raw / name / "uncoded.pdf", uncoded)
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
