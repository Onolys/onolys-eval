// @vitest-environment jsdom
import { cleanup, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, failAll, openData, showSection } from '../testChart';

afterEach(cleanup);

it('prints each sentence verbatim with its n', () => {
  const { section, report } = showSection('overview', 'verdict');
  expect(screen.getByText(String(section.rows[0].extra.text))).toBeTruthy();
  const combo = report.meta.combos.find(c => c.combo_key === section.rows[0].combo)!;
  expect(screen.getByText('n=2').title).toBe(`count_error: ${combo.label}`);
  expect(screen.getByText('n=2').title).not.toContain(combo.combo_key);
});
it('twin table has the sentences', () => {
  const { section } = showSection('overview', 'verdict');
  openData();
  expect(screen.getByRole('table', { name: 'Verdict data' }).textContent).toContain(String(section.rows[0].extra.text));
});
it('without a verdict says no human reference (n/a state) and notes failed combos as excluded', () => {
  showSection('overview', 'verdict', (section, report) => { section.rows = []; report.meta.has_human = false; failAll(report, report.meta.run_ids[0]); });
  expect(screen.getByText('No human reference in this run').closest('[data-slot="badge"]')).toBeTruthy();
  expect(screen.getByText(/Excluded from best: A \(all runs failed: invalid_parameters\)/).className).toContain('text-muted-foreground');
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('overview', 'verdict');
  openData();
  expect(dataTwin('Verdict')).toBeTruthy();
});
