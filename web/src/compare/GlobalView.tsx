import type { ReactNode } from 'react';
import { DataTable, Disclosure, NOTE, Select, ToggleChipGroup, type Column } from '@onolys/common';
import { GLOBAL_RATING_IDS } from '../constants';
import type { CompareGlobals, GlobalRepeat, GlobalSession, GlobalTip } from './compareApi';
import type { CompareTabProps } from './compareTypes';
import { ALL_SESSIONS } from './compareUrl';
import { comboLetterOf, itemLabel } from './report/helpers';
import { sessionLabel, type SessionLabels } from './sessionLabel';

export function selectedGlobals(value: string | undefined) {
 const keys = value?.split(',');
 const selected = GLOBAL_RATING_IDS.filter(key => keys?.includes(key));
 return selected.length ? selected : GLOBAL_RATING_IDS;
}

type GlobalKey = (typeof GLOBAL_RATING_IDS)[number];
type GlobalRow = { session: GlobalSession; global: GlobalKey };

function orderedRepeats(session: GlobalSession, run: string) {
 return [...(session.runs[run] ?? [])].sort((a, b) => a.repeat - b.repeat);
}

function scoreText({ session, global }: GlobalRow, run: string, withReason = false) {
 const repeats = orderedRepeats(session, run);
 if (!repeats.length) return withReason ? 'n/a · No saved output' : 'n/a';
 return repeats.map(repeat => {
  const value = repeat.globals[global];
  if (value !== undefined) return String(value);
  return withReason ? `n/a · ${repeat.na?.reason ?? 'No saved score for this global'}` : 'n/a';
 }).join(' / ');
}

function GlobalScoreTable({ sessions, globals, runs, legend, labels, all }: {
 sessions: GlobalSession[];
 globals: readonly GlobalKey[];
 runs: string[];
 legend: CompareTabProps<CompareGlobals>['legend'];
 labels: SessionLabels;
 all: boolean;
}) {
 const rows = sessions.flatMap(session => globals.map(global => ({ session, global })));
 const columns: Column<GlobalRow>[] = [];
 if (all) columns.push({
  key: 'session', header: 'Session', value: row => sessionLabel(labels, row.session.session_id),
 });
 columns.push(
  { key: 'global', header: 'Global', value: row => itemLabel(row.global), sortable: false },
  { key: 'human', header: 'Human', value: row => row.session.human[row.global] ?? 'n/a',
   render: row => row.session.human[row.global] ?? <span title="No human rating">n/a</span>, sortable: false },
  ...runs.map((run, index): Column<GlobalRow> => ({
   key: `run:${run}`, header: `Combo ${comboLetterOf(legend, run)}`, priority: index === 0 ? undefined : 'low',
   value: row => scoreText(row, run, true), render: row => scoreText(row, run), sortable: false,
  })),
 );

 return <DataTable rows={rows} columns={columns} rowKey={row => `${row.session.session_id}:${row.global}`}
  ariaLabel={all ? 'Global scores by session' : 'Global scores'} searchLabel="Search sessions" />;
}

function TipDetails({ tip }: { tip: GlobalTip }) {
 return <article className="space-y-2">
  <h5 className="font-semibold">{tip.rank}. {tip.title || 'Tip'}</h5>
  <dl className="grid gap-1">
   <dt className={NOTE}>Item</dt><dd>{tip.item_id}</dd>
   <dt className={NOTE}>Observation</dt><dd>{tip.observation}</dd>
   <dt className={NOTE}>Quote</dt><dd><blockquote title={tip.quote.turn_id}>{tip.quote.text}</blockquote></dd>
   <dt className={NOTE}>Alternative</dt><dd>{tip.alternative}</dd>
   <dt className={NOTE}>Why it matters</dt><dd>{tip.why_it_matters}</dd>
  </dl>
 </article>;
}

function RunDetails({ repeats, globals, combo }: {
 repeats: GlobalRepeat[];
 globals: readonly GlobalKey[];
 combo: string;
}) {
 const reasons = repeats.flatMap(repeat => globals.flatMap(global => {
  const reason = repeat.reasons[global];
  return reason && (reason.reason || reason.withheld || reason.evidence.length) ? [{ repeat: repeat.repeat, global, reason }] : [];
 }));
 const withTips = repeats.filter(repeat => repeat.tips.length);
 return <section className="space-y-4 rounded-lg border border-border p-4">
  <h3 className="font-semibold">{combo}</h3>
  {!repeats.length && <p className={NOTE}>n/a · No saved output</p>}
  {repeats.map(repeat => repeat.na && <p key={repeat.repeat} className={NOTE}>
   {repeats.length > 1 && `Repeat ${repeat.repeat + 1} · `}n/a · {repeat.na.reason}
  </p>)}
  {reasons.length > 0 && <section aria-label={`Reasons for ${combo}`} className="space-y-3">
   <h4 className="font-medium">Reasons</h4>
   {reasons.map(({ repeat, global, reason }) => <article key={`${repeat}:${global}`}>
    <h5 className="font-medium">{itemLabel(global)}</h5>
    {repeats.length > 1 && <p className={NOTE}>Repeat {repeat + 1}</p>}
    {reason.reason ? <p className="whitespace-pre-wrap">{reason.reason}</p> :
     reason.withheld && <p className={NOTE}>reason withheld</p>}
    {reason.evidence.map(({ turn_id, quote }, index) =>
     <blockquote key={`${turn_id}:${index}`} title={turn_id} className="whitespace-pre-wrap border-s border-border ps-3">{quote}</blockquote>)}
   </article>)}
  </section>}
  {withTips.length > 0 && <section aria-label={`Tips for ${combo}`} className="space-y-3">
   <h4 className="font-medium">Tips</h4>
   {withTips.map(repeat => <div key={repeat.repeat} className="space-y-3 whitespace-pre-wrap">
    {repeats.length > 1 && <p className={NOTE}>Repeat {repeat.repeat + 1}</p>}
    {repeat.tips.map(tip => <TipDetails key={tip.rank} tip={tip} />)}
   </div>)}
  </section>}
 </section>;
}

export function GlobalView({ data, meta, state, navigate, legend, fallback }: {
 data?: CompareGlobals;
 fallback?: ReactNode;
} & Pick<CompareTabProps<CompareGlobals>, 'meta' | 'state' | 'navigate' | 'legend'>) {
 const selected = state.session ?? ALL_SESSIONS;
 const all = selected === ALL_SESSIONS;
 const globals = selectedGlobals(state.globals);
 const runs = state.runs ?? [];
 const labels = meta.session_labels;
 const sessions = data?.sessions ?? [];
 const options = new Set([
  ...(meta.header.line_sessions ?? []).map(session => session.session_id),
  ...sessions.map(session => session.session_id),
 ]);
 if (!all) options.add(selected);

 return <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
  <div className="flex flex-wrap items-center gap-4">
   <label className="flex min-w-0 max-w-full flex-wrap items-center gap-2">Session
    <Select className="min-w-0 max-w-full" value={selected}
     onChange={event => navigate({ ...state, session: event.target.value, turn: undefined })}>
     <option value={ALL_SESSIONS}>All sessions</option>
     {[...options].map(id => <option key={id} value={id}>{sessionLabel(labels, id)}</option>)}
    </Select>
   </label>
   <ToggleChipGroup label="Globals" value={globals} items={GLOBAL_RATING_IDS.map(global => ({
    value: global, children: itemLabel(global), disabled: globals.length === 1 && globals[0] === global,
   }))} onValueChange={next => navigate({ ...state, globals: selectedGlobals(next.join(',')).join(',') })} />
  </div>
  {!data ? fallback : sessions.length === 0 ? <p>No sessions available</p> : <>
   <GlobalScoreTable sessions={sessions} globals={globals} runs={runs} legend={legend} labels={labels} all={all} />
   {sessions.map(session => {
    const details = <div className="space-y-3">{runs.map(run => <RunDetails key={run}
     combo={`Combo ${comboLetterOf(legend, run)}`} repeats={orderedRepeats(session, run)} globals={globals} />)}</div>;
    return all ? <Disclosure key={session.session_id}
     label={`Show details for ${sessionLabel(labels, session.session_id)}`}>{details}</Disclosure> :
     <div key={session.session_id}>{details}</div>;
   })}
  </>}
 </div>;
}
