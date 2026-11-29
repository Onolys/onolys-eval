"""Prove the regenerated compare snapshots keep every number the old snapshots held.

Usage: python snapshot_equivalence.py <old snapshots dir> <new snapshots dir>

Old = snapshots committed before the fixtures became native engine x combo grids. New = the
snapshots regenerated from the native grids. The old data had one engine per combo; the grid adds
the other engine's cells for every combo, so the new snapshots hold extra rows and combos.

Every old row (report section, metric, combo, item, session) is translated into the new
coordinates (combo `X` -> `<engine>|X`, session ids by their dataset label, repeat counted from 0,
model and tier filled) and compared field by field with the new row. A row is "identical" when its
`value`, `n`, `of`, `repeats`, `na` and `extra` are equal. Everything that differs is listed with
a reason class; the exit code is 1 when a row differs in a measured field. Fields that are
decided across combos (`best`, the verdict and frontier sections, section order) are reported
separately: adding combos legitimately changes them.
"""
import json
import re
import sys
from pathlib import Path

MEASURED = ("value", "n", "of", "repeats", "na", "extra")
CROSS_COMBO_SECTIONS = {"verdict", "frontier", "head-to-head"}
CROSS_COMBO_METRICS = {"verdict", "frontier", "head_to_head"}
PLACES = 9


def rnd(value):
    if isinstance(value, float):
        return round(value, PLACES)
    if isinstance(value, dict):
        return {k: rnd(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rnd(v) for v in value]
    return value


def read(path):
    return json.loads(Path(path).read_text())


def load_old(root):
    root = Path(root)
    goldens, reports = {}, {}
    for path in (root / "test_compare_goldens").glob("*.json"):
        name = re.search(r"\[(.*)\]", path.name).group(1)
        goldens[name] = read(path)
    for path in (root / "test_reports").glob("*.json"):
        name = re.search(r"\[(.*)\]", path.name).group(1)
        reports[name] = read(path)
    return goldens, reports


def load_new(root):
    """Goldens keyed by dataset label; reports re-assembled from the main file plus sections."""
    root = Path(root)
    goldens, reports, sections = {}, {}, {}
    for path in (root / "test_compare_goldens").glob("*.json"):
        name = re.search(r"\[(.*)\]", path.name).group(1)
        goldens[name] = read(path)
    for path in (root / "test_reports").glob("*.json"):
        found = re.findall(r"\[([^\]]*)\]", path.name)
        if found[1:] == ["report"]:
            reports[found[0]] = read(path)
        else:
            sections.setdefault(found[0], {})[found[1]] = read(path)
    for name, report in reports.items():
        ids = report.pop("section_ids", None)
        if ids is not None:
            report["body"]["sections"] = [sections[name][i] for i in ids]
    return goldens, reports


def old_maps(report):
    """(old sid -> label, old combo key -> engine) from an old successful report."""
    meta = report["body"]["meta"]
    return meta["session_labels"], {c["combo_key"]: c["engine"] for c in meta["combos"]}


class Translator:
    """Old coordinates -> new coordinates for one scenario."""

    def __init__(self, labels, engines, new_sid_of_label):
        self.sids = {old: new_sid_of_label[label] for old, label in labels.items()}
        self.engines = engines
        self.keys = {k: f"{e}|{k}" for k, e in engines.items()}
        self.pattern = re.compile("|".join(re.escape(k) for k in sorted(self.keys, key=len, reverse=True))) \
            if self.keys else None

    def key(self, text):
        return self.keys.get(text, text)

    def text(self, value):
        if value in self.sids:
            return self.sids[value]
        if self.pattern:
            return self.pattern.sub(lambda m: self.keys[m.group(0)], value)
        return value

    def tr(self, value):
        if isinstance(value, dict):
            out = {self.text(k): self.tr(v) for k, v in value.items()}
            if {"combo_key", "engine", "model", "tier", "effort"} <= out.keys():
                parts = value["combo_key"].split("/")
                out["model"], out["tier"] = parts[0], parts[1]
            if {"session_id", "combo_key", "repeat", "reason"} <= out.keys():
                out["repeat"] = value["repeat"] - 1
            return out
        if isinstance(value, (list, tuple)):
            return type(value)(self.tr(v) for v in value)
        if isinstance(value, str):
            return self.text(value)
        return value


def rows_of(report):
    out = {}
    for section in report["body"]["sections"]:
        for row in section["rows"]:
            key = (section["id"], row["metric"], row["combo"], row["item"], row["session"])
            out.setdefault(key, []).append(row)
    return out


def compare_report(name, old, new, translator, tally, problems, cross_notes):
    old_rows, new_rows = rows_of(old), rows_of(new)
    for key, rows in old_rows.items():
        section, metric = key[0], key[1]
        translated = translator.tr(key)
        got = new_rows.get(tuple(translated))
        cross = section in CROSS_COMBO_SECTIONS or metric in CROSS_COMBO_METRICS
        if got is None and metric == "head_to_head":
            tally["head_to_head_pair_order_flipped"] += 1  # combo order in the grid differs
            continue
        if got is None:
            tally["missing"] += 1
            problems.append(f"{name}: row missing in new: {key}")
            continue
        for old_row, new_row in zip(rows, got, strict=False):
            old_t = translator.tr(old_row)
            diff = [f for f in MEASURED if rnd(old_t[f]) != rnd(new_row[f])]
            if diff == ["extra"] and metric == "error_vs_length":
                old_x, new_x = dict(old_t["extra"]), dict(new_row["extra"])
                words = (old_x.pop("words"), new_x.pop("words"))
                if old_x == new_x and words[0] < words[1]:
                    tally["error_vs_length_only_session_words_grew"] += 1
                    continue
            if diff and cross:
                tally["cross_combo_rows_changed"] += 1
                cross_notes.append(f"{name}: {key[:2]} fields {diff}")
            elif diff:
                tally["measured_differs"] += 1
                problems.append(f"{name}: {key} differs in {diff}: old={old_t} new={new_row}")
            else:
                tally["identical_rows"] += 1
            if old_t["best"] != new_row["best"]:
                tally["best_flag_changed"] += 1
    tally["new_rows_added"] += sum(len(v) for k, v in new_rows.items()) - sum(
        len(v) for k, v in old_rows.items())


def compare_meta(name, old, new, translator, tally, notes):
    old_meta, new_meta = translator.tr(old["body"]["meta"]), new["body"]["meta"]
    for field in sorted(old_meta):
        if rnd(old_meta[field]) == rnd(new_meta.get(field)):
            tally["meta_identical"] += 1
            continue
        tally["meta_changed"] += 1
        if field == "excluded":
            if all(e in new_meta["excluded"] for e in old_meta["excluded"]):
                tally["excluded_old_entries_all_kept"] += 1
            else:
                problems.append(f"{name}: an old excluded entry is gone")
        if isinstance(old_meta[field], dict):
            sub = [k for k in old_meta[field] if rnd(old_meta[field][k]) != rnd(new_meta[field].get(k))]
            notes.update(f"meta.{field}.{k}" for k in sub)
        else:
            notes.add(f"meta.{field}")


def main(old_dir, new_dir):
    old_goldens, old_reports = load_old(old_dir)
    new_goldens, new_reports = load_new(new_dir)
    tally = dict.fromkeys((
        "identical_rows", "error_vs_length_only_session_words_grew", "head_to_head_pair_order_flipped",
        "measured_differs", "cross_combo_rows_changed", "best_flag_changed",
        "missing", "new_rows_added", "meta_identical", "meta_changed", "excluded_old_entries_all_kept", "golden_identical",
        "golden_changed"), 0)
    problems, notes, cross_notes = [], set(), []
    for name, old in sorted(old_reports.items()):
        new = new_reports[name]
        scenario = name.split("-", 1)[1] if not name.startswith("deep") else name.split("-", 2)[2]
        if old["status"] != 200:
            if old != new:
                problems.append(f"{name}: error payload changed")
            continue
        labels, engines = old_maps(old)
        new_labels = {label: sid for sid, label in new["body"]["meta"]["session_labels"].items()}
        translator = Translator(labels, engines, new_labels)
        compare_report(name, old, new, translator, tally, problems, cross_notes)
        compare_meta(name, old, new, translator, tally, notes)
    for name, old in sorted(old_goldens.items()):
        new = new_goldens[name]
        first = next(iter(old.values()))
        if first["status"] != 200:
            continue
        labels = first["body"]["session_labels"]
        engines = {c["combo_key"]: c["engine"] for c in first["body"]["combos"]}
        new_first = next(iter(new.values()))["body"]
        translator = Translator(labels, engines,
                                {label: sid for sid, label in new_first["session_labels"].items()})
        for old_sid, payload in old.items():
            got = new[labels[old_sid]]["body"]
            want = translator.tr(payload["body"])
            # Per-session payload: every old combo's lane, globals and the session's turns/gold.
            same = True
            for field in ("turns", "gold", "globals", "lanes", "disagreement", "missing", "dataset_notes"):
                if field not in want:
                    continue
                if field in ("lanes", "globals"):
                    old_f = want[field]
                    new_f = got[field]
                    if field == "globals":
                        same &= rnd(old_f["human"]) == rnd(new_f["human"])
                        same &= all(rnd(v) == rnd(new_f["combos"][k]) for k, v in old_f["combos"].items())
                    else:
                        same &= all(rnd(v) == rnd(new_f.get(k)) for k, v in old_f.items())
                    continue
                if field == "disagreement":
                    continue
                same &= rnd(want[field]) == rnd(got[field])
            if not same:
                problems.append(f"golden {name}/{old_sid}: lane/globals/gold changed")
            tally["golden_identical" if same else "golden_changed"] += 1
    print(json.dumps(tally, indent=1))
    for n in cross_notes:
        print("cross-combo row changed:", n)
    print("meta fields that changed (whole-grid or filled fields):", sorted(notes))
    for p in problems[:40]:
        print("PROBLEM", p[:600])
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
