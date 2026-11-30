"""Report and compare endpoints: list and evaluate the shipped reports, and the read-only
reasoning, session lines and turn popup drill-downs."""
import base64
import binascii
import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from onolys_engine import Engine
from onolys_eval.constants import (
    DEFAULT_EVALUATION,
    EVALUATIONS_WITHOUT_REASONS,
    LINE_TABLE_EVALUATION,
)
from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.metrics.line_drilldown import instance_snippet, session_lanes, turn_lane
from onolys_eval.metrics.line_table import line_table
from onolys_eval.metrics.lines import DATASET_NOTES, MULTI, NONE, LineSession, aligned
from onolys_eval.summary.gold_view import label_coverage
from onolys_eval.summary.source import SourceNotFound
from onolys_eval.summary.transcript_view import TranscriptChanged

from onolys_eval_backend.compare.data import CompareData
from onolys_eval_backend.compare.global_view import session_globals, verified_evidence
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection
from onolys_eval_backend.compare.request import fail, load_saved_view, load_view
from onolys_eval_backend.reports import evaluate

compare_router = APIRouter(prefix="/v1/compare")
CompareView = Annotated[CompareData, Depends(load_view)]
SavedView = Annotated[tuple[CompareLoader, CompareProjection, list[str]], Depends(load_saved_view)]


def _line_matches(v):
    return [{"session_id": sid, "matched_lines": None if s.transcript_changed else len(aligned(
        LineSession(sid, s.gold, s.turns, {}), frozenset(s.gold.counts)))}
        for sid, s in v.projection.sessions.items()]


def envelope(v):
    """The fields every report carries: run header, combos, coverage, exclusions, labels."""
    group = v.projection.group
    labels = label_coverage(group.get("dataset_id"))
    header = {"name": group.get("name"), "dataset_id": group.get("dataset_id"),
              "sessions": len(v.sessions), "repeats": group["repeats"],
              "progress": group.get("progress") or {
                  key: group.get(key) or 0
                  for key in ("done_units", "total_units")},
              "line_sessions": _line_matches(v), "pairing": v.common["pairing"],
              "label_coverage": None if labels is None else {
                  "counts": list(labels.counts), "globals": list(labels.globals),
                  "line_labels": labels.line_labels}, "coverage": v.common["coverage"]}
    return {**v.common, "header": header}


def _report_file(request, data):
    families = [request.app.state.reports[combo["engine"]]
                for combo in data.projection.group["combos"]]
    if len({family.id for family in families}) != 1:
        fail(422, "mixed_evaluation_families")
    return families[0]


def _codes():
    items = Engine.load(DEFAULT_EVALUATION).protocol().data["items"]
    return [{key: item[key] for key in ("id", "label", "definition")}
            for item in items if item["kind"] == "count"] + [
        {"id": NONE, "label": "None", "definition": "No count code assigned to this turn."},
        {"id": MULTI, "label": "Multiple",
         "definition": "More than one count code assigned to this turn."}]


@compare_router.get("/reports")
def list_reports(request: Request, data: CompareView):
    family = _report_file(request, data)
    return {"evaluation": family.id,
            "tabs": [{"id": tab.id, "title": tab.title} for tab in family.tabs],
            "codes": _codes()}


@compare_router.get("/reports/{tab_id}")
def get_report(request: Request, tab_id: str, data: CompareView):
    family = _report_file(request, data)
    tab = next((tab for tab in family.tabs if tab.id == tab_id), None)
    if tab is None:
        fail(404, "not_found")
    return {**evaluate(tab, data, data.keys),
            "meta": {**envelope(data), "cohorts": data.metrics.cohorts}}


def _snippet(run, instance):
    turn = next((t for t in run.turns if t.id == instance.turn_id), None)
    return {"session_id": run.cell["sid"], "combo_key": run.cell["combo_key"],
            "repeat": run.cell["repeat"], "turn_id": instance.turn_id,
            **instance_snippet(run.parsed, instance, turn)}


def _cursor_decode(cursor, scope):
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor))
        if data["scope"] == scope and type(data["offset"]) is int and data["offset"] >= 0:
            return data["offset"]
    except (ValueError, TypeError, KeyError, binascii.Error):
        pass
    fail(422, "invalid_cursor")


def _human_notes(v, code, session):
    rows = []
    for sid, saved in v.projection.sessions.items():
        if saved.transcript_changed or session is not None and sid != session:
            continue
        line_session = LineSession(sid, saved.gold, saved.turns, {})
        turns_of = dict(aligned(line_session, frozenset(saved.gold.counts)))
        for row in saved.gold.utterance_codes or ():
            if not row.note or row.turn_id not in turns_of:
                continue
            for metric in sorted(turns_of[row.turn_id]):
                if code is None or code == metric:
                    rows.append((metric, "human_notes", {
                        "session_id": sid, "turn_id": row.turn_id, "note": row.note}))
    return rows


@compare_router.get("/reasoning")
def reasoning(v: CompareView, code: str | None = None, combo: str | None = None,
              session: str | None = None, kind: str | None = None,
              cursor: str | None = Query(None, max_length=2048)):
    if combo is not None and combo not in v.keys or code and code not in (*COUNT_IDS, *GLOBAL_IDS) \
            or kind not in (None, "global"):
        fail(422, "invalid_filter")
    if session is not None and session not in v.projection.sessions:
        fail(404, "not_found")
    scope = [sorted(v.keys), code, combo, session, kind]
    offset = _cursor_decode(cursor, scope) if cursor else 0
    rows = []
    for run in v.projection.runs:
        if run.parsed.status != "ok" or combo and run.cell["combo_key"] != combo \
                or session is not None and run.cell["sid"] != session:
            continue
        if kind is None:
            for inst in run.parsed.instances:
                if code is None or code == inst.code:
                    rows.append((inst.code, "snippets", _snippet(run, inst)))
        quote_only = run.parsed.engine in EVALUATIONS_WITHOUT_REASONS
        turns = {t.id: t for t in run.turns}
        for metric, reason in run.parsed.global_reasons.items():
            if code is None or code == metric:
                evidence = verified_evidence(reason, turns)
                if quote_only and not evidence:
                    continue
                rows.append((metric, "snippets", {"session_id": run.cell["sid"],
                    "combo_key": run.cell["combo_key"], "repeat": run.cell["repeat"],
                    "rationale": "" if quote_only else reason.reason,
                    "withheld": not quote_only and reason.reason == "", "evidence": evidence}))
    # Gold notes share the same page budget and are omitted for AI-only/global requests.
    if combo is None and kind is None:
        rows.extend(_human_notes(v, code, session))
    grouped = {}
    for metric, section, snippet in rows[offset:offset + 50]:
        group = grouped.setdefault(metric, {"code": metric, "snippets": []})
        group.setdefault(section, []).append(snippet)
    next_cursor = base64.urlsafe_b64encode(json.dumps({"scope": scope, "offset": offset + 50})
                                         .encode()).decode() if len(rows) > offset + 50 else None
    return {**v.common, "groups": list(grouped.values()), "next_cursor": next_cursor}


def _engines(v):
    return {c["combo_key"]: c["engine"] for c in v.combos}


def _checked_turns(read_turns, projection, sid):
    try:
        return read_turns(projection, sid)
    except TranscriptChanged:
        fail(409, "transcript_changed")
    except SourceNotFound:
        fail(404, "not_found")


def _session(v, sid):
    turns = _checked_turns(v.loader.session_turns, v.projection, sid)
    s = next(s for s in v.sessions if s.session_id == sid)
    return s, turns


def _session_lines(v, sid):
    """Build one session's line payload from the shared compare view."""
    s, turns = _session(v, sid)
    missing = "human" if s.human.utterance_codes is None else None
    lanes, disagreement = ({}, {}) if missing else session_lanes(
        s.human, s.runs, _engines(v), v.keys, turns)
    if not missing:
        for key in v.keys:
            lanes[key]["repeat_indices"] = []
        # Match the parseable projection order used to build s.runs.
        for run in v.projection.runs:
            cell = run.cell
            if cell["sid"] == sid and run.parsed.status == "ok":
                lanes[cell["combo_key"]]["repeat_indices"].append(cell["repeat"])
    return {**v.common, "session_id": sid, "turns": [t.to_dict() for t in turns],
            "gold": s.human.to_dict(), "missing": missing, "lanes": lanes,
            "disagreement": disagreement,
            "globals": {"human": dict(s.human.globals), "combos": {
                key: [dict(r.globals) for r in s.runs.get(key, ())] for key in v.keys}},
            "dataset_notes": [DATASET_NOTES[v.projection.group["dataset_id"]]]
            if v.projection.group.get("dataset_id") in DATASET_NOTES else []}


@compare_router.get("/line-matches")
def line_matches(v: CompareView):
    return {"sessions": _line_matches(v)}


@compare_router.get("/line-table")
def get_line_table(request: Request, v: CompareView):
    if _report_file(request, v).id != LINE_TABLE_EVALUATION:
        fail(422, "unsupported_evaluation")
    return line_table(v)


def _all_sessions(projection, build):
    sessions = []
    for sid in projection.sessions:
        try:
            sessions.append(build(sid))
        except HTTPException as exc:
            if exc.status_code not in (404, 409):  # changed transcript or missing source
                raise
    return {"sessions": sessions}


@compare_router.get("/lines")
def lines(v: CompareView, session: str | None = None):
    if session not in (None, "all"):
        return _session_lines(v, session)
    return _all_sessions(v.projection, lambda sid: _session_lines(v, sid))


@compare_router.get("/globals")
def globals_view(view: SavedView, session: str | None = None,
                 global_ids: str | None = Query(None, alias="globals")):
    selected = global_ids.split(",") if global_ids else GLOBAL_IDS
    if any(key not in GLOBAL_IDS for key in selected):
        fail(422, "invalid_filter")
    loader, projection, run_ids = view

    def build(sid):
        turns = _checked_turns(loader.session_run_turns, projection, sid)
        return session_globals(projection, sid, run_ids, selected, turns)

    if session not in (None, "all"):
        return {"sessions": [build(session)]}
    return _all_sessions(projection, build)


@compare_router.get("/turn")
def turn_popup(v: CompareView, session: str, turn_id: str):
    s, turns = _session(v, session)
    turn = next((t for t in turns if t.id == turn_id), None)
    if turn is None:
        fail(404, "not_found")
    human = next((row for row in s.human.utterance_codes or () if row.turn_id == turn_id), None)
    engines = _engines(v)
    combos_out = {}
    for key in v.keys:
        loaded = [r for r in v.projection.runs if r.cell["sid"] == session
                  and r.cell["combo_key"] == key and r.parsed.status == "ok"]
        combos_out[key] = {
            **turn_lane(human, s.human.counts, [r.parsed for r in loaded], engines[key], turn_id),
            "rationales": [_snippet(r, i) for r in loaded for i in r.parsed.instances
                           if i.turn_id == turn_id]}
    return {**v.common, "session_id": session, "turn_id": turn_id, "text": turn.text,
            "human": {"codes": list(human.codes), "note": human.note} if human else None,
            "combos": combos_out if s.human.utterance_codes is not None else {},
            "missing": "human" if s.human.utterance_codes is None else None}
