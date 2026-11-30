// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { GlobalView } from './GlobalView';
import type { CompareGlobals, CompareLines, GlobalSession } from './compareApi';
import jevFixture from './fixtures/miti-jev.json';
import { reportFixture } from './testReports';

afterEach(cleanup);

const keys = ['a', 'b', 'c', 'd'];
const report = reportFixture('overview');
const legend = keys.map((key, index) => ({
 combo: { ...report.meta.combos[0], combo_key: key },
 letter: String.fromCharCode(65 + index),
 label: `Run ${key}`,
}));
const session: GlobalSession = {
 session_id: 's/1',
 human: { cct: 5, sst: 3, partnership: 4, empathy: 2 },
 runs: {
  a: [
   { repeat: 1, globals: { cct: 4 }, reasons: { cct: { evidence: [{ turn_id: 't2', quote: 'Change is possible.' }] } }, tips: [] },
   { repeat: 0, globals: { cct: 3, empathy: 4 }, reasons: {
    cct: { reason: 'Asked about change.', withheld: false, evidence: [{ turn_id: 't1', quote: 'What would you change?' }] },
    empathy: { reason: '', withheld: true, evidence: [] },
   }, tips: [{ rank: 1, title: 'Reflect first', item_id: 'sr', observation: 'Asked a question.',
    quote: { turn_id: 't1', start: 0, end: 22, text: 'What would you change?' },
    alternative: 'You want something to change.', why_it_matters: 'A reflection can deepen the discussion.' }] },
  ],
  b: [{ repeat: 0, globals: { cct: 2 }, reasons: {}, tips: [] }],
  c: [{ repeat: 0, globals: { cct: 1 }, reasons: {}, tips: [] }],
  d: [{ repeat: 0, globals: {}, reasons: {}, tips: [], na: { reason: 'no global output' } }],
 },
};
const data: CompareGlobals = { sessions: [session, { ...session, session_id: 's2', human: { cct: 1 }, runs: {} }] };
const labels = { 's/1': 'First interview', s2: 'Second interview' };
const meta = { ...report.meta, session_labels: labels, header: {
 ...report.meta.header, line_sessions: data.sessions.map(row => ({ session_id: row.session_id, matched_lines: 8 })),
} };

it('shows four run columns and the repeat scores, with verified reasons and saved tips below the table', () => {
 render(<GlobalView data={{ sessions: [session] }} meta={meta}
  state={{ view: 'compare', tab: 'global', runs: keys, session: 's/1' }} legend={legend} navigate={vi.fn()} />);
 expect(screen.getByLabelText('Session')).toHaveProperty('value', 's/1');
 const table = screen.getByRole('table', { name: 'Global scores' });
 expect(within(table).getAllByRole('columnheader').map(cell => cell.textContent))
  .toEqual(['Global', 'Human', 'Combo A', 'Combo B', 'Combo C', 'Combo D']);
 const row = within(table).getByRole('row', { name: /Cultivating change talk/ });
 expect(within(row).getAllByRole('cell').map(cell => cell.textContent))
  .toEqual(['Cultivating change talk', '5', '3 / 4', '2', '1', 'n/a']);
 expect(within(row).getByText('n/a').closest('td')?.getAttribute('title')).toContain('no global output');
 const reasons = screen.getByRole('region', { name: 'Reasons for Combo A' });
 expect(within(reasons).getByText('Asked about change.')).toBeTruthy();
 expect(within(reasons).getByText('What would you change?')).toBeTruthy();
 expect(within(reasons).getByText('Change is possible.')).toBeTruthy();
 expect(within(reasons).getAllByText('reason withheld')).toHaveLength(1);
 expect(within(reasons).getAllByText('Repeat 1').length).toBeGreaterThan(0);
 expect(within(reasons).getByText('Repeat 2')).toBeTruthy();
 const tips = screen.getByRole('region', { name: 'Tips for Combo A' });
 for (const text of ['1. Reflect first', 'sr', 'Asked a question.', 'What would you change?',
  'You want something to change.', 'A reflection can deepen the discussion.']) {
  expect(within(tips).getByText(text)).toBeTruthy();
 }
});

it('shows an unavailable first repeat and labels the two saved reasons with their original repeats', () => {
 const [third, second] = session.runs.a;
 const row = { ...session, runs: { a: [
  { repeat: 0, globals: {}, reasons: {}, tips: [], na: { reason: 'Run failed' } },
  { ...second, repeat: 1 }, { ...third, repeat: 2 },
  { repeat: 3, globals: {}, reasons: {}, tips: [], na: { reason: 'Run cancelled' } },
  { repeat: 4, globals: {}, reasons: {}, tips: [], na: { reason: 'No saved output' } },
 ] } };
 render(<GlobalView data={{ sessions: [row] }} meta={meta}
  state={{ view: 'compare', tab: 'global', runs: ['a'], session: 's/1', globals: 'cct' }}
  legend={legend} navigate={vi.fn()} />);
 const table = screen.getByRole('table', { name: 'Global scores' });
 const scores = within(table).getByText('n/a / 3 / 4 / n/a / n/a');
 expect(scores.closest('td')?.getAttribute('title')).toContain('n/a · Run failed / 3 / 4');
 expect(screen.getByText('Repeat 1 · n/a · Run failed')).toBeTruthy();
 expect(screen.getByText('Repeat 4 · n/a · Run cancelled')).toBeTruthy();
 expect(screen.getByText('Repeat 5 · n/a · No saved output')).toBeTruthy();

 const reasons = screen.getByRole('region', { name: 'Reasons for Combo A' });
 const secondReason = within(reasons).getByText('What would you change?').closest('article')!;
 const thirdReason = within(reasons).getByText('Change is possible.').closest('article')!;
 expect(within(secondReason).getByText('Repeat 2')).toBeTruthy();
 expect(within(thirdReason).getByText('Repeat 3')).toBeTruthy();
 const tips = screen.getByRole('region', { name: 'Tips for Combo A' });
 expect(within(tips).getByText('Repeat 2')).toBeTruthy();
});

it('shows one matrix row per session with a score column for each selected global', () => {
 render(<GlobalView data={data} meta={meta}
  state={{ view: 'compare', tab: 'global', runs: ['a', 'd'], session: 'all', globals: 'cct,empathy' }}
  legend={legend} navigate={vi.fn()} />);
 const table = screen.getByRole('table', { name: 'Global scores by session' });
 expect(within(table).getAllByRole('columnheader').map(cell => cell.textContent))
  .toEqual(['Session', 'Cultivating change talk', 'Empathy']);
 const rows = within(table).getAllByRole('row').slice(1);
 expect(rows).toHaveLength(2);
 const [firstSession, changeTalk, empathy] = within(rows[0]).getAllByRole('cell');
 expect(firstSession.textContent).toBe('First interview');
 expect(within(changeTalk).getByText('Human: 5')).toBeTruthy();
 expect(within(changeTalk).getByText('Combo A: 3 / 4')).toBeTruthy();
 expect(within(changeTalk).getByText('Combo D: n/a').getAttribute('title')).toContain('no global output');
 expect(within(empathy).getByText('Human: 2')).toBeTruthy();
 expect(within(empathy).getByText('Combo A: 4 / n/a').getAttribute('title')).toContain('No saved score for this global');
 const [secondSession, , secondEmpathy] = within(rows[1]).getAllByRole('cell');
 expect(secondSession.textContent).toBe('Second interview');
 expect(within(secondEmpathy).getByText('Human: n/a').getAttribute('title')).toContain('No human rating');
 expect(within(secondEmpathy).getByText('Combo A: n/a').getAttribute('title')).toContain('No saved output');
});

it('lists session scores first and expands only the selected session details', () => {
 const navigate = vi.fn();
 render(<GlobalView data={data} meta={meta}
  state={{ view: 'compare', tab: 'global', runs: ['a'], session: 'all', globals: 'cct' }} legend={legend} navigate={navigate} />);
 const table = screen.getByRole('table', { name: 'Global scores by session' });
 expect(within(table).getAllByRole('columnheader').map(cell => cell.textContent))
  .toEqual(['Session', 'Cultivating change talk']);
 expect(within(table).queryByText('Empathy')).toBeNull();
 const first = screen.getByRole('button', { name: 'Show details for First interview' });
 const second = screen.getByRole('button', { name: 'Show details for Second interview' });
 expect(first.getAttribute('aria-expanded')).toBe('false');
 expect(second.getAttribute('aria-expanded')).toBe('false');
 expect(screen.queryByText('Asked about change.')).toBeNull();
 fireEvent.click(first);
 expect(screen.getByText('Asked about change.')).toBeTruthy();
 expect(screen.getByText('1. Reflect first')).toBeTruthy();
 expect(screen.queryByText('reason withheld')).toBeNull();
 expect(second.getAttribute('aria-expanded')).toBe('false');
 fireEvent.change(screen.getByLabelText('Session'), { target: { value: 's2' } });
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ session: 's2', globals: 'cct' }));
 fireEvent.click(screen.getByRole('button', { name: 'Empathy' }));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ session: 'all', globals: 'cct,empathy' }));
 expect(screen.getByRole('button', { name: 'Cultivating change talk' })).toHaveProperty('disabled', true);
});

it.each([2, 3])('keeps the human rating and first of %i runs visible at medium widths', count => {
 render(<GlobalView data={{ sessions: [session] }} meta={meta}
  state={{ view: 'compare', tab: 'global', runs: keys.slice(0, count), session: 's/1' }}
  legend={legend} navigate={vi.fn()} />);
 const table = screen.getByRole('table', { name: 'Global scores' });
 const headers = within(table).getAllByRole('columnheader');
 expect(headers.map(header => header.textContent)).toEqual(['Global', 'Human', ...legend.slice(0, count).map(({ letter }) => `Combo ${letter}`)]);
 expect(headers.map(header => header.classList.contains('ui-col-low'))).toEqual([
  false, false, false, ...Array<boolean>(count - 1).fill(true),
 ]);
});

it('shows saved Jev global scores without reasons or tips', () => {
 const [combo] = (jevFixture.lines as CompareLines).combos;
 const [session] = jevFixture.globals.sessions;
 const jevLegend = [{ combo, letter: 'A', label: combo.label }];
 const jevMeta = { ...meta, session_labels: jevFixture.lines.session_labels };
 render(<GlobalView data={jevFixture.globals} meta={jevMeta}
  state={{ view: 'compare', tab: 'global', runs: [combo.combo_key], session: session.session_id }}
  legend={jevLegend} navigate={vi.fn()} />);

 const table = screen.getByRole('table', { name: 'Global scores' });
 const rows = within(table).getAllByRole('row').slice(1);
 expect(rows.map(row => within(row).getAllByRole('cell').at(-1)?.textContent))
  .toEqual(['2', '3', '4', '5']);
 expect(screen.queryByRole('region', { name: /Reasons|Tips/ })).toBeNull();
 expect(screen.queryByRole('button', { name: /Reasons|Tips/ })).toBeNull();
});
