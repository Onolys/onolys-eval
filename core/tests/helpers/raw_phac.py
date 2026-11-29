"""Synthetic raw input builders for the phac converter tests (no dataset text)."""

from helpers.converters import manifest, provenance, raw_dir, session, written

from onolys_eval.convert.phac import PhacConverter

EN = """<html><h1>x</h1><div><h2>Transcript - Synthetic</h2>
<p>(Music playing.)</p>
<p><strong>Text on screen:</strong><br>Synthetic title</p>
<p>DR. SYNTH: Synthetic narrator explains that this is a reflection.</p>
<p><strong>Text on screen:</strong><br>Reflect</p>
<p>DOCTOR: Synthetic question &amp; more?</p>
<p>PATIENT:&nbsp;Synthetic answer.</p>
<p>DOCTOR:<br>
Synthetic wrapped body.</p>
<p>Production of this video was made possible by synthetic funders.</p>
</div><div>after</div></html>"""


BASE = "https://www.canada.ca/en/public-health/services/chronic-diseases/videos-on-supporting-behaviour-change/"


def convert(cache, pages, sessions=None):
    """Convert synthetic pages (file name to HTML); sessions default to the matching ids."""
    raw = raw_dir(cache, "phac-en")
    for name, page in pages.items():
        (raw / name).write_text(page, encoding="utf-8")
    provenance(raw, "phac-en", {name: (BASE + name, "e" * 64) for name in pages})
    ids = sessions or [n.removeprefix("motivational-interviewing-").removesuffix(".html")
                       for n in pages]
    spec = manifest("phac-en", "phac_html", [BASE + n for n in pages],
                    [session(i, ["DOCTOR"]) for i in ids])
    return PhacConverter().convert(spec, cache)


def smoking(cache, page=EN):
    status, report = convert(cache, {"motivational-interviewing-smoking.html": page})
    return status, report, written(cache, "phac-en", "smoking")
