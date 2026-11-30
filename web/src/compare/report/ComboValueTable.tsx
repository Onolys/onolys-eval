import { Badge, DataTable, NOTE, type Column } from '@onolys/common';
import { comboColor } from '../../ui/chart';
import type { ComboLegendEntry } from '../compareTypes';
import { comboIndex, comboLetterOf } from './helpers';
import type { PivotCell, PivotSpec } from './types';
import './charts.css';

const clamp = (v: number) => Math.max(0, Math.min(1, v));

function ValueCell({ cell, combo, combos }: { cell: PivotCell | undefined; combo: string; combos: ComboLegendEntry[] }) {
  if (!cell) return <Badge variant="outline" className="ui-table-value chart-na-text">n/a</Badge>;
  const badge = <Badge variant="outline" className={`ui-table-value${cell.na ? ' chart-na-text' : ''}`}>{cell.text}</Badge>;
  return <span className="chart-f1">
    {cell.bar === null || cell.bar === undefined ? badge
      : <span className="chart-f1-line"><span className="chart-f1-track" aria-hidden="true"><span data-bar={combo} style={{ width: `${clamp(cell.bar) * 100}%`, background: comboColor(comboIndex(combos, combo)) }} /></span>{badge}</span>}
    {cell.note ? <small>{cell.note}</small> : null}
  </span>;
}

/**
 * The shared "Show data" table: an item column, one column per combo (value, inline bar, small note) and a notes footer.
 * Narrow screens (design rule 1): the item and first combo column stay; every other combo column is `priority: "low"` and hides below 1000px; below 760px rows become cards.
 */
export function ComboValueTable({ spec, combos, ariaLabel, searchLabel = 'Search rows' }: { spec: PivotSpec; combos: ComboLegendEntry[]; ariaLabel: string; searchLabel?: string }) {
  const columns: Column<{ key: string; label: string }>[] = [
    { key: 'item', header: spec.itemHeader, value: r => r.label, width: '24%' },
    ...spec.combos.map((combo, i): Column<{ key: string; label: string }> => ({
      key: `combo:${combo}`, header: `${spec.columnLabels?.[combo] ?? (combo ? comboLetterOf(combos, combo) : 'All')}${spec.valueLabel ? ` · ${spec.valueLabel}` : ''}`,
      value: r => spec.cell(r.key, combo)?.value ?? null, priority: i === 0 ? undefined : 'low',
      render: r => <ValueCell cell={spec.cell(r.key, combo)} combo={combo} combos={combos} />,
    })),
  ];
  return <div className="combo-value-table">
    <DataTable rows={spec.items} columns={columns} rowKey={r => r.key} ariaLabel={ariaLabel} searchLabel={searchLabel} />
    {spec.notes?.map((n, i) => <p key={i} className={`${NOTE} mt-2`}>{n}</p>)}
  </div>;
}
