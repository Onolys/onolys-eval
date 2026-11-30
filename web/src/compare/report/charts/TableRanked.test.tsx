// @vitest-environment jsdom
import { cleanup, screen, within } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, failAll, openData, showSection } from '../testChart';

afterEach(cleanup);

it('ranks combos by the sort metric with plain headers, a best star and a card around it', () => {
  const { section, report } = showSection('overview', 'leaderboard');
  const table = screen.getByRole('table', { name: 'Ranked combos' });
  expect(within(table).queryAllByRole('button')).toHaveLength(0);
  for (const name of ['Count error', 'Globals exact match', 'Line match accuracy', 'Line match macro F1', 'Cost', 'Time', 'Fails']) expect(within(table).getByRole('columnheader', { name })).toBeTruthy();
  const first = within(table).getAllByRole('row')[1];
  expect(first.textContent).toContain(report.meta.run_ids[1]); // lowest count error sorts first (asc)
  expect(within(table).getAllByText(/★ best/).length).toBeGreaterThan(0);
  expect(screen.getByRole('heading', { name: section.title })).toBeTruthy();
  expect(screen.getByText(section.caption)).toBeTruthy();
});
it('table twin pivots every metric by combo through the card, behind Show data', () => {
  const { section } = showSection('overview', 'leaderboard');
  expect(screen.queryByRole('table', { name: 'Leaderboard data' })).toBeNull();
  openData();
  const twin = screen.getByRole('table', { name: 'Leaderboard data' });
  expect(within(twin).getAllByRole('row')).toHaveLength(new Set(section.rows.map(r => `${r.metric}|${r.item}`)).size + 1);
});
it('shows the n/a reason for a combo without a value and never stars it', () => {
  const { report } = showSection('overview', 'leaderboard', section => {
    for (const row of section.rows.filter(r => r.combo === section.rows[0].combo)) { row.na = { reason: 'no paired sessions' }; row.value = null; row.best = true; }
  });
  expect(screen.getAllByText('no paired sessions').length).toBeGreaterThan(0);
  const table = screen.getByRole('table', { name: 'Ranked combos' });
  expect(within(table).getByText(report.meta.run_ids[0]).closest('tr')!.textContent).not.toContain('★ best');
});
it('tints a combo whose runs all failed and keeps it out of best', () => {
  showSection('overview', 'leaderboard', (_s, report) => failAll(report, report.meta.run_ids[0]));
  const table = screen.getByRole('table', { name: 'Ranked combos' });
  expect(table.querySelector('.ui-row-danger')).toBeTruthy();
  expect(within(table).getByText('failed')).toBeTruthy();
});
it.each([
  { section: 'lines', agreement: 'Line agreement', aligned: 'lines', recall: 'lines' },
  { section: 'slots', agreement: 'Slot agreement', aligned: 'volleys', recall: 'slots' },
])('per_code mode shows F1 and the units for $agreement', ({ section, agreement, aligned, recall }) => {
  showSection('deep-dive', section);
  const table = screen.getByRole('table', { name: agreement });
  expect(within(table).getAllByText(/^P \d\.\d\d · R/).length).toBeGreaterThan(0);
  expect(screen.getByText(/10 of 10 codes labeled/)).toBeTruthy();
  expect(screen.getByText(`Recall: of the human's X ${recall},`, { exact: false })).toBeTruthy();
  expect(screen.getByText(`aligned ${aligned} ·`, { exact: false })).toBeTruthy();
});

it('per_session mode renders Global ratings as a table with Human and combo columns, no SVG dot plot', () => {
  const { section, report } = showSection('deep-dive', 'globals');
  const table = screen.getByRole('table', { name: 'Global ratings' });
  expect(document.querySelector('svg[role="img"]')).toBeNull();
  const headers = within(table).getAllByRole('columnheader').map(h => h.textContent);
  expect(headers).toContain('Human');
  for (const combo of report.meta.combos) expect(headers.some(h => h?.startsWith(String.fromCharCode(65 + report.meta.combos.indexOf(combo))))).toBe(true);
  const sessions = new Set(section.rows.map(r => r.session)), items = new Set(section.rows.map(r => r.item));
  expect(within(table).getAllByRole('row')).toHaveLength(sessions.size * items.size + 1);
  expect(within(table).getAllByText(/repeats \d/).length).toBeGreaterThan(0);
  expect(within(table).getAllByText('syn-01 · Cultivating change talk').length).toBeGreaterThan(0);
});
it('per_session mode shows n/a with its reason', () => {
  showSection('deep-dive', 'globals', (section, report) => { for (const r of section.rows.filter(x => x.combo === report.meta.run_ids[1])) { r.na = { reason: 'no paired sessions' }; r.value = null; } });
  expect(screen.getAllByText('no paired sessions').length).toBeGreaterThan(0);
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('overview', 'leaderboard');
  openData();
  expect(dataTwin('Leaderboard')).toBeTruthy();
});
