// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { DeepDive } from './DeepDive';
import { parseCompareUrl } from './compareUrl';
import reasoning from './fixtures/reasoning.json';
import { legendOf } from './report/testChart';
import { reportFixture } from './testReports';
import type { ReportCode } from './compareApi';
afterEach(cleanup);
const codes: ReportCode[] = ['question', 'affirm', 'gi', 'none', 'multi'].map(id => ({ id, label: id, definition: '' }));
const state = { ...parseCompareUrl('?runs=r1&view=compare&tab=deep-dive'), runs: reportFixture('deep-dive').meta.run_ids };
const client = () => ({ ...createEvalApi('', vi.fn()), compareReports: vi.fn().mockResolvedValue({evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'deep-dive',title:'Deep dive'},{id:'more-analysis',title:'More analysis'}],codes:[]}), run: vi.fn().mockRejectedValue(new Error('unused')), compareReport: vi.fn(async (_r: string[], id: string) => reportFixture(id as 'overview')), compareReasoning: vi.fn().mockResolvedValue(reasoning) });
function props(data = reportFixture('deep-dive')) { return { data, codes, meta: data.meta, state, navigate: vi.fn(), api: client(), legend: legendOf(data) }; }
const openCode = (code: string) => { fireEvent.click(screen.getByRole('button', { name: 'Show reasoning roll-up' })); fireEvent.click(screen.getByRole('button', { name: code })); };
const pages = (p: ReturnType<typeof props>) => {
  const group = reasoning.groups.find(g => g.code === 'question')!;
  p.api.compareReasoning.mockImplementation(async (_r: string[], o: { combo?: string; cursor?: string }) => o.combo !== p.data.meta.combos[0].combo_key ? { ...reasoning, groups: [], next_cursor: null } : o.cursor === 'page2' ? { ...reasoning, groups: [{ ...group, snippets: group.snippets.slice(1, 2) }], next_cursor: null } : { ...reasoning, groups: [{ ...group, snippets: group.snippets.slice(0, 1) }], next_cursor: 'page2' });
  return group;
};

it('draws the deep-dive report with a collapsed roll-up; reasoning loads only when a code is expanded', async () => {
  const p = props(); render(<DeepDive {...p} />);
  expect(screen.getByRole('heading', { level: 2, name: 'Deep dive' })).toBeTruthy();
  expect(screen.queryByRole('group', { name: 'Combos to compare' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'question' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Show reasoning roll-up' })); expect(p.api.compareReasoning).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'question' })); await act(async () => {});
  expect(p.api.compareReasoning).toHaveBeenCalledWith(p.state.runs, expect.objectContaining({ code: 'question' }), expect.any(AbortSignal));
  expect(p.api.compareReasoning.mock.calls.every(c => c[1].code === 'question')).toBe(true);
});
it('loads reasoning on demand, preserves verbatim and withheld text and follows cursors', async () => {
  const p = props(); const group = pages(p);
  render(<DeepDive {...p} />); openCode('question');
  expect(await screen.findByText('withheld')).toBeTruthy(); fireEvent.click(await screen.findByRole('button', { name: 'Load more' })); expect(await screen.findByText(group.snippets[1].rationale)).toBeTruthy();
  expect(p.api.compareReasoning).toHaveBeenLastCalledWith(p.state.runs, expect.objectContaining({ code: 'question', combo: p.data.meta.combos[0].combo_key, cursor: 'page2' }), expect.any(AbortSignal));
});
it('shows verified quotes without a withheld label when the evaluation has no rationales', async () => {
  const p = props();
  const key = p.data.meta.combos[0].combo_key;
  const group = reasoning.groups.find(g => g.code === 'question')!;
  const quote = 'What has helped?';
  const snippet = { ...group.snippets[0], quote, rationale: '', withheld: false };
  p.data.sections.forEach(section => { section.rows = section.rows.filter(row => row.metric !== 'rationale_count'); });
  p.api.compareReasoning.mockImplementation(async (_r: string[], o: { combo?: string }) => ({
    ...reasoning, groups: o.combo === key ? [{ code: 'question', snippets: [snippet] }] : [], next_cursor: null,
  }));

  render(<DeepDive {...p} />); openCode('question');
  const panel = within(screen.getByRole('region', { name: 'question A reasoning' }));
  expect((await panel.findByRole('blockquote')).textContent).toBe(quote);
  expect(panel.queryByText('withheld')).toBeNull();
  expect(panel.getByRole('heading', { name: 'A · n/a rationales' })).toBeTruthy();
});
it('shows the Human count and n for each code from the report', async () => {
  const p = props(); render(<DeepDive {...p} />); openCode('question');
  const row = p.data.sections.flatMap(s => s.rows).find(r => r.metric === 'item_miss' && r.item === 'question')!;
  const human = row.extra.paired_human as { value: number | null; n: number };
  expect(screen.getByText(`Count: ${human.value} · n=${human.n}`)).toBeTruthy();
  await act(async () => {});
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
  p.api.compareReasoning.mockImplementation(async (_r: string[], o: { combo?: string }) => o.combo ? { ...reasoning, groups: [], next_cursor: null } : { ...reasoning, groups: [{ code: 'affirm', snippets: [], human_notes: [note] }], next_cursor: null });
  render(<DeepDive {...p} />); openCode('affirm');
  expect((await screen.findByText(/Saved human note/)).textContent).toBe(note.note);
  expect(p.api.compareReasoning).toHaveBeenCalledWith(p.state.runs, expect.objectContaining({ code: 'affirm', combo: undefined }), expect.any(AbortSignal));
  expect(screen.getByText('syn-01 · t7')).toBeTruthy(); expect(screen.queryByText(/synthetic-s01/)).toBeNull();
});
it('lists the roll-up codes from the report codes, not from report rows, and leaves out none and multi', () => {
  const p = props(); p.data.sections.forEach(section => { section.rows = section.rows.filter(row => row.metric !== 'rationale_count'); });
  render(<DeepDive {...p} />); fireEvent.click(screen.getByRole('button', { name: 'Show reasoning roll-up' }));
  expect(['question', 'affirm', 'gi'].every(code => screen.queryByRole('button', { name: code }))).toBe(true);
  expect(screen.queryByRole('button', { name: 'none' })).toBeNull(); expect(screen.queryByRole('button', { name: 'multi' })).toBeNull();
});
it('shows no human reference and no charts for unlabelled runs', () => {
  const p = props(); p.data.meta.has_human = false; p.meta = p.data.meta;
  const view = render(<DeepDive {...p} />);
  expect(screen.getByText('no human reference')).toBeTruthy(); expect(view.container.querySelector('svg[role="img"]')).toBeNull(); expect(screen.queryByRole('group', { name: 'Combos to compare' })).toBeNull();
});
