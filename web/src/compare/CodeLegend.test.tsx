// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { CompareApp } from './CompareApp';
import { CodeLegend } from './CodeLegend';
import { LineFilters } from './line/LineFilters';
import { parseCompareUrl } from './compareUrl';
import { reportFixture } from './testReports';
import linesFixture from './fixtures/lines.json';
import type { CompareLines, ReportCode } from './compareApi';
afterEach(cleanup);
const codes: ReportCode[] = [{ id: 'gi', label: 'Giving information', definition: 'd' }, { id: 'sr', label: 'Simple reflection', definition: 'd' }, { id: 'none', label: 'No code', definition: '' }];
const discovered = { evaluation: 'miti', tabs: [{ id: 'overview', title: 'Overview' }], codes };
const client = () => ({ ...createEvalApi('', vi.fn()), compareReports: vi.fn().mockResolvedValue(discovered), run: vi.fn().mockRejectedValue(new Error('unused')), compareReport: vi.fn(async () => reportFixture('overview')), compareLines: vi.fn().mockResolvedValue(structuredClone(linesFixture) as CompareLines), compareLineMatches: vi.fn().mockResolvedValue({ session_ids: [] }) });

it('lists uppercase id and label from codes inside a disclosure, and nothing when empty', () => {
 const view = render(<CodeLegend codes={codes} />);
 fireEvent.click(screen.getByRole('button', { name: 'Code legend' }));
 expect(screen.getByText('GI').nextSibling?.textContent).toBe('Giving information');
 expect(screen.getByText('SR')).toBeTruthy();
 view.rerender(<CodeLegend codes={[]} />); expect(view.container.textContent).toBe('');
});
it('renders the API legend in the tabs and in Line view', async () => {
 const api = client();
 const view = render(<CompareApp api={api} runId="r1" state={parseCompareUrl('?run=r1&view=compare&tab=overview')} navigate={vi.fn()} />);
 expect(await screen.findByRole('button', { name: 'Code legend' })).toBeTruthy();
 view.rerender(<CompareApp api={api} runId="r1" state={parseCompareUrl('?run=r1&view=compare&tab=lines')} navigate={vi.fn()} />);
 expect(await screen.findByRole('button', { name: 'Code legend' })).toBeTruthy();
 expect(screen.getAllByRole('button', { name: 'Code legend' })).toHaveLength(1);
});
it('LineFilters code options match the API list', () => {
 render(<LineFilters state={{ view: 'compare', run: 'r1' }} sessionId="s" sessions={[]} codes={codes} differing={0} change={vi.fn()} />);
 for (const label of ['Human code', 'Prediction code']) expect([...(screen.getByLabelText(label) as HTMLSelectElement).options].map(o => o.value).filter(Boolean)).toEqual(['gi', 'sr', 'none']);
});
