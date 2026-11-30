import { ComboTag } from '../../../ui/ComboTag';
import { EvalLink } from '../../CompareLink';
import type { CompareUrlState } from '../../compareUrl';
import { useReportContext } from '../context';
import { comboIndex, comboLabelOf, comboLetterOf, fmtRow, itemLabel, metricLabel, num, pivotRows, round2, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, PivotSpec, ReportRow } from '../types';
import { DataTable, StatusChip, type Column } from '@onolys/common';
import { ComboValueTable } from '../ComboValueTable';
import { HUMAN } from '../../../constants';

interface Options { sort?: string; order?: 'asc' | 'desc'; per?: 'per_code' | 'per_session' }
const failureList = (row: ReportRow) => (Array.isArray(row.extra.cell) ? (row.extra.cell as { code: string; count: number }[]) : []);
const colKey = (row: ReportRow) => `${row.metric}|${row.item ?? ''}`;
interface ComboRow { combo: string; cells: Map<string, ReportRow> }

function Cell({ row }: { row: ReportRow | undefined }) {
  if (!row) return <span className="chart-na-text">n/a</span>;
  if (row.na) return <><span className="chart-na-text">n/a</span><small>{row.na.reason}</small></>;
  const fails = row.metric === 'ops_failures' ? failureList(row) : [];
  return <>
    {row.metric === 'ops_failures' ? (fails.length ? fails.map(f => <span key={f.code} className="chart-code" title={`${f.count} × ${f.code}`}>{f.count} × {f.code}</span>) : <span>0</span>) : <span>{fmtRow(row)}</span>}
    {row.best && <span className="chart-best">★ best</span>}
    <small>{row.of > 0 ? `${row.n} of ${row.of} paired` : `n=${row.n}`}</small>
  </>;
}

function ByCombo({ rows, options, combos }: ChartProps<Options>) {
  const { failed, navigate, state } = useReportContext();
  const cols = uniq(rows.filter(r => r.combo).map(colKey));
  const head = new Map(rows.map(r => [colKey(r), r]));
  const keys = uniq(rows.map(r => r.combo).filter(Boolean));
  const data: ComboRow[] = keys.map(combo => ({ combo, cells: new Map(rows.filter(r => r.combo === combo).map(r => [colKey(r), r])) }));
  const sortKey = options.sort ? cols.find(c => c.startsWith(`${options.sort}|`)) : undefined;
  const dir = options.order === 'desc' ? -1 : 1;
  const sortVal = (r: ComboRow) => { if (failed.has(r.combo)) return Infinity; const c = sortKey ? r.cells.get(sortKey) : undefined; return !c || c.na || c.value === null ? Infinity : c.value * dir; };
  data.sort((a, b) => { const x = sortVal(a), y = sortVal(b); return x === y ? 0 : x < y ? -1 : 1; });
  const drill = (combo: string): CompareUrlState => ({ ...state, view: 'compare', tab: 'deep-dive', runs: [combo], combo, metric: undefined, code: undefined, session: undefined, turn: undefined, only: undefined });
  const columns: Column<ComboRow>[] = [
    { key: 'combo', header: 'Combo', value: r => comboLetterOf(combos, r.combo), render: r => {
      const tag = <ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} />;
      const fail = failed.get(r.combo);
      return <>{fail ? tag : <EvalLink state={drill(r.combo)} navigate={navigate}>{tag}</EvalLink>}<small className="chart-label" title={comboLabelOf(combos, r.combo)}>{comboLabelOf(combos, r.combo)}</small>
        {fail && <StatusChip tone="failed">failed</StatusChip>}</>;
    } },
    ...cols.map((c): Column<ComboRow> => {
      const first = head.get(c)!;
      return { key: c, header: metricLabel(first), value: r => { const x = r.cells.get(c); return !x || x.na ? null : x.metric === 'ops_failures' ? failureList(x).reduce((n, f) => n + f.count, 0) : x.value; },
        render: r => failed.has(r.combo) ? <span className="chart-na-text" title="n/a: all runs failed">—</span> : <Cell row={r.cells.get(c)} /> };
    }),
  ];
  return <DataTable rows={data} columns={columns} rowKey={r => r.combo} rowTone={r => (failed.has(r.combo) ? 'danger' : undefined)} searchLabel="Search combos" ariaLabel="Ranked combos" />;
}

type Stats = { p: number | null; r: number | null; f1: number | null };
const stat = (v: number | null | undefined) => (v === null || v === undefined ? 'n/a' : v.toFixed(2));
const perCode = (row: ReportRow) => (row.extra.per_code ?? {}) as Record<string, Stats>;
const perCodeLabels = (rows: ReportRow[]) => rows[0]?.metric === 'slot_detail'
  ? { agreement: 'Slot agreement', aligned: 'volleys', recall: 'slots' }
  : { agreement: 'Line agreement', aligned: 'lines', recall: 'lines' };

/** Per-code F1 pivot: one row per code, one column per combo with the F1 bar and P/R beneath. */
function perCodePivot({ rows, combos }: ChartProps<Options>): PivotSpec {
  const series = combos.filter(c => rows.some(r => r.combo === c.combo.combo_key && !r.na));
  const codes = uniq(rows.flatMap(r => Object.keys(perCode(r))));
  const by = (code: string, key: string) => { const row = rows.find(r => r.combo === key); return row ? perCode(row)[code] : undefined; };
  const labeled = (rows[0]?.extra.codes_labeled as string[] | undefined)?.length ?? 0;
  const { aligned, recall } = perCodeLabels(rows);
  return {
    itemHeader: 'Code', valueLabel: 'F1', items: codes.map(c => ({ key: c, label: c })), combos: series.map(s => s.combo.combo_key),
    cell: (code, key) => {
      const st = by(code, key);
      if (!st || st.f1 === null) return { value: null, text: 'n/a', na: true };
      return { value: st.f1, text: stat(st.f1), bar: st.f1, note: `P ${stat(st.p)} · R ${stat(st.r)}` };
    },
    notes: [
      `${labeled} of 10 codes labeled. Precision: when the combo says X, how often the human agreed. Recall: of the human's X ${recall}, how many it found. F1 is low if either is low.`,
      series.map(s => { const r = rows.find(x => x.combo === s.combo.combo_key)!; return `${s.letter}: n=${r.n} sessions · ${num(r.extra.aligned) ?? 0} aligned ${aligned} · ${r.repeats} repeats`; }).join('  |  '),
    ],
  };
}

const reps = (row: ReportRow) => (Array.isArray(row.extra.values) ? (row.extra.values as number[]) : []);

/** Global ratings pivot: one row per session and global, a Human column and one column per combo (repeat mean, repeats beneath). */
function perSessionPivot({ rows, combos, labels }: ChartProps<Options>): PivotSpec {
  const ratings = rows.filter(r => r.metric === 'global_ratings' && r.session && r.item);
  const keyOf = (r: ReportRow) => `${r.session}|${r.item}`;
  const items = uniq(ratings.map(keyOf)).map(key => { const r = ratings.find(x => keyOf(x) === key)!; return { key, label: `${labels?.[r.session!] ?? r.session} · ${itemLabel(r.item!)}` }; });
  const series = uniq(ratings.map(r => r.combo)).filter(k => combos.some(c => c.combo.combo_key === k));
  return {
    itemHeader: 'Session · global', columnLabels: { [HUMAN]: 'Human' }, items, combos: [HUMAN, ...series],
    cell: (item, combo) => {
      const row = ratings.find(r => keyOf(r) === item && (combo === HUMAN || r.combo === combo));
      if (!row) return undefined;
      if (combo === HUMAN) { const human = num(row.extra.human); return human === null ? { value: null, text: 'n/a', na: true } : { value: human, text: String(human) }; }
      if (row.na || row.value === null) return { value: null, text: 'n/a', na: true, note: row.na?.reason };
      return { value: row.value, text: String(round2(row.value)), note: reps(row).length ? `repeats ${reps(row).join(', ')}` : undefined };
    },
    notes: ['Each rating is the mean of the combo repeats; the repeats are listed beneath it.'],
  };
}

function PerSession(props: ChartProps<Options>) {
  return <ComboValueTable spec={perSessionPivot(props)} combos={props.combos} ariaLabel="Global ratings" searchLabel="Search sessions" />;
}

function PerCode(props: ChartProps<Options>) {
  return <ComboValueTable spec={perCodePivot(props)} combos={props.combos} ariaLabel={perCodeLabels(props.rows).agreement} searchLabel="Search codes" />;
}

function TableRanked(props: ChartProps<Options>) {
  if (props.rows.length === 0) return <p className="chart-empty">No results available</p>;
  if (props.options.per === 'per_session') return <PerSession {...props} />;
  return props.options.per === 'per_code' ? <PerCode {...props} /> : <ByCombo {...props} />;
}

registerChart<Options>({
  id: 'table.ranked', Component: TableRanked,
  pivot: props => props.options.per === 'per_session' ? perSessionPivot(props) : props.options.per === 'per_code' ? perCodePivot(props)
    : pivotRows(props.rows, props.combos, { itemHeader: 'Metric', item: r => ({ key: `${r.metric}|${r.item ?? ''}`, label: metricLabel(r) }), note: r => (r.metric === 'ops_failures' ? failureList(r).map(f => `${f.count} × ${f.code}`).join(', ') || null : null) }),
});
