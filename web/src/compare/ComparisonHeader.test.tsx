// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import type { ReportMeta } from './report/types';
import { ComparisonHeader } from './ComparisonHeader';
import { reportFixture } from './testReports';
afterEach(cleanup);
const base = reportFixture('overview').meta;
const legend = base.combos.map((combo, index) => ({ combo, letter: String.fromCharCode(65 + index), label: combo.combo_key }));
const show = (data: ReportMeta, extra: Record<string, unknown> = {}) => render(<ComparisonHeader api={createEvalApi('', vi.fn())} data={data} runId="r1" navigate={vi.fn()} legend={legend} {...extra}/>);
const incomplete = (n: number) => ({
 ...base, cohorts: Object.fromEntries(Object.keys(base.cohorts).map((k, i) => [k, { paired: i < n ? 0 : 2, of: 2 }])),
}) as ReportMeta;

it('titles the page exactly "Compare - <name>" with a Back to run link and no jumbled text', () => {
 show(base);
 expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Compare - Synthetic lines');
 expect(screen.getByRole('link', { name: 'Back to run' }).getAttribute('href')).toBe('?run=r1');
 expect(screen.queryByText(/^Human labels:/)).toBeNull();
 expect(screen.queryByText(/^gi: paired/)).toBeNull();
 expect(screen.queryByText(/^Coverage:/)).toBeNull();
});
it('falls back to the run id when the run has no name', () => {
 show({ ...base, header: { ...base.header, name: null } });
 expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Compare - r1');
});
it('renders four summary cards from the payload', () => {
 show(base);
 const sessions = screen.getByText('Sessions').closest('.ui-summary') as HTMLElement;
 expect(within(sessions).getByText('2')).toBeTruthy();
 expect(within(sessions).getByText('3 attempts each')).toBeTruthy();
 const labels = screen.getByText('Human labels').closest('.ui-summary') as HTMLElement;
 expect(within(labels).getByText('All 10 counts')).toBeTruthy();
 expect(within(labels).getByText('4 globals')).toBeTruthy();
 const coverage = screen.getByText('Coverage').closest('.ui-summary') as HTMLElement;
 expect(within(coverage).getByText('12 of 12 runs done')).toBeTruthy();
 expect(within(coverage).getByText('20 of 20 complete').dataset.tone).toBe('done');
 const excluded = screen.getByText('Excluded').closest('.ui-summary') as HTMLElement;
 expect(within(excluded).getByText('0')).toBeTruthy();
 expect(within(excluded).getByText('Nothing excluded')).toBeTruthy();
});
it('shows labels as unavailable and no partial badge for a finished run', () => {
 const { container } = show({ ...base, header: { ...base.header, label_coverage: null } });
 expect(screen.getByText('No human labels')).toBeTruthy();
 expect(container.querySelector('[data-partial-badge]')).toBeNull();
});
it('shows the partial badge and measured coverage', () => {
 const partial = { ...base, header: { ...base.header, progress: { done_units: 11, total_units: 15 } }, coverage: { ...base.coverage, eval_status: 'partial', runs_done: 3, runs_total: 8 } } as ReportMeta;
 const { container } = show(partial);
 expect(container.querySelector('[data-partial-badge]')!.textContent).toContain('Partial — 11 of 15 runs done');
 expect(screen.getByText('3 of 8 runs done')).toBeTruthy();
});
it('marks incomplete coverage amber, listing at most three and hiding the rest behind Show all', () => {
 show(incomplete(5));
 const coverage = screen.getByText('Coverage').closest('.ui-summary') as HTMLElement;
 const amber = within(coverage).getAllByText(/paired 0 of 2/);
 expect(amber).toHaveLength(3);
 amber.forEach(chip => expect(chip.dataset.tone).toBe('wait'));
 expect(within(coverage).getByText('15 of 20 complete').dataset.tone).toBe('wait');
 fireEvent.click(within(coverage).getByRole('button', { name: 'Show all' }));
 expect(within(coverage).getAllByText(/paired 0 of 2/)).toHaveLength(5);
 expect(within(coverage).getAllByText(/paired 2 of 2/)).toHaveLength(15);
});
it('has no Show all toggle when all coverage fits', () => {
 show(base);
 expect(screen.queryByRole('button', { name: 'Show all' })).toBeNull();
});
it('Excluded card lists the failed combo with its error code', () => {
 const [first] = base.combos;
 const failed = { ...base, combos: [{ ...first, status: 'failed', failed_units: 4 }, ...base.combos.slice(1)], excluded: [0, 1].flatMap(repeat => ['s1', 's2'].map(session_id => ({ session_id, combo_key: first.combo_key, repeat, reason: 'failed:invalid_parameters' }))) } as ReportMeta;
 show(failed);
 const card = screen.getByText('Excluded').closest('.ui-summary') as HTMLElement;
 expect(within(card).getByText('1')).toBeTruthy();
 expect(within(card).getByText('A: invalid_parameters').dataset.tone).toBe('failed');
 expect(within(card).getByText('all runs failed')).toBeTruthy();
});
it('Excluded card lists non-combo exclusions by reason', () => {
 show({ ...base, excluded: [{ session_id: 's1', combo_key: null, reason: 'cancelled' }] } as ReportMeta);
 const card = screen.getByText('Excluded').closest('.ui-summary') as HTMLElement;
 expect(within(card).getByText('s1: cancelled')).toBeTruthy();
});
it('Excluded card names the dataset session, not the internal id', () => {
 show({ ...base, session_labels: { s1: 'high-001' }, excluded: [{ session_id: 's1', combo_key: null, reason: 'cancelled' }] } as ReportMeta);
 const card = screen.getByText('Excluded').closest('.ui-summary') as HTMLElement;
 expect(within(card).getByText('high-001: cancelled')).toBeTruthy();
 expect(within(card).queryByText(/s1:/)).toBeNull();
});
it('Config opens the saved-configuration popup only when the run detail is loaded', () => {
 show(base);
 expect(screen.queryByRole('button', { name: 'Config' })).toBeNull();
 cleanup();
 const run = { run_id: 'r1', name: 'Synthetic lines', engine: 'miti', combo: { model: 'claude', tier: 'synthetic-large', effort: 'low' }, input: { dataset_id: 'synthetic', session_ids: ['s1'] }, repeats: 2 };
 show(base, { run });
 fireEvent.click(screen.getByRole('button', { name: 'Config' }));
 expect(screen.getByRole('dialog')).toBeTruthy();
 expect(screen.getByText('Run configuration')).toBeTruthy();
});
it('styles Back to run as an arrow back link and has no coverage prop', () => {
 show(base);
 const link = screen.getByRole('link', { name: 'Back to run' });
 expect(link.className).toContain('compare-back');
 expect(link.textContent).toContain('←');
});

it('hides engine changes when selected runs share a version', () => {
 show({ ...base, combos: base.combos.map(combo => ({ ...combo, engine_version: 3 })) });
 expect(screen.queryByText(/Engine differs/)).toBeNull();
 expect(screen.queryByRole('button', { name: 'Show changes' })).toBeNull();
});
