import { useEffect, useId, useRef, useState, type SyntheticEvent } from 'react';
import { Badge, Button, Checkbox, DataTable, NOTE, type Column, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, Input, SlowStartNotice, Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@onolys/common';
import { ApiError } from './api';
import { CancelRunDialog, CancellationNote, canCancelRun, isActiveRun, mergeRunStatus } from './CancelRunDialog';
import { PartialBadge, partialStatusText } from './RunStatus';
import { RunConfigDialog, savedConfiguration } from './RunConfigDialog';
import './runs.css';
import { EvalLink, type CompareNavigate } from './compare/CompareLink';
import { engineVersionLabel } from './run/engineVersion';
import { RunHeader } from './run/RunHeader';
import { UnitTable } from './run/UnitTable';
import { RunStatusChips } from './run/RunStatusChips';
import { formatEstimatedCost, UsageTiles } from './run/UsageTiles';
import { AlertsStrip } from './run/AlertsStrip';
import { COMPARABLE_RUN_STATES, MAX_COMPARE_COMBOS, TERMINAL_RUN_STATES, isActiveStatus } from './constants';
import { navigateEval } from './evalNavigation';
import type { EvalApi, RunDetail, RunSummary } from './api';

const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Could not load run. Please try again.';
const terminal = (status: string) => !isActiveStatus(status);
const deletable = (status: string) => TERMINAL_RUN_STATES.includes(status);
const statusLabel = (run: RunSummary, cancelRequested = false) => cancelRequested && !terminal(run.status) ? 'cancelling' : partialStatusText(run) ?? (run.status === 'cancelled' ? (run.done_units > 0 ? 'Cancelled' : 'Cancelled — no units completed') : run.status);
const dateText = (iso: string) => { const date = new Date(iso); return Number.isNaN(date.getTime()) ? iso : date.toLocaleString(); };
const localDate = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '' : `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
};
const POLL_MS = 3000, MAX_POLL_MS = 30000;
const inputName = (run: RunSummary) => 'dataset_id' in run.input ? run.input.dataset_id : run.input.upload_id;

const runName = (run: RunSummary) => run.name || inputName(run);
const hasResults = (run: RunSummary) => COMPARABLE_RUN_STATES.includes(run.status) && run.done_units > 0;

function useRerun(api: EvalApi, onOpen: (id: string) => void) {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const rerun = async (run: RunSummary) => {
    if (lock.current) return;
    lock.current = true;
    setPending(true);
    setError('');
    try {
      const created = await api.rerun(run.run_id);
      onOpen(created.run_id);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      lock.current = false;
      setPending(false);
    }
  };
  return { rerun, pending, error };
}

function RunActions({ run, onOpen, onNavigate, onRerun, rerunPending, onDelete, onCancel }: {
  run: RunSummary; onOpen: (id: string) => void; onNavigate: CompareNavigate;
  onRerun: (run: RunSummary) => void; rerunPending: boolean; onDelete: (run: RunSummary, trigger: HTMLElement | null) => void;
  onCancel: (run: RunSummary, trigger: HTMLElement | null) => void;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const openingDialog = useRef(false);
  const open = hasResults(run);
  return <span className="history-actions">
    <EvalLink state={open ? { view: 'compare', runs: [run.run_id] } : { view: 'run', run: run.run_id }}
      navigate={open ? onNavigate : () => onOpen(run.run_id)}>Open</EvalLink>
    <DropdownMenu>
      <DropdownMenuTrigger asChild><Button ref={trigger} variant="ghost" size="icon" aria-label={`Actions for ${runName(run)}`}>⋮</Button></DropdownMenuTrigger>
      <DropdownMenuContent align="end" onCloseAutoFocus={event => {
        if (openingDialog.current) { event.preventDefault(); openingDialog.current = false; }
      }}>
        <DropdownMenuItem disabled={rerunPending || run.status === 'deleting'} onSelect={() => onRerun(run)}>Re-run</DropdownMenuItem>
        {canCancelRun(run) && <DropdownMenuItem onSelect={() => { openingDialog.current = true; onCancel(run, trigger.current); }}>Cancel run</DropdownMenuItem>}
        {deletable(run.status) && <DropdownMenuItem onSelect={() => { openingDialog.current = true; onDelete(run, trigger.current); }}>Delete</DropdownMenuItem>}
        <DropdownMenuItem onSelect={() => onOpen(run.run_id)}>Details</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  </span>;
}

function HistoryStatus({ run }: { run: RunSummary }) {
  return <>
    {run.status === 'partial' ? <PartialBadge run={run} short /> : <Badge variant="outline">{statusLabel(run, Boolean(run.cancel_requested))}</Badge>}
    {isActiveRun(run) && <span className="block text-sm text-muted-foreground">{run.done_units} of {run.total_units} units done{run.running_units ? `, ${run.running_units} running` : ''}</span>}
    <CancellationNote run={run} />
  </>;
}

const historyColumns: Column<RunSummary>[] = [
  { key: 'date', header: 'Date', width: '11%', value: run => run.created_at, render: run => <time dateTime={run.created_at}>{dateText(run.created_at)}</time> },
  { key: 'dataset', header: 'Dataset', width: '9%', priority: 'low', value: inputName },
  { key: 'sessions', header: 'Sessions', width: '6%', value: run => run.session_count },
  { key: 'engine', header: 'Evaluation type', width: '11%', value: run => run.engine },
  { key: 'model', header: 'Model / tier', width: '11%', value: run => `${run.combo.model} / ${run.combo.tier}` },
  { key: 'settings', header: 'Settings', width: '9%', priority: 'low', value: run => `${run.combo.effort} · ${run.repeats} ${run.repeats === 1 ? 'repeat' : 'repeats'}` },
  { key: 'version', header: 'Engine version', width: '9%', priority: 'low', value: run => run.engine_version, render: run => <Tooltip>
    <TooltipTrigger type="button" className="flex-col items-start text-left">
      <span>{engineVersionLabel(run.engine_version)}</span><span className={NOTE}>{run.engine_git_sha.slice(0, 7)}</span>
    </TooltipTrigger>
    <TooltipContent className="max-w-[calc(100vw-2rem)] [overflow-wrap:anywhere]">{run.engine_git_sha}</TooltipContent>
  </Tooltip> },
  { key: 'status', header: 'Status', width: '8%', value: run => statusLabel(run, Boolean(run.cancel_requested)), render: run => <HistoryStatus run={run} /> },
  { key: 'failures', header: 'Failures', width: '5%', priority: 'low', value: run => run.failed_units },
  { key: 'cost', header: 'Cost', width: '6%', priority: 'low', value: run => run.cost_usd_est, render: run => formatEstimatedCost(run.cost_usd_est) },
];
const filterColumns = historyColumns.filter(column => column.key !== 'date');

const openRun = (id: string) => navigateEval({ view: 'run', run: id });
export function RunView({ api, runId, onOpen = openRun, onNavigate = navigateEval }: {
  api: EvalApi; runId: string; onOpen?: (id: string) => void; onNavigate?: CompareNavigate;
}) {
  const rerun = useRerun(api, onOpen);
  const [run, setRun] = useState<RunDetail>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [toCancel, setToCancel] = useState<RunSummary | null>(null);
  const cancelTrigger = useRef<HTMLElement | null>(null);
  const [missing, setMissing] = useState(false);
  const [configuration, setConfiguration] = useState<RunSummary | null>(null);
  const configTrigger = useRef<HTMLElement | null>(null);
  const stop = useRef<() => void>(() => {});
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const halt = () => { clearTimeout(timer); controller.abort(); };
    stop.current = halt;
    let failures = 0;
    const poll = async () => {
      try {
        const value = await api.run(runId, controller.signal);
        if (controller.signal.aborted) return;
        failures = 0; setError(''); setMissing(false);
        setRun(previous => previous ? mergeRunStatus(previous, value) : value);
        if (!terminal(value.status)) timer = setTimeout(() => void poll(), POLL_MS);
      } catch (e) {
        if (controller.signal.aborted) return;
        failures += 1; setError(errorMessage(e));
        if (e instanceof ApiError && e.status === 404) { setMissing(true); return; }
        timer = setTimeout(() => void poll(), Math.min(POLL_MS * 2 ** (failures - 1), MAX_POLL_MS));
      }
    };
    void poll(); return halt;
  }, [api, runId, attempt]);
  return <section className="run-detail">{error && <div role="alert">{error}{!missing && run && !terminal(run.status) && ' Still trying to refresh.'}<button onClick={() => { setError(''); setMissing(false); setAttempt(n => n + 1); }}>Retry run status</button></div>}
    {rerun.error && <p role="alert">{rerun.error}</p>}
    {!run ? (!error && <><h1>Run - {runId}</h1><p role="status">Loading run…</p></>) : <>
      <RunHeader run={run} onNavigate={onNavigate} onRerun={rerun.rerun} rerunPending={rerun.pending}
        onConfig={(value, trigger) => { configTrigger.current = trigger; setConfiguration(value); }}
        onCancel={(value, trigger) => { cancelTrigger.current = trigger; setToCancel(value); }}><RunStatusChips run={run} /></RunHeader>
      <UsageTiles run={run} />
      <AlertsStrip run={run} />
      <UnitTable api={api} runId={runId} run={run} />
    </>}<CancelRunDialog api={api} run={toCancel} returnFocus={cancelTrigger} onClose={() => setToCancel(null)} onUpdated={fresh => { if (!isActiveRun(fresh)) stop.current(); setRun(fresh); }} /><RunConfigDialog returnFocus={configTrigger} run={configuration} onClose={() => setConfiguration(null)} />
  </section>;
}
export function History({ api, onOpen = openRun, onNavigate = navigateEval }: { api: EvalApi; onOpen?: (id: string) => void; onNavigate?: CompareNavigate }) {
  const rerun = useRerun(api, onOpen);
  const [runs, setRuns] = useState<RunSummary[]>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [cursor, setCursor] = useState<string>();
  const [nextCursor, setNextCursor] = useState<string | null>();
  const [loading, setLoading] = useState(true);
  const [source, setSource] = useState(api);
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [from, setFrom] = useState(''), [to, setTo] = useState('');
  const [sorting, setSorting] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [toCancel, setToCancel] = useState<RunSummary | null>(null);
  const cancelTrigger = useRef<HTMLElement | null>(null);
  const [toDelete, setToDelete] = useState<RunSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const deleteTrigger = useRef<HTMLElement | null>(null);
  const filterId = useId();
  const exhaustive = Boolean(query.trim() || from || to || sorting || Object.values(filters).some(Boolean));
  if (source !== api) {
    setSource(api); setRuns(undefined); setCursor(undefined); setNextCursor(undefined); setLoading(true); setError(''); setSelected([]);
  }
  useEffect(() => {
    const controller = new AbortController();
    api.runs(controller.signal, cursor).then(value => {
      if (controller.signal.aborted) return;
      if (value.next_cursor && value.next_cursor === cursor) throw new Error('History returned the same page cursor. Please retry.');
      setRuns(previous => cursor ? [...(previous ?? []), ...value.runs.filter(run => !previous?.some(old => old.run_id === run.run_id))] : value.runs);
      setNextCursor(value.next_cursor ?? null); setLoading(false);
    }).catch(e => { if (!controller.signal.aborted) { setError(errorMessage(e)); setLoading(false); } });
    return () => controller.abort();
  }, [api, attempt, cursor]);
  const activeIds = JSON.stringify((runs ?? []).filter(isActiveRun).map(run => run.run_id));
  useEffect(() => {
    const ids = JSON.parse(activeIds) as string[];
    if (!ids.length) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      await Promise.all(ids.map(async id => {
        try {
          const fresh = await api.run(id, controller.signal);
          if (!controller.signal.aborted) setRuns(previous => previous?.map(old => old.run_id === id ? mergeRunStatus(old, fresh) : old));
        } catch (e) { if (!controller.signal.aborted) setError(errorMessage(e)); }
      }));
      if (!controller.signal.aborted) timer = setTimeout(() => void poll(), POLL_MS);
    };
    timer = setTimeout(() => void poll(), POLL_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [api, activeIds, attempt]);
  // Search, filters and sorting must include the entire history, using summaries only.
  useEffect(() => {
    if (exhaustive && nextCursor && !loading && !error) {
      const timer = setTimeout(() => { setLoading(true); setCursor(nextCursor); }, 0);
      return () => clearTimeout(timer);
    }
  }, [exhaustive, nextCursor, loading, error]);
  const visible = (runs ?? []).filter(run => {
    const date = localDate(run.created_at);
    if ((from && date < from) || (to && date > to)) return false;
    if (filterColumns.some(column => filters[column.key] && !String(column.value(run) ?? '').toLocaleLowerCase().includes(filters[column.key].toLocaleLowerCase()))) return false;
    if (!query.trim()) return true;
    const haystack = `${JSON.stringify(savedConfiguration(run))} ${historyColumns.map(column => column.value(run)).join(' ')} ${dateText(run.created_at)}`;
    return haystack.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
  });
  const sessionHash = runs?.find(run => run.run_id === selected[0])?.session_set_hash;
  const selectDisabled = (run: RunSummary) => {
    if (!hasResults(run)) return 'No finished results';
    if (sessionHash !== undefined && sessionHash !== run.session_set_hash) return 'different sessions';
    if (selected.length >= MAX_COMPARE_COMBOS && !selected.includes(run.run_id)) return `Compare up to ${MAX_COMPARE_COMBOS} runs`;
    return undefined;
  };
  // DataTable owns sorting. Load the full history when a sortable header is activated.
  const startSorting = (event: SyntheticEvent) => {
    if (event.target instanceof Element && event.target.closest('th[aria-sort]')) setSorting(true);
  };
  const confirmDelete = async () => {
    if (!toDelete || deleting) return;
    setDeleting(true); setDeleteError('');
    try {
      await api.deleteRun(toDelete.run_id);
      const id = toDelete.run_id;
      setRuns(previous => previous?.map(run => run.run_id === id ? { ...run, status: 'deleting' } : run));
      setSelected(previous => previous.filter(runId => runId !== id));
      setToDelete(null);
    } catch (e) { setDeleteError(errorMessage(e)); }
    setDeleting(false);
  };
  const columns: Column<RunSummary>[] = [
    { key: 'select', header: 'Select', width: '5%', value: () => null, sortable: false, render: run => {
      const reason = selectDisabled(run);
      return <Checkbox aria-label={`Select ${runName(run)}`} checked={selected.includes(run.run_id)}
        className="history-select" aria-disabled={Boolean(reason)} title={reason} onCheckedChange={checked => {
          if (reason) return;
          setSelected(previous => checked ? [...previous, run.run_id] : previous.filter(id => id !== run.run_id));
        }} />;
    } },
    ...historyColumns.map(column => column.key === 'dataset' ? {
      ...column, render: (run: RunSummary) => <EvalLink state={{ run: run.run_id, view: 'run' }} navigate={() => onOpen(run.run_id)}>{inputName(run)}</EvalLink>,
    } : column),
    { key: 'actions', header: 'Actions', width: '10%', value: () => null, sortable: false, render: run =>
      <RunActions run={run} onOpen={onOpen} onNavigate={onNavigate} onRerun={rerun.rerun} rerunPending={rerun.pending}
        onCancel={(saved, trigger) => { cancelTrigger.current = trigger; setToCancel(saved); }}
        onDelete={(target, trigger) => { deleteTrigger.current = trigger; setDeleteError(''); setToDelete(target); }} /> },
  ];
  return <section className="history"><h1>History</h1>
    <label htmlFor={`${filterId}-search`} className="history-search">Search history<Input id={`${filterId}-search`} type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search saved settings, names, descriptions…" /></label>
    <fieldset className="history-filters"><legend>Filter history</legend>
      <label htmlFor={`${filterId}-from`}>Date from<Input id={`${filterId}-from`} type="date" value={from} onChange={event => setFrom(event.target.value)} /></label><label htmlFor={`${filterId}-to`}>Date to<Input id={`${filterId}-to`} type="date" value={to} onChange={event => setTo(event.target.value)} /></label>
      {filterColumns.map(({ key, header }) => <label key={key} htmlFor={`${filterId}-${key}`}>{header}<Input id={`${filterId}-${key}`} aria-label={`Filter ${header}`} value={filters[key] ?? ''} onChange={event => setFilters(previous => ({ ...previous, [key]: event.target.value }))} /></label>)}
    </fieldset>
    {error && <div role="alert">{error}{exhaustive && ' Results are incomplete until history finishes loading.'}<Button disabled={loading} onClick={() => { setError(''); setLoading(true); setAttempt(n => n + 1); }}>Retry history</Button></div>}
    {rerun.error && <p role="alert">{rerun.error}</p>}
    {runs && runs.length === 0 ? <p>No saved runs yet.</p> : runs && <>
      <div className="history-compare">
        <Button type="button" disabled={!selected.length} onClick={() => onNavigate({ view: 'compare', runs: selected })}>Compare</Button>
        <span className={NOTE} aria-live="polite">{selected.length} selected</span>
      </div>
      <div onClickCapture={startSorting} onKeyDownCapture={event => {
        if (event.key === 'Enter' || event.key === ' ') startSorting(event);
      }}>
        <TooltipProvider><DataTable rows={visible} columns={columns} rowKey={run => run.run_id} ariaLabel="Run history"
          searchThreshold={Infinity} empty="No runs match these filters." /></TooltipProvider>
      </div>
    </>}
    {loading && <p role="status">{exhaustive ? 'Loading full history for search, filters and sorting…' : 'Loading history…'}</p>}<SlowStartNotice pending={loading && !error && !runs?.length} />
    {nextCursor && !error && <Button disabled={loading} onClick={() => { setLoading(true); setCursor(nextCursor); }}>Load more</Button>}
    {exhaustive && !loading && !nextCursor && !error && <p role="status">All {runs?.length ?? 0} saved runs searched.</p>}
    <CancelRunDialog api={api} run={toCancel} returnFocus={cancelTrigger} onClose={() => setToCancel(null)} onUpdated={fresh => setRuns(previous => previous?.map(old => old.run_id === fresh.run_id ? fresh : old))} />
    <Dialog open={toDelete !== null} onOpenChange={open => { if (!open && !deleting) setToDelete(null); }}>
      <DialogContent onCloseAutoFocus={event => { event.preventDefault(); deleteTrigger.current?.focus(); }}>
        <DialogHeader><DialogTitle>Delete run {toDelete?.name || (toDelete ? inputName(toDelete) : '')}?</DialogTitle>
          <DialogDescription>{toDelete && `${toDelete.total_units} units, ${toDelete.done_units} reports, ${toDelete.done_units} output files; datasets, gold and sessions stay. This cannot be undone.`}</DialogDescription></DialogHeader>
        {deleteError && <div role="alert">{deleteError}</div>}
        <DialogFooter><Button variant="ghost" disabled={deleting} onClick={() => setToDelete(null)}>Cancel</Button><Button variant="destructive" disabled={deleting} onClick={() => void confirmDelete()}>Delete</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  </section>;
}
