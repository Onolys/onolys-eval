import { StatusChip, ToggleChipGroup, NOTE } from '@onolys/common';
import { ComboTag } from '../ui/ComboTag';
import type { ComboLegendEntry } from './compareTypes';
import type { FailedCombo } from './failedCombos';
import type { ReportRow } from './report/types';
import './deepDive.css';
import './comboPicker.css';

export interface Paired { n: number; of: number }

/** Sessions paired across the chosen combos: fewest paired (n) over the largest planned (of), from the Count error rows. */
export function pairedSessions(countError: Pick<ReportRow, 'combo' | 'n' | 'of' | 'na'>[], keys: string[]): Paired | null {
 const cells = countError.filter(row => keys.includes(row.combo) && !row.na);
 if (!cells.length) return null;
 return { n: Math.min(...cells.map(cell => cell.n)), of: Math.max(...cells.map(cell => cell.of)) };
}

const HUMAN = 'human';

/**
 * The one combo picker, shown above every tab. Human is fixed on; each combo is a toggle chip (letter + shape + colour + display label, never an id).
 * Failed combos are disabled, the last healthy selection cannot be turned off, and `max` (Line view lanes) disables further unselected chips.
 */
export function ComboSelector({ legend, failed, selected, paired, onChange, max, note }: { legend: ComboLegendEntry[]; failed: FailedCombo[]; selected: string[]; paired: Paired | null; onChange: (keys: string[]) => void; max?: number; note?: string }) {
 const failures = new Map(failed.filter(item => item.all).map(item => [item.combo_key, item]));
 const on = (key: string) => !failures.has(key) && selected.includes(key);
 const onKeys = legend.map(item => item.combo.combo_key).filter(on);
 const items = [
  { value: HUMAN, disabled: true, children: <><span className="deep-human-swatch" aria-hidden="true"/>Human</> },
  ...legend.map((item, index) => {
   const key = item.combo.combo_key, fail = failures.get(key), pressed = on(key);
   const last = pressed && onKeys.length <= 1;
   const full = !pressed && max !== undefined && onKeys.length >= max;
   return { value: key, disabled: Boolean(fail) || last || full, children: <><ComboTag index={index} letter={item.letter}/><span>{item.label}</span>{fail && <span className="picker-fail">failed: {fail.code}</span>}</> };
  }),
 ];
 const change = (next: string[]) => {
  const keys = next.filter(key => key !== HUMAN);
  const added = keys.find(key => !onKeys.includes(key)), removed = onKeys.find(key => !keys.includes(key));
  if (added) onChange([...selected, added]);
  else if (removed) onChange(selected.filter(key => key !== removed));
 };
 return <section className="deep-card compare-picker" aria-label="Compare combos">
  <header className="deep-card-head"><p className={NOTE}>Human is always shown. Pick the combos to compare{max !== undefined ? ` (up to ${max} here)` : ''}.</p>
   {paired && <StatusChip tone="muted">{`paired ${paired.n} of ${paired.of} sessions`}</StatusChip>}</header>
  <ToggleChipGroup label="Combos to compare" items={items} value={[HUMAN, ...onKeys]} onValueChange={change}/>
  {note && <p className={`${NOTE} picker-note`} role="status">{note}</p>}
 </section>;
}
