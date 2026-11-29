"""Project old tabs and report rows onto the same measured values (test code only).

The old-side function is used only to extract immutable references from Git history;
normal tests read those saved references and project the live report response.
"""


def pick(value, *keys):
    return {key: value[key] for key in keys}


def ordered(rows):
    import json

    return sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))


def claims(clauses):
    return ordered(claim for clause in clauses for claim in clause['claims'])


def old_values(payload, report):
    """Extract measurements from original successful tab snapshots, never live reports."""
    if payload['status'] != 200:
        return payload
    body = payload['body']
    out = {'status': 200, 'meta': pick(body, 'combos', 'coverage', 'excluded',
                                     'session_labels', 'has_human', 'eval_run_id')}
    if report in ('overview', 'deep-dive'):
        out['meta']['cohorts'] = body['cohorts']
    if report == 'overview':
        out['meta']['header'] = body['header']
        out['count_error'] = body['count_error']
        out['quality'] = {row['combo_key']: pick(row, 'globals_within_1', 'line_accuracy',
                                               'macro_f1') for row in body['leaderboard']}
        out['operations'] = {row['combo_key']: pick(row, 'cost', 'time', 'failures',
                                                  'operational_best')
                             for row in body['leaderboard']}
        out['items'] = body['heatmap']['cells']
        out['human'] = body['heatmap']['human']
        out['claims'] = claims(body['verdict'])
    elif report == 'deep-dive':
        out['counts'] = body['counts']
        out['globals'] = body['globals']
        out['lines'] = body['lines']
        out['rationales'] = body['rationale_counts']
    else:
        out['meta']['skipped_combos'] = body['skipped_combos']
        out.update(pick(body, 'count_error', 'baseline', 'frontier', 'grid',
                        'head_to_head', 'error_vs_length'))
        out['reliability'] = body['reliability']
        out['claims'] = claims(body['verdict'])
    return normalize(out, report)


def normalize(out, report):
    """Canonicalize ordering and effective skipped N/A, retaining all measured numbers."""
    if out['status'] != 200:
        return out
    if report in ('overview', 'analysis'):
        # The analysis tab emitted only these fields on skipped Count-error cells.
        for cell in out['count_error'].values():
            if (cell.get('na') or {}).get('reason') == 'skipped: provider unavailable':
                cell.clear()
                cell.update(off=None, n=0, na={'reason': 'skipped: provider unavailable'})
    if report == 'deep-dive':
        for section, field in [('counts', 'totals'), ('globals', 'dots')]:
            out[section][field] = ordered(out[section][field])
    if report == 'analysis':
        for row in out['reliability'].values():
            if row['na']:
                # The old UI applied this reason to the whole combo. Its nested empty
                # levels/repeat placeholders were unmeasured; reports expose one NA row.
                row.pop('levels')
                row.pop('repeat_agreement')
        for field in ('grid', 'head_to_head', 'error_vs_length'):
            out[field] = ordered(out[field])
        for field in out['frontier']:
            out['frontier'][field] = ordered(out['frontier'][field])
    return out


def cell(row):
    """Undo the documented cell -> row field renaming, without computing a metric."""
    extra = row['extra']
    result = {'off': row['value'], **pick(row, 'n', 'of', 'repeats', 'na', 'best')}
    result.update({('value' if key == 'mean' else key): value for key, value in extra.items()
                   if key in ('mean', 'bias', 'within_tolerance', 'observed', 'buckets',
                              'within_1', 'codes_labeled', 'codes_total')})
    return result


def report_values(payload, report):
    """Map the actual report response to the old measurements and denominators."""
    if payload['status'] != 200:
        return payload
    body = payload['body']
    meta = body['meta']
    sections = {s['id']: s for s in body['sections']}

    def rows(section, metric):
        return [r for r in sections[section]['rows'] if r['metric'] == metric]

    def cells(section, metric):
        return {r['combo']: cell(r) for r in rows(section, metric)}

    def items(section):
        out = {}
        for row in rows(section, 'item_miss'):
            assert row['extra']['cohort'] == meta['cohorts'][row['item']]
            out.setdefault(row['item'], {})[row['combo']] = cell(row)
        return out

    def operations(section):
        out = {}
        for name in ('cost', 'time', 'failures'):
            for row in rows(section, 'ops_' + name):
                entry = out.setdefault(row['combo'], {'operational_best': {}})
                entry[name] = row['extra']['cell']
                entry['operational_best'][name] = row['best']
        return out

    out = {'status': 200, 'meta': pick(meta, 'combos', 'coverage', 'excluded',
                                     'session_labels', 'has_human', 'eval_run_id')}
    if report in ('overview', 'deep-dive'):
        out['meta']['cohorts'] = meta['cohorts']
    if report == 'overview':
        out['meta']['header'] = meta['header']
        out['count_error'] = cells('leaderboard', 'count_error')
        out['quality'] = {}
        for metric in ('globals_within_1', 'line_accuracy', 'macro_f1'):
            for row in rows('leaderboard', metric):
                out['quality'].setdefault(row['combo'], {})[metric] = pick(
                    row, 'value', 'n', 'repeats', 'na', 'best')
        out['operations'] = operations('leaderboard')
        out['items'] = items('heatmap')
        out['human'] = {r['item']: r['extra']['human'] for r in rows('heatmap', 'item_miss')}
        out['claims'] = claims(r['extra'] for r in rows('verdict', 'verdict'))
    elif report == 'deep-dive':
        counts = out['counts'] = {'cells': items('counts'), 'bias_pct': {}, 'human': {}}
        for row in rows('counts', 'count_bias'):
            counts['bias_pct'].setdefault(row['item'], {})[row['combo']] = pick(row, 'value', 'n', 'na')
        for row in rows('counts', 'item_miss'):
            counts['human'][row['item']] = row['extra']['paired_human']
        counts['totals'] = [dict(combo_key=r['combo'], session_id=r['session'],
                                 **pick(r, 'n', 'repeats'), **pick(r['extra'], 'human', 'values'))
                            for r in rows('counts', 'count_totals')]
        out['globals'] = {'cells': items('globals'), 'dots': [
            dict(combo_key=r['combo'], session_id=r['session'], metric=r['item'],
                 **pick(r, 'n', 'repeats'), **pick(r['extra'], 'human', 'values'))
            for r in rows('globals', 'global_ratings')]}
        details = rows('lines', 'line_detail')
        out['lines'] = {'codes_labeled': details[0]['extra']['codes_labeled'],
                        'missing': details[0]['extra']['missing'],
                        'dataset_notes': sections['lines']['notes'], 'combos': {}}
        for row in details:
            extra = row['extra']
            if 'lane' in extra:
                out['lines']['combos'][row['combo']] = dict(
                    line_accuracy=row['value'], **pick(row, 'n', 'repeats'),
                    **pick(extra, 'lane', 'aligned', 'per_code', 'macro_f1', 'confusion', 'multi'))
        # The same metric is independently evaluated for the confusion section.
        assert rows('confusion', 'line_detail') == details
        assert rows('miss-buckets', 'item_miss') == rows('globals', 'item_miss')
        out['rationales'] = {}
        for row in rows('rationales', 'rationale_count'):
            out['rationales'].setdefault(row['item'], {})[row['combo']] = row['value']
    else:
        out['meta']['skipped_combos'] = meta['skipped_combos']
        out['count_error'] = cells('frontier', 'count_error')
        [base] = rows('baseline', 'baseline')
        out['baseline'] = pick(base, 'value', 'n', 'na')
        out['claims'] = claims(r['extra'] for r in rows('verdict', 'verdict'))
        out['frontier'] = {key: [] for key in ('points', 'dominated', 'unpriced', 'unavailable')}
        for row in rows('frontier', 'frontier'):
            extra = row['extra']
            status = extra['status']
            point = dict(combo_key=row['combo'], n=row['n'])
            if status != 'unavailable':
                point.update(count_error=extra['count_error'], cost_per_run_usd=row['value'])
            if status in ('points', 'dominated'):
                point['cost_n'] = extra['cost_n']
            else:
                point['na'] = row['na']
            out['frontier'][status].append(point)
        grid = {}
        for row in rows('grid', 'interview_miss'):
            grid.setdefault(row['session'], {})[row['combo']] = dict(
                off=row['value'], **pick(row, 'n', 'repeats', 'na'), **row['extra'])
        out['grid'] = [dict(session_id=s, cells=c) for s, c in grid.items()]
        out['head_to_head'] = [dict(a=r['combo'], b=r['item'], a_closer=r['value'],
                                    **pick(r, 'n', 'na'), **r['extra'])
                               for r in rows('head-to-head', 'head_to_head')]
        out['error_vs_length'] = [dict(combo_key=r['combo'], session_id=r['session'],
                                       off=r['value'], **pick(r, 'n', 'repeats'), **r['extra'])
                                  for r in rows('error-vs-length', 'error_vs_length')]
        reliability = out['reliability'] = operations('reliability')
        for entry in reliability.values():
            entry.pop('operational_best')
            entry.update(na=None, levels={}, repeat_agreement={})
        for metric, field, extras in [('level_agreement', 'levels', ('observed',)),
                                       ('repeat_agreement', 'repeat_agreement', ('agree',))]:
            for row in rows('reliability', metric):
                entry = reliability[row['combo']]
                if row['item'] is None:
                    entry['na'] = row['na']
                else:
                    entry[field][row['item']] = dict(**pick(row, 'value', 'n', 'na'),
                                                     **pick(row['extra'], *extras))
    return normalize(out, report)


# The original tabs predate the common line-bearing report. They name the oneshot fixture engine
# `oneshot:synthetic` and had no line lane, rationale counts or line repeat agreement for oneshot
# runs; every evaluation now saves counted instances, so those three are newly measured for
# oneshot combos and have no original to compare with.
RENAMED_ENGINES = {'oneshot:synthetic': 'oneshot-single'}


def align_with_original(actual, original):
    """Make live values and original values comparable where evaluations changed (in place).

    Applies only the engine rename and drops the newly measured oneshot line/rationale
    values from both sides; every other measurement is still compared exactly.
    """
    if actual['status'] != 200:
        return
    for combo in original['meta']['combos']:
        combo['engine'] = RENAMED_ENGINES.get(combo['engine'], combo['engine'])
    oneshot = {c['combo_key'] for c in actual['meta']['combos'] if c['engine'].startswith('oneshot')}
    for values in (actual, original):
        for combo in oneshot:
            for metric in ('line_accuracy', 'macro_f1'):
                values.get('quality', {}).get(combo, {}).pop(metric, None)
            values.get('lines', {}).get('combos', {}).pop(combo, None)
            values.get('reliability', {}).get(combo, {}).get('repeat_agreement', {}).pop('lines', None)
            for by_combo in values.get('rationales', {}).values():
                by_combo.pop(combo, None)
        rationales = values.get('rationales', {})
        for item in [item for item, by_combo in rationales.items() if not by_combo]:
            del rationales[item]
