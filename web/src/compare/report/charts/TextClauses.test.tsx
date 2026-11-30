// @vitest-environment jsdom
import { cleanup, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, failAll, openData, showSection } from '../testChart';

afterEach(cleanup);

it('prints each sentence verbatim with its n', () => {
  const { section } = showSection('overview', 'verdict');
  expect(screen.getByText(String(section.rows[0].extra.text))).toBeTruthy();
  expect(screen.getByText('n=2').title).toContain('count_error');
});
it('twin table has the sentences', () => {
  const { section } = showSection('overview', 'verdict');
  openData();
  expect(screen.getByRole('table', { name: 'Verdict data' }).textContent).toContain(String(section.rows[0].extra.text));
});
it('without a verdict says no human reference (n/a state) and notes failed combos as excluded', () => {
  showSection('overview', 'verdict', (section, report) => { section.rows = []; report.meta.has_human = false; failAll(report, 'miti|claude/synthetic-large/low'); });
  expect(screen.getByText('No human reference in this run').closest('[data-slot="badge"]')).toBeTruthy();
  expect(screen.getByText(/Excluded from best: A \(all runs failed: invalid_parameters\)/).className).toContain('text-muted-foreground');
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('overview', 'verdict');
  openData();
  expect(dataTwin('Verdict')).toBeTruthy();
});
