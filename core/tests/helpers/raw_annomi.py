"""Synthetic raw input builders for the annomi converter tests (no dataset text)."""
import csv
import io

from helpers.converters import manifest, provenance, raw_dir, session

from onolys_eval.convert.annomi import AnnomiConverter

COLUMNS = ["mi_quality", "transcript_id", "video_title", "video_url", "topic", "utterance_id",
          "interlocutor", "timestamp", "utterance_text", "annotator_id", "therapist_input_exists",
          "therapist_input_subtype", "reflection_exists", "reflection_subtype", "question_exists",
          "question_subtype", "main_therapist_behaviour", "client_talk_type"]


def row(utt, who, text, ann="0", quality="high", tid="5", question=None, reflection=None,
        inp=None):
    t = who == "therapist"

    def flag(v):
        return "n/a" if not t else str(v is not None)

    def sub(v):
        return v if v else "n/a"

    return dict(zip(COLUMNS, [
        quality, tid, "Synthetic video", "https://www.youtube.com/watch?v=xxxxxxxxxxx", "topic x",
        str(utt), who, "00:00:01", text, ann, flag(inp), sub(inp), flag(reflection), sub(reflection),
        flag(question), sub(question), "other" if t else "n/a", "neutral" if not t else "n/a"], strict=False))


def basic():
    return [
        row(1, "client", "Synthetic client one"),
        row(0, "therapist", "Synthetic open question?", question="open"),
        row(2, "therapist", "Synthetic simple reflection", reflection="simple"),
        row(3, "client", "Synthetic client two"),
        row(4, "therapist", "Synthetic info and a question?", inp="information", question="closed"),
        row(5, "therapist", "Synthetic complex reflection", reflection="complex"),
        row(6, "therapist", "Synthetic advice", inp="advice"),
        row(7, "therapist", "Synthetic chat"),
    ]


def convert(cache, rows, **session_extra):
    """Convert transcript 5 of synthetic rows; return (status, report)."""
    raw = raw_dir(cache, "annomi")
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    (raw / "AnnoMI-full.csv").write_text(out.getvalue())
    provenance(raw, "annomi", {"AnnoMI-full.csv": ("https://example.org/AnnoMI-full.csv", "b" * 64)})
    spec = manifest("annomi", "annomi_csv", ["https://example.org/AnnoMI-full.csv"],
                    [session("transcript-5", ["therapist"], change_goal_source="header",
                             **session_extra)])
    return AnnomiConverter().convert(spec, cache)
