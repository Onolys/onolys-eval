// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { LineTable } from './LineTable';
import type { CompareLineTable } from './compareApi';
import { reportFixture } from './testReports';

afterEach(cleanup);

const keys = ['a', 'b', 'c', 'd'];
const legend = keys.map((key, i) => ({
 combo: { ...reportFixture('overview').meta.combos[0], combo_key: key },
 letter: String.fromCharCode(65 + i),
 label: key,
}));
const scores = {
 a: { value: 0.75, aligned: 4 },
 b: { value: 0, aligned: 4 },
 c: { value: 1, aligned: 1 },
 d: { value: null, aligned: 0, na: { reason: 'no line-level output' } },
};
const data: CompareLineTable = { rows: [
 { session_id: 'saved/id', human: { aligned: 4 }, runs: scores },
 { session_id: 'another-id', human: { aligned: 1 }, runs: scores },
 { session_id: 'all', human: { aligned: 5 }, runs: scores },
] };
const state = { view: 'compare' as const, tab: 'lines', runs: keys, session: 'saved/id', turn: 't2' };

it('collapses the four-run comparison and marks the current session', () => {
 const view = render(<LineTable data={data} state={state} labels={{ 'saved/id': 'Saved session' }} legend={legend} navigate={vi.fn()} />);
 const toggle = screen.getByRole('button', { name: 'Agreement by session' });
 expect(toggle.getAttribute('aria-expanded')).toBe('false');
 fireEvent.click(toggle);
 const table = screen.getByRole('table', { name: 'Agreement by session' });
 expect(within(table).getAllByRole('columnheader').map(cell => cell.textContent)).toEqual(['Session', 'Human', 'Combo A', 'Combo B', 'Combo C', 'Combo D']);
 const row = within(table).getByRole('row', { name: /Saved session/ });
 expect(within(row).getAllByRole('cell').map(cell => cell.textContent)).toEqual(['Saved session', '4 lines', '75% 4 lines', '0% 4 lines', '100% 1 line', 'n/a no line output']);
 expect(within(row).getByRole('link').getAttribute('aria-current')).toBe('true');
 expect(within(table).getByRole('link', { name: 'another-id' }).getAttribute('aria-current')).toBeNull();
 expect(within(table).getByRole('link', { name: 'All' })).toBeTruthy();
 view.rerender(<LineTable data={data} state={{ ...state, session: 'all' }} legend={legend} navigate={vi.fn()} />);
 expect(within(table).getByRole('link', { name: 'All' }).getAttribute('aria-current')).toBe('true');
 fireEvent.click(toggle);
 expect(screen.queryByRole('table', { name: 'Agreement by session' })).toBeNull();
});

it('opens a session from any cell and uses a stable URL for the focusable session link', () => {
 const navigate = vi.fn();
 render(<LineTable data={data} state={state} labels={{ 'another-id': 'Second session' }} legend={legend} navigate={navigate} />);
 fireEvent.click(screen.getByRole('button', { name: 'Agreement by session' }));
 const row = screen.getByRole('row', { name: /Second session/ });
 const link = within(row).getByRole('link', { name: 'Second session' });
 const query = new URL(link.getAttribute('href')!, 'https://eval.example').searchParams;
 expect(query.get('session')).toBe('another-id');
 expect(query.has('turn')).toBe(false);
 fireEvent.click(within(row).getByText('75%'));
 expect(navigate).toHaveBeenLastCalledWith({ ...state, session: 'another-id', turn: undefined });
 fireEvent.click(row);
 expect(navigate).toHaveBeenCalledTimes(2);
 expect(navigate).toHaveBeenLastCalledWith({ ...state, session: 'another-id', turn: undefined });
 fireEvent.click(screen.getByRole('link', { name: 'All' }));
 expect(navigate).toHaveBeenCalledTimes(3);
 expect(navigate).toHaveBeenLastCalledWith({ ...state, session: 'all', turn: undefined });
});

it('hides the entire panel for missing human line labels', () => {
 render(<LineTable data={{ rows: [], missing: 'human' }} state={state} legend={legend} navigate={vi.fn()} />);
 expect(screen.queryByRole('button', { name: 'Agreement by session' })).toBeNull();
});
