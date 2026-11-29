// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { reportFixture } from '../testReports';
import { legendOf } from './testChart';
import { ReportView } from './ReportView';

afterEach(cleanup);
const view = (report = reportFixture('overview')) => render(<ReportView report={report} legend={legendOf(report)} runId="r1" state={{ view: 'compare', run: 'r1' }} navigate={vi.fn()} />);

it('loops the sections of a report in order, one card each, collapsed ones behind a verb toggle', () => {
  const report = reportFixture('overview');
  view(report);
  expect(screen.getByRole('heading', { level: 2, name: 'Overview' })).toBeTruthy();
  expect(screen.getAllByRole('heading', { level: 3 }).map(h => h.textContent)).toEqual(['Leaderboard', 'Verdict']);
  const toggle = screen.getByRole('button', { name: 'Show metric heatmap' });
  expect(toggle.getAttribute('aria-expanded')).toBe('false');
  fireEvent.click(toggle);
  expect(screen.getByRole('heading', { level: 3, name: 'Metric heatmap' })).toBeTruthy();
});
it('card shows caption, legend, cohort line, notes and n/a reasons from the section', () => {
  const report = reportFixture('overview');
  Object.assign(report.sections[0], { cohort: { paired: 1, of: 2 }, notes: ['Started resets on re-claim.'] });
  report.sections[0].rows[0].na = { reason: 'no completed runs' };
  view(report);
  expect(screen.getByText('Paired 1 of 2 sessions')).toBeTruthy();
  expect(screen.getByText('Started resets on re-claim.').className).toContain('text-muted-foreground');
  expect(screen.getByLabelText('Not available').textContent).toContain('n/a - no completed runs');
  expect(within(document.querySelector('.ui-chart-legend') as HTMLElement).getAllByRole('img')).toHaveLength(2);
});
it('a new report is data only: an unknown chart id is reported, not rendered', () => {
  const report = reportFixture('overview');
  report.sections = [{ ...report.sections[0], id: 'x', chart: { use: 'no.such', with: {} } }];
  view(report);
  expect(screen.getByRole('alert').textContent).toBe('Unknown chart no.such');
});
