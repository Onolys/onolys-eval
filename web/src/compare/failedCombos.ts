import type { ReportMeta } from './report/types';

export interface FailedCombo { combo_key: string; code: string; runs: number; all: boolean }
/** Combos with failed runs and the first error code, from the payload's exclusions. `all` = every planned run failed. */
export function failedCombos(data: Pick<ReportMeta, 'excluded' | 'combos'>): FailedCombo[] {
 const combos = new Map(data.combos.map(combo => [combo.combo_key, combo]));
 const found = new Map<string, FailedCombo>();
 for (const item of data.excluded) {
  if (!item.combo_key || !item.reason.startsWith('failed:')) continue;
  const entry = found.get(item.combo_key) ?? { combo_key: item.combo_key, code: item.reason.slice('failed:'.length), runs: 0, all: false };
  entry.runs += 1; entry.all = combos.get(item.combo_key)?.status === 'failed'; found.set(item.combo_key, entry);
 }
 return [...found.values()];
}
