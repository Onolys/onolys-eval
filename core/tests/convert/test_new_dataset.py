"""tools/new_dataset.py: write a manifest from a converter's session_specs (synthetic data)."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from onolys_eval.convert.base import CONVERTERS, Converter
from onolys_eval.manifest import load_manifest

spec = importlib.util.spec_from_file_location(
    "new_dataset", Path(__file__).resolve().parents[3] / "tools" / "new_dataset.py")
new_dataset = importlib.util.module_from_spec(spec)
spec.loader.exec_module(new_dataset)

DATASET_FIELDS = {
    "dataset_id": "tiny", "title": "Tiny synthetic set", "license_note": "Synthetic.",
    "source_page": "https://example.org", "miti_version": None, "source_media": ["transcript"],
    "source_format": "tiny_csv", "source_files": ["https://example.org/tiny.csv"]}
LONG = " ".join(["word"] * 2500)
ROWS = ("session,speaker,text\n"
        "s1,doc,Synthetic one\ns1,pat,Synthetic two\n"
        f"s2,doc,{LONG}\ns2,pat,{LONG}\ns2,doc,{LONG}\ns2,pat,tail\n")


@pytest.fixture
def tiny():
    with patch.dict(CONVERTERS):
        class Tiny(Converter):
            source_format = "tiny_csv"

            def read(self, raw):
                out = {}
                for row in self.read_csv(raw / "tiny.csv"):
                    out.setdefault(row["session"], []).append(row)
                return out

            def session_specs(self, source):
                return [{"session_id": name, "title": f"Synthetic {name}",
                         "clinician_labels": ["doc"], "code_header": None,
                         "change_goal": "x", "change_goal_source": "curated",
                         "coded_span": None, "notes": f"{len(rows)} turns"}
                        for name, rows in source.items()]

            def turns(self, source, session):
                return [self.make_turn(n, r["speaker"], r["text"], role="client")
                        for n, r in enumerate(source[session.session_id], 1)]

        yield Tiny


@pytest.fixture
def env(tmp_path):
    datasets, cache = tmp_path / "datasets", tmp_path / "cache"
    (datasets / "tiny").mkdir(parents=True)
    (cache / "tiny" / "raw").mkdir(parents=True)
    (cache / "tiny" / "raw" / "tiny.csv").write_text(ROWS)  # fetch keeps files already cached
    header = tmp_path / "header.yaml"
    header.write_text(yaml.safe_dump(DATASET_FIELDS))
    return datasets, cache, header


def test_writes_a_valid_manifest_from_session_specs(tiny, env):
    datasets, cache, header = env
    manifest = new_dataset.new_dataset("tiny", header, datasets_dir=datasets, cache=cache)
    path = datasets / "tiny" / "manifest.yaml"
    assert load_manifest(path) == manifest
    assert [s.session_id for s in manifest.sessions] == ["s1", "s2"]
    assert manifest.sessions[0].coded_span is None and manifest.sessions[0].notes == "2 turns"
    data = yaml.safe_load(path.read_text())
    assert list(data)[:2] == ["dataset_id", "title"] and list(data)[-1] == "sessions"
    assert "language" not in data and "sessions_from_source" not in data


def test_long_session_gets_a_word_cap_span(tiny, env):
    datasets, cache, header = env
    long = new_dataset.new_dataset("tiny", header, datasets_dir=datasets, cache=cache).sessions[1]
    assert (long.coded_span.start_turn, long.coded_span.end_turn) == (0, 2)
    assert "6000-word" in long.notes


def test_header_is_reused_from_the_existing_manifest(tiny, env):
    datasets, cache, header = env
    new_dataset.new_dataset("tiny", header, datasets_dir=datasets, cache=cache)
    (cache / "tiny" / "raw" / "tiny.csv").write_text(ROWS.replace("s1", "s0"))
    manifest = new_dataset.new_dataset("tiny", None, datasets_dir=datasets, cache=cache)
    assert [s.session_id for s in manifest.sessions] == ["s0", "s2"]
    assert manifest.title == "Tiny synthetic set"


def test_needs_a_header_and_a_registered_format(tiny, env):
    datasets, cache, header = env
    with pytest.raises(SystemExit, match="header"):
        new_dataset.new_dataset("tiny", None, datasets_dir=datasets, cache=cache)
    header.write_text(yaml.safe_dump({**DATASET_FIELDS, "source_format": "nope"}))
    with pytest.raises(ValueError, match="Unknown source_format"):
        new_dataset.new_dataset("tiny", header, datasets_dir=datasets, cache=cache)
