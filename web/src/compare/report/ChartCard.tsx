import type { ReactNode } from 'react';
import { ChartFrame } from '../../ui/ChartFrame';
import { DataTable } from '../../ui/DataTable';
import { comboLabelOf, comboTag, naText } from './helpers';
import type { ChartProps, ReportRow } from './types';
import type { Column } from '../../ui/DataTable';
import './charts.css';
import { NOTE } from '@onolys/common';

/** The one card every chart sits in: title, caption, combo legend, n/a reasons, cohort line, notes, and the table twin built from the chart's `columns`. */
export function ChartCard({ title, caption, props, columns, legend, children }: { title: string; caption: string; props: ChartProps; columns: Column<ReportRow>[]; legend?: ReactNode; children: ReactNode }) {
  const { rows, combos, cohort, notes } = props;
  const present = [...new Set(rows.map(r => r.combo).filter(Boolean))];
  const naByReason = new Map<string, Set<string>>();
  for (const row of rows) if (row.na) { const set = naByReason.get(naText(row.na)) ?? new Set<string>(); if (row.combo) set.add(row.combo); naByReason.set(naText(row.na), set); }
  const defaultLegend = present.length ? present.map(key => <span key={key} className="chart-legend-item">{comboTag(combos, key)}<span>{comboLabelOf(combos, key)}</span></span>) : null;
  return <ChartFrame title={title} caption={caption} legend={legend ?? defaultLegend}
    table={<DataTable rows={rows} columns={columns} rowKey={r => `${r.metric}|${r.combo}|${r.item ?? ''}|${r.session ?? ''}|${rows.indexOf(r)}`} ariaLabel={`${title} data`} searchLabel="Search rows" />}>
    {cohort ? <p className="chart-cohort">Paired {cohort.paired} of {cohort.of} sessions</p> : null}
    {children}
    {naByReason.size > 0 ? <ul className="chart-na" aria-label="Not available">{[...naByReason].slice(0, 6).map(([reason, set]) => <li key={reason}>{[...set].map(k => comboTag(combos, k))} {reason}</li>)}</ul> : null}
    {notes.map((note, i) => <p key={i} className={`${NOTE} mt-2`}>{note}</p>)}
  </ChartFrame>;
}
