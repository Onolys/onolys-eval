"""Converter base behaviour, using a tiny CSV subclass with synthetic rows."""
import json
import zipfile
from unittest.mock import patch

import pytest
import yaml

from onolys_eval.convert.base import CONVERTERS, Converter, Mapping, load_mapping
from onolys_eval.gold import COUNT_IDS, Gold
from onolys_eval.manifest import DatasetManifest

MAPPING = {
    "roles": {"doc": "clinician", "pat": "client"},
    "labels": {"Ask": "question", "Mirror": "sr"},
    "ignored_labels": ["Chat"],
    "labeled": ["question", "sr"],
    "source_urls": ["https://example.org/tiny.csv"],
    "label_scheme": "Tiny scheme",
    "label_source": "Tiny annotators",
}
ROWS = (
    "session,speaker,text,label,globals,quality\n"
    "s1,doc,Synthetic one,Ask,,high\n"
    "s1,pat,Synthetic two,,,high\n"
    "s1,doc,Synthetic three,Mirror,,high\n"
    "s1,doc,Synthetic four,Ask,,high\n"
    "s2,doc,Synthetic five,Chat,,low\n"
    "s2,pat,Synthetic six,,,low\n"
)


@pytest.fixture
def registry():
    with patch.dict(CONVERTERS):
        yield CONVERTERS


@pytest.fixture
def tiny(registry):
    class Tiny(Converter):
        source_format = "tiny_csv"

        def read(self, raw):
            rows = self.read_csv(raw / "tiny.csv")
            out = {}
            for row in rows:
                out.setdefault(row["session"], []).append(row)
            return out

        def session_specs(self, source):
            return [session_spec(name) for name in source]

        def turns(self, source, session):
            turns = []
            for number, row in enumerate(source[session.session_id], 1):
                label = row["label"]
                if label and label not in self.mapping.labels | dict.fromkeys(
                        self.mapping.ignored_labels):
                    self.warn(f"unknown-label: t{number}: {label}")
                code = self.mapping.labels.get(label)
                turns.append(self.make_turn(number, row["speaker"], row["text"],
                                            codes=[code] if code else []))
            return turns

    return Tiny


def session_spec(name, **extra):
    return {"session_id": name, "title": f"Synthetic {name}", "clinician_labels": ["doc"],
            "code_header": None, "change_goal": "x", "change_goal_source": "curated",
            "coded_span": None, "notes": "", **extra}


def make_manifest(sessions=("s1", "s2"), span=None, **extra):
    manifest = DatasetManifest.model_validate({
        "dataset_id": "tiny", "title": "t", "license_note": "l",
        "source_page": "https://example.org", "miti_version": None,
        "source_media": ["transcript"], "source_format": "annomi_csv",
        "source_files": ["https://example.org/tiny.csv"],
        "sessions": [session_spec(name, coded_span=span) for name in sessions], **extra})
    return manifest.model_copy(update={"source_format": "tiny_csv"})


@pytest.fixture
def env(tmp_path):
    """Datasets dir with tiny/mapping.yaml and a cache with raw/tiny.csv plus fetch.json."""
    datasets = tmp_path / "datasets"
    (datasets / "tiny").mkdir(parents=True)
    (datasets / "tiny" / "mapping.yaml").write_text(yaml.safe_dump(MAPPING))
    cache = tmp_path / "cache"
    raw = cache / "tiny" / "raw"
    raw.mkdir(parents=True)
    (raw / "tiny.csv").write_text(ROWS)
    (raw / "fetch.json").write_text(json.dumps({"dataset_id": "tiny", "files": {"tiny.csv": {
        "url": "https://example.org/tiny.csv", "sha256": "a" * 64,
        "retrieved_at": "2026-11-24T00:00:00+00:00"}}}))
    return datasets, cache


def run(tiny, env, manifest=None, session_id=None):
    datasets, cache = env
    return tiny(datasets).convert(manifest or make_manifest(), cache, session_id)


def written(env, session):
    _, cache = env
    folder = cache / "tiny" / session
    return (json.loads((folder / "transcript.json").read_text()),
            Gold.model_validate_json((folder / "gold.json").read_text()))


def test_mapping_loads_every_table(env):
    mapping = load_mapping("tiny", env[0])
    assert mapping.roles["doc"] == "clinician"
    assert mapping.labels == {"Ask": "question", "Mirror": "sr"}
    assert mapping.ignored_labels == ["Chat"]
    assert mapping.labeled == ["question", "sr"]
    assert mapping.source_urls == ["https://example.org/tiny.csv"]
    assert (mapping.label_scheme, mapping.label_source) == ("Tiny scheme", "Tiny annotators")


def test_missing_mapping_is_empty_and_unknown_keys_are_rejected(env, tmp_path):
    assert load_mapping("absent", env[0]) == Mapping()
    (env[0] / "bad").mkdir()
    (env[0] / "bad" / "mapping.yaml").write_text("rolez: {}\n")
    with pytest.raises(ValueError):
        load_mapping("bad", env[0])


def test_subclass_registers_under_source_format(tiny):
    assert CONVERTERS["tiny_csv"] is tiny


def test_duplicate_source_format_is_rejected(tiny):
    with pytest.raises(ValueError, match="Duplicate source_format 'tiny_csv'"):
        class Again(Converter):
            source_format = "tiny_csv"


def test_subclass_needs_source_format_and_one_level_only(tiny):
    with pytest.raises(TypeError, match="must set source_format"):
        class Nameless(Converter):
            pass
    with pytest.raises(TypeError, match="one level only"):
        class Deeper(tiny):
            source_format = "deeper_csv"
    assert "deeper_csv" not in CONVERTERS


def test_defaults_tally_codes_with_partial_counts_and_write_files(tiny, env):
    status, report = run(tiny, env)
    assert (status, report) == (0, ["2 sessions processed"])
    transcript, gold = written(env, "s1")
    assert transcript == {"language": "en", "turns": [
        {"id": "t1", "speaker": "doc", "role": "clinician", "text": "Synthetic one"},
        {"id": "t2", "speaker": "pat", "role": "client", "text": "Synthetic two"},
        {"id": "t3", "speaker": "doc", "role": "clinician", "text": "Synthetic three"},
        {"id": "t4", "speaker": "doc", "role": "clinician", "text": "Synthetic four"}]}
    assert gold.counts["question"] == 2 and gold.counts["sr"] == 1
    # Counts the mapping does not label are null, not zero.
    assert [k for k, v in gold.counts.items() if v is None] == [
        k for k in COUNT_IDS if k not in ("question", "sr")]
    assert gold.globals is None and gold.quality_label is None and gold.coded_span is None
    assert [u.codes for u in gold.utterance_codes] == [["question"], [], ["sr"], ["question"]]
    assert gold.source.model_dump()["sha256"] == "a" * 64
    assert (gold.label_source, gold.label_scheme) == ("Tiny annotators", "Tiny scheme")
    text = (env[1] / "tiny" / "s1" / "gold.json").read_text()
    assert text.endswith("}\n") and '\n  "schema": "gold.v1"' in text
    assert written(env, "s2")[1].counts["question"] == 0


def test_session_filter_and_unknown_session(tiny, env):
    assert run(tiny, env, session_id="s2")[1] == ["1 sessions processed"]
    assert not (env[1] / "tiny" / "s1").exists()
    with pytest.raises(ValueError, match="Unknown session: nope"):
        run(tiny, env, session_id="nope")


def test_dataset_id_class_var_must_match_manifest(registry, env, tiny):
    class Fixed(Converter):
        source_format = "fixed_csv"
        dataset_id = "other"

    with pytest.raises(ValueError, match="converts other, not tiny"):
        Fixed(env[0]).convert(make_manifest(), env[1])


def test_coded_span_limits_counts_and_utterance_codes_not_transcript(tiny, env):
    manifest = make_manifest(["s1"], span={"start_turn": 1, "end_turn": 3})
    assert run(tiny, env, manifest)[0] == 0
    transcript, gold = written(env, "s1")
    assert len(transcript["turns"]) == 4
    assert gold.coded_span.model_dump() == {"start_turn": 1, "end_turn": 3}
    assert (gold.counts["question"], gold.counts["sr"]) == (0, 1)
    assert [u.turn_id for u in gold.utterance_codes] == ["t2", "t3"]


@pytest.mark.parametrize("span", [{"start_turn": 0, "end_turn": 9}, {"start_ms": 0, "end_ms": 5}])
def test_unusable_span_is_an_error(tiny, env, span):
    manifest = make_manifest(["s1"], span=span)
    with pytest.raises(ValueError, match="coded_span|time spans"):
        run(tiny, env, manifest)


def test_warnings_reach_gold_report_and_status(tiny, env):
    datasets, cache = env
    (cache / "tiny" / "raw" / "tiny.csv").write_text(ROWS.replace("Chat", "Mystery"))
    status, report = run(tiny, env)
    assert status == 1
    assert report == ["s2: unknown-label: t1: Mystery", "2 sessions processed"]
    assert written(env, "s2")[1].parse.warnings == ["unknown-label: t1: Mystery"]
    assert written(env, "s1")[1].parse.warnings == []


def test_notes_come_first_and_finish_lines_last(registry, env):
    class Chatty(Converter):
        source_format = "chatty_csv"

        def read(self, raw):
            return None

        def turns(self, source, session):
            self.note(f"{session.session_id}: seen")
            return [self.make_turn(1, "doc", "Synthetic", codes=[])]

        def source_name(self, source, session):
            return "tiny.csv"

        def finish(self, source):
            return ["done"]

    status, report = Chatty(env[0]).convert(make_manifest(["s1"]), env[1])
    assert (status, report) == (0, ["s1: seen", "1 sessions processed", "done"])


def test_globals_and_quality_hooks(registry, env):
    class Rated(Converter):
        source_format = "rated_csv"
        scores = {"empathy": 4}

        def read(self, raw):
            return None

        def turns(self, source, session):
            return [self.make_turn(1, "doc", "Synthetic")]

        def source_name(self, source, session):
            return "tiny.csv"

        def globals(self, source, session):
            return self.scores

        def quality(self, source, session):
            return "high"

    assert Rated(env[0]).convert(make_manifest(["s1"]), env[1])[0] == 0
    gold = written(env, "s1")[1]
    assert gold.globals == {"empathy": 4} and gold.quality_label == "high"
    # No turn carries codes: no per-utterance codes, and every labeled count is zero.
    assert gold.utterance_codes is None and gold.counts["question"] == 0


def test_invalid_globals_give_no_gold_and_remove_stale_files(registry, env):
    class Bad(Converter):
        source_format = "bad_csv"

        def read(self, raw):
            return None

        def turns(self, source, session):
            return [self.make_turn(1, "doc", "Synthetic")]

        def source_name(self, source, session):
            return "tiny.csv"

        def globals(self, source, session):
            return {"cct": 7, "sst": None}

    folder = env[1] / "tiny" / "s1"
    folder.mkdir()
    for name in ("transcript.json", "gold.json"):
        (folder / name).write_text("stale")
    status, report = Bad(env[0]).convert(make_manifest(["s1"]), env[1])
    assert status == 1
    assert report == ["s1: globals-out-of-range: cct=7", "s1: globals-out-of-range: sst=None",
                      "1 sessions processed"]
    assert not (folder / "gold.json").exists() and not (folder / "transcript.json").exists()


def test_unknown_speaker_is_an_error(tiny, env):
    (env[1] / "tiny" / "raw" / "tiny.csv").write_text(ROWS.replace("s2,pat", "s2,bot"))
    with pytest.raises(ValueError, match="Unknown speaker: 'bot'"):
        run(tiny, env)


def test_sessions_from_source_uses_session_specs(tiny, env):
    manifest = DatasetManifest.model_validate({
        **make_manifest().model_dump(mode="json"), "sessions": [],
        "sessions_from_source": True, "source_format": "annomi_csv"})
    manifest = manifest.model_copy(update={"source_format": "tiny_csv"})
    assert tiny(env[0]).resolve_sessions(manifest, env[1]).sessions[1].session_id == "s2"
    assert run(tiny, env, manifest) == (0, ["2 sessions processed"])
    assert written(env, "s2")[1].counts["question"] == 0


def test_missing_source_file_asks_for_fetch(tiny, env):
    (env[1] / "tiny" / "raw" / "tiny.csv").unlink()
    with pytest.raises(ValueError, match="run fetch first"):
        run(tiny, env)


def test_file_helpers(tmp_path):
    (tmp_path / "a.csv").write_text("x;y\n1;2\n")
    assert Converter.read_csv(tmp_path / "a.csv", delimiter=";") == [{"x": "1", "y": "2"}]
    (tmp_path / "a.json").write_text('{"k": [1]}')
    assert Converter.read_json(tmp_path / "a.json") == {"k": [1]}
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as archive:
        archive.writestr("dir/", "")
        archive.writestr("dir/f.txt", "hi")
    assert Converter.read_zip(tmp_path / "a.zip") == {"dir/f.txt": b"hi"}
    (tmp_path / "a.html").write_text("<p>Tom &amp; <b>Jo</b>\n x</p>")
    assert Converter.html_text(Converter.read_html(tmp_path / "a.html")) == "Tom & Jo x"
