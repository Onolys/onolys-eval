import { ToggleChipGroup, NOTE } from '@onolys/common';
import { ComboTag } from '../ui/ComboTag';
import type { ComboLegendEntry } from './compareTypes';
import type { FailedCombo } from './failedCombos';
import { HUMAN, MAX_COMPARE_COMBOS } from '../constants';
import './comboPicker.css';

/** Human is fixed on. The run chips change the selected cohort for every tab. */
export function ComboSelector({ legend, failed, selected, onChange }: {
 legend: ComboLegendEntry[]; failed: FailedCombo[]; selected: string[]; onChange: (keys: string[]) => void;
}) {
 const failures = new Map(failed.map(item => [item.combo_key, item]));
 const items = [
  { value: HUMAN, disabled: true, children: <><span className="picker-human-swatch" aria-hidden="true"/>Human</> },
  ...legend.map((item, index) => {
   const key = item.combo.combo_key;
   const fail = failures.get(key);
   const pressed = selected.includes(key);
   return { value: key, disabled: pressed ? selected.length === 1 : selected.length >= MAX_COMPARE_COMBOS, children: <><ComboTag index={index} letter={item.letter}/><span>{item.label}</span>{fail && <span className="picker-fail">failed: {fail.code}</span>}</> };
  }),
 ];
 const change = (next: string[]) => {
  const runs = next.filter(key => key !== HUMAN);
  if (runs.length >= 1 && runs.length <= MAX_COMPARE_COMBOS) onChange(runs);
 };
 return <section className="compare-picker" aria-label="Compare runs">
  <p className={NOTE}>Human is always shown. Pick up to {MAX_COMPARE_COMBOS} runs to compare.</p>
  <ToggleChipGroup label="Runs to compare" items={items} value={[HUMAN, ...selected]} onValueChange={change}/>
 </section>;
}
