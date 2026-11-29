"""Synthetic raw input builders for the mitags converter tests (no dataset text)."""
import csv
import io

from helpers.converters import manifest, provenance, raw_dir, session, written

from onolys_eval.convert.mitags import MitagsConverter

GLOBAL_COLUMNS = ["id", "Video Title", "Annotator", "Empathy", "SofteningSustainTalk",
                 "CultivatingChangeTalk", "Partnership", "Only Text", "Tagged Text", "Only Tags"]
UTT_COLUMNS = ["id", "Video Title", "Turn", "Speaker", "Text", "Code", "Annotator", "Normalized Turn"]
TAGGED = ("T: [Question] Synthetic question?\nC: [Neutral] Synthetic answer\n"
          "T: [Structure Statement] Synthetic setup\nT: [Complex Reflection] Synthetic reflection\n"
          "C: [Change Talk] Synthetic change\nT: [Giving Information] Synthetic info\n"
          "T: [Affirm] Synthetic praise")
PLAIN = ("T: Synthetic question?\nC: Synthetic answer\nT: Synthetic setup\nT: Synthetic reflection\n"
         "C: Synthetic change\nT: Synthetic info\nT: Synthetic praise")


def to_csv(header, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def global_row(title="Synthetic Video", annotator="A1", scores=("3", "2", "4", "5"),
               tagged=TAGGED, plain=PLAIN):
    return dict(zip(GLOBAL_COLUMNS, ["1", title, annotator, *scores, plain, tagged, ""], strict=False))


def convert(cache, global_rows=(), utterance_rows=(), titles=("Synthetic Video",)):
    """Convert one session per title from synthetic sample files."""
    raw = raw_dir(cache, "mi-tags-sample")
    (raw / "sample_global_mitis.csv").write_text(
        to_csv(GLOBAL_COLUMNS, [list(r.values()) for r in global_rows]))
    (raw / "sample_utterances.csv").write_text(to_csv(UTT_COLUMNS, utterance_rows))
    provenance(raw, "mi-tags-sample", {
        "sample_global_mitis.csv": ("https://example.org/g.csv", "b" * 64),
        "sample_utterances.csv": ("https://example.org/u.csv", "c" * 64)})
    spec = manifest("mi-tags-sample", "mitags_csv",
                    ["https://example.org/g.csv", "https://example.org/u.csv"],
                    [session(t.lower().replace(" ", "-"), ["T"], title=t) for t in titles],
                    miti_version="4.2")
    return MitagsConverter().convert(spec, cache)


def gold_of(cache, title="Synthetic Video"):
    return written(cache, "mi-tags-sample", title.lower().replace(" ", "-"))
