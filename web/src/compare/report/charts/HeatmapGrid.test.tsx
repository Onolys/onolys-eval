// @vitest-environment jsdom
import { cleanup, fireEvent, screen, within } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, failAll, openData, showSection } from '../testChart';

afterEach(cleanup);

it('draws items by combo, grouped, with the best cell marked and links into Deep dive', () => {
  const { navigate } = showSection('overview', 'heatmap');
  const table = screen.getByRole('table', { name: 'Metric heatmap' });
  expect(within(table).getByText('Behavior counts')).toBeTruthy();
  expect(within(table).getByText('Globals')).toBeTruthy();
  expect(within(table).getByText('R:Q')).toBeTruthy();
  expect(table.querySelector('.is-best')).toBeTruthy();
  fireEvent.click(within(table).getByRole('link', { name: 'sr, A: open Deep dive' }));
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ tab: 'deep-dive', combos: ['miti|claude/synthetic-large/low'], metric: 'sr' }));
});
it('table twin pivots the rows: one row per item, one column per combo', () => {
  const { section } = showSection('overview', 'heatmap');
  openData();
  expect(within(screen.getByRole('table', { name: 'Metric heatmap data' })).getAllByRole('row')).toHaveLength(new Set(section.rows.map(r => `${r.metric}|${r.item}|${r.session}`)).size + 1);
});
it('shows n/a with the reason and a dash for failed combos', () => {
  showSection('overview', 'heatmap', (section, report) => {
    section.rows[0].na = { reason: 'not labeled in this dataset' }; section.rows[0].value = null;
    failAll(report, 'miti|openai/synthetic-mid/low');
  });
  expect(screen.getAllByText('not labeled in this dataset').length).toBeGreaterThan(0);
  expect(screen.getAllByTitle('n/a: all runs failed').length).toBeGreaterThan(0);
});
it('session rows open that session in Line view', () => {
  const { navigate, section } = showSection('analysis', 'grid');
  const table = screen.getByRole('table', { name: 'Count error by interview' });
  fireEvent.click(within(table).getAllByRole('link', { name: /open Line view/ })[0]);
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ tab: 'lines', session: section.rows[0].session }));
});
it('confusion mode switches combo and opens the matching lines', () => {
  const { navigate } = showSection('deep-dive', 'confusion');
  const grid = screen.getByRole('table', { name: 'Confusion grid' });
  fireEvent.click(within(grid).getByRole('button', { name: 'Human question, A question: 3' }));
  expect(navigate).toHaveBeenCalledWith(expect.objectContaining({ tab: 'lines', code: 'question', metric: 'question', combo: 'miti|claude/synthetic-large/low', session: 'all' }));
  expect(within(grid).getByRole('button', { name: /Multi-code lines, A: 1/ })).toBeTruthy();
});
it('confusion mode explains missing line-level output', () => {
  showSection('deep-dive', 'confusion', section => { for (const r of section.rows) { r.na = { reason: 'no line-level output' }; r.value = null; } });
  expect(screen.getByText('No line-level results available')).toBeTruthy();
  expect(screen.getAllByText(/n\/a - no line-level output/).length).toBeGreaterThan(0);
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('overview', 'heatmap');
  openData();
  expect(dataTwin('Metric heatmap')).toBeTruthy();
});
