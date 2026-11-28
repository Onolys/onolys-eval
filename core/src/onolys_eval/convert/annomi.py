"""AnnoMI (full CSV) to transcript.v1 and partial gold.v1.

Source: https://github.com/uccollab/AnnoMI (``AnnoMI-full.csv``; Wu et al., ICASSP 2022).
133 transcripts of public MI demonstration videos, one row per (utterance, annotator).
126 transcripts have one annotator; 7 were annotated by all ten. A code is counted only
when a strict majority of the annotators of that utterance gave it.

Therapist utterances map through ``datasets/annomi/mapping.yaml``: a question, a simple or
complex reflection and an information input give question, sr, cr and gi. The other counts
are not labeled. ``mi_quality`` gives the transcript's high/low quality label.
"""
from collections import Counter, defaultdict

from .base import Converter

_SUBTYPES = {
    "reflection_subtype": {"simple", "complex", "n/a"},
    "question_subtype": {"open", "closed", "n/a"},
    "therapist_input_subtype": {"information", "advice", "negotiation", "options", "n/a"},
}


class AnnomiConverter(Converter):
    dataset_id = "annomi"
    source_format = "annomi_csv"

    def read(self, raw):
        grouped = defaultdict(list)
        for row in self.read_csv(raw / "AnnoMI-full.csv"):
            grouped[row["transcript_id"]].append(row)
        return dict(grouped)

    def quality(self, source, session):
        return source[session.session_id.removeprefix("transcript-")][0]["mi_quality"]

    def turns(self, source, session):
        by_utterance = defaultdict(list)
        for row in source[session.session_id.removeprefix("transcript-")]:
            by_utterance[int(row["utterance_id"])].append(row)
        turns = []
        for number, utterance_id in enumerate(sorted(by_utterance), 1):
            group = by_utterance[utterance_id]
            if len({r["utterance_text"] for r in group}) > 1 or \
                    len({r["interlocutor"] for r in group}) > 1:
                raise ValueError(f"Utterance {utterance_id} differs between annotators")
            if len({r["annotator_id"] for r in group}) != len(group):
                raise ValueError(f"Utterance {utterance_id} has duplicate annotator rows")
            votes = Counter(code for row in group for code in self._codes(row))
            codes = [c for c in self.mapping.labeled if votes[c] * 2 > len(group)]
            turns.append(self.make_turn(number, group[0]["interlocutor"],
                                        group[0]["utterance_text"].strip(), codes=codes))
        return turns

    def _codes(self, row) -> set[str]:
        """Gold codes for one annotator's row (therapist utterances only)."""
        codes = set()
        if row["interlocutor"] != "therapist":
            return codes
        for column, allowed in _SUBTYPES.items():
            if row[column] not in allowed:
                raise ValueError(f"Unknown {column}: {row[column]!r}")
        labels = self.mapping.labels
        if row["question_exists"] == "True":
            codes.add(labels["question"])
        if row["reflection_exists"] == "True" and row["reflection_subtype"] in labels:
            codes.add(labels[row["reflection_subtype"]])
        if row["therapist_input_exists"] == "True" and row["therapist_input_subtype"] in labels:
            codes.add(labels[row["therapist_input_subtype"]])
        return codes
