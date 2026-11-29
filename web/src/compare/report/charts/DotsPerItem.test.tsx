// @vitest-environment jsdom
import { cleanup, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, openData, showSection } from '../testChart';

afterEach(cleanup);

it('draws one dot plot per global with a human circle and one symbol per repeat, scaled by viewBox', () => {
  showSection('deep-dive', 'globals');
  const svgs = document.querySelectorAll('svg.chart-dot-svg');
  expect(svgs).toHaveLength(4);
  svgs.forEach(svg => { expect(svg.getAttribute('viewBox')).toMatch(/^0 0 \d+ \d+(\.\d+)?$/); expect(svg.hasAttribute('width')).toBe(false); });
  const card = document.querySelector('[data-item="cct"]') as HTMLElement;
  expect(card.querySelectorAll('[data-global-dot="human"]')).toHaveLength(2);
  expect(card.querySelectorAll('[data-global-dot="claude/synthetic-large/low"]')).toHaveLength(4); // 2 sessions x 2 repeats
  expect(screen.getAllByText(/miss 0 · ±1 100%/).length).toBeGreaterThan(0);
});
it('table twin lists each session, combo and the repeat ratings', () => {
  const { section } = showSection('deep-dive', 'globals');
  openData();
  const rows = screen.getByRole('table', { name: 'Global ratings data' }).querySelectorAll('tbody tr');
  expect(rows).toHaveLength(new Set(section.rows.map(r => `${r.item}|${r.session}`)).size); // one row per item and session, one column per combo
  expect(screen.getAllByText(/repeats 4, 4/).length).toBeGreaterThan(0);
});
it('gives the n/a reason when a combo has no ratings', () => {
  showSection('deep-dive', 'globals', section => {
    for (const r of section.rows.filter(x => x.metric === 'item_miss' && x.combo === 'openai/synthetic-mid/low')) { r.na = { reason: 'no paired sessions' }; r.value = null; }
  });
  expect(screen.getAllByText(/n\/a - no paired sessions/).length).toBeGreaterThan(0);
});
it('says so when there are no ratings at all', () => {
  showSection('deep-dive', 'globals', section => { section.rows = []; });
  expect(screen.getByText('No paired ratings for the selected combos.')).toBeTruthy();
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('deep-dive', 'globals');
  openData();
  expect(dataTwin('Global ratings')).toBeTruthy();
});
