// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { MoreAnalysis } from './MoreAnalysis';
import { parseCompareUrl } from './compareUrl';
import { failAll, legendOf } from './report/testChart';
import { reportFixture } from './testReports';
afterEach(cleanup);
function show(data = reportFixture('analysis')) {
 const navigate = vi.fn();
 const view = render(<MoreAnalysis data={data} meta={data.meta} state={parseCompareUrl('?run=r1&view=compare&tab=more-analysis')} navigate={navigate} legend={legendOf(data)} api={createEvalApi('',vi.fn())} runId="r1"/>);
 return {navigate,view};
}
it('shows verdict, cost against count error and reliability by default; the rest sits behind verb toggles', () => {
 show();
 expect(screen.getByRole('heading',{level:2,name:'More analysis'})).toBeTruthy();
 for(const title of ['Verdict','Cost against count error','Reliability'])expect(screen.getByRole('heading',{level:3,name:title})).toBeTruthy();
 for(const label of ['Show head to head','Show count error by interview','Show error against session length','Show human baseline'])expect(screen.getByRole('button',{name:label}).getAttribute('aria-expanded')).toBe('false');
 expect(screen.queryByRole('heading',{level:3,name:'Head to head'})).toBeNull();
});
it('opens a toggled section and draws its chart', () => {
 show();
 fireEvent.click(screen.getByRole('button',{name:'Show human baseline'}));
 expect(screen.getByText('Inter-rater agreement')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Show error against session length'}));
 expect(document.querySelectorAll('[data-length-point]').length).toBeGreaterThan(0);
});
it('keeps a failed combo muted and never best in reliability, and out of the cost scatter', () => {
 const data=reportFixture('analysis'),bad=data.meta.combos[0].combo_key;failAll(data,bad);show(data);
 const table=screen.getByRole('table',{name:'Ranked combos'});
 expect(table.querySelector('.ui-row-danger')?.textContent).not.toContain('★ best');
 expect(document.querySelector(`[data-cost-point="${bad}"]`)).toBeNull();
 expect(screen.getAllByLabelText('Not plotted')[0].textContent).toContain('all runs failed: invalid_parameters');
});
