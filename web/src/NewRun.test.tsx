// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import fixture from '../../fixtures/selection_cases.json';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { NewRun } from './NewRun';
import { createEvalApi, type EvalApi, type Options, type Upload } from './api';

afterEach(() => { cleanup(); vi.useRealTimers(); });
const sonnetLow = { models: ['claude'], tiers: ['claude-sonnet-5-5'], efforts: ['low'] };
const createdRun = { run_id: 'run-1', status: 'queued', engine: 'miti', combo_key: 'claude/claude-sonnet-5-5/low' } as const;
const launch = { launch_id: 'launch-1', runs: [createdRun] };
const duplicates = ['done', 'running', 'queued'].map(status => ({
  ...createdRun, run_id: status + '/run', status, created_at: '2026-11-23T10:00:00Z', engine_version: 5,
}));
const options: Options = {
  engines: [
    { id: 'miti', engine: 'miti', label: 'MITI lean (prod)', prod: true, model_kind: 'chat' },
    { id: 'oneshot-single', engine: 'oneshot-single', label: 'One-shot single', prod: false, model_kind: 'chat' },
    { id: 'oneshot-split', engine: 'oneshot-split', label: 'One-shot split', prod: false, model_kind: 'chat' },
    { id: 'miti-jev', engine: 'miti-jev', label: 'MITI Jev', prod: false, model_kind: 'classifier' },
  ],
  models: [
    ...Object.entries(fixture.models).map(([id, tiers]) => ({ id, label: id === 'claude' ? 'Claude' : 'Gemini', kind: 'chat' as const, context_tokens: 1000, max_output_tokens: 100, tiers: Object.entries(tiers).map(([tier, efforts]) => ({ id: tier, efforts, default_effort: 'low' })) })),
    { id: 'typesafe', label: 'TypeSafe', kind: 'classifier', context_tokens: 1000, max_output_tokens: 100, tiers: [{ id: 'jev-1.14.0', efforts: ['none'], default_effort: 'none' }] },
  ],
  defaults: { dataset: { engines: ['miti'], selection: sonnetLow, label: 'Claude / claude-sonnet-5-5 / low (prod)' }, upload: { engines: ['miti'], selection: sonnetLow, label: 'Claude / claude-sonnet-5-5 / low (prod)' } },
};
function makeApi(sessionCount = 2) {
  return {
    ...createEvalApi('', vi.fn()),
    me: vi.fn().mockResolvedValue({}),
    options: vi.fn().mockResolvedValue(options),
    datasets: vi.fn().mockResolvedValue({ datasets: [{ dataset_id: 'sample', title: 'Sample dataset', source_media: ['video', 'transcript'], transcript_origin: 'human', labels_summary: 'MITI counts', miti_version: '4.2.1' }] }),
    dataset: vi.fn().mockResolvedValue({ dataset_id: 'sample', title: 'Sample dataset', sessions: sessionCount === 2 ? [{ session_id: 's1', title: 'First session' }, { session_id: 's2', title: 'Second session' }] : Array.from({ length: sessionCount }, (_, i) => ({ session_id: i === 0 ? 's1' : `x${i}`, title: i === 0 ? 'First session' : `Session ${i}` })) }),
    upload: vi.fn().mockResolvedValue({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] }),
    getUpload: vi.fn().mockResolvedValue({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] }),
    speakers: vi.fn().mockResolvedValue({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] }),
    start: vi.fn().mockResolvedValue(launch),
    rerun: vi.fn().mockResolvedValue({ run_id: 'run-2', status: 'queued' }),
  } satisfies EvalApi;
}
async function mount(sessionCount = 2) {
  const api = makeApi(sessionCount); const onLaunchCreated = vi.fn();
  render(<NewRun api={api} onLaunchCreated={onLaunchCreated} />);
  await screen.findByRole('slider');
  return { api, onLaunchCreated };
}
async function uploadMode() {
  const ctx = await mount();
  fireEvent.click(screen.getByLabelText('Upload'));
  await waitFor(() => expect(screen.queryByLabelText('Human score')).toBeNull());
  fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'Reduce smoking' } });
  fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'en' } });
  return ctx;
}
function chooseFile(label = 'Session file', name = 'session.txt') {
  fireEvent.change(screen.getByLabelText(label), { target: { files: [new File(['example'], name)] } });
}
const checked = (name: string) => screen.getByLabelText(name).getAttribute('aria-checked') === 'true';
const start = () => screen.getByRole('button', { name: 'Start run' }) as HTMLButtonElement;

describe('new run', () => {
  it('shows the shared slow-start notice while choices stay loading', async () => {
    vi.useFakeTimers();
    const api = { ...makeApi(), options: vi.fn(() => new Promise<Options>(() => undefined)) };
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    expect(screen.queryByText(/Starting the server/)).toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(screen.getByText(/Starting the server/)).toBeTruthy();
  });
  it('defaults the session slider to 50 for a large dataset and submits the first 50 in order', async () => {
    const { api } = await mount(200);
    const slider = screen.getByRole('slider') as HTMLInputElement;
    expect(slider.min).toBe('1'); expect(slider.max).toBe('200'); expect(slider.value).toBe('50');
    expect(screen.getByLabelText('Sessions to run: 50 of 200')).toBe(slider);
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalled());
    const ids = (api.start as ReturnType<typeof vi.fn>).mock.calls[0][0].input.session_ids;
    expect(ids).toHaveLength(50); expect(ids.slice(0, 3)).toEqual(['s1', 'x1', 'x2']); expect(ids[49]).toBe('x49');
  });
  it('defaults the slider to the total when the dataset has fewer than 50 sessions', async () => {
    await mount(7);
    const slider = screen.getByRole('slider') as HTMLInputElement;
    expect(slider.value).toBe('7'); expect(screen.getByLabelText('Sessions to run: 7 of 7')).toBe(slider);
  });
  it('moving the slider changes the submitted session list', async () => {
    const { api } = await mount(200);
    fireEvent.change(screen.getByRole('slider'), { target: { value: '3' } });
    expect(screen.getByLabelText('Sessions to run: 3 of 200')).toBeTruthy();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { dataset_id: 'sample', session_ids: ['s1', 'x1', 'x2'] } })));
  });
  it('shows the original source media line for the selected dataset', async () => {
    await mount();
    expect(screen.getByTestId('dataset-source').querySelectorAll('dt')).toHaveLength(4);
    expect(screen.getByText('Original')).toBeTruthy();
    expect(screen.getByText('Video + transcript')).toBeTruthy();
    expect(screen.getByText('MITI version')).toBeTruthy();
    expect(screen.getByRole('option', { name: 'Sample dataset (Video + transcript)' })).toBeTruthy();
  });
  it('loads configured dataset defaults, all sessions, prod labels and starts with a selection', async () => {
    const { api, onLaunchCreated } = await mount();
    expect(screen.getByLabelText(/Sessions to run: 2 of 2/)).toBeTruthy();
    expect(screen.queryByLabelText('Human score')).toBeNull();
    expect(checked('MITI lean (prod)')).toBe(true);
    expect(checked('Claude')).toBe(true); expect(checked('claude-sonnet-5-5')).toBe(true); expect(checked('low')).toBe(true);
    expect(screen.getByText('2 units = 2 sessions x 1 engines x 1 combos x 1 repeats')).toBeTruthy();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith({ input: { dataset_id: 'sample', session_ids: ['s1', 's2'] }, engines: ['miti'], selection: sonnetLow, repeats: 1 }));
    expect(onLaunchCreated).toHaveBeenCalledWith(['run-1']);
  });
  it('blocks mixed engine kinds and keeps the chat choices when the classifier is removed', async () => {
    const { api } = await mount();
    const chatModel = screen.getByRole('checkbox', { name: 'Claude' }) as HTMLButtonElement;
    const classifierModel = screen.getByRole('checkbox', { name: 'TypeSafe' }) as HTMLButtonElement;
    const classifierEngine = screen.getByRole('checkbox', { name: 'MITI Jev' });
    expect(chatModel.disabled).toBe(false);
    expect(classifierModel.disabled).toBe(true);

    fireEvent.click(classifierEngine);
    expect(screen.getByText('A chat evaluation and a classifier evaluation cannot use the same model. Start them as separate runs.')).toBeTruthy();
    expect(chatModel.disabled).toBe(true);
    expect(classifierModel.disabled).toBe(true);
    expect(start().disabled).toBe(true);
    fireEvent.submit(start().closest('form')!);
    expect(api.start).not.toHaveBeenCalled();

    fireEvent.click(classifierEngine);
    expect(screen.queryByText(/Start them as separate runs/)).toBeNull();
    expect(checked('Claude')).toBe(true);
    expect(checked('claude-sonnet-5-5')).toBe(true);
    expect(checked('low')).toBe(true);
    expect(start().disabled).toBe(false);
  });
  it('clears incompatible choices when switching kinds and launches with TypeSafe', async () => {
    const { api } = await mount();
    const chatEngine = screen.getByRole('checkbox', { name: 'MITI lean (prod)' });
    const classifierEngine = screen.getByRole('checkbox', { name: 'MITI Jev' });
    const chatModel = screen.getByRole('checkbox', { name: 'Claude' }) as HTMLButtonElement;
    const classifierModel = screen.getByRole('checkbox', { name: 'TypeSafe' }) as HTMLButtonElement;

    fireEvent.click(classifierEngine);
    fireEvent.click(chatEngine);
    expect(chatModel.disabled).toBe(true);
    expect(checked('Claude')).toBe(false);
    expect(screen.queryByLabelText('claude-sonnet-5-5')).toBeNull();
    expect(screen.queryByLabelText('low')).toBeNull();
    expect(classifierModel.disabled).toBe(false);
    expect(start().disabled).toBe(true);

    fireEvent.click(classifierModel);
    fireEvent.click(screen.getByLabelText('jev-1.14.0'));
    fireEvent.click(screen.getByLabelText('none'));
    expect(start().disabled).toBe(false);
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({
      engines: ['miti-jev'],
      selection: { models: ['typesafe'], tiers: ['jev-1.14.0'], efforts: ['none'] },
    })));

    fireEvent.click(chatEngine);
    fireEvent.click(classifierEngine);
    expect(classifierModel.disabled).toBe(true);
    expect(checked('TypeSafe')).toBe(false);
    expect(screen.queryByLabelText('jev-1.14.0')).toBeNull();
    expect(screen.queryByLabelText('none')).toBeNull();
    expect(chatModel.disabled).toBe(false);
    fireEvent.click(chatModel);
    fireEvent.click(screen.getByLabelText('claude-sonnet-5-5'));
    fireEvent.click(screen.getByLabelText('low'));
    expect(start().disabled).toBe(false);
  });
  it('deselecting a model drops its tiers and the efforts only they offered', async () => {
    await mount();
    expect(screen.queryByLabelText('gemini-4-neon')).toBeNull();
    fireEvent.click(screen.getByLabelText('Gemini')); fireEvent.click(screen.getByLabelText('gemini-4-neon'));
    expect(checked('gemini-4-neon')).toBe(true);
    fireEvent.click(screen.getByLabelText('Gemini'));
    expect(screen.queryByLabelText('gemini-4-neon')).toBeNull();
    fireEvent.click(screen.getByLabelText('Gemini'));
    expect(checked('gemini-4-neon')).toBe(false);
  });
  it('effort list is the union of the selected tiers efforts', async () => {
    await mount();
    expect(screen.getAllByRole('checkbox').map(c => c.parentElement?.textContent)).toContain('max');
    fireEvent.click(screen.getByLabelText('Claude')); // no tiers left
    expect(screen.queryByLabelText('max')).toBeNull();
    fireEvent.click(screen.getByLabelText('Gemini')); fireEvent.click(screen.getByLabelText('gemini-4-neon'));
    expect(screen.queryByLabelText('max')).toBeNull(); expect(screen.getByLabelText('high')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Claude')); fireEvent.click(screen.getByLabelText('claude-haiku-5-5'));
    expect(screen.getByLabelText('max')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('max'));
    fireEvent.click(screen.getByLabelText('claude-haiku-5-5')); // drops max again, effort pruned
    expect(screen.queryByLabelText('max')).toBeNull();
  });
  it('shows the shared-fixture count, combo list and skipped combos', async () => {
    await mount();
    fireEvent.click(screen.getByLabelText('Gemini')); fireEvent.click(screen.getByLabelText('gemini-4-neon'));
    fireEvent.click(screen.getByLabelText('low')); fireEvent.click(screen.getByLabelText('max'));
    expect(screen.getByText('2 units = 2 sessions x 1 engines x 1 combos x 1 repeats')).toBeTruthy();
    expect(screen.getByText('claude/claude-sonnet-5-5/max')).toBeTruthy();
    expect(screen.getByText('skipped: gemini-4-neon has no max')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('One-shot single'));
    fireEvent.change(screen.getByLabelText('Runs per cell'), { target: { value: '3' } });
    expect(screen.getByText('12 units = 2 sessions x 2 engines x 1 combos x 3 repeats')).toBeTruthy();
  });
  it('disables Start with the server message above 499 units', async () => {
    await mount(250);
    const slider = screen.getByRole('slider');
    fireEvent.click(screen.getByLabelText('One-shot single'));
    fireEvent.change(slider, { target: { value: '250' } });
    expect(screen.getByText('Run has 500 units; the maximum is 499. Remove sessions, combos or repeats.')).toBeTruthy();
    expect(start().disabled).toBe(true);
    fireEvent.change(slider, { target: { value: '249' } });
    expect(screen.queryByText(/the maximum is 499/)).toBeNull();
    expect(start().disabled).toBe(false);
  });
  it('requires a selected engine and a valid combo', async () => {
    await mount();
    fireEvent.click(screen.getByLabelText('low'));
    expect(start().disabled).toBe(true);
    fireEvent.click(screen.getByLabelText('low'));
    expect(start().disabled).toBe(false);
    fireEvent.click(screen.getByLabelText('MITI lean (prod)'));
    expect(start().disabled).toBe(true);
  });
  it('upload defaults omit Human and require a saved ready upload; changing input invalidates it', async () => {
    const { api } = await uploadMode();
    expect(checked('MITI lean (prod)')).toBe(true); expect(start().disabled).toBe(true);
    chooseFile();
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'Reduce smoking' } });
    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'en' } });
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    await waitFor(() => expect(start().disabled).toBe(false));
    expect(api.upload).toHaveBeenCalledOnce();
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'A different goal' } });
    expect(start().disabled).toBe(true);
  });
  it('keeps uploaded gold as a reference without launching a Human engine', async () => {
    const { api } = await uploadMode();
    chooseFile(); chooseFile('Gold file (optional)', 'gold.json');
    expect(screen.queryByLabelText('Human score')).toBeNull();
    api.upload.mockResolvedValueOnce({ upload_id: 'gold', status: 'ready', has_gold: true, speakers: [] });
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    await waitFor(() => expect(start().disabled).toBe(false));
    expect(screen.queryByLabelText('Human score')).toBeNull();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { upload_id: 'gold' }, engines: ['miti'] })));
  });
  it('uses actual detected labels and samples for clinician selection before Start', async () => {
    const { api } = await uploadMode(); chooseFile();
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'awaiting_speakers', has_gold: false, speakers: [{ speaker: 'Actual label', samples: ['An actual sample'] }, { speaker: 'Other label', samples: ['Another sample'] }] } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('An actual sample')).toBeTruthy(); expect(start().disabled).toBe(true);
    const confirm = screen.getByRole('button', { name: 'Confirm clinician' }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText('Actual label')); fireEvent.click(confirm);
    await waitFor(() => expect(api.speakers).toHaveBeenCalledWith('plain', 'Actual label'));
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it('polls a transcription until speakers are available', async () => {
    const { api } = await uploadMode(); chooseFile('Session file', 'recording.wav');
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'transcribing', has_gold: false, speakers: [] });
    api.getUpload.mockResolvedValueOnce({ upload_id: 'plain', status: 'awaiting_speakers', has_gold: false, speakers: [{ speaker: 'Detected', samples: ['Sample'] }] } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('Transcribing recording…')).toBeTruthy();
    expect(start().disabled).toBe(true);
    expect(await screen.findByLabelText('Detected', {}, { timeout: 5000 })).toBeTruthy();
    expect(api.getUpload).toHaveBeenCalledWith('plain', expect.any(AbortSignal));
  });
  it('shows request failures, allows retry and prevents duplicate upload/start while pending', async () => {
    const { api } = await uploadMode(); chooseFile();
    let resolve!: (upload: Upload) => void;
    api.upload.mockImplementationOnce(() => new Promise<Upload>(r => { resolve = r; }));
    const prepare = screen.getByRole('button', { name: 'Prepare upload' }) as HTMLButtonElement;
    fireEvent.click(prepare); expect(prepare.disabled).toBe(true); fireEvent.click(prepare);
    expect(api.upload).toHaveBeenCalledOnce();
    resolve({ upload_id: 'plain', status: 'ready', has_gold: false, speakers: [] });
    await waitFor(() => expect(start().disabled).toBe(false));
    api.start.mockRejectedValueOnce(new Error('Please retry'));
    fireEvent.click(start());
    expect(await screen.findByRole('alert')).toBeTruthy();
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it('requires a file, goal, language and a valid optional coded portion', async () => {
    const { api } = await uploadMode();
    const prepare = screen.getByRole('button', { name: 'Prepare upload' }) as HTMLButtonElement;
    expect(prepare.disabled).toBe(true);
    chooseFile();
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: '' } });
    expect(prepare.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Change goal'), { target: { value: 'Goal' } });
    fireEvent.click(screen.getByLabelText('Override coded portion'));
    expect(prepare.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('End'), { target: { value: '5' } });
    expect(prepare.disabled).toBe(false);
    fireEvent.click(prepare);
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith(expect.objectContaining({ coded_span: { start_turn: 0, end_turn: 5 } })));
    await waitFor(() => expect(start().disabled).toBe(false));
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { upload_id: 'plain' }, change_goal: 'Goal', language: 'en', coded_span: { start_turn: 0, end_turn: 5 } })));
  });
  it('shows a failed upload, blocks Start and permits preparing it again', async () => {
    const { api } = await uploadMode(); chooseFile();
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'failed', has_gold: false, speakers: [], error: { code: 'stt_failed', message: 'Recording could not be transcribed' } } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('Recording could not be transcribed')).toBeTruthy();
    expect(start().disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Try upload again' }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Prepare upload' }) as HTMLButtonElement).disabled).toBe(false));
  });
  it('does not submit a run twice while Start is pending', async () => {
    const { api, onLaunchCreated } = await mount();
    let resolve!: (run: typeof launch) => void;
    api.start.mockImplementationOnce(() => new Promise(r => { resolve = r; }));
    const button = start(); fireEvent.click(button); fireEvent.click(button);
    expect(button.disabled).toBe(true); expect(api.start).toHaveBeenCalledOnce();
    resolve(launch);
    await waitFor(() => expect(onLaunchCreated).toHaveBeenCalledOnce());
  });

  it('runs all selected dataset sessions regardless of gold availability', async () => {
    const api = makeApi();
    api.dataset.mockResolvedValue({ dataset_id: 'sample', title: 'Sample dataset', sessions: [{ session_id: 's1', title: 'First session', has_gold: true }, { session_id: 's2', title: 'Second session', has_gold: false }] });
    render(<NewRun api={api} onLaunchCreated={vi.fn()} />);
    await screen.findByText(/Sessions to run: 2 of 2/);
    expect(screen.queryByLabelText('Human score')).toBeNull();
    fireEvent.click(start());
    await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ input: { dataset_id: 'sample', session_ids: ['s1', 's2'] }, engines: ['miti'] })));
  });
  it('limits the change goal to 4000 characters with a counter', async () => {
    await uploadMode();
    const goalInput = screen.getByLabelText('Change goal') as HTMLInputElement;
    expect(goalInput.maxLength).toBe(4000);
    expect(screen.getByText('14 / 4000')).toBeTruthy();
  });
  it('offers only server-allowed audio types for the session file', async () => {
    await uploadMode();
    const accept = (screen.getByLabelText('Session file') as HTMLInputElement).accept;
    expect(accept).toContain('.mp3'); expect(accept).toContain('.ogg'); expect(accept).not.toContain('audio/*');
  });
  it('shows Retry (not Reload choices) for a failed prepare and retries the action', async () => {
    const { api } = await uploadMode(); chooseFile();
    api.upload.mockRejectedValueOnce(new Error('Upload too large'));
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    expect(await screen.findByText('Upload too large')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Reload choices' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it('keeps polling transcription with backoff after a failed status check and shows a non-blocking error', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { api } = await uploadMode(); chooseFile('Session file', 'recording.wav');
    api.upload.mockResolvedValueOnce({ upload_id: 'plain', status: 'transcribing', has_gold: false, speakers: [] });
    api.getUpload.mockRejectedValueOnce(new Error('net down')).mockRejectedValueOnce(new Error('net down'))
      .mockResolvedValueOnce({ upload_id: 'plain', status: 'awaiting_speakers', has_gold: false, speakers: [{ speaker: 'Detected', samples: ['Sample'] }] } as Upload);
    fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
    await screen.findByText('Transcribing recording…');
    const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    await advance(3000); expect(api.getUpload).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Could not check transcription status/)).toBeTruthy();
    expect(screen.getByText('Transcribing recording…')).toBeTruthy();
    await advance(3000); expect(api.getUpload).toHaveBeenCalledTimes(1);
    await advance(3100); expect(api.getUpload).toHaveBeenCalledTimes(2);
    await advance(6000); expect(api.getUpload).toHaveBeenCalledTimes(2);
    await advance(6100); expect(api.getUpload).toHaveBeenCalledTimes(3);
    expect(await screen.findByLabelText('Detected')).toBeTruthy();
    expect(screen.queryByText(/Could not check transcription status/)).toBeNull();
  });
});

it('retries preparation with the same input object so a completed PUT is not repeated', async () => {
  const { api } = await uploadMode(); chooseFile('Session file', 'session.wav');
  api.upload.mockRejectedValueOnce(new Error('completion unavailable'));
  fireEvent.click(screen.getByRole('button', { name: 'Prepare upload' }));
  await screen.findByText('completion unavailable');
  const initial = api.upload.mock.calls[0][0];
  fireEvent.click(screen.getByRole('button', { name: 'Retry' })); await screen.findByText(/Upload ready/);
  expect(api.upload.mock.calls[1][0]).toBe(initial);
});


it('saves optional run details only after explicit submit', async () => {
  const { api } = await mount(12);
  const slider = screen.getByRole('slider') as HTMLInputElement;
  expect(slider.style.getPropertyValue('--range-fill')).toBe('100%');
  fireEvent.change(screen.getByLabelText('Name (optional)'), { target: { value: 'Baseline' } });
  fireEvent.change(screen.getByLabelText('Description (optional)'), { target: { value: 'Compare the same sessions' } });
  expect(api.start).not.toHaveBeenCalled();
  fireEvent.click(start());
  await waitFor(() => expect(api.start).toHaveBeenCalledWith(expect.objectContaining({ name: 'Baseline', description: 'Compare the same sessions' })));
});

async function duplicateLaunch(errorField = 'error') {
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(new Response(JSON.stringify({ [errorField]: { code: 'duplicate_runs', matches: duplicates } }), { status: 409 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ ...launch, runs: [createdRun, { ...createdRun, run_id: 'run-2' }] })));
  const api = { ...makeApi(), start: createEvalApi('', fetcher).start };
  const onLaunchCreated = vi.fn();
  render(<NewRun api={api} onLaunchCreated={onLaunchCreated} />);
  await waitFor(() => expect(start().disabled).toBe(false));
  fireEvent.change(screen.getByLabelText('Name (optional)'), { target: { value: 'Baseline' } });
  const trigger = start();
  trigger.focus();
  fireEvent.click(trigger);
  const dialog = await screen.findByRole('dialog', { name: 'Duplicate runs' });
  return { dialog, fetcher, onLaunchCreated, trigger };
}

it('links each duplicate to its Compare or run detail view in a new tab and resends the original launch with permission', async () => {
  const { dialog, fetcher, onLaunchCreated } = await duplicateLaunch();
  const links = within(dialog).getAllByRole('link', { name: 'Open' });
  expect(links).toHaveLength(3);
  for (const [index, link] of links.entries()) {
    expect(link.getAttribute('target')).toBe('_blank');
    const query = new URL(link.getAttribute('href')!, window.location.href).searchParams;
    if (index === 0) {
      expect(query.get('view')).toBe('compare');
      expect(query.get('runs')).toBe('done/run');
    } else {
      expect(query.get('view')).toBeNull();
      expect(query.get('run')).toBe(duplicates[index].run_id);
    }
  }
  expect(onLaunchCreated).not.toHaveBeenCalled();
  const override = within(dialog).getByRole('button', { name: 'Run all anyway' });
  fireEvent.click(override);
  fireEvent.click(override);
  await waitFor(() => expect(onLaunchCreated).toHaveBeenCalledExactlyOnceWith(['run-1', 'run-2']));
  expect(fetcher).toHaveBeenCalledTimes(2);
  const original = JSON.parse(String(fetcher.mock.calls[0][1]?.body));
  expect(original).not.toHaveProperty('allow_duplicates');
  expect(fetcher.mock.calls[1][0]).toBe('/v1/runs');
  expect(JSON.parse(String(fetcher.mock.calls[1][1]?.body))).toEqual({ ...original, allow_duplicates: true });
  expect(screen.queryByRole('dialog')).toBeNull();
});

it('cancels the duplicate dialog without another launch and restores focus to Start', async () => {
  const { dialog, fetcher, onLaunchCreated, trigger } = await duplicateLaunch('detail');
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(trigger));
  expect(fetcher).toHaveBeenCalledOnce();
  expect(onLaunchCreated).not.toHaveBeenCalled();
});
