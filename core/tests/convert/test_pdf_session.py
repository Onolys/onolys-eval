"""Building a session from parsed PDFs: self-checks, overrides, source-number corrections."""

import pytest
from helpers.contract_data import manifest_data
from helpers.pdf_pages import page
from pydantic import ValidationError

from onolys_eval.convert import pdf
from onolys_eval.gold import Gold
from onolys_eval.manifest import DatasetManifest


def make_result(coded=None, uncoded=None, overrides=None):
    manifest = DatasetManifest.model_validate(manifest_data())
    coded = coded or pdf.parse_pages([(page(), 792)], code_header="Code")
    uncoded = uncoded or coded
    return pdf.build_session(manifest, manifest.sessions[0], coded, uncoded,
                                 {"sha256": "a"*64, "retrieved_at": "2026-11-23T00:00:00Z"},
                                 overrides)


def test_build_typed_gold_roles_summaries_and_span():
    transcript, gold, warnings = make_result()
    assert warnings == []
    assert transcript["turns"][0] == {"id": "t1", "speaker": "I", "role": "clinician",
                                       "text": "Synthetic speech continues"}
    assert gold.counts["persuade_permission"] == 1
    assert gold.summaries.total_mia == 1
    assert gold.parse.method == "auto"
    Gold.model_validate_json(gold.model_dump_json(by_alias=True))


@pytest.mark.parametrize("kind", ["unknown-code", "empty-row", "noncontiguous-numbers",
                                   "globals-missing", "globals-out-of-range",
                                   "printed-count-mismatch", "text-mismatch"])
def test_every_self_check(kind):
    coded = pdf.parse_pages([(page(), 792)], code_header="Code")
    uncoded = pdf.parse_pages([(page(), 792)], code_header="Code")
    if kind == "unknown-code":
        coded.rows[0].unknown_codes = ["Mystery"]
    elif kind == "empty-row":
        coded.rows[0].text = ""
    elif kind == "noncontiguous-numbers":
        coded.rows[0].number = 2
    elif kind == "globals-missing":
        del coded.globals["cct"]
    elif kind == "globals-out-of-range":
        coded.globals["cct"] = 7
    elif kind == "printed-count-mismatch":
        coded.printed_counts["gi"] = 4
    else:
        uncoded.rows[0].text = "Different source"
    _, gold, warnings = make_result(coded, uncoded)
    assert any(w.startswith(kind + ":") for w in warnings)
    if kind in {"globals-missing", "globals-out-of-range"}:
        assert gold is None  # never fabricate ratings even with --allow-warnings


def test_overrides_fix_codes_globals_counts_and_acknowledge_only_reviewed_text():
    coded = pdf.parse_pages([(page(label="Mystery"), 792)], code_header="Code")
    coded.globals["cct"] = 8
    uncoded = pdf.parse_pages([(page(text="Different source"), 792)], code_header="Code")
    override = {"utterance_codes": [{"turn_id": "t1", "codes": ["emphasize_autonomy"]}],
                "globals": {"cct": 4}, "reviewed_utterance_ids": ["t1"]}
    transcript, gold, warnings = make_result(coded, uncoded, override)
    assert warnings == []
    assert gold.parse.method == "auto+override"
    assert transcript["turns"][0]["text"] == "Synthetic speech continues"
    with pytest.raises(ValidationError):
        make_result(overrides={"text": "Forbidden"})
    with pytest.raises(ValueError, match="Unknown override"):
        make_result(overrides={"reviewed_utterance_ids": ["t99"]})


def test_reviewed_ids_never_suppress_other_warnings_and_override_rejects_notes():
    coded = pdf.parse_pages([(page(label="Unknown", number="3"), 792)], code_header="Code")
    _, _, warnings = make_result(coded, overrides={"reviewed_utterance_ids": ["t3"]})
    assert any(w.startswith("unknown-code:") for w in warnings)
    assert any(w.startswith("noncontiguous-numbers:") for w in warnings)
    with pytest.raises(ValidationError):
        make_result(overrides={"utterance_codes": [{"turn_id":"t1", "codes":[], "note":"text"}]})


def test_client_codes_excluded_and_zero_based_half_open_span():
    manifest = manifest_data()
    manifest['sessions'][0]['coded_span'] = {'start_turn':1, 'end_turn':2}
    manifest = DatasetManifest.model_validate(manifest)
    doc = pdf.ParsedDocument(
        rows=[pdf.ParsedRow(1,'I','First', codes=['gi']),
              pdf.ParsedRow(2,'I','Second', codes=['question']),
              pdf.ParsedRow(3,'C','Third', codes=['gi'])],
        globals=dict.fromkeys(('cct','sst','partnership','empathy'),3))
    transcript, gold, warnings = pdf.build_session(manifest, manifest.sessions[0],doc,doc,
        {'sha256':'a'*64,'retrieved_at':'2026-11-23T00:00:00Z'})
    assert not warnings
    assert gold.counts['gi'] == 0 and gold.counts['question'] == 1
    assert gold.coded_span.model_dump() == {'start_turn':1, 'end_turn':2}
    assert transcript['turns'][2]['role'] == 'client'


def test_uncoded_extra_row_warns_and_missing_text_not_acknowledged():
    coded = pdf.parse_pages([(page(),792)], code_header='Code')
    uncoded = pdf.parse_pages([(page(),792)], code_header='Code')
    uncoded.rows.append(pdf.ParsedRow(2,'C','Additional'))
    coded.rows[0].text = ''
    _, _, warnings = make_result(coded,uncoded,{'reviewed_utterance_ids':['t1']})
    assert 'empty-row: t1' in warnings
    assert 'text-mismatch: t2: missing from coded PDF' in warnings


def test_source_number_correction_is_explicit_indexed_and_checks_original():
    doc = pdf.ParsedDocument(rows=[pdf.ParsedRow(1,'I','First'),
        pdf.ParsedRow(1,'C','Second')], globals=dict.fromkeys(pdf.GLOBAL_IDS,3))
    other = pdf.ParsedDocument(rows=[pdf.ParsedRow(1,'I','First'),
        pdf.ParsedRow(2,'C','Second')])
    correction = {'source_numbers':[{'row_index':1,'source_number':1,'number':2}]}
    transcript, _gold, warnings = make_result(doc,other,correction)
    assert warnings == []
    assert [t['id'] for t in transcript['turns']] == ['t1','t2']
    assert doc.rows[1].number == 1  # source evidence stays unchanged
    correction['source_numbers'][0]['source_number'] = 9
    with pytest.raises(ValueError,match='source number'):
        make_result(doc,other,correction)


def test_uncoded_source_number_correction():
    doc=pdf.ParsedDocument(rows=[pdf.ParsedRow(1,'I','First'),pdf.ParsedRow(2,'C','Second')],globals=dict.fromkeys(pdf.GLOBAL_IDS,3))
    other=pdf.ParsedDocument(rows=[pdf.ParsedRow(1,'I','First'),pdf.ParsedRow(1,'C','Second')])
    _,_,warnings=make_result(doc,other,{'source_numbers':[{'document':'uncoded','row_index':1,'source_number':1,'number':2}]})
    assert warnings == []


def test_uncoded_text_override_replaces_annotated_coded_text():
    coded = pdf.parse_pages([(page(text="Synthetic speech (GI)"), 792)], code_header="Code")
    uncoded = pdf.parse_pages([(page(text="Synthetic speech"), 792)], code_header="Code")
    _, _, warnings = make_result(coded, uncoded)
    assert any(w.startswith("text-mismatch:") for w in warnings)
    transcript, gold, warnings = make_result(
        coded, uncoded, {"uncoded_text_turn_ids": ["t1"]})
    assert warnings == []
    assert transcript["turns"][0]["text"] == "Synthetic speech continues"
    with pytest.raises(ValueError, match="Unknown override"):
        make_result(coded, uncoded, {"uncoded_text_turn_ids": ["t9"]})
