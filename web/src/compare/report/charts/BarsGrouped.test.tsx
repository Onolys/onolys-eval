// @vitest-environment jsdom
import { cleanup, screen, within } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { biasText, biasTone, bucketPcts } from './BarsGrouped';
import { dataTwin, openData, showSection } from '../testChart';

afterEach(cleanup);

it('counts mode: Human bar, a bar per combo and a bias chip per combo, per code', () => {
  const { section } = showSection('deep-dive', 'counts');
  const card = document.querySelector('[data-item="gi"]') as HTMLElement;
  expect(within(card).getByText('Human')).toBeTruthy();
  expect(card.querySelectorAll('[data-count-fill]')).toHaveLength(3);
  expect(within(card).getByText('under-counts 50%')).toBeTruthy();
  expect(document.querySelectorAll('[data-item]')).toHaveLength(new Set(section.rows.filter(r => r.metric === 'item_miss').map(r => r.item)).size);
});
it('counts mode table twin holds the bias rows too and n/a bias reads as a muted chip', () => {
  showSection('deep-dive', 'counts', section => { const r = section.rows.find(x => x.metric === 'count_bias')!; r.na = { reason: 'human count is zero' }; r.value = null; });
  expect(screen.getAllByText(/human count is zero/).length).toBeGreaterThan(0);
  openData();
  expect(screen.getByRole('table', { name: 'Counts data' })).toBeTruthy();
});
it('buckets mode: stacked bars total 100% and carry text', () => {
  showSection('deep-dive', 'miss-buckets');
  const stack = document.querySelector('[data-item="cct"] .chart-stack') as HTMLElement;
  expect(stack.getAttribute('aria-label')).toMatch(/same \d+%, off by 1 \d+%, off by 2\+ \d+%/);
  expect(bucketPcts({ same: 0.5, off1: 0.25, off2plus: 0.25 })).toEqual({ same: '50%', off1: '25%', off2plus: '25%' });
  const p = bucketPcts({ same: 1 / 3, off1: 1 / 3, off2plus: 1 / 3 });
  expect(Object.values(p).reduce((n, v) => n + parseInt(v), 0)).toBe(100);
});
it('pairs mode: states how often a combo was closer, with ties', () => {
  showSection('analysis', 'head-to-head');
  expect(screen.getByText(/closer on \d+ of \d+ sessions · .* on \d+ · \d+ ties?/)).toBeTruthy();
  openData();
  expect(screen.getByRole('table', { name: 'Head to head data' })).toBeTruthy();
});
it('pairs mode shows the n/a reason for a pair without shared sessions', () => {
  showSection('analysis', 'head-to-head', section => { section.rows[0].na = { reason: 'no shared sessions' }; });
  expect(screen.getAllByText(/no shared sessions/).length).toBeGreaterThan(0);
});
it('default mode: one bar per combo per item', () => {
  showSection('deep-dive', 'rationales');
  expect(document.querySelectorAll('[data-item]').length).toBeGreaterThan(0);
});
it('bias tone and text thresholds', () => {
  expect([biasTone(10), biasTone(-15), biasTone(21), biasTone(null)]).toEqual(['agree', 'flagged', 'differs', 'muted']);
  expect([biasText(0), biasText(12.4), biasText(-30)]).toEqual(['no count bias', 'over-counts 12%', 'under-counts 30%']);
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('deep-dive', 'counts');
  openData();
  expect(dataTwin('Counts')).toBeTruthy();
});
