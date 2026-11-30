import type { ReactNode } from 'react';
import { ChartFrame } from '../../ui/ChartFrame';
import { comboLabelOf, comboTag, naText } from './helpers';
import { ComboValueTable } from './ComboValueTable';
import type { ChartProps, PivotSpec } from './types';
import './charts.css';
import { NOTE } from '@onolys/common';

/** The one card every chart sits in: title, caption, combo legend, n/a reasons, cohort line, notes, and the table twin built from the chart's pivot spec. */
export function ChartCard({ title, caption, props, pivot, legend, children }: { title: string; caption: string; props: ChartProps; pivot: PivotSpec; legend?: ReactNode; children: ReactNode }) {
  const { rows, combos, cohort, notes } = props;
  const present = [...new Set(rows.map(r => r.combo).filter(Boolean))];
  const naByReason = new Map<string, Set<string>>();
  for (const row of rows) if (row.na) { const set = naByReason.get(naText(row.na)) ?? new Set<string>(); if (row.combo) set.add(row.combo); naByReason.set(naText(row.na), set); }
  const defaultLegend = present.length ? present.map(key => <span key={key} className="chart-legend-item">{comboTag(combos, key)}<span>{comboLabelOf(combos, key)}</span></span>) : null;
  return <ChartFrame title={title} caption={caption} legend={legend ?? defaultLegend}
    table={<ComboValueTable spec={pivot} combos={combos} ariaLabel={`${title} data`} />}>
    {cohort ? <p className="chart-cohort">Paired {cohort.paired} of {cohort.of} sessions</p> : null}
    {children}
    {naByReason.size > 0 ? <ul className="chart-na" aria-label="Not available">{[...naByReason].slice(0, 6).map(([reason, set]) => <li key={reason}>{[...set].map(k => comboTag(combos, k))} {reason}</li>)}</ul> : null}
    {notes.map((note, i) => <p key={i} className={`${NOTE} mt-2`}>{note}</p>)}
  </ChartFrame>;
}
