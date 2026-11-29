"""PDF reading: column layout, code labels, notes, headers, global ratings."""

import pytest
from helpers.pdf_pages import page, words

from onolys_eval.convert import pdf


@pytest.mark.parametrize("label,expected", [
    ("GI", ["gi"]), ("Persuade", ["persuade"]),
    ("Persuade / with", ["persuade_permission"]),
    ("Emphasize / Persuade with", ["emphasize_autonomy", "persuade_permission"]),
    ("AF / Q", ["affirm", "question"]), ("Af", ["affirm"]),
    ("Q", ["question"]), ("SR", ["sr"]), ("CR", ["cr"]),
    ("Seek", ["seek_collab"]), ("Confront", ["confront"]),
    ("NC", []), ("NOT CODED", []), ("", []),
])
def test_labels(label, expected):
    assert pdf.parse_codes(label) == (expected, [])


def test_word_positions_headers_notes_continuations_and_globals():
    parsed = pdf.parse_pages([(page(), 792)], code_header="Code")
    assert parsed.rows[0].text == "Synthetic speech continues"
    assert parsed.rows[0].speaker == "I"
    assert parsed.rows[0].codes == ["emphasize_autonomy", "persuade_permission"]
    assert parsed.globals == {"cct": 4, "sst": 3, "partnership": 5, "empathy": 5}
    assert parsed.printed_counts == {"emphasize_autonomy": 1}


def test_wraps_codes_and_text_across_pages_and_headerless_settings():
    first = words([(80, [(70, "1"), (100, "I"), (125, "First"), (440, "Persuade")])])
    second = words([(80, [(125, "second"), (440, "with")]),
                    (100, [(70, "2"), (100, "C"), (125, "Reply")])])
    parsed = pdf.parse_pages([(first, 792), (second, 792)], code_header=None,
                                 layout={"number_x": 70, "speaker_x": 100,
                                         "text_x": 125, "code_x": 440})
    assert parsed.rows[0].text == "First second"
    assert parsed.rows[0].codes == ["persuade_permission"]
    assert parsed.rows[1].speaker == "C"


def test_multiword_header_and_per_pdf_margins():
    data = words([(20, [(40,'Utt.'),(65,'I'),(90,'Content'),(400,'Final'),(425,'Code')]),
                  (40, [(40,'1'),(65,'I'),(90,'Synthetic'),(400,'Q')])])
    doc = pdf.parse_pages([(data,792)],code_header='Final Code',
                              layout={'header_bottom':0.,'number_x':40.})
    assert doc.rows[0].text == 'Synthetic'
    assert doc.rows[0].codes == ['question']


def test_ordinary_content_notes_and_code_words_never_change_columns():
    source = page(label='Q')
    source += words([(140, [(125,'Content'),(170,'notes'),(200,'code')])])
    doc = pdf.parse_pages([(source,792)],code_header='Code')
    assert doc.rows[0].text.endswith('Content notes code')
    assert doc.rows[0].codes == ['question']


@pytest.mark.parametrize('label,expected',[
    ('NC\nA “no code”\nwould not be\nwrong if the\nrater views\nGI', []),
    ('CR\nAffirm codes\nwas considered\nbut not assigned', ['cr']),
    ('Q\nGI\n(High in CCT)', ['question','gi']),
    ('NC - support', []), ('CR*', ['cr']),
    ('Q\n*high empat\nhy', ['question']),
    ('SR\n+CCT', ['sr']), ('Empha\nsize', ['emphasize_autonomy']),
    ('Persuade\nwith', ['persuade_permission']),
    ('NC\n(1)', []),
])
def test_explicit_source_annotations_do_not_become_behavior_codes(label,expected):
    assert pdf.parse_codes(label) == (expected,[])


def test_unknown_code_after_recognized_code_still_warns():
    assert pdf.parse_codes('Q\nMystery') == (['question'],['MYSTERY'])


def test_inline_notes_preserve_later_codes_and_considered_codes_are_not_assignments():
    assert pdf.parse_codes('CR (4)\nQ (high in\nCCT)') == (['cr','question'],[])
    assert pdf.parse_codes('Q\nSeek code\nconsidered\nbut not assigned') == (['question'],[])
    assert pdf.parse_codes('Persuade\nreached\nbecause of tone\nCR\nconsidered') == (['persuade'],[])


def test_global_heading_footnote_does_not_enter_last_utterance():
    data=words([(100,[(70,'1'),(100,'C'),(125,'Synthetic')]),
                (140,[(70,'Global'),(110,'ratings'),(160,'(4)')]),
                (170,[(70,'CCT 4 SST 3 PAR 5 EMP 5')])])
    doc=pdf.parse_pages([(data,792)])
    assert doc.rows[0].text == 'Synthetic'
    assert doc.globals['cct'] == 4


def test_unrecognized_parenthetical_annotation_stays_a_warning():
    assert pdf.parse_codes('Q (Mystery)') == (['question'],['(MYSTERY)'])


def test_global_rating_singular_and_long_global_names():
    data=words([(100,[(70,'1'),(100,'C'),(125,'Synthetic')]),
                (140,[(70,'Global'),(110,'Rating:')]),
                (170,[(70,'CULTIVATING: 3')]), (190,[(70,'SOFTENING: 2')]),
                (210,[(70,'PARTNERSHIP: 5')]), (230,[(70,'EMPATHY: 4')])])
    doc=pdf.parse_pages([(data,792)])
    assert doc.rows[0].text == 'Synthetic'
    assert doc.globals == {'cct': 3, 'sst': 2, 'partnership': 5, 'empathy': 4}


def test_misprinted_number_alias_starts_a_row():
    data=words([(100,[(70,'1'),(100,'P'),(125,'First')]),
                (130,[(70,'Q'),(100,'C'),(125,'Second')]),
                (160,[(70,'3'),(100,'P'),(125,'Third')])])
    doc=pdf.parse_pages([(data,792)], layout={'number_aliases': {'Q': 2}})
    assert [(r.number, r.text) for r in doc.rows] == [(1,'First'),(2,'Second'),(3,'Third')]
    without=pdf.parse_pages([(data,792)])
    assert [r.number for r in without.rows] == [1, 3]
