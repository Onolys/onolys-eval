// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { History, RunView } from './Runs';
import { ApiError, createEvalApi, type RunDetail, type RunSummary } from './api';
afterEach(() => { cleanup(); vi.useRealTimers(); });
const summary = (): RunSummary => ({ run_id: 'r1', status: 'done', created_at: '2026-11-23T10:00:00Z', input: { dataset_id: 'saved', session_ids: ['s1'] }, launch_id: 'launch', engine: 'miti', combo: { model: 'claude', tier: 'sonnet', effort: 'low' }, combo_key: 'claude/sonnet/low', session_count: 1, session_set_hash: 'hash', repeats: 3, total_units: 4, completed_units: 4, done_units: 3, failed_units: 1, cancelled_units: 0, usage: { input_tokens: 10, output_tokens: 4 }, cost_usd_est: .012, unpriced_units: 1, engine_version: 5, engine_git_sha: 'abc123', eval_git_sha: 'eval-sha' });
const detail = (status: RunDetail['status'] = 'done'): RunDetail => ({ ...summary(), status, units: [{ unit_id: 'u1', session_id: 's1', engine: 'miti', combo_key: 'claude/sonnet/low', repeat: 0, status: 'done', stage: 'saved' }, { unit_id: 'u3', session_id: 's1', engine: 'miti', combo_key: 'claude/sonnet/low', repeat: 2, status: 'failed' }] });
it('provenance shows identities and the saved combo', async () => {
 const run = detail();
 render(<RunView api={{ ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(run) }} runId="r1" />);
 await act(async () => {});
 fireEvent.click(screen.getByRole('button', { name: 'Config' }));
 fireEvent.click(screen.getByRole('button', { name: 'Show raw JSON' }));
 expect(screen.getByText(/"eval_git_sha": "eval-sha"/)).toBeTruthy();
 expect(screen.getByText(/"combo_key": "claude\/sonnet\/low"/)).toBeTruthy();
});
it('does not render the removed embedded comparison or summary', async () => {
 render(<RunView api={{...createEvalApi('', vi.fn()), run:vi.fn().mockResolvedValue(detail())}} runId="r1" />);
 await screen.findByRole('heading', {name:'Run - r1'}); expect(screen.queryByRole('tab', {name:'Summary'})).toBeNull(); expect(screen.queryByRole('heading', {name:'Compare'})).toBeNull();
});
it('polls at 3s, stops terminal, loads JSON lazily as escaped text and aborts unmount', async () => {
 vi.useFakeTimers(); const api = {...createEvalApi('',vi.fn()), run:vi.fn().mockResolvedValueOnce(detail('running')).mockResolvedValue(detail()), output:vi.fn().mockResolvedValue({text:'<img src=x onerror=alert(1)>'})}; const view=render(<RunView api={api} runId="r1"/>); await act(async()=>{}); expect(api.run).toHaveBeenCalledTimes(1); await act(async()=>{await vi.advanceTimersByTimeAsync(3000)}); expect(api.run).toHaveBeenCalledTimes(2); await act(async()=>{await vi.advanceTimersByTimeAsync(9000)}); expect(api.run).toHaveBeenCalledTimes(2); expect(api.output).not.toHaveBeenCalled(); fireEvent.click(screen.getByRole('button',{name:'View JSON'})); await act(async()=>{}); expect(api.output).toHaveBeenCalledWith('r1','u1',expect.any(AbortSignal)); expect(screen.getByText(/<img src=x/)).toBeTruthy(); expect(document.querySelector('img')).toBeNull(); const signal=api.run.mock.calls[0][1] as AbortSignal; view.unmount(); expect(signal.aborted).toBe(true);
});
it('loads spilled JSON lazily from the detail wire shape with output and private ref omitted', async () => {
  const saved = detail();
  expect(saved.units[0]).not.toHaveProperty('output');
  expect(saved.units[0]).not.toHaveProperty('output_ref');
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(saved), output: vi.fn().mockResolvedValue({ stored: true }) };
  render(<RunView api={api} runId="r1" />);
  await act(async () => {});
  expect(api.output).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'View JSON' }));
  await act(async () => {});
  expect(api.output).toHaveBeenCalledExactlyOnceWith('r1', 'u1', expect.any(AbortSignal));
  expect(screen.getByText(/"stored": true/)).toBeTruthy();
});
it.each([null, false, 0, ''])('renders inline JSON %j without fetching', async output => {
  const saved = detail();
  saved.units[0] = { ...saved.units[0], output };
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(saved), output: vi.fn() };
  render(<RunView api={api} runId="r1" />);
  await act(async () => {});
  fireEvent.click(screen.getByRole('button', { name: 'View JSON' }));
  await act(async () => {});
  expect(api.output).not.toHaveBeenCalled();
  expect(within(screen.getByRole('dialog', { name: 'Unit output' })).getByTestId('json-scroll').textContent).toBe(JSON.stringify(output, null, 2));
});
it('refreshes terminal cancellation details before stopping polling', async () => {
  vi.useFakeTimers();
  const cancelled = { ...detail('cancelled'), done_units: 0, completed_units: 4, cancelled_units: 2, units: [{ ...detail().units[0], unit_id: 'cancelled-unit', status: 'cancelled' as const }] };
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValueOnce(detail('running')).mockResolvedValue(cancelled), cancel: vi.fn().mockResolvedValue({ run_id: 'r1', status: 'cancelled' }) };
  render(<RunView api={api} runId="r1" />);
  await act(async () => {});
  fireEvent.click(screen.getByRole('button', { name: 'Cancel run' }));
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel run' }));
  await act(async () => {});
  expect(api.cancel).toHaveBeenCalledWith('r1');
  expect(api.run).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Cancelled0 of 4 done1 failed2 cancelled');
  expect(screen.queryByRole('button', { name: 'View JSON' })).toBeNull();
  await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
  expect(api.run).toHaveBeenCalledTimes(2);
});
it('keeps polling after cancellation while in-flight work runs, then shows final outputs and costs', async () => {
  vi.useFakeTimers();
  const pending = { ...detail('running'), completed_units: 0, units: [{ ...detail().units[0], status: 'running' as const }], cost_usd_est: 0 };
  const done = { ...detail('done'), cost_usd_est: 0.25 };
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValueOnce(pending).mockResolvedValueOnce(pending).mockResolvedValue(done), cancel: vi.fn().mockResolvedValue({ run_id: 'r1', status: 'running' }) };
  render(<RunView api={api} runId="r1" />);
  await act(async () => {});
  expect(screen.queryByRole('button', { name: 'View JSON' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Cancel run' }));
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel run' }));
  await act(async () => {});
  expect(api.run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(api.run).toHaveBeenCalledTimes(3);
  expect(screen.getByRole('status', { name: 'Run status' }).textContent).toBe('Done3 of 4 done1 failed0 cancelled');
  expect(screen.getByRole('button', { name: 'View JSON' })).toBeTruthy();
  expect(screen.getByText(/~\$0.2500/)).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
  expect(api.run).toHaveBeenCalledTimes(3);
});
it('history Re-run posts the saved id and opens the new run directly', async () => {
 const onOpen = vi.fn();
 const rerun = vi.fn().mockResolvedValue({ run_id: 'new', launch_id: 'next', status: 'queued', engine: 'miti', combo_key: 'claude/sonnet/low' });
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }), rerun };
 render(<History api={api} onOpen={onOpen} />);
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Re-run' }));
 await waitFor(() => expect(onOpen).toHaveBeenCalledExactlyOnceWith('new'));
 expect(rerun).toHaveBeenCalledExactlyOnceWith('r1');
 expect(screen.queryByRole('dialog')).toBeNull();
});
it.each(['done', 'partial', 'failed', 'cancelled'] as const)('does not poll terminal %s runs', async status => {
 vi.useFakeTimers(); const api={...createEvalApi('',vi.fn()),run:vi.fn().mockResolvedValue(detail(status))}; render(<RunView api={api} runId="r1"/>); await act(async()=>{}); await act(async()=>{await vi.advanceTimersByTimeAsync(9000)}); expect(api.run).toHaveBeenCalledTimes(1); expect(screen.queryByRole('button',{name:'Cancel run'})).toBeNull();
});
it('aborts in-flight progress requests on unmount and never schedules another poll', async()=>{
 vi.useFakeTimers(); let resolve!: (value:RunDetail)=>void; const api={...createEvalApi('',vi.fn()),run:vi.fn().mockImplementation(()=>new Promise<RunDetail>(r=>{resolve=r}))}; const view=render(<RunView api={api} runId="r1"/>); const signal=api.run.mock.calls[0][1] as AbortSignal; view.unmount(); expect(signal.aborted).toBe(true); await act(async()=>{resolve(detail('running')); await vi.advanceTimersByTimeAsync(9000)}); expect(api.run).toHaveBeenCalledTimes(1);
});

it('keeps polling with backoff after a failed status poll and shows a non-blocking error', async () => {
  vi.useFakeTimers();
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockRejectedValueOnce(new Error('net down')).mockRejectedValueOnce(new Error('net down')).mockResolvedValueOnce(detail('running')).mockResolvedValue(detail()) };
  render(<RunView api={api} runId="r1" />);
  await act(async () => {});
  expect(api.run).toHaveBeenCalledTimes(1);
  expect(screen.getByText(/net down/)).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(api.run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(api.run).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(api.run).toHaveBeenCalledTimes(3);
  expect(screen.queryByText(/net down/)).toBeNull();
  expect(screen.getByRole('button', { name: 'Cancel run' })).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(api.run).toHaveBeenCalledTimes(4);
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull();
});
it('shows the cancelling note and hides Cancel when the run summary says cancel_requested', async () => {
  vi.useFakeTimers();
  const api = { ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue({ ...detail('running'), cancel_requested: true }) };
  render(<RunView api={api} runId="r1" />);
  await act(async () => {});
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull();
  expect(screen.getByText('Cancelled — runs already in progress will finish; no new runs start.')).toBeTruthy();
  expect(screen.getByText('Cancelling')).toBeTruthy();
});
it('history loads more using the server cursor, retains rows on failure and retries that page', async () => {
  const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'page2' }).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: null });
  render(<History api={{ ...createEvalApi('', vi.fn()), runs }} onOpen={vi.fn()} />);
  await screen.findByRole('link', { name: 'saved' });
  fireEvent.click(screen.getByRole('button', { name: 'Load more' })); await screen.findByText('offline');
  expect(screen.getAllByRole('link', { name: 'saved' })[0]).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Retry history' })); await act(async () => {});
  expect(screen.getAllByRole('link', { name: 'saved' }).map(link => link.getAttribute('href'))).toEqual(['?run=r1', '?run=r2']);
  expect(runs.mock.calls[1][1]).toBe('page2'); expect(runs.mock.calls[2][1]).toBe('page2');
  expect(screen.getAllByRole('link', { name: 'saved' })[0]).toBeTruthy(); expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull();
});
it('stops polling a structured HTTP 404 until an explicit retry', async () => {
  vi.useFakeTimers(); const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response('{"detail":"Run not found"}', { status: 404 }));
  render(<RunView api={createEvalApi('', fetcher)} runId="missing" />); await act(async () => {});
  await act(async () => { await vi.advanceTimersByTimeAsync(90000); }); expect(fetcher).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('alert').textContent).not.toContain('Still trying');
  fireEvent.click(screen.getByRole('button', { name: 'Retry run status' })); await act(async () => {}); expect(fetcher).toHaveBeenCalledTimes(2);
});
it('aborts stale history requests on API change and ignores late results', async () => {
  let resolve!: (value: { runs: RunSummary[]; next_cursor: null }) => void;
  const old = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockImplementation(() => new Promise(r => { resolve = r; })) };
  const view = render(<History api={old} onOpen={vi.fn()} />);
  const fresh = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), run_id: 'fresh' }], next_cursor: null }) };
  view.rerender(<History api={fresh} onOpen={vi.fn()} />); await screen.findByRole('link', { name: 'saved' });
  expect(old.runs.mock.calls[0][0].aborted).toBe(true);
  await act(async () => { resolve({ runs: [summary()], next_cursor: null }); }); expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
  expect(screen.getByRole('link', { name: 'saved' }).getAttribute('href')).toBe('?run=fresh');
});
it('history formats the run date for the locale instead of showing raw ISO', async () => {
  const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) };
  render(<History api={api} onOpen={vi.fn()} />);
  expect(await screen.findByText(new Date('2026-11-23T10:00:00Z').toLocaleString())).toBeTruthy();
  expect(screen.queryByText('2026-11-23T10:00:00Z')).toBeNull();
});

it('shows the engine version and short SHA with the full SHA in the tooltip', async () => {
 const sha = 'abcdef0123456789abcdef0123456789abcdef01';
 const runs = vi.fn().mockResolvedValue({ runs: [{ ...summary(), engine_git_sha: sha }] });
 render(<History api={{ ...createEvalApi('', vi.fn()), runs }} onOpen={vi.fn()} />);
 const version = await screen.findByText('engine-v5');
 const cell = version.closest('td');
 expect(cell?.textContent).toContain('abcdef0');
 act(() => version.closest('button')?.focus());
 expect((await screen.findByRole('tooltip')).textContent).toBe(sha);
});

it('history searches the complete saved configuration across cursor pages without fetching details', async () => {
 const remote = { ...summary(), run_id: 'remote', name: 'Evening', description: 'Rare metadata', combo: { model: 'gemini', tier: 'pro', effort: 'high' }, combo_key: 'gemini/pro/high', eval_git_sha: 'different-eval-sha' };
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'tail' }).mockResolvedValueOnce({ runs: [remote] }), run: vi.fn() };
 render(<History api={api} onOpen={vi.fn()} />);
 await screen.findByRole('link', { name: 'saved' });
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: 'RARE METADATA' } });
 await screen.findByRole('button', { name: 'Actions for Evening' });
 expect(api.runs.mock.calls[1][1]).toBe('tail'); expect(api.run).not.toHaveBeenCalled();
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: 'different-eval-sha' } });
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: '' } });
 for (const name of ['Date', 'Dataset', 'Sessions', 'Evaluation type', 'Model / tier', 'Settings', 'Engine version', 'Status', 'Failures', 'Cost']) {
   if (name !== 'Date') expect(screen.getByLabelText(`Filter ${name}`)).toBeTruthy();
   const column = screen.getByRole('columnheader', { name });
   expect(within(column).queryByRole('button')).toBeNull();
   fireEvent.click(column);
   expect(column.getAttribute('aria-sort')).toBe('ascending');
   fireEvent.keyDown(column, { key: 'Enter' });
   expect(column.getAttribute('aria-sort')).toBe('descending');
 }
 fireEvent.change(screen.getByLabelText('Filter Model / tier'), { target: { value: 'claude' } });
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
 fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-11-24' } });
 expect(screen.queryAllByRole('link')).toHaveLength(0);
});
it('history uses native run links with ordinary-click SPA navigation', async () => {
 const onOpen = vi.fn();
 render(<History api={{ ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) }} onOpen={onOpen} />);
 const link = await screen.findByRole('link', { name: 'saved' });
 expect(link.getAttribute('href')).toContain('?run=r1');
 fireEvent.click(link, { ctrlKey: true }); expect(onOpen).not.toHaveBeenCalled();
 fireEvent.click(link); expect(onOpen).toHaveBeenCalledExactlyOnceWith('r1');
 expect(screen.queryByRole('columnheader', { name: 'ID' })).toBeNull();
});
it('detail names runs and labels unit configuration and repeated attempts in a compact table', async () => {
 const run = { ...detail(), name: 'Morning', combo: { model: 'claude', tier: 'sonnet', effort: 'high' }, combo_key: 'claude/sonnet/high', units: detail().units.map(unit => ({ ...unit, combo: { model: 'claude', tier: 'sonnet', effort: 'high' }, combo_key: 'claude/sonnet/high' })) };
 render(<RunView api={{ ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(run) }} runId="r1" />);
 await screen.findByRole('heading', { name: 'Run - Morning' });
 const table = screen.getByRole('table');
 expect(table.textContent).toContain('sonnet'); expect(table.textContent).toContain('1 / 3'); expect(table.textContent).toContain('3 / 3');
 expect(screen.queryByText('Saved configuration and versions', { selector: 'summary' })).toBeNull();
});

it('a keyboard sort loads all history pages and orders cost numerically', async () => {
 const runs = vi.fn().mockResolvedValueOnce({ runs: [{ ...summary(), cost_usd_est: 10 }], next_cursor: 'p2' })
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2', cost_usd_est: 2 }] });
 render(<History api={{ ...createEvalApi('', vi.fn()), runs }} />);
 const cost = await screen.findByRole('columnheader', { name: 'Cost' });
 fireEvent.keyDown(cost, { key: 'Enter' });
 await screen.findByText('All 2 saved runs searched.');
 const ordered = () => screen.getAllByRole('link', { name: 'saved' }).map(link => link.getAttribute('href'));
 expect(ordered()).toEqual(['?run=r2', '?run=r1']);
 fireEvent.keyDown(cost, { key: ' ' });
 expect(ordered()).toEqual(['?run=r1', '?run=r2']);
});
it('automatically drains every history page for a filter and aborts the active page on unmount', async () => {
 let pageSignal: AbortSignal | undefined;
 const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'p2' })
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: 'p3' })
   .mockImplementationOnce((signal: AbortSignal) => { pageSignal = signal; return new Promise(() => {}); });
 const view = render(<History api={{ ...createEvalApi('', vi.fn()), runs }} onOpen={vi.fn()} />);
 await screen.findByRole('link', { name: 'saved' });
 fireEvent.change(screen.getByLabelText('Filter Status'), { target: { value: 'DONE' } });
 await screen.findByText('Loading full history for search, filters and sorting…');
 await waitFor(() => expect(runs).toHaveBeenCalledTimes(3));
 expect(runs.mock.calls.map(call => call[1])).toEqual([undefined, 'p2', 'p3']);
 view.unmount(); expect(pageSignal?.aborted).toBe(true);
});
it('full-history search keeps partial rows on a failed page and retries the same cursor', async () => {
 const runs = vi.fn().mockResolvedValueOnce({ runs: [summary()], next_cursor: 'p2' })
   .mockRejectedValueOnce(new Error('Page unavailable'))
   .mockResolvedValueOnce({ runs: [{ ...summary(), run_id: 'r2' }], next_cursor: null });
 render(<History api={{ ...createEvalApi('', vi.fn()), runs }} onOpen={vi.fn()} />);
 await screen.findByRole('link', { name: 'saved' });
 fireEvent.change(screen.getByLabelText('Search history'), { target: { value: 'saved' } });
 expect((await screen.findByRole('alert')).textContent).toContain('Results are incomplete');
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(1);
 fireEvent.click(screen.getByRole('button', { name: 'Retry history' }));
 await screen.findByText('All 2 saved runs searched.');
 expect(screen.getAllByRole('link', { name: 'saved' })).toHaveLength(2);
 expect(runs.mock.calls.map(call => call[1])).toEqual([undefined, 'p2', 'p2']);
});
it('config omits private run references and offers manual copying on clipboard failure', async () => {
 const run = { ...detail(), output_ref: 'private-storage-location', description: '<script>unsafe</script>' };
 Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } });
 render(<RunView api={{ ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(run) }} runId="r1" />);
 fireEvent.click(await screen.findByRole('button', { name: 'Config' }));
 const dialog = screen.getByRole('dialog');
 fireEvent.click(within(dialog).getByRole('button', { name: 'Show raw JSON' }));
 expect(dialog.textContent).not.toContain('private-storage-location');
 expect(within(dialog).getByRole('textbox').textContent).toContain('<script>unsafe</script>');
 expect(document.querySelector('script')).toBeNull();
 fireEvent.click(within(dialog).getByRole('button', { name: 'Copy' }));
 await screen.findByText('Could not copy. Expand the raw JSON and select it to copy manually.');
});

it.each(['Escape', 'Close'])('restores focus to detail Config after %s dismissal', async dismissal => {
 render(<RunView api={{ ...createEvalApi('', vi.fn()), run: vi.fn().mockResolvedValue(detail()) }} runId="r1" />);
 const trigger = await screen.findByRole('button', { name: 'Config' });
 trigger.focus(); fireEvent.click(trigger);
 const dialog = await screen.findByRole('dialog');
 await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
 if (dismissal === 'Escape') fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
 else fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }));
 await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
 await waitFor(() => expect(document.activeElement).toBe(trigger));
});
it('opens Details by keyboard at the existing run detail route', async () => {
 const onOpen = vi.fn();
 render(<History api={{ ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }) }} onOpen={onOpen} />);
 await openActions();
 const details = await screen.findByRole('menuitem', { name: 'Details' });
 details.focus();
 fireEvent.keyDown(details, { key: 'Enter' });
 expect(onOpen).toHaveBeenCalledExactlyOnceWith('r1');
});
it('filters by the same local calendar date shown for a run near midnight', async () => {
 // Run this test in America/Los_Angeles too: local late evening is the next UTC day.
 const created_at = new Date(2026, 10, 23, 23, 30).toISOString();
 render(<History api={{ ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), created_at }] }) }} onOpen={vi.fn()} />);
 await screen.findByText(new Date(created_at).toLocaleString());
 fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-11-23' } });
 fireEvent.change(screen.getByLabelText('Date to'), { target: { value: '2026-11-23' } });
 expect(screen.getByRole('link', { name: 'saved' })).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Date from'), { target: { value: '2026-11-24' } });
 expect(screen.queryByRole('link', { name: 'saved' })).toBeNull();
});
const openActions = async (name = 'saved') => {
 await screen.findByRole('link', { name });
 fireEvent.keyDown(screen.getByRole('button', { name: `Actions for ${name}` }), { key: 'Enter' });
};
it('shows Delete only for terminal runs', async () => {
 for (const [status, enabled] of [['done', true], ['partial', true], ['failed', true], ['cancelled', true], ['queued', false], ['running', false], ['deleting', false]] as const) {
  const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status }] }) };
  const view = render(<History api={api} onOpen={vi.fn()} />);
  await openActions();
  await screen.findByRole('menuitem', { name: 'Details' });
  expect(Boolean(screen.queryByRole('menuitem', { name: 'Delete' }))).toBe(enabled);
  view.unmount();
 }
});
it('Delete confirm states counts and what stays, posts the run id, then shows deleting', async () => {
 const deleteRun = vi.fn().mockResolvedValue({ run_id: 'r1', status: 'deleting' });
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }), deleteRun };
 render(<History api={api} onOpen={vi.fn()} />);
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }));
 const dialog = await screen.findByRole('dialog', { name: /Delete run/ });
 expect(dialog.textContent).toContain('4 units, 3 reports, 3 output files; datasets, gold and sessions stay');
 expect(deleteRun).not.toHaveBeenCalled();
 fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
 expect(deleteRun).not.toHaveBeenCalled();
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }));
 fireEvent.click(within(await screen.findByRole('dialog', { name: /Delete run/ })).getByRole('button', { name: 'Delete' }));
 await waitFor(() => expect(deleteRun).toHaveBeenCalledExactlyOnceWith('r1'));
 await waitFor(() => expect(screen.getByText('deleting')).toBeTruthy());
});
it('Delete shows a run_active refusal and keeps the row', async () => {
 const deleteRun = vi.fn().mockRejectedValue(new ApiError('Run is still active.', 409));
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [summary()] }), deleteRun };
 render(<History api={api} onOpen={vi.fn()} />);
 await openActions();
 fireEvent.click(await screen.findByRole('menuitem', { name: 'Delete' }));
 fireEvent.click(within(await screen.findByRole('dialog', { name: /Delete run/ })).getByRole('button', { name: 'Delete' }));
 expect((await screen.findByRole('alert')).textContent).toContain('Run is still active.');
 expect(screen.getByText('done')).toBeTruthy();
});
it('deleteRun posts confirm_run_id to /runs/{id}/delete', async () => {
 const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ run_id: 'r 1', status: 'deleting' }) });
 await createEvalApi('https://x', fetcher as unknown as typeof fetch).deleteRun('r 1');
 expect(fetcher).toHaveBeenCalledWith('https://x/v1/runs/r%201/delete', expect.objectContaining({ method: 'POST', body: JSON.stringify({ confirm_run_id: 'r 1' }) }));
});
it.each(['done','partial','queued','running','failed','cancelled','deleting'] as const)('offers Compare only with finished results: %s',async status=>{
 const run={...detail(status),run_id:`entry-${status}`};
 const client={...createEvalApi('',vi.fn()),run:vi.fn().mockResolvedValue(run),runs:vi.fn().mockResolvedValue({runs:[run]})};
 const onNavigate=vi.fn();
 const view=render(<RunView api={client} runId={run.run_id} onNavigate={onNavigate}/>);
 await act(async()=>{});
 if(status==='done'||status==='partial'||status==='cancelled'){
  const link=screen.getByRole('link',{name:'Compare'});expect(link.getAttribute('href')).toContain(`view=compare&runs=entry-${status}&tab=overview`);fireEvent.click(link);expect(onNavigate).toHaveBeenCalledWith({runs:[run.run_id],view:'compare',tab:'overview'});
 }else{expect(screen.queryByRole('link',{name:'Compare'})).toBeNull();const off=screen.getByRole('button',{name:'Compare'});expect((off as HTMLButtonElement).disabled).toBe(true);expect(off.getAttribute('title')).toBe('Compare opens when the run has finished results');}
 view.unmount();
});

it('selects up to four finished runs with the same sessions and opens them together', async () => {
 const rows: RunSummary[] = [
  { ...summary(), run_id: 'a', name: 'a' },
  { ...summary(), run_id: 'b', name: 'b', status: 'partial', failed_units: 2 },
  { ...summary(), run_id: 'c', name: 'c', status: 'cancelled', done_units: 1, repeats: 1, engine_version: 4 },
  { ...summary(), run_id: 'd', name: 'd' },
  { ...summary(), run_id: 'e', name: 'e' },
  { ...summary(), run_id: 'other', name: 'other', session_set_hash: 'different' },
  { ...summary(), run_id: 'active', name: 'active', status: 'running' },
  { ...summary(), run_id: 'empty', name: 'empty', done_units: 0 },
  { ...summary(), run_id: 'failed', name: 'failed', status: 'failed', done_units: 0 },
 ];
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: rows }) };
 render(<History api={api} onOpen={vi.fn()} />);
 const select = (name: string) => screen.getByRole('checkbox', { name: `Select ${name}` });
 const compare = await screen.findByRole('button', { name: 'Compare' });
 expect((compare as HTMLButtonElement).disabled).toBe(true);
 for (const id of ['active', 'empty', 'failed']) expect(select(id).getAttribute('aria-disabled')).toBe('true');
 fireEvent.click(select('a'));
 expect(select('other').getAttribute('aria-disabled')).toBe('true');
 expect(select('other').getAttribute('title')).toBe('different sessions');
 fireEvent.click(select('other'));
 expect(select('other').getAttribute('aria-checked')).toBe('false');
 expect(screen.getByText('1 selected')).toBeTruthy();
 for (const id of ['b', 'c', 'd']) fireEvent.click(select(id));
 expect(select('e').getAttribute('aria-disabled')).toBe('true');
 fireEvent.click(select('e'));
 expect(select('e').getAttribute('aria-checked')).toBe('false');
 expect(screen.getByText('4 selected')).toBeTruthy();
 fireEvent.click(select('d'));
 expect(select('e').getAttribute('aria-disabled')).not.toBe('true');
 fireEvent.click(select('e'));
 const originalUrl = window.location.href;
 try {
  fireEvent.click(compare);
  const params = new URLSearchParams(window.location.search);
  expect(params.get('view')).toBe('compare');
  expect(params.get('runs')).toBe('a,b,c,e');
  expect(params.has('run')).toBe(false);
  expect(params.has('launch')).toBe(false);
 } finally {
  window.history.replaceState({}, '', originalUrl);
 }
});

it.each([
 ['done', 3, true], ['partial', 1, true], ['cancelled', 1, true], ['cancelled', 0, false],
 ['failed', 0, false], ['queued', 0, false], ['running', 1, false], ['deleting', 1, false],
] as const)('opens %s (%i done) at the appropriate destination', async (status, done_units, compare) => {
 const api = { ...createEvalApi('', vi.fn()), runs: vi.fn().mockResolvedValue({ runs: [{ ...summary(), status, done_units }] }) };
 render(<History api={api} onOpen={vi.fn()} />);
 const link = await screen.findByRole('link', { name: 'Open' });
 const params = new URLSearchParams(link.getAttribute('href')!);
 expect(params.get(compare ? 'runs' : 'run')).toBe('r1');
 expect(params.get('view')).toBe(compare ? 'compare' : null);
 expect(params.has(compare ? 'run' : 'runs')).toBe(false);
 expect(params.has('launch')).toBe(false);
});
