import type { ReactNode } from 'react';
import { ComboTag } from '../../ui/ComboTag';
import type { ComboLegendEntry } from '../compareTypes';
import type { NA, PivotCell, PivotSpec, ReportRow } from './types';

export const METRIC_LABELS: Record<string, string> = {
  count_error: 'Count error', globals_exact: 'Globals exact match', line_accuracy: 'Line match accuracy', macro_f1: 'Line match macro F1',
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

export function comboIndex(combos: ComboLegendEntry[], key: string) {
 const index = combos.findIndex(entry => entry.combo.combo_key === key);
 return combos[index]?.index ?? Math.max(0, index);
}
export const comboLetterOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.letter ?? key;
export const comboLabelOf = (combos: ComboLegendEntry[], key: string) => combos.find(e => e.combo.combo_key === key)?.label ?? key;
export const comboTag = (combos: ComboLegendEntry[], key: string): ReactNode => <ComboTag index={comboIndex(combos, key)} letter={comboLetterOf(combos, key)} />;
export const num = (v: unknown): number | null => (typeof v === 'number' ? v : null);
export const uniq = <T,>(values: Iterable<T>): T[] => [...new Set(values)];

const PERCENT = new Set(['globals_exact', 'line_accuracy', 'level_agreement', 'repeat_agreement']);
/** A row's value as the tables show it. */
export function fmtRow(row: ReportRow): string {
  if (row.value === null) return 'n/a';
  if (PERCENT.has(row.metric)) return pct(row.value);
  if (row.metric === 'ops_cost') return usd(row.value);
  if (row.metric === 'ops_time') return seconds(row.value);
  return String(round2(row.value));
}

/**
 * Default pivot of uniform report rows: one item per metric/item/session, one column per combo (a trailing "All" column when rows carry no combo).
 * `note` adds chart-specific detail beneath the value; n, best and the n/a reason are added here.
 */
export function pivotRows(rows: ReportRow[], combos: ComboLegendEntry[], o: { itemHeader?: string; item?: (r: ReportRow) => { key: string; label: string }; note?: (r: ReportRow) => string | null | undefined; notes?: string[] } = {}): PivotSpec {
  const itemOf = o.item ?? ((r: ReportRow) => ({ key: `${r.metric}|${r.item ?? ''}|${r.session ?? ''}`, label: `${metricLabel(r)}${r.session ? ` · ${r.session}` : ''}` }));
  const items: { key: string; label: string }[] = [];
  const cells = new Map<string, PivotCell>();
  const at = (item: string, combo: string) => `${item}\u0000${combo}`;
  for (const r of rows) {
    const base = itemOf(r);
    let key = base.key;
    for (let k = 2; cells.has(at(key, r.combo)); k++) key = `${base.key}#${k}`;
    if (!items.some(i => i.key === key)) items.push({ key, label: base.label });
    const usable = !r.na && r.value !== null;
    const note = [usable ? o.note?.(r) : null, usable ? (r.of > 0 ? `${r.n} of ${r.of} paired` : `n=${r.n}`) : r.na?.reason, r.best ? '★ best' : null].filter(Boolean).join(' · ');
    cells.set(at(key, r.combo), { value: usable ? r.value : null, text: usable ? fmtRow(r) : 'n/a', note: note || undefined, na: !usable });
  }
  const present = new Set(rows.map(r => r.combo));
  const keys = [...combos.map(c => c.combo.combo_key).filter(k => present.has(k)), ...[...present].filter(k => k && !combos.some(c => c.combo.combo_key === k))];
  if (present.has('')) keys.push('');
  return { itemHeader: o.itemHeader ?? 'Item', items, combos: keys, cell: (item, combo) => cells.get(at(item, combo)), notes: o.notes };
}
