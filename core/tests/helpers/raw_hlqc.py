"""Synthetic raw input builders for the hlqc converter tests (no dataset text)."""
import zipfile

from helpers.converters import manifest, provenance, raw_dir, session, written

from onolys_eval.convert.hlqc import HlqcConverter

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
