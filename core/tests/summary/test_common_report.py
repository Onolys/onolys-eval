"""Every evaluation uses the same scored report contract."""
import copy

import pytest

from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.summary.run_report import parse_report


@pytest.fixture
def report():
    return {'report': {
        'behaviours': [
            {'item_id': key, 'onolys_count': {'mean': 1}, 'instances': [
                {'turn_id': 't1', 'quote': 'Synthetic.', 'rationale': ''}]} for key in COUNT_IDS],
        'globals': [
            {'item_id': key, 'onolys': {'score': 3, 'reason': 'Synthetic reason.',
             'evidence': [{'turn_id': 't1', 'quote': 'Synthetic.'}]}} for key in GLOBAL_IDS],
    }}


@pytest.mark.parametrize('evaluation', ['miti', 'oneshot-single', 'oneshot-split'])
def test_common_report_preserves_scores_lines_and_reasons(evaluation, report):
    parsed = parse_report(evaluation, report)
    assert parsed.status == 'ok'
    assert parsed.counts == dict.fromkeys(COUNT_IDS, 1)
    assert parsed.globals == dict.fromkeys(GLOBAL_IDS, 3)
    assert parsed.has_lines and len(parsed.instances) == 10
    assert parsed.global_reasons['cct'].reason == 'Synthetic reason.'
    assert parsed.rationales[0] == ''


@pytest.mark.parametrize('evaluation', ['oneshot:miti', 'oneshot:synthetic', 'unknown'])
def test_unknown_ids_are_rejected(evaluation, report):
    assert parse_report(evaluation, report).reason == 'unknown_engine'


@pytest.mark.parametrize('evaluation', ['miti', 'oneshot-single', 'oneshot-split'])
@pytest.mark.parametrize('mutation,reason', [
    ('fractional', 'non_integer_count'), ('null_global', 'null_global'),
    ('duplicate', 'schema_mismatch'), ('missing', 'schema_mismatch'),
    ('unknown', 'schema_mismatch'), ('malformed_line', 'schema_mismatch'),
])
def test_common_report_fails_closed(evaluation, report, mutation, reason):
    body = report['report']
    if mutation == 'fractional':
        body['behaviours'][0]['onolys_count']['mean'] = 2.5
    elif mutation == 'null_global':
        body['globals'][0]['onolys']['score'] = None
    elif mutation == 'duplicate':
        body['behaviours'].append(copy.deepcopy(body['behaviours'][0]))
    elif mutation == 'missing':
        body['behaviours'].pop()
    elif mutation == 'unknown':
        body['globals'][0]['item_id'] = 'unknown'
    else:
        del body['behaviours'][0]['instances'][0]['turn_id']
    parsed = parse_report(evaluation, report)
    assert parsed.status == 'unparseable' and parsed.reason == reason
    assert not parsed.counts and not parsed.instances
