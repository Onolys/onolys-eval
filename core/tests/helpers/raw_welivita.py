"""Synthetic raw input builders for the welivita converter tests (no dataset text)."""
import csv
import io

from helpers.converters import manifest, provenance, raw_dir, session

from onolys_eval.convert.welivita import WelivitaConverter
from onolys_eval.manifest import DatasetManifest

URL = "https://example.org/MI%20Dataset.csv"
COLUMNS = ["dialog_id", "turn_count", "turn", "author", "text", "ann1", "ann2",
          "stage I agreed label", "judge 1 annotation", "stage II agreed label",
          "judge 2 annotation", "final agreed label"]
CC = "counsel_chat |\xa07"
RED = "RED |\xa0123 - SomeSub"


def sentence(dialog, turn, author, text, label="N/A"):
    return dict(zip(COLUMNS, [dialog, "2", str(turn), author, text, "x", "y", "x", "-", "x", "-", label], strict=False))


def dialogue(dialog=CC):
    return [
        sentence(dialog, 1, "speaker", "Synthetic seeker text.\n  More text."),
        sentence(dialog, 2, "listener", "Synthetic one.", "Open Question"),
        sentence(dialog, 2, "listener", "Synthetic two.", "Closed Question"),
        sentence(dialog, 2, "listener", "Synthetic three.", "Advise without Permission"),
        sentence(dialog, 2, "listener", "Synthetic four.", "Advise with Permission"),
        sentence(dialog, 2, "listener", "Synthetic five.", "Support"),
        sentence(dialog, 2, "listener", "Synthetic six.", "-"),
        sentence(dialog, 3, "speaker", "Synthetic reply."),
        sentence(dialog, 4, "listener", "Synthetic seven.", "Complex Reflection"),
        sentence(dialog, 4, "listener", "Synthetic eight.", "Complex Reflection"),
        sentence(dialog, 4, "listener", "Synthetic nine.", "Give Information"),
        sentence(dialog, 4, "listener", "Synthetic ten.", "Warn"),
        sentence(dialog, 4, "listener", "Synthetic eleven.", "Direct"),
    ]


def csv_text(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def generated_manifest(**changes):
    data = {"dataset_id": "welivita-mi", "title": "t", "license_note": "l", "source_page": "https://example.org",
            "miti_version": None, "source_media": ["transcript"], "source_format": "welivita_csv",
            "source_files": ["https://example.org/MI%20Dataset.csv"], "sessions": []}
    return DatasetManifest.model_validate({**data, "sessions_from_source": True, **changes})


def convert(cache, rows, sessions=None):
    """Convert synthetic dialogue rows; sessions are derived from the source when not listed."""
    raw = raw_dir(cache, "welivita-mi")
    (raw / "MI Dataset.csv").write_text(csv_text(rows), encoding="utf-8")
    provenance(raw, "welivita-mi", {"MI Dataset.csv": (URL, "e" * 64)})
    if sessions is None:
        spec = generated_manifest()
    else:
        spec = manifest("welivita-mi", "welivita_csv", [URL],
                        [session(s, ["helper"]) for s in sessions], source_media=["transcript"])
    return WelivitaConverter().convert(spec, cache)
