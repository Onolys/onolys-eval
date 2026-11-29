"""MI-TAGS sample CSVs to transcript.v1 and gold.v1 (MITI 4.2 codes, 4 globals).

Source: https://github.com/Advanced-Reality-Lab/MI-TAGS sample files. ``sample_global_mitis.csv``:
one row per (video, annotator) with the four global scores and the whole session as ``Tagged
Text`` lines ``T: [Code] text`` (``Only Text`` is the same session untagged, a consistency check).
``sample_utterances.csv``: isolated utterances, a session only when a manifest title matches.
Tags map to counts through ``mapping.yaml``; ``labeled`` counts are always integers, the others
only when the session has such a tag. Missing or invalid ratings give no gold, never a guess.
"""
import re
from collections import Counter

from ..gold import COUNT_IDS
from .base import Converter

_GLOBAL_COLUMNS = {"CultivatingChangeTalk": "cct", "SofteningSustainTalk": "sst",
                   "Partnership": "partnership", "Empathy": "empathy"}   # in GLOBAL_IDS order
_LINE = re.compile(r"^([TC]): \[([^\]]*)\]\s?(.*)$")


def _norm(text: str) -> str:
    return " ".join(text.split())


def _score(text: str) -> int | None:
    try:
        return int(text)
    except ValueError:
        return None


class MitagsConverter(Converter):
    dataset_id = "mi-tags-sample"
    source_format = "mitags_csv"

    def read(self, raw):
        """Return {kind: (file name, rows)} for the global-score and utterance files."""
        source = {"globals": (None, []), "utterances": (None, [])}
        for path in sorted(raw.glob("*.csv")):
            rows = self.read_csv(path)
            for kind, column in (("globals", "Tagged Text"), ("utterances", "Turn")):
                if rows and column in rows[0]:
                    source[kind] = (path.name, rows)
        self.used = set()
        return source

    def _rows(self, source, session):
        """(kind, rows) of the session: the global row of its title, else its utterance rows."""
        for kind in ("globals", "utterances"):
            rows = [r for r in source[kind][1] if r["Video Title"] == session.title]
            if rows:
                if len({r["Annotator"] for r in rows}) > 1 or len(rows) > 1 and kind == "globals":
                    raise ValueError(f"Multiple annotators for {session.title}; "
                                     "choose one explicitly")
                return kind, rows
        raise ValueError(f"Video title not found: {session.title}")

    def source_name(self, source, session):
        return source[self._rows(source, session)[0]][0]

    def label_source(self, source, session):
        return f"MI-TAGS sample, annotator {self._rows(source, session)[1][0]['Annotator']}"

    def turns(self, source, session):
        kind, rows = self._rows(source, session)
        if kind == "globals":
            tagged = self._tagged_turns(rows[0]["Tagged Text"])
            plain = [_norm(line) for line in rows[0]["Only Text"].splitlines() if line.strip()]
            if plain != [_norm(f"{speaker}: {text}") for speaker, text, _ in tagged]:
                self.warn("text-mismatch: Only Text differs from Tagged Text")
        else:
            numbers = [int(row["Turn"]) for row in rows]
            if len(set(numbers)) != len(numbers):
                raise ValueError("Duplicate Turn numbers for one video")
            self.used.update(id(r) for r in rows)
            tagged = [(r["Speaker"].strip(), r["Text"].strip(), r["Code"].strip())
                      for r in sorted(rows, key=lambda r: int(r["Turn"]))]
        turns = []
        for number, (speaker, text, tag) in enumerate(tagged, 1):
            turn = self.make_turn(number, speaker, text)
            turns.append({**turn, "codes": self._codes(turn, tag)})
        return turns

    def counts(self, turns, session):
        counter = Counter(c for t in turns for c in t["codes"])
        labeled = set(self.mapping.labeled) | set(counter)
        return {key: counter[key] if key in labeled else None for key in COUNT_IDS}

    def globals(self, source, session):
        kind, rows = self._rows(source, session)
        if kind != "globals":
            return None
        return {key: _score(rows[0][column]) for column, key in _GLOBAL_COLUMNS.items()}

    def finish(self, source):
        left = [r for r in source["utterances"][1] if id(r) not in self.used]
        if not left:
            return []
        videos = len({r["Video Title"] for r in left})
        return [f"{len(left)} utterance rows from {videos} videos not converted "
                "(isolated sample utterances, not sessions)"]

    def _tagged_turns(self, tagged: str):
        """Split ``T: [Code] text`` lines into (speaker, text, tag); wrapped lines join on."""
        turns = []
        for line in filter(str.strip, tagged.splitlines()):
            if match := _LINE.match(line):
                turns.append((match[1], match[3].strip(), match[2].strip()))
            elif turns:
                turns[-1] = (turns[-1][0], turns[-1][1] + " " + line.strip(), turns[-1][2])
                self.warn(f"unparsed-line: appended to t{len(turns)}")
            else:
                raise ValueError("Tagged text does not start with a tagged turn")
        return turns

    def _codes(self, turn, tag) -> list[str]:
        key = " ".join(tag.lower().split())
        if key in self.mapping.labels:
            if turn["role"] == "clinician":
                return [self.mapping.labels[key]]
            self.warn(f"role-mismatch: {turn['id']}: clinician code on client turn")
        elif key not in self.mapping.ignored_labels:
            self.warn(f"unknown-code: {turn['id']}: {tag}")
        return []
