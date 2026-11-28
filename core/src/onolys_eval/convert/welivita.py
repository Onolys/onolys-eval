"""Welivita & Pu MI dataset to transcript.v1 and partial gold.v1.

Source: https://github.com/anuradha1992/Motivational-Interviewing-Dataset, file
``MI Dataset.csv`` (COLING 2022; CC BY-NC-SA 3.0). 2,000 short forum dialogues (1,000
CounselChat threads answered by professional counsellors, 1,000 Reddit "RED" peer-support
threads), one CSV row per SENTENCE.

Labels are HUMAN: ``final agreed label`` is the resolved label of each listener sentence;
``-`` means it stayed unresolved and is not counted. Seeker (``speaker``) is the client,
listener the clinician. A transcript turn is one dialogue turn (its sentences joined by a
space); the gold codes of a turn list the mapped code of each labeled sentence in order.
Counts are per sentence. ``mapping.yaml`` holds the label map; ``ignored_labels`` are
labels with no MITI count. The session list is derived from the source file.
"""
import re
from collections import Counter

from .base import Converter

UNRESOLVED = "-"
_SIDES = {"speaker": "seeker", "listener": "helper"}


def session_id_for(dialog_id: str) -> str:
    """``counsel_chat |<nbsp>1`` -> ``counsel-chat-1``; ``RED |<nbsp>115 - Sub`` -> ``red-115-sub``."""
    return re.sub(r"[^a-z0-9]+", "-", dialog_id.replace("\xa0", " ").lower()).strip("-")


class WelivitaConverter(Converter):
    dataset_id = "welivita-mi"
    source_format = "welivita_csv"

    def read(self, raw):
        """Return {session_id: (dialog_id, rows)} in file order; ids must be unique."""
        grouped = {}
        for row in self.read_csv(raw / "MI Dataset.csv", encoding="utf-8-sig"):
            grouped.setdefault(row["dialog_id"], []).append(row)
        out = {}
        for dialog_id, rows in grouped.items():
            key = session_id_for(dialog_id)
            if key in out:
                raise ValueError(f"Duplicate session id: {key}")
            out[key] = (dialog_id, rows)
        return out

    def session_specs(self, source):
        specs = []
        for key, (dialog_id, rows) in source.items():
            turns = self._dialogue(rows)
            stats = Counter(self._sentence(label)[1] for turn in turns for label in turn["labels"]
                            if turn["role"] == "clinician")
            counsel = dialog_id.startswith("counsel_chat")
            post_id = dialog_id.replace("\xa0", " ").split("|", 1)[1].strip()
            specs.append({
                "session_id": key,
                "title": f"CounselChat thread {post_id}" if counsel else f"Reddit RED thread {post_id}",
                "clinician_labels": ["helper"], "code_header": None,
                "change_goal": "Not stated (forum post seeking support or advice)",
                "change_goal_source": "curated", "coded_span": None,
                "notes": (f"{'CounselChat (professional counsellor answers)' if counsel else 'Reddit peer support'}; "
                          f"{len(turns)} turns; helper sentences: {stats['mapped']} mapped, "
                          f"{stats['unmapped']} labelled but not mapped, "
                          f"{stats['unresolved']} unresolved (not counted)")})
        return specs

    def turns(self, source, session):
        turns = []
        for number, turn in enumerate(self._dialogue(source[session.session_id][1]), 1):
            codes = []
            if turn["role"] == "clinician":
                for label in turn["labels"]:
                    code, outcome = self._sentence(label)
                    if outcome == "unknown":
                        self.warn(f"unknown-label: t{number}: {label!r}")
                    elif code:
                        codes.append(code)
            turns.append(self.make_turn(number, turn["speaker"], turn["text"], codes=codes))
        return turns

    def _sentence(self, label) -> tuple[str | None, str]:
        """(code, outcome) of one listener sentence label: mapped, unmapped, unresolved or unknown."""
        if label in self.mapping.labels:
            return self.mapping.labels[label], "mapped"
        if label in self.mapping.ignored_labels:
            return None, "unmapped"
        return None, "unresolved" if label == UNRESOLVED else "unknown"

    def _dialogue(self, rows):
        """One dialogue's sentence rows -> ordered turns: speaker, role, text, label per sentence."""
        turns = []
        for row in rows:
            author = row["author"]
            if author not in _SIDES:
                raise ValueError(f"Unknown author: {author!r}")
            key = (row["turn"], author)
            if not turns or turns[-1]["key"] != key:
                if any(t["key"] == key for t in turns):
                    raise ValueError(f"Turn {row['turn']} is not contiguous")
                turns.append({"key": key, "speaker": _SIDES[author],
                              "role": self.mapping.roles[_SIDES[author]],
                              "sentences": [], "labels": []})
            sentence = " ".join(row["text"].split())
            if sentence:
                turns[-1]["sentences"].append(sentence)
                turns[-1]["labels"].append(row["final agreed label"].strip()
                                           if author == "listener" else None)
        if any(not t["sentences"] for t in turns):
            raise ValueError("Turn without text")
        return [{**t, "text": " ".join(t["sentences"])} for t in turns]
