// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { cleanup, fireEvent, render, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { History } from '../Runs';
import { Overview } from './Overview';
import { DeepDive } from './DeepDive';
import { MoreAnalysis } from './MoreAnalysis';
import { GlobalView } from './GlobalView';
import { LineView } from './LineView';
import { LineTable } from './LineTable';
import { LaneTable } from './line/LaneTable';
import type { CompareGlobals, CompareLines, ModelLane } from './compareApi';
import lines from './fixtures/lines.json';
import { reportFixture } from './testReports';
import { ComboValueTable } from './report/ComboValueTable';
import { pivotRows } from './report/helpers';
import type { ReportRow } from './report/types';

afterEach(cleanup);
const css = (file: string) => readFileSync(new URL(file, import.meta.url), 'utf8');
const styles = ['compare.css', 'report/charts.css', 'deepDive.css', 'lineView.css'].map(css).join('\n');
const sheet = document.createElement('style');
sheet.textContent = styles;
document.head.append(sheet);

// jsdom does not lay out pages. Verify the actual CSS breakpoint contract and
// semantic scroll/chart structure; the owner's browser check verifies pixels.
it.each([320, 768, 1280])('retains accessible chart/table structure at the %ipx breakpoint', width => {
 Object.defineProperty(window, 'innerWidth', { value: width, configurable: true });
 const overview = reportFixture('overview'), deep = reportFixture('deep-dive'), analysis = reportFixture('analysis');
 const props = {
  meta: overview.meta, countError: overview.sections[0].rows, state: { view: 'compare' as const, runs: overview.meta.run_ids }, navigate: vi.fn(),
  api: { ...createEvalApi('', vi.fn()), compareReasoning: vi.fn().mockResolvedValue({ groups: [], next_cursor: null }) },
  legend: overview.meta.combos.map((combo, index) => ({ combo, letter: String.fromCharCode(65 + index), label: combo.combo_key })),
 };
 const view = render(<>
  <Overview {...props} data={overview}/>
  <DeepDive {...props} codes={[]} data={deep}/>
  <MoreAnalysis {...props} data={analysis}/>
  <LineView {...props} codes={[]} data={lines as CompareLines}/>
 </>);
 // Every remaining scroll region (Overview/MoreAnalysis/LineView) must stay named and keyboard-focusable.
 view.container.querySelectorAll('[role="region"]').forEach(region => {
  expect(region.getAttribute('aria-label')).toBeTruthy();
  expect(region.getAttribute('tabindex')).toBe('0');
 });
 // Deep dive cards use the shared ui ChartFrame: titled section, one-sentence caption, table twin collapsed behind "Show data".
 const deepRoot = view.container.querySelector('.deep-dive') as HTMLElement;
 const cards = deepRoot.querySelectorAll('.ui-chart-frame');
 expect(cards.length).toBeGreaterThanOrEqual(3); // one card per report section
 cards.forEach(card => {
  expect(card.querySelector('h3')?.id).toBe(card.getAttribute('aria-labelledby'));
    const twin = card.querySelector('.ui-disclosure-toggle');
  expect(twin?.textContent).toMatch(/Show data/);
  expect(twin?.getAttribute('aria-expanded')).toBe('false');
  expect(card.querySelector('.ui-chart-data')).toBeNull(); // twin not rendered until opened (no hidden wide tables)
 });
 // Global ratings is a table (Human and combo columns), not an SVG dot plot.
 expect(deepRoot.querySelectorAll('svg[role="img"]')).toHaveLength(0);
 expect(within(deepRoot).getByRole('table', { name: 'Global ratings' })).toBeTruthy();
 // Cards stack to one column at the breakpoint.
 expect(styles).toMatch(/@media \(max-width: 760px\)[^]*\.chart-bars-grid[^{]*\{\s*grid-template-columns:\s*minmax\(0, 1fr\)/);
 expect(styles).not.toMatch(/overflow-x\s*:\s*(auto|scroll)/);
 // Heatmap is collapsed by default (opened by toggle); the leaderboard is a DataTable with no scroll region.
 expect(view.container.querySelector('.chart-grid')).toBeNull();
 const media = [...sheet.sheet!.cssRules].filter((rule): rule is CSSMediaRule => rule.type === CSSRule.MEDIA_RULE);
 expect(media.some(rule => rule.conditionText.replaceAll(' ', '') === '(max-width:760px)')).toBe(true);
 expect(width <= 760).toBe(width === 320);
 // Line view: fixed-layout lane table that wraps (no scroll region), stacked cards at <=760px, no pixel widths.
 const lineView = view.container.querySelector('.line-view') as HTMLElement;
 expect(lineView.querySelector('.line-lanes table')).toBeTruthy();
 expect(lineView.querySelector('.line-lanes [role="region"], .line-lanes .table-scroll')).toBeNull();
 expect(lineView.querySelector('.line-lanes td.line-verbatim, .line-lanes [data-transcript]')).toBeTruthy();
 const lineCss = css('lineView.css');
 expect(lineCss).toMatch(/\.line-view \.line-lanes table\s*\{[^}]*table-layout:\s*fixed/);
 expect(lineCss).toMatch(/\.line-view \.line-lanes table\s*\{[^}]*width:\s*100%/);
 expect(lineCss).toMatch(/@media \(max-width: 760px\)\s*\{[\s\S]*\.line-view \.line-lanes tr[^{]*\{[^}]*display:\s*block/);
 expect(lineCss).toMatch(/td\[data-label\]::before/);
 expect(lineCss).not.toMatch(/\.line-view thead th:nth-child/); // column widths are scoped to the lane table only
 expect(lineCss).toMatch(/\.line-view \.line-lanes thead th:nth-child\(1\)/);
 expect(lineView.querySelectorAll('.line-lanes thead th .ui-combo-tag').length).toBeGreaterThan(0);
 expect(lineView.querySelector('.line-lanes td[data-label^="Combo "]')).toBeTruthy();
 // Turns/Words toggle must reset the global white-on-primary button colour so the unpressed segment is readable.
 // Turns/Words toggle must reset the global white-on-primary button colour so the unpressed segment is readable.
 expect(css('report/charts.css')).toMatch(/\.chart-toggle\s*\{[^}]*margin:\s*0[^}]*min-height:\s*0[^}]*color:\s*var\(--foreground/);
 expect(lineCss).not.toMatch(/overflow(-x)?\s*:\s*(auto|scroll)/);
 // Wide content wraps inside its container, not a fixed pixel width on a page.
 expect(styles).not.toMatch(/(?:^|[;{])\s*width:\s*\d+px/);
 expect(view.container.querySelector('[style*="width: 320px"], [style*="width: 768px"], [style*="width: 1280px"]')).toBeNull();
});

// ComboValueTable with 4 combo columns (design rule 1). jsdom has no layout: assert the priority classes it renders and the 1000/760 rules in the shipped common CSS.
it('ComboValueTable: 4 combos keep item + first combo, mark the other combos low, and the shipped CSS hides them at 1000px and stacks cards at 760px', () => {
 const keys = ['a/x/low', 'b/x/low', 'c/x/low', 'd/x/low'];
 const legend = keys.map((key, i) => ({ combo: { ...reportFixture('overview').meta.combos[0], combo_key: key }, letter: String.fromCharCode(65 + i), label: key }));
 const rows: ReportRow[] = keys.map((combo, i) => ({ metric: 'macro_f1', combo, item: null, session: null, value: 0.5 + i / 10, n: 3, of: 3, repeats: 1, na: null, best: false, extra: {} }));
 const view = render(<ComboValueTable spec={pivotRows(rows, legend, { itemHeader: 'Metric' })} combos={legend} ariaLabel="Four combos" />);
 const heads = [...view.container.querySelectorAll('thead th')];
 expect(heads.map(h => h.textContent?.trim())).toEqual(['Metric', 'A', 'B', 'C', 'D']);
 expect(heads.map(h => h.classList.contains('ui-col-low'))).toEqual([false, false, true, true, true]);
 const cells = [...view.container.querySelectorAll('tbody tr:first-child td')];
 expect(cells.map(c => c.classList.contains('ui-col-low'))).toEqual([false, false, true, true, true]);
 expect(cells.every(c => c.getAttribute('data-label'))).toBe(true);
 const base = readFileSync(resolve(process.cwd(), 'node_modules/@onolys/common/dist/base.css'), 'utf8');
 expect(base).toMatch(/@media \(max-width: 1000px\)\s*\{\s*\.ui-table \.ui-col-low\s*\{\s*display:\s*none/);
 expect(base).toMatch(/@media \(max-width: 760px\)\s*\{[^]*\.ui-table tr[^{]*\{[^}]*\}[^]*td::before\s*\{\s*content:\s*attr\(data-label\)/);
 expect(base).toMatch(/\.ui-table td\.ui-col-low\s*\{\s*display:\s*grid/);
});

it('Run history keeps its core columns visible and uses the shared 1000px and 760px breakpoints', async () => {
 const api = createEvalApi('', vi.fn<typeof fetch>(async () => new Response(JSON.stringify({ runs: [{
  run_id: 'r1', launch_id: 'launch', status: 'done', created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'sample', session_ids: ['s1'] },
  engine: 'miti', combo: { model: 'claude', tier: 'sonnet', effort: 'low' }, combo_key: 'claude/sonnet/low',
  session_count: 1, session_set_hash: 'hash', repeats: 1, engine_version: 5, engine_git_sha: 'engine-sha', eval_git_sha: 'eval-sha',
  total_units: 1, completed_units: 1, done_units: 1, failed_units: 0, cancelled_units: 0,
  usage: { input_tokens: 10, output_tokens: 4 }, cost_usd_est: 0.012, unpriced_units: 0,
 }] }))));
 const view = render(<History api={api} />);
 const table = await view.findByRole('table', { name: 'Run history' });
 const heads = within(table).getAllByRole('columnheader');
 expect(heads.map(head => head.textContent)).toEqual(['Select', 'Date', 'Dataset', 'Sessions', 'Evaluation type', 'Model / tier', 'Settings', 'Engine version', 'Status', 'Failures', 'Cost', 'Actions']);
 const lowPriority = ['Dataset', 'Settings', 'Engine version', 'Failures', 'Cost'];
 expect(heads.filter(head => head.classList.contains('ui-col-low')).map(head => head.textContent)).toEqual(lowPriority);
 const cells = within(table).getAllByRole('cell');
 expect(cells.filter(cell => cell.classList.contains('ui-col-low')).map(cell => cell.getAttribute('data-label'))).toEqual(lowPriority);
 expect(cells.every(cell => cell.getAttribute('data-label'))).toBe(true);
 expect(heads.reduce((sum, head) => sum + Number.parseFloat(head.style.width), 0)).toBe(100);
 expect(view.queryByRole('region')).toBeNull();
 const base = readFileSync(resolve(process.cwd(), 'node_modules/@onolys/common/dist/base.css'), 'utf8');
 expect(base).toMatch(/@media \(max-width: 1000px\)\s*\{\s*\.ui-table \.ui-col-low\s*\{\s*display:\s*none/);
 expect(base).toMatch(/@media \(max-width: 760px\)\s*\{[^]*\.ui-table tr[^{]*\{[^}]*\}[^]*td::before\s*\{\s*content:\s*attr\(data-label\)/);
 const historyStyles = css('../runs.css');
 expect(historyStyles).toMatch(/\.history \.ui-table thead \{[^}]*clip-path: none/);
 expect(historyStyles).toMatch(/@media \(max-width: 760px\)\s*\{\s*\.history \.ui-table td\.ui-col-low\s*\{\s*display:\s*none/);
});

const fourRuns = ['r1', 'r2', 'r3', 'r4'];
const meta = reportFixture('overview').meta;
const fourRunLegend = fourRuns.map((key, i) => ({
 combo: { ...meta.combos[0], combo_key: key },
 letter: String.fromCharCode(65 + i),
 label: key,
}));
const fourRunState = { view: 'compare' as const, runs: fourRuns };

function expectScoreTableColumns(table: HTMLElement, core: string[]) {
 const heads = within(table).getAllByRole('columnheader');
 const low = ['Combo B', 'Combo C', 'Combo D'];
 expect(heads.filter(head => !head.classList.contains('ui-col-low')).map(head => head.textContent)).toEqual(core);
 expect(heads.filter(head => head.classList.contains('ui-col-low')).map(head => head.textContent)).toEqual(low);
 for (const row of within(table).getAllByRole('row').slice(1)) {
  const cells = within(row).getAllByRole('cell');
  expect(cells.map(cell => cell.getAttribute('data-label'))).toEqual([...core, ...low]);
  expect(cells.filter(cell => cell.classList.contains('ui-col-low')).map(cell => cell.getAttribute('data-label'))).toEqual(low);
 }
 expect(table.classList.contains('ui-table')).toBe(true);
}

const globalData: CompareGlobals = { sessions: [{
 session_id: 's1', human: { cct: 5, empathy: 4 },
 runs: Object.fromEntries(fourRuns.map((key, i) => [key, [{ repeat: 0, globals: { cct: i + 1, empathy: 4 - i }, reasons: {}, tips: [] }]])),
}] };

it('applies the shared responsive columns to a single session with four runs', () => {
 const view = render(<GlobalView data={globalData} meta={meta} legend={fourRunLegend} navigate={vi.fn()}
  state={{ ...fourRunState, tab: 'global', session: 's1', globals: 'cct' }} />);
 expectScoreTableColumns(view.getByRole('table', { name: 'Global scores' }), ['Global', 'Human', 'Combo A']);
 expect(view.queryByRole('region')).toBeNull();
});

it('hides secondary scores inside each global at medium widths and keeps every score in the mobile cards', () => {
 const view = render(<GlobalView data={globalData} meta={meta} legend={fourRunLegend} navigate={vi.fn()}
  state={{ ...fourRunState, tab: 'global', session: 'all', globals: 'cct,empathy' }} />);
 const table = view.getByRole('table', { name: 'Global scores by session' });
 expect(table.classList.contains('ui-table')).toBe(true);
 const [, ...globals] = within(table).getAllByRole('cell');
 expect(globals.map(cell => cell.getAttribute('data-label'))).toEqual(['Cultivating change talk', 'Empathy']);
 for (const cell of globals) {
  expect(within(cell).getByText(/^Human:/).classList.contains('global-matrix-score-low')).toBe(false);
  expect(within(cell).getByText(/^Combo A:/).classList.contains('global-matrix-score-low')).toBe(false);
  expect([...cell.querySelectorAll('.global-matrix-score-low')].map(score => score.textContent?.split(':')[0]))
   .toEqual(['Combo B', 'Combo C', 'Combo D']);
 }
 expect(css('compare.css')).toMatch(/@media \(760px < width <= 1000px\)\s*\{\s*\.global-matrix-score-low\s*\{\s*display:\s*none/);
 expect(view.queryByRole('region')).toBeNull();
});

it('applies the shared responsive columns to Agreement by session with four runs', () => {
 const data = { rows: [{ session_id: 's1', human: { aligned: 4 }, runs: Object.fromEntries(fourRuns.map(key => [key, { value: 0.75, aligned: 4 }])) }] };
 const view = render(<LineTable data={data} state={fourRunState} legend={fourRunLegend} navigate={vi.fn()} />);
 fireEvent.click(view.getByRole('button', { name: 'Agreement by session' }));
 expectScoreTableColumns(view.getByRole('table', { name: 'Agreement by session' }), ['Session', 'Human', 'Combo A']);
 expect(view.queryByRole('region')).toBeNull();
});

it('hides secondary transcript lanes at 1000px and restores their inline reasons in the 760px cards', () => {
 const longReason = 'unbroken'.repeat(30);
 const lanes = new Map<string, ModelLane>(fourRuns.map(key => [key, {
  missing: null, n: 1, repeats: 1, repeat_indices: [0], turns: { t1: [['sr']] }, supports_reasons: true,
  reasons: { t1: [[{ code: 'sr', quote: null, rationale: `${key} ${longReason}` }]] },
 }]));
 const index = (key: string) => fourRuns.indexOf(key);
 const view = render(<div className="line-view">
  <LaneTable turns={[{ id: 't1', speaker: 'A', is_clinician: true, text: 'A transcript line.' }]}
   selected={fourRuns} human={{ t1: ['sr'] }} lane={key => lanes.get(key)} showReasons index={index}
   letter={key => fourRunLegend[index(key)].letter} unavailable={() => null} isDisagreement={() => false}
   inspect={vi.fn()} setTrigger={vi.fn()} />
 </div>);
 const table = view.getByRole('table', { name: 'Transcript and saved line codes' });
 const headers = within(table).getAllByRole('columnheader');
 const cells = within(table).getAllByRole('cell');
 expect(headers.map(header => header.classList.contains('line-lane-low')))
  .toEqual([false, false, false, false, false, true, true, true]);
 expect(cells.filter(cell => cell.classList.contains('line-lane-low')).map(cell => cell.getAttribute('data-label')))
  .toEqual(['Combo B', 'Combo C', 'Combo D']);
 fourRuns.forEach((key, i) => {
  const reason = within(table).getByText(`sr: ${key} ${longReason}`);
  expect(reason.closest('td')?.dataset.label).toBe(`Combo ${fourRunLegend[i].letter}`);
  expect(reason.classList.contains('line-verbatim')).toBe(true);
 });
 const lineCss = css('lineView.css');
 expect(lineCss).toMatch(/@media \(max-width: 1000px\)\s*\{\s*\.line-view \.line-lanes \.line-lane-low\s*\{\s*display:\s*none/);
 expect(lineCss).toMatch(/@media \(max-width: 760px\)\s*\{[^]*\.line-view \.line-lanes td\.line-lane-low\s*\{\s*display:\s*block/);
 expect(lineCss).toMatch(/\.line-view \.line-verbatim[^{]*\{[^}]*overflow-wrap:\s*anywhere/);
 expect(view.queryByRole('region')).toBeNull();
});
