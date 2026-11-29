import { CHART_COLORS, comboColor, comboShape } from '../../../ui/chart/theme';
import { ComboTag, SHAPES } from '../../../ui/ComboTag';
import { useReportContext } from '../context';
import { dotPlotLayout, ROW_PAD, SYMBOL_SIZE, type DotRowInput, type DotSeries } from '../dotPlotLayout';
import { comboIndex, itemLabel, metricLabel, naText, num, pct, pivotRows, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';
import { StatusChip } from '@onolys/common';

const values = (r: ReportRow) => (Array.isArray(r.extra.values) ? (r.extra.values as number[]) : []);

function MissChip({ s, cell }: { s: DotSeries; cell: ReportRow | undefined }) {
  const usable = cell && !cell.na && cell.value !== null;
  const within = cell ? num(cell.extra.within_1) : null;
  return <span className="chart-miss-chip" title={cell ? `paired ${cell.n} of ${cell.of} · ${cell.repeats} repeats` : undefined}>
    <StatusChip tone={usable ? 'neutral' : 'muted'}>
      <ComboTag index={s.index} letter={s.letter} />      {usable ? `miss ${cell.value} · ±1 ${within === null ? 'n/a' : pct(within)}` : naText(cell?.na)}
    </StatusChip>
  </span>;
}

function ItemPlot({ item, rows, series, miss }: { item: string; rows: ReportRow[]; series: DotSeries[]; miss: ReportRow[] }) {
  const { labels } = useReportContext();
  const title = `${itemLabel(item)} ratings`;
  const sessions = uniq(rows.map(r => r.session).filter((v): v is string => Boolean(v)));
  const input: DotRowInput[] = sessions.map(session => ({
    session_id: session, label: labels?.[session] ?? session, human: num(rows.find(r => r.session === session)?.extra.human),
    values: Object.fromEntries(series.map(s => [s.key, values(rows.find(r => r.session === session && r.combo === s.key) ?? ({ extra: {} } as ReportRow))])),
  }));
  const layout = dotPlotLayout({ rows: input, series });
  return <section data-item={item} className="chart-dot-card"><h4>{title}</h4>
    {input.length === 0 ? <p className="chart-empty">No paired ratings for the selected combos.</p> :
      <svg className="chart-dot-svg" viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label={`${title}: human and combo ratings per session`}>
        {layout.ticks.map(t => <g key={t.value}><line x1={t.x} x2={t.x} y1={layout.rows[0].top} y2={layout.height - 6} stroke={CHART_COLORS.grid} strokeDasharray={t.value === 1 || t.value === 5 ? undefined : '3 4'} />
          <text x={t.x} y={t.labelY} textAnchor="middle" fontSize="12" fill={CHART_COLORS.muted}>{t.value}</text></g>)}
        {layout.rows.map((row, i) => <g key={row.session_id} data-session={row.session_id}>
          {i % 2 === 0 && <rect x="0" y={row.top} width={layout.width} height={row.height} fill="#f7f9f9" opacity=".8" />}
          <text x={row.labelX} y={row.labelY} dy=".35em" fontSize="13" fontWeight="600" fill={CHART_COLORS.ink}>{row.label}<title>{row.labelFull}</title></text>
          {row.lanes.map(lane => <text key={lane.key} x={lane.letterX} y={lane.y} dy=".35em" textAnchor="end" fontSize="10" fontWeight="700" fill={comboColor(lane.index)}>{lane.letter}</text>)}
          {row.human && <line x1={row.human.x} x2={row.human.x} y1={row.top + ROW_PAD / 2} y2={row.top + row.height - ROW_PAD / 2} stroke={CHART_COLORS.ink} strokeOpacity=".35" strokeDasharray="2 3" />}
          {row.human && <circle data-global-dot="human" cx={row.human.x} cy={row.human.y} r={SYMBOL_SIZE / 2} fill="#fff" stroke={CHART_COLORS.ink} strokeWidth="2"><title>{`${row.labelFull}, Human: ${row.human.value}`}</title></circle>}
          {row.lanes.flatMap(lane => lane.symbols.map(sym => <path key={`${lane.key}-${sym.repeat}`} data-global-dot={lane.key} d={SHAPES[comboShape(lane.index)]} transform={`translate(${sym.x - SYMBOL_SIZE / 2} ${sym.y - SYMBOL_SIZE / 2}) scale(${SYMBOL_SIZE / 12})`} fill={comboColor(lane.index)}><title>{`${row.labelFull}, ${lane.letter}, repeat ${sym.repeat + 1}: ${sym.value}`}</title></path>))}
        </g>)}
      </svg>}
    <div className="chart-miss-chips">{series.map(s => <MissChip key={s.key} s={s} cell={miss.find(r => r.item === item && r.combo === s.key)} />)}</div>
  </section>;
}

/** One dot plot per rated item: a row per session, one lane per combo, hollow circle = human. Miss chips come from the item_miss rows. */
function DotsPerItem({ rows, combos }: ChartProps) {
  const { failed } = useReportContext();
  const dots = rows.filter(r => r.metric === 'global_ratings'), miss = rows.filter(r => r.metric === 'item_miss');
  const series: DotSeries[] = uniq(rows.map(r => r.combo)).filter(k => !failed.has(k)).map(key => ({ key, letter: combos.find(c => c.combo.combo_key === key)?.letter ?? key, index: comboIndex(combos, key), label: combos.find(c => c.combo.combo_key === key)?.label ?? key }));
  const items = uniq(rows.map(r => r.item).filter((v): v is string => Boolean(v)));
  if (!items.length) return <p className="chart-empty">No paired ratings for the selected combos.</p>;
  return <div className="chart-dots-grid">{items.map(item => <ItemPlot key={item} item={item} rows={dots.filter(r => r.item === item)} series={series} miss={miss} />)}</div>;
}

registerChart({
  id: 'dots.per_item', Component: DotsPerItem,
  pivot: ({ rows, combos }) => pivotRows(rows, combos, {
    itemHeader: 'Item',
    item: r => ({ key: `${r.item ?? ''}|${r.session ?? ''}`, label: `${r.item ? itemLabel(r.item) : metricLabel(r)}${r.session ? ` · ${r.session}` : ''}` }),
    note: r => { const human = num(r.extra.human); return [human === null ? null : `human ${human}`, values(r).length ? `repeats ${values(r).join(', ')}` : null].filter(Boolean).join(' · ') || null; },
  }),
});
