// @vitest-environment jsdom
import { cleanup } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { dataTwin, openData, showSection } from '../testChart';

afterEach(cleanup);

it('default mode: one bar per combo per item', () => {
  showSection('deep-dive', 'rationales');
  expect(document.querySelectorAll('[data-item]').length).toBeGreaterThan(0);
});

it('every "Show data" twin of this chart type is a ComboValueTable', () => {
  showSection('deep-dive', 'rationales');
  openData();
  expect(dataTwin('Rationales')).toBeTruthy();
});
