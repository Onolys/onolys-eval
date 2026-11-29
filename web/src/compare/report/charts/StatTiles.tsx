import { StatTile } from '../../../ui/StatTile';
import { METRIC_LABELS, pct, pivotRows } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';

/** One tile per row: the label, the value (n/a with the reason when there is none) and n. */
function StatTiles({ rows }: ChartProps) {
  if (!rows.length) return <p className="chart-empty">No results available</p>;
  return <div className="chart-tiles">{rows.map((r, i) => {
    const has = !r.na && r.value !== null;
    const reason = r.na?.reason;
    return <StatTile key={i} label={METRIC_LABELS[r.metric] ?? r.metric} value={has ? pct(r.value!) : 'n/a'} sub={has ? `n=${r.n}` : reason ? reason.charAt(0).toUpperCase() + reason.slice(1) : undefined} />;
  })}</div>;
}

registerChart({ id: 'stat.tiles', Component: StatTiles, pivot: ({ rows, combos }) => pivotRows(rows, combos, { itemHeader: 'Metric' }) });
