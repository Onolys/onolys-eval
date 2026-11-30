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
type ScoreRun = { key: string; label: string };
type ScoreTableProps = { sessions: GlobalSession[]; globals: readonly GlobalKey[]; runs: ScoreRun[] };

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

function SessionScoreTable({ sessions, globals, runs }: ScoreTableProps) {
 const rows = sessions.flatMap(session => globals.map(global => ({ session, global })));
 const columns: Column<GlobalRow>[] = [
  { key: 'global', header: 'Global', value: row => itemLabel(row.global), sortable: false },
  { key: 'human', header: 'Human', value: row => row.session.human[row.global] ?? 'n/a',
   render: row => row.session.human[row.global] ?? <span title="No human rating">n/a</span>, sortable: false },
  ...runs.map(({ key, label }, index): Column<GlobalRow> => ({
   key: `run:${key}`, header: label, priority: index === 0 ? undefined : 'low',
   value: row => scoreText(row, key, true), render: row => scoreText(row, key), sortable: false,
  })),
 ];

 return <DataTable rows={rows} columns={columns} rowKey={row => `${row.session.session_id}:${row.global}`}
  ariaLabel="Global scores" searchLabel="Search sessions" />;
}

function GlobalScoreMatrix({ sessions, globals, runs, labels }: ScoreTableProps & { labels: SessionLabels }) {
 const columns: Column<GlobalSession>[] = [
  { key: 'session', header: 'Session', value: session => sessionLabel(labels, session.session_id) },
  ...globals.map((global): Column<GlobalSession> => ({
   key: global, header: itemLabel(global), sortable: false,
   value: session => [
    `Human: ${session.human[global] ?? 'n/a · No human rating'}`,
    ...runs.map(({ key, label }) => `${label}: ${scoreText({ session, global }, key, true)}`),
   ].join(' · '),
   render: session => {
    const human = session.human[global];
    return <>
     <span className="block" title={human === undefined ? 'No human rating' : undefined}>Human: {human ?? 'n/a'}</span>
     {runs.map(({ key, label }, index) => <span key={key}
      className={index === 0 ? 'block' : 'block global-matrix-score-low'}
      title={scoreText({ session, global }, key, true)}>{label}: {scoreText({ session, global }, key)}</span>)}
    </>;
   },
  })),
 ];
 return <div className="global-score-matrix">
  <DataTable rows={sessions} columns={columns} rowKey={session => session.session_id}
   ariaLabel="Global scores by session" searchLabel="Search sessions" />
 </div>;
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
 const runs = (state.runs ?? []).map(key => ({ key, label: `Combo ${comboLetterOf(legend, key)}` }));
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
   {all ? <GlobalScoreMatrix sessions={sessions} globals={globals} runs={runs} labels={labels} /> :
    <SessionScoreTable sessions={sessions} globals={globals} runs={runs} />}
   {sessions.map(session => {
    const details = <div className="space-y-3">{runs.map(({ key, label }) => <RunDetails key={key}
     combo={label} repeats={orderedRepeats(session, key)} globals={globals} />)}</div>;
    return all ? <Disclosure key={session.session_id}
     label={`Show details for ${sessionLabel(labels, session.session_id)}`}>{details}</Disclosure> :
     <div key={session.session_id}>{details}</div>;
   })}
  </>}
 </div>;
}
