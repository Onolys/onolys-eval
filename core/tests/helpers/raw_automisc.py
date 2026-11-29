"""Synthetic raw input builders for the automisc converter tests (no dataset text)."""
import csv
import io
import zipfile

from helpers.converters import manifest, provenance, raw_dir, session

from onolys_eval.convert.automisc import AutomiscConverter

COLUMNS = ["corp_conv_idx", "conv_id", "speaker", "corp_vol_idx", "conv_vol_idx", "vol_text",
          "corp_utt_idx", "conv_utt_idx", "utt_text", "t1_label_GT", "t2_label_GT"]


def rows(conv, labels):
    """labels: list of (speaker, code); utterances numbered in order."""
    out = []
    for i, (speaker, code) in enumerate(labels):
        out.append(dict(zip(COLUMNS, ["0", conv, speaker, str(i), str(i), f"Synthetic volley {i}",
                                     str(i), str(i), f"Synthetic utterance {i}", "x", code], strict=False)))
    return out


LABELS = [("counsellor", "OQ"), ("client", "N"), ("counsellor", "CQ"), ("client", "R+"),
          ("counsellor", "SR"), ("counsellor", "CR"), ("counsellor", "AF"), ("counsellor", "GI"),
          ("counsellor", "ADP"), ("counsellor", "ADW"), ("counsellor", "RCW"), ("counsellor", "EC"),
          ("counsellor", "CO"), ("counsellor", "FI"), ("counsellor", "ST"), ("counsellor", "SU"),
          ("counsellor", "RF"), ("counsellor", "WA"), ("counsellor", "DI"), ("counsellor", "FA")]


def write_archive(tmp_path, hlqc_rows, smoking_rows):
    path = tmp_path / "main.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, data in (("HLQC_balanced_manual.csv", hlqc_rows), ("MIV6.3A_manual.csv", smoking_rows)):
            out = io.StringIO()
            writer = csv.DictWriter(out, COLUMNS)
            writer.writeheader()
            writer.writerows(data)
            z.writestr(f"AutoMISC-main/data/manual/{name}", "﻿" + out.getvalue())
    return path


def convert(cache, hlqc_rows, smoking_rows):
    """Convert hlqc-high-001 and smoking-abc123 from synthetic archives."""
    raw = raw_dir(cache, "automisc-human")
    write_archive(raw, hlqc_rows, smoking_rows)
    provenance(raw, "automisc-human", {"main.zip": ("https://example.org/main.zip", "d" * 64)})
    spec = manifest("automisc-human", "automisc_zip", ["https://example.org/main.zip"],
                    [session("hlqc-high-001", ["counsellor"]),
                     session("smoking-abc123", ["counsellor"])])
    return AutomiscConverter().convert(spec, cache)
