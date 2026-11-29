"""Synthetic raw input builders for the annosum converter tests (no dataset text)."""
import csv
import io

from helpers.converters import manifest, provenance, raw_dir, session

from onolys_eval.convert.annosum import AnnosumConverter

TRAIN = ["transcript_id", "mi_quality", "topic_new", "utterance_id", "interlocutor",
         "utterance_text", "main_therapist_behaviour", "client_talk_type", "", ""]
TEST = ["transcript_id", "mi_quality", "utterance_id", "interlocutor", "utterance_text",
        "main_therapist_behaviour", "client_talk_type"]
RATE_TRAIN = ["transcript_id", "mi_quality", "Evocation", "Collaboration", "Autonomy", "Direction",
              "Empathy", "Non-Judgmental Attitude", "Competence", "Ethical Behavior",
              "Reflectiveness"]
RATE_TEST = RATE_TRAIN[:8]


def row(utt, who, text, main="", tid="5", quality="high"):
    return {"transcript_id": tid, "mi_quality": quality, "topic_new": "topic x",
            "utterance_id": str(utt), "interlocutor": who, "utterance_text": text,
            "main_therapist_behaviour": main, "client_talk_type": "neutral" if who == "client" else ""}


def basic():
    return [
        row(1, "therapist", "Synthetic open question?", "question"),
        row(0, "client", ""),
        row(2, "client", "Synthetic client one"),
        row(3, "therapist", "Synthetic reflection", "reflection"),
        row(4, "therapist", "Synthetic question two?", "question"),
        row(5, "therapist", "Synthetic input", "therapist_input"),
        row(6, "therapist", "Synthetic chat", "other"),
    ]


def write_csv(path, header, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, header, delimiter=";", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text("﻿" + out.getvalue(), encoding="utf-8")


def write_raw(cache, rows=None, ratings=None):
    raw = raw_dir(cache, "annosum-mi")
    write_csv(raw / "train_dataset_MI_sessions.csv", TRAIN, rows or basic())
    other = [{**r, "transcript_id": "7", "mi_quality": "low"} for r in basic()[:3]]
    write_csv(raw / "test_dataset_MI_sessions.csv", TEST, other)
    rating = {"transcript_id": "5", "mi_quality": "high", "Evocation": "1", "Collaboration": "2",
              "Autonomy": "", "Direction": "4", "Empathy": "5", "Non-Judgmental Attitude": "3",
              "Competence": "3", "Ethical Behavior": "3", "Reflectiveness": "2"}
    write_csv(raw / "train_data_MI_annotated.csv", RATE_TRAIN, ratings or [rating])
    write_csv(raw / "test_data_MI_annotated.csv", RATE_TEST,
           [{**rating, "transcript_id": "7", "mi_quality": "low", "Empathy": "2"}])
    names = ["train_dataset_MI_sessions.csv", "test_dataset_MI_sessions.csv",
             "train_data_MI_annotated.csv", "test_data_MI_annotated.csv"]
    provenance(raw, "annosum-mi", {n: (f"https://example.org/{n}", "b" * 64) for n in names})
    return [f"https://example.org/{n}" for n in names]


def convert(cache, sessions=("transcript-5",), rows=None, ratings=None, **session_extra):
    urls = write_raw(cache, rows, ratings)
    spec = manifest("annosum-mi", "annosum_csv", urls,
                    [session(s, ["therapist"], **session_extra) for s in sessions])
    return AnnosumConverter().convert(spec, cache)
