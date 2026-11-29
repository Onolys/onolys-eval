import { ComboTag } from '../../../ui/ComboTag';
import { comboColor } from '../../../ui/chart';
import { comboIndex, comboLetterOf, itemLabel, metricLabel, naText, num, pivotRows, round2, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';

function Items({ rows, combos }: ChartProps) {
  const items = uniq(rows.map(r => r.item).filter((v): v is string => Boolean(v)));
  const max = Math.max(0, ...rows.map(r => r.value ?? 0)) || 1;
  if (!items.length) return <p className="chart-empty">No results available</p>;
  return <div className="chart-bars-grid">{items.map(item => <section key={item} data-item={item} className="chart-bars-card"><h4>{itemLabel(item)}</h4>
    {rows.filter(r => r.item === item).map(r => <div key={r.combo} className="chart-bar-row"><span className="chart-bar-label"><ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} /></span>
      <div className="chart-bar-track"><span style={{ width: `${Math.min(100, ((r.value ?? 0) / max) * 100)}%`, background: comboColor(comboIndex(combos, r.combo)) }} /></div>
      <span className="chart-bar-value"><strong>{r.value === null ? naText(r.na) : round2(r.value)}</strong></span></div>)}
  </section>)}</div>;
}

function BarsGrouped(props: ChartProps) {
  if (props.rows.length === 0) return <p className="chart-empty">No results available</p>;
  return <Items {...props} />;
}

registerChart({
  id: 'bars.grouped', Component: BarsGrouped,
  pivot: ({ rows, combos }) => pivotRows(rows, combos, {
    itemHeader: 'Metric',
    item: r => ({ key: `${r.metric}|${r.item ?? ''}|${r.session ?? ''}`, label: `${metricLabel(r)}${r.session ? ` · ${r.session}` : ''}` }),
    note: r => { const mean = num(r.extra.mean); return mean === null ? null : `mean ${round2(mean)}`; },
  }),
});
