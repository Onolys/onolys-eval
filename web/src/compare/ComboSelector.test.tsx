// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { reportFixture } from './testReports';
import { ComboSelector, pairedSessions } from './ComboSelector';
afterEach(cleanup);
const mk = (key: string, letter: string) => ({ letter, label: `${letter}-label`, combo: { combo_key: key, engine: 'e', model: null, tier: null, effort: null } });
const legend = [mk('a', 'A'), mk('b', 'B'), mk('c', 'C')];
const failed = [{ combo_key: 'c', code: 'invalid_parameters', runs: 2, all: true }];

it('shows Human as always on, toggles for each combo, and reflects the default selection', () => {
  render(<ComboSelector legend={legend} failed={failed} selected={['a', 'b']} paired={{ n: 2, of: 2 }} onChange={vi.fn()} />);
  const human = screen.getByRole('button', { name: /Human/ });
  expect(human.getAttribute('aria-pressed')).toBe('true');
  expect(human).toHaveProperty('disabled', true);
  expect(screen.getByRole('button', { name: /A-label/ }).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByRole('button', { name: /B-label/ }).getAttribute('aria-pressed')).toBe('true');
});
it('toggles combos on and off through onChange, keeping at least one selected', () => {
  const onChange = vi.fn();
  const view = render(<ComboSelector legend={legend} failed={[]} selected={['a']} paired={null} onChange={onChange} />);
  fireEvent.click(screen.getByRole('button', { name: /B-label/ }));
  expect(onChange).toHaveBeenLastCalledWith(['a', 'b']);
  expect(screen.getByRole('button', { name: /A-label/ })).toHaveProperty('disabled', true);
  view.rerender(<ComboSelector legend={legend} failed={[]} selected={['a', 'b']} paired={null} onChange={onChange} />);
  fireEvent.click(screen.getByRole('button', { name: /A-label/ }));
  expect(onChange).toHaveBeenLastCalledWith(['b']);
});
it('greys out and disables a failed combo with its error code, never selectable', () => {
  const onChange = vi.fn();
  render(<ComboSelector legend={legend} failed={failed} selected={['a']} paired={null} onChange={onChange} />);
  const button = screen.getByRole('button', { name: /C-label/ });
  expect(button).toHaveProperty('disabled', true);
  expect(button.getAttribute('aria-pressed')).toBe('false');
  expect(button.textContent).toContain('failed: invalid_parameters');
  fireEvent.click(button);
  expect(onChange).not.toHaveBeenCalled();
});
it('prints a paired chip as text and omits it without data', () => {
  const view = render(<ComboSelector legend={legend} failed={[]} selected={['a']} paired={{ n: 1, of: 5 }} onChange={vi.fn()} />);
  expect(screen.getByText('paired 1 of 5 sessions')).toBeTruthy();
  view.rerender(<ComboSelector legend={legend} failed={[]} selected={['a']} paired={null} onChange={vi.fn()} />);
  expect(screen.queryByText(/paired/)).toBeNull();
});
it('derives paired x of y from the selected non-failed combos count error cells', () => {
  const report = reportFixture('overview');
  const keys = report.meta.combos.map((c) => c.combo_key);
  const rows = report.sections.flatMap(section => section.rows).filter(row => row.metric === 'count_error');
  rows.find(row => row.combo === keys[0])!.n = 1; rows.find(row => row.combo === keys[0])!.of = 2;
  expect(pairedSessions(rows, keys)).toEqual({ n: 1, of: 2 });
  expect(pairedSessions(rows, [])).toBeNull();
});
it('shows display labels only, never combo ids, and is a labelled group', () => {
  render(<ComboSelector legend={legend} failed={[]} selected={['a']} paired={null} onChange={vi.fn()} />);
  expect(screen.getByRole('group', { name: 'Combos to compare' })).toBeTruthy();
  const chip = screen.getByRole('button', { name: /B-label/ });
  expect(chip.textContent).toBe('BB-label');
});
it('disables unselected chips at the max, keeps selected ones togglable', () => {
  const onChange = vi.fn();
  render(<ComboSelector legend={legend} failed={[]} selected={['a', 'b']} paired={null} max={2} onChange={onChange} />);
  expect(screen.getByRole('button', { name: /C-label/ })).toHaveProperty('disabled', true);
  fireEvent.click(screen.getByRole('button', { name: /A-label/ }));
  expect(onChange).toHaveBeenLastCalledWith(['b']);
});
it('prints the trim note when given', () => {
  render(<ComboSelector legend={legend} failed={[]} selected={['a']} paired={null} note="hidden here" onChange={vi.fn()} />);
  expect(screen.getByRole('status').textContent).toBe('hidden here');
});
