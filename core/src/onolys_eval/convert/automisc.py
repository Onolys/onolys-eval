"""AutoMISC human-coded subsets to transcript.v1 and partial gold.v1.

Source: https://github.com/cimhasgithub/AutoMISC (``main.zip``). Only the two HUMAN-coded
files are read; the repo's automated (LLM) codes are never used:

* ``data/manual/HLQC_balanced_manual.csv``: 10 HLQC conversations (5 high, 5 low quality),
  manual MISC 2.5 ground truth.
* ``data/manual/MIV6.3A_manual.csv``: 10 conversations of a smoking cessation chatbot study
  (the counsellor is an LLM chatbot, the client a human smoker); the ``*_auto`` columns are ignored.

Each conversation is coded in full, so counts cover the whole session. ``t2_label_GT`` is the
human MISC 2.5 code; counsellor codes map to counts through ``mapping.yaml`` (``labels``;
``ignored_labels`` are counsellor codes with no MITI count). Client codes are ignored. A client
code on a counsellor row, the reverse, and any unknown code are parse warnings.
"""
from collections import defaultdict

from .base import Converter

_MEMBERS = {"hlqc": "AutoMISC-main/data/manual/HLQC_balanced_manual.csv",
            "smoking": "AutoMISC-main/data/manual/MIV6.3A_manual.csv"}
CLIENT_CODES = {"N", "N+", "N-", "R+", "R-", "AB+", "AB-", "AC+", "AC-", "O+", "O-", "D+", "D-",
                "C+", "C-", "TS+", "TS-"}


class AutomiscConverter(Converter):
    dataset_id = "automisc-human"
    source_format = "automisc_zip"

    def read(self, raw):
        """Return {session_id: {"rows", "quality"}} for the human subsets."""
        members = self.read_zip(raw / "main.zip")
        sessions = {}
        for origin, member in _MEMBERS.items():
            grouped = defaultdict(list)
            for row in self.parse_csv(members[member].decode("utf-8-sig")):
                grouped[row["conv_id"]].append(row)
            for conv_id, rows in grouped.items():
                quality = None
                if origin == "hlqc":
                    quality = conv_id.split("_")[0]
                    if quality not in ("high", "low"):
                        raise ValueError(f"Unexpected HLQC id: {conv_id}")
                sessions[f"{origin}-{conv_id.replace('_', '-')}"] = {"rows": rows, "quality": quality}
        return sessions

    def quality(self, source, session):
        return source[session.session_id]["quality"]

    def turns(self, source, session):
        ordered = sorted(source[session.session_id]["rows"], key=lambda r: int(r["conv_utt_idx"]))
        numbers = [int(r["conv_utt_idx"]) for r in ordered]
        if numbers != list(range(numbers[0], numbers[0] + len(numbers))):
            raise ValueError("Utterance indexes are not contiguous")
        turns = []
        for number, row in enumerate(ordered, 1):
            turn = self.make_turn(number, row["speaker"], row["utt_text"].strip())
            turn["codes"] = self._codes(turn, row["t2_label_GT"].strip())
            turns.append(turn)
        return turns

    def _codes(self, turn, code) -> list[str]:
        """The turn's gold codes; codes on the wrong side or unknown ones warn."""
        counsellor = set(self.mapping.labels) | set(self.mapping.ignored_labels)
        if turn["role"] == "clinician":
            if code in self.mapping.labels:
                return [self.mapping.labels[code]]
            if code in CLIENT_CODES:
                self.warn(f"role-mismatch: {turn['id']}: client code on counsellor turn")
            elif code not in counsellor:
                self.warn(f"unknown-code: {turn['id']}: {code}")
        elif code in counsellor:
            self.warn(f"role-mismatch: {turn['id']}: counsellor code on client turn")
        elif code not in CLIENT_CODES:
            self.warn(f"unknown-code: {turn['id']}: {code}")
        return []
