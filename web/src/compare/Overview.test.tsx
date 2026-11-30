// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { Overview } from './Overview';
import { parseCompareUrl } from './compareUrl';
import { failAll, legendOf } from './report/testChart';
import { reportFixture } from './testReports';
afterEach(cleanup);
function show(data = reportFixture('overview')) {
 const navigate = vi.fn();
 render(<Overview data={data} meta={data.meta} state={parseCompareUrl('?run=r1&view=compare')} navigate={navigate} legend={legendOf(data)} api={createEvalApi('',vi.fn())} runId="r1"/>);
 return navigate;
}
it('draws the overview report: leaderboard, verbatim verdict with n, heatmap collapsed behind a toggle',()=>{
 const data=reportFixture('overview');show(data);
 expect(screen.getByText(String(data.sections[1].rows[0].extra.text))).toBeTruthy();
 const table=screen.getByRole('table',{name:'Ranked combos'});
 expect(within(table).queryAllByRole('button')).toHaveLength(0);
 for(const name of ['Count error','Globals exact match','Line match accuracy','Line match macro F1','Fails','Cost','Time'])expect(within(table).getByRole('columnheader',{name})).toBeTruthy();
 expect(screen.getByText('Sessions have equal weight; repeats are averaged within each session.').className).toContain('ui-chart-caption');
 const toggle=screen.getByRole('button',{name:'Show metric heatmap'});expect(toggle.getAttribute('aria-expanded')).toBe('false');
 expect(screen.queryByRole('table',{name:'Metric heatmap'})).toBeNull();
 fireEvent.click(toggle);expect(screen.getByRole('table',{name:'Metric heatmap'})).toBeTruthy();
});
it('notes excluded failed combos and tints their rows',()=>{
 const data=reportFixture('overview');failAll(data,data.meta.combos[0].combo_key);show(data);
 expect(screen.getByText(/Excluded from best: A \(all runs failed: invalid_parameters\)/).className).toContain('text-muted-foreground');
 expect(screen.getByRole('table',{name:'Ranked combos'}).querySelector('.ui-row-danger')).toBeTruthy();
});
