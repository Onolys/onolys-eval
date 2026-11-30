// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, failAll, openData, showSection } from '../testChart';

afterEach(cleanup);

it('frontier: plots priced combos with shape markers and flags the frontier', () => {
  showSection('analysis', 'frontier');
  const points = document.querySelectorAll('[data-cost-point]');
  expect(points.length).toBeGreaterThan(0);
  points.forEach(p => expect(p.getAttribute('data-shape')).toBeTruthy());
  expect(document.querySelectorAll('[data-frontier="true"]').length).toBeGreaterThan(0);
  expect(screen.getByRole('img', { name: 'Cost vs accuracy scatter' })).toBeTruthy();
});
it('frontier: unpriced combos are listed with the reason, never plotted at $0', () => {
  showSection('analysis', 'frontier', section => {
    const r = section.rows.find(x => x.metric === 'frontier')!;
    r.value = null; r.na = { reason: 'no price for x' }; r.extra = { ...r.extra, status: 'unpriced' };
  });
  expect(screen.getByLabelText('Not plotted').textContent).toContain('no price for x');
  expect(document.querySelectorAll('[data-cost-point]').length).toBeLessThan(2);
});
it('frontier table twin carries the status', () => {
  showSection('analysis', 'frontier');
  openData();
  expect(screen.getByRole('table', { name: 'Cost against count error data' }).textContent).toMatch(/points|dominated/);
});
it('error vs length: one series per combo, a Turns/Words switch re-places the points', () => {
  showSection('analysis', 'error-vs-length');
  const point = document.querySelector('[data-length-point]') as SVGElement;
  expect(point.getAttribute('data-x')).toMatch(/^\d+$/);
  const turns = point.getAttribute('data-x');
  fireEvent.click(screen.getByRole('button', { name: 'Words' }));
  expect((document.querySelector('[data-length-point]') as SVGElement).getAttribute('data-x')).not.toBe(turns);
  expect(document.querySelectorAll('[data-length-series]').length).toBeGreaterThan(0);
});
it('error vs length: failed combos are listed, not plotted', () => {
  const { report } = showSection('analysis', 'error-vs-length', (_s, report) => failAll(report, report.meta.combos[1].combo_key));
  expect(screen.getByLabelText('Not plotted').textContent).toContain('all runs failed: invalid_parameters');
  expect(document.querySelector(`[data-length-series="${report.meta.combos[1].combo_key}"]`)).toBeNull();
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('analysis', 'frontier');
  openData();
  expect(dataTwin('Cost against count error')).toBeTruthy();
});
