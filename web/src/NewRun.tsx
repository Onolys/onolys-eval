import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Badge, Button, Checkbox, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, Input, Select, SlowStartNotice, Textarea } from '@onolys/common';
import { sourceLine, originalMedia } from './sourceMedia';
import { DuplicateRunsError, type CodedSpan, type Dataset, type DatasetMetadata, type DuplicateRun, type EvalApi, type Mode, type Options, type RunInput, type Selection, type Upload, type UploadInput } from './api';
import { buildCompareUrl } from './compare/compareUrl';
import { MAX_UNITS } from './constants';
import { comboKey, countText, effortsFor, modelChoices, modelMap, planCount, restrictSelection, skippedText, tiersFor, tooLargeMessage, validateSelection } from './matrix';

const emptySelection: Selection = { models: [], tiers: [], efforts: [] };
const message = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong. Please try again.';
const POLL_MS = 3000, MAX_POLL_MS = 30000;
const MAX_GOAL = 4000; // RunRequest.change_goal limit
const toggle = (values: string[], value: string) => values.includes(value) ? values.filter(v => v !== value) : [...values, value];

const DEFAULT_SESSIONS = 50;

/** Labelled @onolys/common checkbox (as in prod forms). */
function Check({ checked, disabled, onChange, children }: { checked: boolean; disabled?: boolean; onChange: (checked: boolean) => void; children: React.ReactNode }) {
  return <label><Checkbox className="size-5 min-h-5 min-w-5" checked={checked} disabled={disabled} onCheckedChange={value => onChange(value === true)} />{children}</label>;
}

export function NewRun({ api, onLaunchCreated }: { api: EvalApi; onLaunchCreated: (ids: string[]) => void }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [mode, setMode] = useState<Mode>('dataset');
  const [options, setOptions] = useState<Options>();
  const [optionsLoading, setOptionsLoading] = useState(true);
  const [datasets, setDatasets] = useState<DatasetMetadata[]>([]);
  const [datasetId, setDatasetId] = useState('');
  const [dataset, setDataset] = useState<Dataset>();
  const [sessionLimit, setSessionLimit] = useState(0);
  const [engines, setEngines] = useState<string[]>([]);
  const [selection, setSelection] = useState<Selection>(emptySelection);
  const [repeats, setRepeats] = useState<1 | 3>(1);
  const [file, setFile] = useState<File>();
  const [gold, setGold] = useState<File>();
  const [goal, setGoal] = useState('');
  const [language, setLanguage] = useState('');
  const [overrideSpan, setOverrideSpan] = useState(false);
  const [spanUnit, setSpanUnit] = useState('turns');
  const [spanStart, setSpanStart] = useState('0');
  const [spanEnd, setSpanEnd] = useState('');
  const [upload, setUpload] = useState<Upload>();
  const [clinician, setClinician] = useState('');
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const startButton = useRef<HTMLButtonElement>(null);
  const [duplicates, setDuplicates] = useState<{ input: RunInput; matches: DuplicateRun[] } | null>(null);
  const [error, setError] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [errorKind, setErrorKind] = useState<'load' | 'action'>('load');
  const [pollError, setPollError] = useState('');
  const lastAction = useRef<(() => Promise<void>) | undefined>(undefined);
  const uploadId = upload?.upload_id;
  const uploadStatus = upload?.status;

  useEffect(() => {
    let active = true;
    api.options(mode, mode === 'upload' ? uploadId : undefined).then(result => {
      if (!active) return;
      const defaults = result.defaults[mode];
      const choices = modelChoices(result, defaults.engines);
      setOptions(result);
      setEngines(defaults.engines);
      setSelection(choices.mixed ? defaults.selection : restrictSelection(choices.models, defaults.selection));
      setOptionsLoading(false);
    }).catch(e => { if (active) { setErrorKind('load'); setError(message(e)); setOptions(undefined); setEngines([]); setSelection(emptySelection); setOptionsLoading(false); } });
    return () => { active = false; };
  }, [api, mode, uploadId, loadAttempt]);

  useEffect(() => {
    let active = true;
    api.datasets().then(result => {
      if (!active) return;
      setDatasets(result.datasets);
      setDatasetId(current => result.datasets.some(d => d.dataset_id === current) ? current : (result.datasets[0]?.dataset_id ?? ''));
    }).catch(e => { if (active) { setErrorKind('load'); setError(message(e)); } });
    return () => { active = false; };
  }, [api, loadAttempt]);

  useEffect(() => {
    if (!datasetId || mode !== 'dataset') return;
    let active = true;
    api.dataset(datasetId).then(result => {
      if (!active) return;
      setDataset(result); setSessionLimit(Math.min(DEFAULT_SESSIONS, result.sessions.length));
    }).catch(e => { if (active) { setErrorKind('load'); setError(message(e)); } });
    return () => { active = false; };
  }, [api, datasetId, mode, loadAttempt]);

  useEffect(() => {
    if (!uploadId || uploadStatus !== 'transcribing' || mode !== 'upload') return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;
    const poll = async () => {
      try {
        const result = await api.getUpload(uploadId, controller.signal);
        if (controller.signal.aborted) return;
        failures = 0; setPollError('');
        setUpload(result);
        if (result.status === 'transcribing') timer = setTimeout(() => void poll(), POLL_MS);
      } catch (e) {
        if (controller.signal.aborted) return;
        failures += 1; setPollError(message(e));
        timer = setTimeout(() => void poll(), Math.min(POLL_MS * 2 ** failures, MAX_POLL_MS));
      }
    };
    timer = setTimeout(() => void poll(), POLL_MS);
    return () => { clearTimeout(timer); controller.abort(); setPollError(''); };
  }, [api, uploadId, uploadStatus, mode]);

  const invalidateUpload = () => {
    if (upload) setOptionsLoading(true);
    setUpload(undefined); setClinician(''); setPollError(''); setError('');
  };
  const changeMode = (next: Mode) => {
    if (mode === next) return;
    setMode(next); setOptions(undefined); setOptionsLoading(true); setEngines([]); setSelection(emptySelection); setError('');
    setDataset(undefined); setSessionLimit(0);
  };
  const datasetReady = !!dataset && dataset.dataset_id === datasetId;
  const totalSessions = datasetReady ? dataset.sessions.length : 0;
  const shownLimit = Math.min(sessionLimit, totalSessions);
  const sessionIds = datasetReady ? dataset.sessions.slice(0, shownLimit).map(s => s.session_id) : [];
  const startNumber = Number(spanStart), endNumber = Number(spanEnd);
  const spanValid = !overrideSpan || (spanStart !== '' && spanEnd !== '' && Number.isInteger(startNumber) && Number.isInteger(endNumber) && startNumber >= 0 && endNumber > startNumber);
  const codedSpan: CodedSpan | undefined = !overrideSpan || !spanValid ? undefined : spanUnit === 'turns' ? { start_turn: startNumber, end_turn: endNumber } : { start_ms: startNumber, end_ms: endNumber };
  const sessionCount = mode === 'dataset' ? sessionIds.length : 1;
  const models = options?.models ?? [];
  const choices = modelChoices(options, engines);
  const validation = choices.mixed
    ? { error: 'A chat evaluation and a classifier evaluation cannot use the same model. Start them as separate runs.' }
    : validateSelection(modelMap(models), selection);
  const combos = validation.error === undefined ? validation.combos : [];
  const dropped = validation.error === undefined ? validation.dropped : [];
  const plan = planCount(sessionCount, engines, combos.length, repeats);
  const unitCount = plan.units;
  const tooLarge = unitCount > MAX_UNITS;
  const tiers = tiersFor(models, selection.models);
  const efforts = effortsFor(models, selection.tiers);
  const toggleEngine = (id: string) => {
    const next = toggle(engines, id);
    const nextChoices = modelChoices(options, next);
    setEngines(next);
    if (!nextChoices.mixed) setSelection(cur => restrictSelection(nextChoices.models, cur));
  };
  const pruneEfforts = (next: Selection): Selection => ({ ...next, efforts: next.efforts.filter(e => effortsFor(models, next.tiers).includes(e)) });
  const toggleModel = (id: string) => setSelection(cur => {
    if (!cur.models.includes(id)) return { ...cur, models: [...cur.models, id] };
    return restrictSelection(models.filter(m => m.id !== id), cur);
  });
  const toggleTier = (id: string) => setSelection(cur => cur.tiers.includes(id) ? pruneEfforts({ ...cur, tiers: cur.tiers.filter(t => t !== id) }) : { ...cur, tiers: [...cur.tiers, id] });
  const toggleEffort = (id: string) => setSelection(cur => ({ ...cur, efforts: toggle(cur.efforts, id) }));
  const canPrepare = !!file && !!goal.trim() && !!language.trim() && spanValid && !busy && !upload;
  const canStart = !duplicates && !busy && !optionsLoading && unitCount > 0 && !tooLarge && validation.error === undefined && (mode === 'dataset' ? datasetReady && sessionIds.length > 0 : upload?.status === 'ready' && !!goal.trim() && !!language.trim() && spanValid);

  const mutate = async (operation: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true; setBusy(true); setError(''); lastAction.current = operation;
    try { await operation(); } catch (e) { setErrorKind('action'); setError(message(e)); }
    finally { inFlight.current = false; setBusy(false); }
  };
  const saveUpload = () => {
    if (!canPrepare || !file) return;
    const input: UploadInput = { file, ...(gold ? { gold } : {}), change_goal: goal.trim(), language: language.trim(), ...(codedSpan ? { coded_span: codedSpan } : {}) };
    void mutate(async () => {
      const saved = await api.upload(input);
      setOptionsLoading(true); setUpload(saved); setClinician('');
    });
  };
  const launchRun = (input: RunInput) => void mutate(async () => {
    try {
      const launch = await api.start(input);
      onLaunchCreated(launch.runs.map(run => run.run_id));
    } catch (e) {
      if (!(e instanceof DuplicateRunsError) || input.allow_duplicates) throw e;
      setDuplicates({ input, matches: e.matches });
    }
  });
  const runDetails = { ...(name ? { name } : {}), ...(description ? { description } : {}) };
  const startRun = () => {
    if (!canStart) return;
    const input: RunInput = {
      input: mode === 'dataset' ? { dataset_id: datasetId, session_ids: sessionIds } : { upload_id: upload!.upload_id },
      engines, selection, repeats, ...runDetails,
      ...(mode === 'upload' ? { change_goal: goal.trim(), language: language.trim(), ...(codedSpan ? { coded_span: codedSpan } : {}) } : {}),
    };
    launchRun(input);
  };

  const selectedDataset = datasets.find(d => d.dataset_id === datasetId);
  return <section className="new-run">
    <h1>New run</h1>
    <p>Compare MITI 4.2.1 coding across engines and human scores.</p>
    {error && <div role="alert"><p>{error}</p>{errorKind === 'action' ? <Button type="button" disabled={busy} onClick={() => { const action = lastAction.current; if (action) void mutate(action); else setError(''); }}>Retry</Button> : <Button type="button" disabled={busy} onClick={() => { setError(''); setOptionsLoading(true); setLoadAttempt(n => n + 1); }}>Reload choices</Button>}</div>}
    <form aria-busy={busy} onSubmit={event => { event.preventDefault(); startRun(); }}>
      {busy && <p role="status">Working…</p>}
      <fieldset disabled={busy}><legend>Run details</legend>
        <label>Name (optional)<Input value={name} maxLength={200} onChange={event => setName(event.target.value)} /></label>
        <label>Description (optional)<Textarea value={description} maxLength={4000} rows={3} onChange={event => setDescription(event.target.value)} /></label>
      </fieldset>
      <fieldset disabled={busy}><legend>Input</legend>
        <div className="choice-row">{(['dataset', 'upload'] as const).map(value => <label key={value}><input type="radio" name="mode" checked={mode === value} onChange={() => changeMode(value)} />{value === 'dataset' ? 'Dataset' : 'Upload'}</label>)}</div>
        {mode === 'dataset' ? <>
          <label>Choose dataset<Select value={datasetId} onChange={event => { setDatasetId(event.target.value); setDataset(undefined); setSessionLimit(0); setError(''); }}><option value="" disabled>Select a dataset</option>{datasets.map(d => <option key={d.dataset_id} value={d.dataset_id}>{d.title} ({originalMedia(d.source_media)})</option>)}</Select></label>
          {selectedDataset && <dl className="dataset-source" data-testid="dataset-source">{sourceLine(selectedDataset).split(' · ').map(line => { const separator = line.indexOf(':'); return <div key={line}><dt>{separator >= 0 ? line.slice(0, separator) : 'MITI version'}</dt><dd>{separator >= 0 ? line.slice(separator + 2) : line}</dd></div>; })}</dl>}
          {datasetReady && totalSessions > 0 && <label className="session-limit">Sessions to run: {shownLimit} of {totalSessions}<input type="range" style={{ '--range-fill': `${totalSessions <= 1 ? 100 : (shownLimit - 1) / (totalSessions - 1) * 100}%` } as CSSProperties} min={1} max={totalSessions} step={1} value={shownLimit} aria-valuetext={`${shownLimit} of ${totalSessions} sessions`} onChange={event => setSessionLimit(Number(event.target.value))} /></label>}
        </> : <>
          <label>Session file<Input type="file" accept=".mp3,.wav,.m4a,.webm,.ogg,.json,.txt" onChange={event => { invalidateUpload(); setFile(event.target.files?.[0]); }} /></label>
          <p>Recordings up to 300 MiB. Files over 25 MiB upload directly to storage. Keep this page open; refreshing starts a new upload.</p>
          <label>Gold file (optional)<Input type="file" accept=".json,application/json" onChange={event => { invalidateUpload(); setGold(event.target.files?.[0]); }} /></label>
          <label>Change goal<Input value={goal} maxLength={MAX_GOAL} onChange={event => { invalidateUpload(); setGoal(event.target.value); }} /></label><small>{goal.length} / {MAX_GOAL}</small>
          <label>Language<Input value={language} placeholder="e.g. en" onChange={event => { invalidateUpload(); setLanguage(event.target.value); }} /></label>
          <Check checked={overrideSpan} onChange={value => { invalidateUpload(); setOverrideSpan(value); }}>Override coded portion</Check>
          {overrideSpan && <fieldset><legend>Coded portion</legend><p>Start is included; end is excluded. Turn numbers start at zero.</p>
            <label>Measure in<Select value={spanUnit} onChange={event => { invalidateUpload(); setSpanUnit(event.target.value); }}><option value="turns">Transcript turns</option><option value="ms">Milliseconds</option></Select></label>
            <label>Start<Input type="number" min="0" step="1" value={spanStart} onChange={event => { invalidateUpload(); setSpanStart(event.target.value); }} /></label>
            <label>End<Input type="number" min="1" step="1" value={spanEnd} onChange={event => { invalidateUpload(); setSpanEnd(event.target.value); }} /></label>
            {!spanValid && <p>Enter whole numbers with end greater than start.</p>}
          </fieldset>}
          {gold && overrideSpan && <p>Human scores keep the coded portion in the gold file if it differs from your chosen portion.</p>}
          <Button type="button" disabled={!canPrepare} onClick={saveUpload}>{busy && !upload ? 'Preparing…' : 'Prepare upload'}</Button>
          {upload?.status === 'transcribing' && <p role="status">Transcribing recording…</p>}{pollError && <p role="status">Could not check transcription status ({pollError}). Still trying…</p>}
          {upload?.status === 'ready' && <p role="status">Upload ready: {file?.name}</p>}
          {upload?.status === 'failed' && <div role="alert"><p>{upload.error?.message || 'Could not prepare this recording. Please try again.'}</p><Button type="button" onClick={invalidateUpload}>Try upload again</Button></div>}
          {upload?.status === 'awaiting_speakers' && <fieldset><legend>Pick the clinician</legend>
            <p>Choose the speaker who is the clinician in this session.</p>
            {upload.speakers.map(s => <div key={s.speaker}><label><input type="radio" name="clinician" checked={clinician === s.speaker} onChange={() => setClinician(s.speaker)} />{s.speaker}</label>{s.samples.map((sample, i) => <blockquote key={i}>{sample}</blockquote>)}</div>)}
            <Button type="button" disabled={!clinician || busy} onClick={() => void mutate(async () => { setUpload(await api.speakers(upload.upload_id, clinician)); })}>Confirm clinician</Button>
          </fieldset>}
        </>}
      </fieldset>
      <div className="configuration-row">
      <fieldset disabled={busy || optionsLoading}><legend>Engines</legend>{optionsLoading && <p role="status">Loading choices…</p>}<SlowStartNotice pending={optionsLoading && !error} />{options?.engines.map(e => <Check key={e.id} checked={engines.includes(e.id)} onChange={() => toggleEngine(e.id)}>{e.label}</Check>)}</fieldset>
      <fieldset disabled={busy || optionsLoading}><legend>Models</legend>{models.map(m => <Check key={m.id} checked={selection.models.includes(m.id)} disabled={!choices.models.includes(m)} onChange={() => toggleModel(m.id)}>{m.label}</Check>)}</fieldset>
      <fieldset disabled={busy || optionsLoading || choices.mixed}><legend>Tiers</legend>{tiers.map(t => <Check key={t.id} checked={selection.tiers.includes(t.id)} onChange={() => toggleTier(t.id)}>{t.id}</Check>)}</fieldset>
      <fieldset disabled={busy || optionsLoading || choices.mixed}><legend>Efforts</legend>{efforts.map(e => <Check key={e} checked={selection.efforts.includes(e)} onChange={() => toggleEffort(e)}>{e}</Check>)}</fieldset>
      </div>
      <label>Runs per cell<Select disabled={busy} value={repeats} onChange={event => setRepeats(Number(event.target.value) as 1 | 3)}><option value="1">1</option><option value="3">3</option></Select></label>
      <p>Each repeat codes the same session again with each selected engine and model configuration. Choose 3 to compare variation between attempts.</p>
      <p className="planned" aria-live="polite">{countText(plan)}</p>
      {combos.length > 0 && <details><summary>Combos ({combos.length})</summary><ul>{combos.map(c => <li key={comboKey(c)}>{comboKey(c)}</li>)}</ul></details>}
      {dropped.length > 0 && <ul aria-label="Skipped combos" className="mb-4">{skippedText(dropped).map(t => <li key={t}>{t}</li>)}</ul>}
      {tooLarge ? <p role="status">{tooLargeMessage(unitCount)}</p> : options && validation.error !== undefined && <p role="status">{validation.error}</p>}
      <Button ref={startButton} type="submit" disabled={!canStart}>{busy && upload?.status === 'ready' ? 'Working…' : 'Start run'}</Button>
    </form>
    <Dialog open={duplicates !== null} onOpenChange={open => { if (!open) setDuplicates(null); }}>
      <DialogContent onCloseAutoFocus={event => { event.preventDefault(); startButton.current?.focus(); }}>
        <DialogHeader>
          <DialogTitle>Duplicate runs</DialogTitle>
          <DialogDescription>These runs already use the same sessions and settings. Open an existing run or start the entire launch again.</DialogDescription>
        </DialogHeader>
        <ul className="max-h-[50vh] space-y-3 overflow-y-auto">
          {duplicates?.matches.map(match => {
            const href = buildCompareUrl(match.status === 'done'
              ? { view: 'compare', runs: [match.run_id] }
              : { view: 'run', run: match.run_id }, window.location.search);
            return <li key={match.run_id} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 border-b pb-2">
              <div className="min-w-0">
                <p className="break-words">{match.engine} · {match.combo_key}</p>
                <p className="text-sm text-muted-foreground"><time dateTime={match.created_at}>{new Date(match.created_at).toLocaleString()}</time> · Engine version {match.engine_version}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant="secondary">{match.status}</Badge>
                <a className="underline" href={href} target="_blank" rel="noopener noreferrer">Open</a>
              </div>
            </li>;
          })}
        </ul>
        <DialogFooter>
          <Button type="button" variant="ghost" onClick={() => setDuplicates(null)}>Cancel</Button>
          <Button type="button" onClick={() => {
            if (!duplicates) return;
            setDuplicates(null);
            launchRun({ ...duplicates.input, allow_duplicates: true });
          }}>Run all anyway</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </section>;
}
