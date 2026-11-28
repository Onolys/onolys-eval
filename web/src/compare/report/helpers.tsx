import type { ReactNode } from 'react';
import { ComboTag } from '../../ui/ComboTag';
import type { Column } from '../../ui/DataTable';
import type { ComboLegendEntry } from '../compareTypes';
import type { NA, ReportRow } from './types';

export const METRIC_LABELS: Record<string, string> = {
  count_error: 'Count error', globals_within_1: 'Globals within ±1', line_accuracy: 'Line match accuracy', macro_f1: 'Line match macro F1',
  ops_cost: 'Cost', ops_time: 'Time', ops_failures: 'Fails', level_agreement: 'Same MITI level', repeat_agreement: 'Repeat agreement',
  baseline: 'Inter-rater agreement', frontier: 'Cost per run', error_vs_length: 'Count error', interview_miss: 'Count error',
};
export const ITEM_LABELS: Record<string, string> = { reflection_question_ratio: 'R:Q', pct_cr: '%CR', technical: 'Technical', relational: 'Relational', cct: 'Cultivating change talk', sst: 'Softening sustain talk', partnership: 'Partnership', empathy: 'Empathy' };
export const itemLabel = (item: string) => ITEM_LABELS[item] ?? item;
export const metricLabel = (row: Pick<ReportRow, 'metric' | 'item'>) => `${METRIC_LABELS[row.metric] ?? row.metric}${row.item && row.metric !== 'item_miss' ? ` · ${itemLabel(row.item)}` : ''}`;

export const naText = (na: NA | undefined) => `n/a${na ? ` - ${na.reason}` : ''}`;
export const round2 = (v: number) => Math.round(v * 100) / 100;
export const pct = (v: number) => `${Math.round(v * 100)}%`;
export const usd = (v: number) => `$${v.toFixed(3)}`;
export const seconds = (v: number) => `${v.toFixed(1)} s`;
/** Signed bias as displayed ("+2", "-1"); null when it rounds to 0 so a zero bias is never shown as "+0". */
export const signed = (v: number) => { const r = round2(v); return r === 0 ? null : r > 0 ? `+${r}` : String(r); };

export const comboIndex = (combos: ComboLegendEntry[], key: string) => Math.max(0, combos.findIndex(e => e.combo.combo_key === key));
export const comboLetterOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.letter ?? key;
export const comboLabelOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.label ?? key;
export const comboTag = (combos: ComboLegendEntry[], key: string): ReactNode => <ComboTag index={comboIndex(combos, key)} letter={comboLetterOf(combos, key)} />;
export const num = (v: unknown): number | null => (typeof v === 'number' ? v : null);
export const uniq = <T,>(values: Iterable<T>): T[] => [...new Set(values)];

/** The default table twin: one line per row, with the raw values from `extra` added by the chart. */
export function flatColumns(combos: ComboLegendEntry[], labels: Record<string, string> | undefined, more: Column<ReportRow>[] = []): Column<ReportRow>[] {
  return [
    { key: 'metric', header: 'Metric', value: r => metricLabel(r) },
    { key: 'session', header: 'Session', value: r => (r.session ? labels?.[r.session] ?? r.session : null) },
    { key: 'combo', header: 'Combo', value: r => (r.combo ? comboLetterOf(combos, r.combo) : null) },
    { key: 'value', header: 'Value', value: r => (r.na || r.value === null ? naText(r.na) : round2(r.value)) },
    ...more,
    { key: 'n', header: 'n', value: r => r.n },
    { key: 'repeats', header: 'Repeats', value: r => r.repeats },
  ];
}
