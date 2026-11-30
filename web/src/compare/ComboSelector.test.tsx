// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ComboSelector } from './ComboSelector';
import { reportFixture } from './testReports';
afterEach(cleanup);
const template = reportFixture('overview').meta.combos[0];
const legend = ['a', 'b', 'c', 'd', 'e'].map((key, index) => ({
 letter: String.fromCharCode(65 + index), label: `model-${key}`, combo: { ...template, combo_key: key },
}));
const chip = (key: string) => screen.getByRole('button', { name: new RegExp(`model-${key}`) });

it('keeps Human on and prevents deselecting the final run', () => {
 const onChange = vi.fn();
 render(<ComboSelector legend={legend} failed={[]} selected={['a']} onChange={onChange} />);
 const human = screen.getByRole('button', { name: 'Human' });
 expect(human.getAttribute('aria-pressed')).toBe('true');
 expect(human).toHaveProperty('disabled', true);
 expect(chip('a').getAttribute('aria-pressed')).toBe('true');
 expect(chip('a')).toHaveProperty('disabled', true);
 fireEvent.click(chip('a'));
 expect(onChange).not.toHaveBeenCalled();
 fireEvent.click(chip('b'));
 expect(onChange).toHaveBeenCalledWith(['a', 'b']);
});

it('blocks a fifth run while allowing a selected run to be removed', () => {
 const onChange = vi.fn();
 render(<ComboSelector legend={legend} failed={[]} selected={['a', 'b', 'c', 'd']} onChange={onChange} />);
 expect(screen.getByRole('group', { name: 'Runs to compare' })).toBeTruthy();
 expect(chip('e')).toHaveProperty('disabled', true);
 fireEvent.click(chip('e'));
 expect(onChange).not.toHaveBeenCalled();
 fireEvent.click(chip('a'));
 expect(onChange).toHaveBeenCalledWith(['b', 'c', 'd']);
});

it('shows the failure on a selected run while allowing it to be removed', () => {
 const onChange = vi.fn();
 const failed = [{ combo_key: 'b', code: 'invalid_parameters', runs: 2, all: true }];
 render(<ComboSelector legend={legend} failed={failed} selected={['a', 'b']} onChange={onChange} />);
 expect(chip('b').textContent).toContain('failed: invalid_parameters');
 expect(chip('b').getAttribute('aria-pressed')).toBe('true');
 fireEvent.click(chip('b'));
 expect(onChange).toHaveBeenCalledWith(['a']);
});
