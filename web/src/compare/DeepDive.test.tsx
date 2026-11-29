// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { DeepDive } from './DeepDive';
import { CompareApp } from './CompareApp';
import { parseCompareUrl } from './compareUrl';
import reasoning from './fixtures/reasoning.json';
import { failAll, legendOf } from './report/testChart';
import type { ReportRow } from './report/types';
import { reportFixture } from './testReports';
afterEach(cleanup);
const state = parseCompareUrl('?run=r1&view=compare&tab=deep');
const countError = (): ReportRow[] => reportFixture('overview').sections[0].rows.filter(r => r.metric === 'count_error');
const client = () => ({ ...createEvalApi('', vi.fn()), compareReports: vi.fn().mockResolvedValue([{id:'overview',title:'Overview'},{id:'deep-dive',title:'Deep dive'},{id:'analysis',title:'More analysis'}]), run: vi.fn().mockRejectedValue(new Error('unused')), compareReport: vi.fn(async (_r: string, id: string) => reportFixture(id as 'overview')), compareReasoning: vi.fn().mockResolvedValue(reasoning) });
function props(data = reportFixture('deep-dive')) { return { data, meta: data.meta, countError: countError(), state, runId: 'r1', navigate: vi.fn(), api: client(), legend: legendOf(data) }; }
const openCode = (code: string) => { fireEvent.click(screen.getByRole('button', { name: 'Show reasoning roll-up' })); fireEvent.click(screen.getByRole('button', { name: code })); };
const pages = (p: ReturnType<typeof props>) => {
  const group = reasoning.groups.find(g => g.code === 'question')!;
  p.api.compareReasoning.mockImplementation(async (_r: string, o: { combo?: string; cursor?: string }) => o.combo !== p.data.meta.combos[0].combo_key ? { ...reasoning, groups: [], next_cursor: null } : o.cursor === 'page2' ? { ...reasoning, groups: [{ ...group, snippets: group.snippets.slice(1, 2) }], next_cursor: null } : { ...reasoning, groups: [{ ...group, snippets: group.snippets.slice(0, 1) }], next_cursor: 'page2' });
  return group;
};

it('draws the deep-dive report with the combo picker and a collapsed roll-up; reasoning loads only when a code is expanded', async () => {
  const p = props(); render(<DeepDive {...p} />);
  expect(screen.getByRole('heading', { level: 2, name: 'Deep dive' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Human' })).toHaveProperty('disabled', true);
  expect(screen.getAllByText('under-counts 50%')[0]).toBeTruthy();
  expect(screen.getByText('paired 2 of 2 sessions', { exact: false })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'question' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Show reasoning roll-up' })); expect(p.api.compareReasoning).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'question' })); await act(async () => {});
  expect(p.api.compareReasoning).toHaveBeenCalledWith('r1', expect.objectContaining({ code: 'question' }), expect.any(AbortSignal));
  expect(p.api.compareReasoning.mock.calls.every(c => c[1].code === 'question')).toBe(true);
});
it('loads reasoning on demand, preserves verbatim and withheld text and follows cursors', async () => {
  const p = props(); const group = pages(p);
  render(<DeepDive {...p} />); openCode('question');
  expect(await screen.findByText('withheld')).toBeTruthy(); fireEvent.click(await screen.findByRole('button', { name: 'Load more' })); expect(await screen.findByText(group.snippets[1].rationale)).toBeTruthy();
  expect(p.api.compareReasoning).toHaveBeenLastCalledWith('r1', expect.objectContaining({ code: 'question', combo: p.data.meta.combos[0].combo_key, cursor: 'page2' }), expect.any(AbortSignal));
});
it('keeps loaded reasoning pages when a code is collapsed and reopened', async () => {
  const p = props(); const group = pages(p);
  render(<DeepDive {...p} />); openCode('question');
  fireEvent.click(await screen.findByRole('button', { name: 'Load more' })); expect(await screen.findByText(group.snippets[1].rationale)).toBeTruthy();
  const calls = p.api.compareReasoning.mock.calls.length;
  fireEvent.click(screen.getByRole('button', { name: 'question' })); expect(screen.queryByText(group.snippets[1].rationale)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'question' })); await act(async () => {});
  expect(p.api.compareReasoning).toHaveBeenCalledTimes(calls); expect(screen.getByText(group.snippets[1].rationale)).toBeTruthy();
});
it('fetches reasoning for a combo even when its rationale count is zero (the report omits zeros)', async () => {
  const p = props(); const key = p.data.meta.combos[0].combo_key;
  p.data.sections.flatMap(s => s.rows).filter(r => r.metric === 'rationale_count' && r.item === 'question' && r.combo === key).forEach(r => { r.value = 0; });
  render(<DeepDive {...p} />); openCode('question'); await act(async () => {});
  expect(p.api.compareReasoning.mock.calls.some(c => c[1].combo === key)).toBe(true);
});
it('loads Human gold notes without a combo filter and labels them with the dataset session name', async () => {
  const p = props(); p.data.meta.session_labels = { 'synthetic-s01': 'syn-01' }; p.meta = p.data.meta;
  const note = { session_id: 'synthetic-s01', turn_id: 't7', note: 'Saved human note.\nSecond line.' };
  p.api.compareReasoning.mockImplementation(async (_r: string, o: { combo?: string }) => o.combo ? { ...reasoning, groups: [], next_cursor: null } : { ...reasoning, groups: [{ code: 'affirm', snippets: [], human_notes: [note] }], next_cursor: null });
  render(<DeepDive {...p} />); openCode('affirm');
  expect((await screen.findByText(/Saved human note/)).textContent).toBe(note.note);
  expect(p.api.compareReasoning).toHaveBeenCalledWith('r1', expect.objectContaining({ code: 'affirm', combo: undefined }), expect.any(AbortSignal));
  expect(screen.getByText('syn-01 · t7')).toBeTruthy(); expect(screen.queryByText(/synthetic-s01/)).toBeNull();
});
it('shows no human reference and no charts for unlabelled runs, but keeps the picker', () => {
  const p = props(); p.data.meta.has_human = false; p.meta = p.data.meta;
  const view = render(<DeepDive {...p} />);
  expect(screen.getByText('no human reference')).toBeTruthy(); expect(view.container.querySelector('svg[role="img"]')).toBeNull(); expect(screen.getByRole('group', { name: 'Combos to compare' })).toBeTruthy();
});
it('greys an all-failed combo in the picker and leaves it out of the dot plots', () => {
  const p = props(), bad = p.data.meta.combos[1].combo_key; failAll(p.data, bad); p.meta = p.data.meta;
  const view = render(<DeepDive {...p} />);
  expect(screen.getByRole('button', { name: /B · .*failed: invalid_parameters/ })).toHaveProperty('disabled', true);
  expect(view.container.querySelectorAll(`[data-global-dot="${bad}"]`).length).toBe(0);
  expect(view.container.querySelectorAll(`[data-global-dot="${p.data.meta.combos[0].combo_key}"]`).length).toBeGreaterThan(0);
});
it('defaults to the three best available Count errors, refetches picker changes and caches effective subsets', async () => {
  const ov = reportFixture('overview'), original = ov.meta.combos[0];
  ov.meta.combos = Array.from({ length: 5 }, (_, i) => ({ ...original, combo_key: `c${i}` }));
  const base = ov.sections[0].rows.find(r => r.metric === 'count_error')!;
  ov.sections[0].rows = ov.meta.combos.map((c, i) => ({ ...base, combo: c.combo_key, value: [9, 1, 2, 3, 0][i], na: i === 4 ? { reason: 'unavailable' } : null }));
  const api = { ...client(), compareReport: vi.fn(async (_r: string, id: string) => (id === 'overview' ? ov : { ...reportFixture('deep-dive'), meta: ov.meta })) }; const navigate = vi.fn();
  const view = render(<CompareApp api={api} runId="r1" state={state} navigate={navigate} />); await act(async () => {});
  expect(api.compareReport).toHaveBeenLastCalledWith('r1', 'deep-dive', { combos: ['c1', 'c2', 'c3'] }, expect.any(AbortSignal));
  fireEvent.click(screen.getByRole('button', { name: /^A ·/})); expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({ combos: ['c1', 'c2', 'c3', 'c0'] }));
  view.rerender(<CompareApp api={api} runId="r1" state={{ ...state, combos: ['c1', 'c2', 'c3', 'c0'] }} navigate={navigate} />); await act(async () => {});
  expect(api.compareReport.mock.calls.filter(c => c[1] === 'deep-dive')).toHaveLength(2);
  view.rerender(<CompareApp api={api} runId="r1" state={{ ...state, combos: ['c1', 'c2', 'c3'] }} navigate={navigate} />); await act(async () => {});
  expect(api.compareReport.mock.calls.filter(c => c[1] === 'deep-dive')).toHaveLength(2);
});
