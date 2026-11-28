"""AnnoSUM-MI (human annotations only) to transcript.v1 and partial gold.v1.

Source: https://github.com/vsrana-ai/AnnoSUM-MI, folder ``Dataset`` (Kumar, Ntoutsi, Rajawat;
IJCNN 2025). 131 of the 133 AnnoMI transcripts, split into a train and a test file,
semicolon-separated; session ids match ``annomi`` (``transcript-<id>``). Only the human
files are read: the dialogue files and the expert session ratings. The LLM summaries and
their ratings are never fetched.

Mapping: ``main_therapist_behaviour == question`` on a therapist utterance gives question;
the Empathy rating (1-5) gives the empathy global; ``mi_quality`` gives the quality label.
Every other count and the other ratings are not labeled. The CSV text has repairable
encoding damage (UTF-8 punctuation read as Mac Roman) and blank utterances, which are skipped.
"""
from collections import defaultdict

from .base import Converter

SESSION_FILES = ("train_dataset_MI_sessions.csv", "test_dataset_MI_sessions.csv")
RATING_FILES = ("train_data_MI_annotated.csv", "test_data_MI_annotated.csv")
_MAIN = {"question", "reflection", "therapist_input", "other", ""}


def repair_text(text: str) -> str:
    """Undo UTF-8 text read as Mac Roman; leave text that does not round-trip untouched."""
    if text.isascii():
        return text
    try:
        return text.encode("mac_roman").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def empathy_of(rating) -> int | None:
    value = (rating.get("Empathy") or "").strip()
    if not value:
        return None
    if value not in {"1", "2", "3", "4", "5"}:
        raise ValueError(f"Empathy rating out of range: {value!r}")
    return int(value)


class AnnosumConverter(Converter):
    dataset_id = "annosum-mi"
    source_format = "annosum_csv"

    def read(self, raw):
        """Return ({tid: (session file, rows)}, {tid: rating row}) in transcript-id order."""
        sessions = {}
        for name in SESSION_FILES:
            grouped = defaultdict(list)
            for row in self.read_csv(raw / name, delimiter=";", encoding="utf-8-sig"):
                grouped[row["transcript_id"]].append(row)
            for tid, rows in grouped.items():
                if tid in sessions:
                    raise ValueError(f"Transcript {tid} is in both session files")
                if len({r["mi_quality"] for r in rows}) > 1:
                    raise ValueError(f"Transcript {tid} has several mi_quality values")
                sessions[tid] = (name, rows)
        ratings = {}
        for name in RATING_FILES:
            for row in self.read_csv(raw / name, delimiter=";", encoding="utf-8-sig"):
                tid = row["transcript_id"]
                if tid in ratings:
                    raise ValueError(f"Transcript {tid} is rated twice")
                if tid in sessions and row["mi_quality"] != sessions[tid][1][0]["mi_quality"]:
                    raise ValueError(
                        f"Transcript {tid}: mi_quality differs between session and rating files")
                ratings[tid] = row
        return dict(sorted(sessions.items(), key=lambda item: int(item[0]))), ratings

    @staticmethod
    def _tid(session):
        return session.session_id.removeprefix("transcript-")

    def source_name(self, source, session):
        return source[0][self._tid(session)][0]

    def quality(self, source, session):
        return source[0][self._tid(session)][1][0]["mi_quality"]

    def globals(self, source, session):
        rating = source[1].get(self._tid(session))
        empathy = empathy_of(rating) if rating else None
        return {"empathy": empathy} if empathy is not None else None

    def turns(self, source, session):
        rows = sorted(source[0][self._tid(session)][1], key=lambda r: int(r["utterance_id"]))
        turns = []
        for row in rows:
            main = row["main_therapist_behaviour"]
            if main not in _MAIN:
                raise ValueError(f"Unknown main_therapist_behaviour: {main!r}")
            question = row["interlocutor"] == "therapist" and main == "question"
            turn = self.make_turn(len(turns) + 1, row["interlocutor"],
                                  repair_text(row["utterance_text"]).strip(),
                                  codes=[self.mapping.labels["question"]] if question else [])
            if turn["text"]:
                turns.append(turn)
        return turns
