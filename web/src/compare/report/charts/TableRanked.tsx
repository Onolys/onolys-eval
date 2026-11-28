import { ComboTag } from '../../../ui/ComboTag';
import { comboColor } from '../../../ui/chart';
import { DataTable, type Column } from '../../../ui/DataTable';
import { EvalLink } from '../../CompareLink';
import type { ComboLegendEntry } from '../../compareTypes';
import type { CompareUrlState } from '../../compareUrl';
import { useReportContext } from '../context';
import { comboIndex, comboLabelOf, comboLetterOf, flatColumns, itemLabel, metricLabel, naText, num, pct, round2, seconds, uniq, usd } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';
import { StatusChip, NOTE } from '@onolys/common';

interface Options { sort?: string; order?: 'asc' | 'desc'; per?: 'per_code' }
const PERCENT = new Set(['globals_within_1', 'line_accuracy', 'level_agreement', 'repeat_agreement']);
const failureList = (row: ReportRow) => (Array.isArray(row.extra.cell) ? (row.extra.cell as { code: string; count: number }[]) : []);
function fmt(row: ReportRow): string {
  if (row.value === null) return 'n/a';
  if (PERCENT.has(row.metric)) return pct(row.value);
  if (row.metric === 'ops_cost') return usd(row.value);
  if (row.metric === 'ops_time') return seconds(row.value);
  return String(round2(row.value));
}
const colKey = (row: ReportRow) => `${row.metric}|${row.item ?? ''}`;
interface ComboRow { combo: string; cells: Map<string, ReportRow> }

function Cell({ row, hideBest }: { row: ReportRow | undefined; hideBest: boolean }) {
  if (!row) return <span className="chart-na-text">n/a</span>;
  if (row.na) return <><span className="chart-na-text">n/a</span><small>{row.na.reason}</small></>;
  const fails = row.metric === 'ops_failures' ? failureList(row) : [];
  return <>
    {row.metric === 'ops_failures' ? (fails.length ? fails.map(f => <span key={f.code} className="chart-code" title={`${f.count} × ${f.code}`}>{f.count} × {f.code}</span>) : <span>0</span>) : <span>{fmt(row)}</span>}
    {row.best && !hideBest && <span className="chart-best">★ best</span>}
    <small>{row.of > 0 ? `${row.n} of ${row.of} paired` : `n=${row.n}`}</small>
  </>;
}

function ByCombo({ rows, options, combos }: ChartProps<Options>) {
  const { failed, skipped, navigate, state, runId } = useReportContext();
  const cols = uniq(rows.filter(r => r.combo).map(colKey));
  const head = new Map(rows.map(r => [colKey(r), r]));
  const keys = uniq(rows.map(r => r.combo).filter(Boolean));
  const data: ComboRow[] = keys.map(combo => ({ combo, cells: new Map(rows.filter(r => r.combo === combo).map(r => [colKey(r), r])) }));
  const sortKey = options.sort ? cols.find(c => c.startsWith(`${options.sort}|`)) : undefined;
  const dir = options.order === 'desc' ? -1 : 1;
  const sortVal = (r: ComboRow) => { if (failed.has(r.combo)) return Infinity; const c = sortKey ? r.cells.get(sortKey) : undefined; return !c || c.na || c.value === null ? Infinity : c.value * dir; };
  data.sort((a, b) => { const x = sortVal(a), y = sortVal(b); return x === y ? 0 : x < y ? -1 : 1; });
  const drill = (combo: string): CompareUrlState => ({ ...state, run: runId, view: 'compare', tab: 'deep', combos: [combo], combo, metric: undefined, code: undefined, session: undefined, turn: undefined, only: undefined });
  const columns: Column<ComboRow>[] = [
    { key: 'combo', header: 'Combo', value: r => comboLetterOf(combos, r.combo), render: r => {
      const tag = <ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} />;
      const fail = failed.get(r.combo);
      return <>{fail ? tag : <EvalLink state={drill(r.combo)} navigate={navigate}>{tag}</EvalLink>}<small className="chart-label" title={comboLabelOf(combos, r.combo)}>{comboLabelOf(combos, r.combo)}</small>
        {fail && <StatusChip tone="failed">failed</StatusChip>}{skipped.has(r.combo) && <StatusChip tone="muted">skipped</StatusChip>}</>;
    } },
    ...cols.map((c): Column<ComboRow> => {
      const first = head.get(c)!;
      return { key: c, header: metricLabel(first), value: r => { const x = r.cells.get(c); return !x || x.na ? null : x.metric === 'ops_failures' ? failureList(x).reduce((n, f) => n + f.count, 0) : x.value; },
        render: r => failed.has(r.combo) ? <span className="chart-na-text" title="n/a: all runs failed">—</span> : <Cell row={r.cells.get(c)} hideBest={skipped.has(r.combo)} /> };
    }),
  ];
  return <DataTable rows={data} columns={columns} rowKey={r => r.combo} rowTone={r => (failed.has(r.combo) ? 'danger' : undefined)} searchLabel="Search combos" ariaLabel="Ranked combos" />;
}

type Stats = { p: number | null; r: number | null; f1: number | null };
const stat = (v: number | null | undefined) => (v === null || v === undefined ? 'n/a' : v.toFixed(2));
const perCode = (row: ReportRow) => (row.extra.per_code ?? {}) as Record<string, Stats>;

function PerCode({ rows, combos }: ChartProps<Options>) {
  const series: ComboLegendEntry[] = combos.filter(c => rows.some(r => r.combo === c.combo.combo_key && !r.na));
  const codes = uniq(rows.flatMap(r => Object.keys(perCode(r))));
  const by = (code: string, key: string) => perCode(rows.find(r => r.combo === key)!)[code];
  const columns: Column<string>[] = [
    { key: 'code', header: 'Code', value: c => c, width: '24%' },
    ...series.map((s): Column<string> => ({ key: s.combo.combo_key, header: `${s.letter} · F1`, value: c => by(c, s.combo.combo_key)?.f1 ?? null, render: c => {
      const st = by(c, s.combo.combo_key);
      if (!st || st.f1 === null) return <span className="chart-na-text">n/a</span>;
      return <span className="chart-f1"><span className="chart-f1-line"><span className="chart-f1-track" aria-hidden="true"><span data-f1-bar={s.combo.combo_key} style={{ width: `${Math.max(0, Math.min(1, st.f1)) * 100}%`, background: comboColor(comboIndex(combos, s.combo.combo_key)) }} /></span><strong>{stat(st.f1)}</strong></span><small>P {stat(st.p)} · R {stat(st.r)}</small></span>;
    } })),
  ];
  const labeled = (rows[0]?.extra.codes_labeled as string[] | undefined)?.length ?? 0;
  return <>
    <DataTable rows={codes} columns={columns} rowKey={c => c} ariaLabel="Line agreement" searchLabel="Search codes" />
    <p className={`${NOTE} mt-2`}>{labeled} of 10 codes labeled. Precision: when the combo says X, how often the human agreed. Recall: of the human&apos;s X lines, how many it found. F1 is low if either is low.</p>
    <p className={`${NOTE} mt-2`}>{series.map(s => { const r = rows.find(x => x.combo === s.combo.combo_key)!; return `${s.letter}: n=${r.n} sessions · ${num(r.extra.aligned) ?? 0} aligned lines · ${r.repeats} repeats`; }).join('  |  ')}</p>
  </>;
}

function TableRanked(props: ChartProps<Options>) {
  if (props.rows.length === 0) return <p className="chart-empty">No results available</p>;
  return props.options.per === 'per_code' ? <PerCode {...props} /> : <ByCombo {...props} />;
}

registerChart<Options>({
  id: 'table.ranked', Component: TableRanked,
  columns: ({ combos, options }) => flatColumns(combos, undefined, options.per === 'per_code'
    ? [{ key: 'codes', header: 'P / R / F1 per code', value: r => Object.entries(perCode(r)).map(([code, s]) => `${itemLabel(code)}: P ${stat(s.p)} R ${stat(s.r)} F1 ${stat(s.f1)}`).join('; ') || naText(r.na) }]
    : [{ key: 'detail', header: 'Detail', value: r => (r.metric === 'ops_failures' ? failureList(r).map(f => `${f.count} × ${f.code}`).join(', ') || '0' : r.best ? 'best' : null) }]),
});
