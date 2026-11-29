import { useState } from 'react';
import { ComboTag } from '../../../ui/ComboTag';
import { EvalLink } from '../../CompareLink';
import { buildCompareUrl, type CompareUrlState } from '../../compareUrl';
import { useReportContext } from '../context';
import { comboIndex, comboLetterOf, itemLabel, metricLabel, num, pivotRows, round2, signed, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';
import { StatusChip } from '@onolys/common';
import { LINE_MULTI } from '../../../constants';

interface Options { rows?: 'item' | 'session'; cols?: 'combo'; cell?: 'confusion' }
const GROUPS: { title: string; kinds: string[] }[] = [
  { title: 'Behavior counts', kinds: ['count', 'total'] }, { title: 'Globals', kinds: ['global'] }, { title: 'Ratios', kinds: ['ratio'] },
];
const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
type Human = { values?: { session_id: string; value: number }[] };

function Grid({ rows, options, combos }: ChartProps<Options>) {
  const { failed, navigate, state, runId, labels } = useReportContext();
  const by = options.rows === 'session' ? 'session' : 'item';
  const ids = uniq(rows.map(r => r[by]).filter((v): v is string => Boolean(v)));
  const cols = combos.filter(c => rows.some(r => r.combo === c.combo.combo_key));
  const cell = (id: string, key: string) => rows.find(r => r[by] === id && r.combo === key);
  const kindOf = (id: string) => rows.find(r => r[by] === id)?.extra.kind as string | undefined;
  const humanOf = (id: string) => (rows.find(r => r[by] === id)?.extra.human ?? undefined) as Human | undefined;
  const showHuman = ids.some(id => humanOf(id));
  const drill = (combo: string, item?: string): CompareUrlState => ({ ...state, run: runId, view: 'compare', tab: 'deep-dive', combos: [combo], combo, metric: item, code: undefined, session: undefined, turn: undefined, only: undefined });
  const open = (combo: string, id: string): CompareUrlState => (by === 'session'
    ? { run: runId, view: 'compare', tab: 'lines', session: id } : drill(combo, id));
  if (!ids.length) return <p className="chart-empty">No results available</p>;
  const groups = ids.some(kindOf) ? GROUPS.map(g => ({ title: g.title, ids: ids.filter(id => g.kinds.includes(kindOf(id) ?? ''))})).filter(g => g.ids.length)
    : [{ title: '', ids }];
  const label = (id: string) => (by === 'session' ? labels?.[id] ?? id : itemLabel(id));
  return <div className="chart-grid-wrap">
    <table className="chart-grid" aria-label={by === 'session' ? 'Count error by interview' : 'Metric heatmap'}>
      <thead><tr><th className="chart-row-label" scope="col">{by === 'session' ? 'Session' : 'Metric'}</th>{showHuman && <th scope="col">Human</th>}
        {cols.map(c => { const key = c.combo.combo_key, fail = failed.get(key);
          return <th scope="col" key={key} className={fail ? 'is-failed' : undefined}>{fail || by === 'session' ? c.letter : <EvalLink state={drill(key)} navigate={navigate}>{c.letter}</EvalLink>}
            {fail && <small>failed</small>}</th>; })}</tr></thead>
      <tbody>{groups.map(g => [
        g.title ? <tr key={`g-${g.title}`} className="chart-group"><th scope="rowgroup" colSpan={cols.length + 1 + (showHuman ? 1 : 0)}>{g.title}</th></tr> : null,
        ...g.ids.map(id => {
          const human = humanOf(id);
          return <tr key={id} data-item={by === 'item' ? id : undefined}>
            <th className="chart-row-label" scope="row">{label(id)}</th>
            {showHuman && <td className="chart-human">{human?.values?.length ? String(round2(mean(human.values.map(v => v.value)))) : 'n/a'}</td>}
            {cols.map(c => {
              const key = c.combo.combo_key, r = cell(id, key), bad = failed.has(key);
              if (!r) return <td key={key} className="chart-cell">n/a</td>;
              const best = r.best && !bad && !r.na, within = r.extra.within_tolerance === true && kindOf(id) !== 'ratio' && !r.na && !bad;
              const bias = !bad && !r.na && num(r.extra.bias) !== null ? signed(num(r.extra.bias)!) : null;
              const next = open(key, id), href = buildCompareUrl(next, window.location.search);
              return <td key={key} title={best ? 'Best in row' : r.of ? `paired ${r.n} of ${r.of} · ${r.repeats} repeats` : undefined} className={`chart-cell${within ? ' within-tolerance' : ''}${best ? ' is-best' : ''}${bad ? ' is-failed' : ''}`}>
                <a href={href} aria-label={`${label(id)}, ${c.letter}: open ${by === 'session' ? 'Line view' : 'Deep dive'}`} onClick={e => { if (e.button === 0 && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) { e.preventDefault(); navigate(next); } }}>
                  {bad ? <strong title="n/a: all runs failed">—</strong> : r.na || r.value === null ? <><strong>n/a</strong><small>{r.na?.reason}</small></> : <><strong>{String(round2(r.value))}</strong>{bias !== null && <span className="chart-bias"> ({bias})</span>}{by === 'session' && <small>n={r.n} · {r.repeats} repeats</small>}</>}
                </a>{best && <span className="ui-sr">best in row</span>}</td>;
            })}
          </tr>;
        })])}</tbody>
    </table>
    {by === 'item' && <ul className="chart-legend-list" aria-label="Heatmap legend">
      <li>Number: average miss vs human</li><li>(±n): signed bias (+ over-counts, − under-counts)</li>
      <li><span className="chart-swatch within-tolerance" />within tolerance (0.6 lines / 0.4 points)</li><li><span className="chart-swatch is-best" />green: best in row</li>
    </ul>}
    {failed.size > 0 && <StatusChip tone="failed">Failed combos are excluded from best</StatusChip>}
  </div>;
}

type Confusion = Record<string, Record<string, number>>;
const confusionOf = (r: ReportRow) => (r.extra.confusion ?? {}) as Confusion;

function ConfusionGrid({ rows, combos }: ChartProps<Options>) {
  const { navigate, state, runId } = useReportContext();
  const usable = rows.filter(r => !r.na && r.extra.confusion);
  const [choice, setChoice] = useState<string>();
  const current = usable.find(r => r.combo === choice) ?? usable[0];
  if (!current) return <p className="chart-empty">No line-level results available</p>;
  const conf = confusionOf(current), multi = num(current.extra.multi) ?? 0;
  const letter = comboLetterOf(combos, current.combo);
  const humans = Object.keys(conf), preds = uniq(Object.values(conf).flatMap(row => Object.keys(row)));
  const go = (code: string, metric: string) => navigate({ ...state, run: runId, view: 'compare', tab: 'lines', combos: usable.map(r => r.combo), combo: current.combo, code, metric, session: undefined, turn: undefined, only: 'disagree' });
  const shade = (value: number, total: number, agree: boolean) => {
    if (value <= 0) return undefined; const share = total > 0 ? value / total : 0;
    return agree ? { background: `rgba(23,91,66,${(0.15 + share * 0.55).toFixed(2)})`, color: share > 0.45 ? '#fff' : undefined } : { background: `rgba(180,83,9,${(0.1 + share * 0.5).toFixed(2)})` };
  };
  return <div className="chart-confusion-wrap">
    <div className="chart-toggles" role="group" aria-label="Confusion combo">{usable.map(r => <button key={r.combo} type="button" className={`chart-toggle${r.combo === current.combo ? ' is-on' : ''}`} aria-pressed={r.combo === current.combo} onClick={() => setChoice(r.combo)}><ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} /></button>)}</div>
    <p className="chart-caption">Rows are human codes, columns are {letter}&apos;s codes; {num(current.extra.aligned) ?? 0} aligned lines over {current.n} sessions.</p>
    <div className="chart-confusion" role="table" aria-label="Confusion grid" style={{ ['--cols' as string]: preds.length }}>
      <div role="row" className="chart-conf-row"><span role="columnheader" className="chart-conf-head">Human / {letter}</span>{preds.map(c => <span key={c} role="columnheader" className="chart-conf-head">{c}</span>)}</div>
      {humans.map(h => { const total = preds.reduce((s, c) => s + (conf[h][c] ?? 0), 0);
        return <div key={h} role="row" className="chart-conf-row"><span role="rowheader" className="chart-conf-head chart-conf-rowhead">{h}</span>{preds.map(p => { const v = round2(conf[h][p] ?? 0);
          return <span key={p} role="cell" className="chart-conf-cell"><button type="button" data-confusion-value={v} disabled={v === 0} style={shade(v, total, h === p)} aria-label={`Human ${h}, ${letter} ${p}: ${v}`} onClick={() => go(h, p)}>{v}</button></span>; })}</div>; })}
      <div role="row" className="chart-conf-row"><span role="rowheader" className="chart-conf-head chart-conf-rowhead">multi (multiple codes on either side)</span><span role="cell" className="chart-conf-cell"><button type="button" data-confusion-multi data-confusion-value={round2(multi)} disabled={!multi} aria-label={`Multi-code lines, ${letter}: ${round2(multi)}`} onClick={() => go(LINE_MULTI, LINE_MULTI)}>{round2(multi)}</button></span></div>
    </div>
    <StatusChip tone="neutral">Multi-code lines are kept in their own row so totals match.</StatusChip>
  </div>;
}

function HeatmapGrid(props: ChartProps<Options>) {
  return props.options.cell === 'confusion' ? <ConfusionGrid {...props} /> : <Grid {...props} />;
}

registerChart<Options>({
  id: 'heatmap.grid', Component: HeatmapGrid,
  pivot: ({ rows, combos, options }) => pivotRows(rows, combos, options.cell === 'confusion'
    ? { itemHeader: 'Metric', item: r => ({ key: r.metric, label: metricLabel(r) }), note: r => Object.entries(confusionOf(r)).flatMap(([h, row]) => Object.entries(row).map(([p, v]) => `${h}→${p}: ${round2(v)}`)).join(', ') || null }
    : { itemHeader: 'Item', item: r => ({ key: `${r.metric}|${r.item ?? ''}|${r.session ?? ''}`, label: `${r.item ? itemLabel(r.item) : metricLabel(r)}${r.session ? ` · ${r.session}` : ''}` }),
        note: r => { const b = num(r.extra.bias); return [b === null ? null : `bias ${round2(b)}`, r.extra.within_tolerance === true ? 'within tolerance' : null].filter(Boolean).join(' · ') || null; } }),
});
