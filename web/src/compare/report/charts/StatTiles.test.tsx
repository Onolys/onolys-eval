// @vitest-environment jsdom
import { cleanup, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, openData, showSection } from '../testChart';

afterEach(cleanup);

it('shows n/a with the reason as a tile when there is no value', () => {
  showSection('analysis', 'baseline');
  expect(screen.getByText('Inter-rater agreement')).toBeTruthy();
  expect(screen.getByText('n/a')).toBeTruthy();
  expect(screen.getAllByText(/Needs a second human coder/).length).toBeGreaterThan(0);
});
it('shows a percent and n when there is a value', () => {
  showSection('analysis', 'baseline', section => { Object.assign(section.rows[0], { value: 0.82, n: 4, na: null }); });
  expect(screen.getByText('82%')).toBeTruthy();
  expect(screen.getByText('n=4')).toBeTruthy();
});
it('table twin has the row', () => {
  showSection('analysis', 'baseline');
  openData();
  expect(screen.getByRole('table', { name: 'Human baseline data' })).toBeTruthy();
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('analysis', 'baseline');
  openData();
  expect(dataTwin('Human baseline')).toBeTruthy();
});
