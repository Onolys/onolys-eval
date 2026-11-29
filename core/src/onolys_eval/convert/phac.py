"""Public Health Agency of Canada MI teaching scenarios: on-page HTML transcripts to transcript.v1.

Source: four scripted primary-care scenarios (alcohol, eating, physical inactivity, smoking) in
English, from the index page
https://www.canada.ca/en/public-health/services/chronic-diseases/videos-on-supporting-behaviour-change.html
Each scenario page has an MP4 (not downloaded) and a ``Transcript`` section made of ``<p>``
paragraphs. There are no human labels, so gold is empty (counts ``{}``, globals null).

Parsing (speakers are never guessed):
- ``DOCTOR:`` paragraphs become clinician turns, ``PATIENT:`` client turns (``mapping.yaml``
  roles); the printed label is kept as ``speaker``.
- Excluded, and reported (never turned into turns): ``Text on screen:`` teaching cues,
  ``( ... )`` stage directions, the on-camera narrator intro (``DR. SELBY:``, any other label)
  and the production credit.
- Any other unlabeled paragraph is a warning (it could be a missed continuation).
"""
import re
from collections import Counter

from .base import Converter

_PAGES = {"eating": "unhealthy-eating"}   # session id -> page name when they differ
_LABEL = re.compile(r"^([A-Z][A-Z.' -]{0,30}?)\s*:\s*(.*)$", re.DOTALL)
_CUE = r"text on screen"
_CREDIT = r"production of this video"


class PhacConverter(Converter):
    dataset_id = "phac-en"
    source_format = "phac_html"

    def read(self, raw):
        return {path.name: self.read_html(path) for path in raw.glob("*.html")}

    def source_name(self, source, session):
        return f"motivational-interviewing-{_PAGES.get(session.session_id, session.session_id)}.html"

    def counts(self, turns, session):
        return {}

    def build(self, source, session, files):
        transcript, gold = super().build(source, session, files)
        # Parse warnings are reported and fail the exit status, but gold stays warning-free.
        gold.parse.warnings.clear()
        return transcript, gold

    def turns(self, source, session):
        name = self.source_name(source, session)
        if name not in source:
            raise ValueError(f"Missing source file {name}; run fetch first")
        section = re.search(r"<h2[^>]*>\s*Transcript[^<]*</h2>(.*?)</div>", source[name], re.DOTALL)
        if section is None:
            raise ValueError("No transcript section found on the page")
        turns, excluded = [], []
        for paragraph in re.findall(r"<p[^>]*>(.*?)</p>", section.group(1), re.DOTALL):
            text = self.html_text(paragraph)
            if not text:
                continue
            lowered = text.lower()
            if re.match(_CUE, lowered):
                excluded.append(("on-screen cue", text))
            elif text.startswith("(") and text.endswith(")"):
                excluded.append(("stage direction", text))
            elif re.match(_CREDIT, lowered):
                excluded.append(("credit", text))
            elif match := _LABEL.match(text):
                label = " ".join(match[1].split()).upper()
                if label not in self.mapping.roles:
                    excluded.append((f"narrator ({label})", text))
                elif match[2].strip():
                    turns.append(self.make_turn(len(turns) + 1, label, match[2].strip()))
                else:
                    self.warn(f"empty-turn: {label}")
            else:
                self.warn(f"unlabeled-paragraph: {text[:60]}")
        if not turns:
            raise ValueError("No speaker-labeled turns found")
        if {t["role"] for t in turns} != {"clinician", "client"}:
            raise ValueError("Transcript lacks a clinician or a client speaker")
        by_category = Counter(category for category, _ in excluded)
        self.note(f"{session.session_id}: {len(turns)} turns; excluded {len(excluded)} "
                  f"non-dialogue paragraphs ({', '.join(f'{n} {c}' for c, n in sorted(by_category.items()))})")
        for category, text in excluded:
            if category.startswith("narrator"):
                self.note(f"{session.session_id}: excluded {category}: {text[:80]}...")
        return turns
