import { useRef, useState } from 'react';
import { Button, StatusChip, Disclosure } from '@onolys/common';
import type { EvalApi, RunDetail } from '../api';
import { engineVersionLabel } from '../run/engineVersion';
import { PartialBadge } from '../RunStatus';
import { RunConfigDialog } from '../RunConfigDialog';
import { SummaryCard } from '../ui/SummaryCard';
import type { ReportMeta } from './report/types';
import { EvalLink, type CompareNavigate } from './CompareLink';
import { EngineChangesDialog } from './EngineChangesDialog';
import { failedCombos } from './failedCombos';
import type { ComboLegendEntry } from './compareTypes';
import { sessionLabel } from './sessionLabel';
import './comparisonHeader.css';

const SHOWN_INCOMPLETE = 3;

function Labels({ data }: { data: ReportMeta }) {
 const labels = data.header.label_coverage;
 if (!labels) return <StatusChip tone="muted">No human labels</StatusChip>;
 return <>{labels.counts.length > 0 && <StatusChip tone="done">{labels.counts.length === 10 ? 'All 10 counts' : `${labels.counts.length} counts`}</StatusChip>}
  {labels.globals.length > 0 && <StatusChip tone="done">{labels.globals.length} globals</StatusChip>}</>;
}

function CoverageChips({ cohorts }: { cohorts: ReportMeta['cohorts'] }) {
 const rows = Object.entries(cohorts).map(([metric, cohort]) => ({ metric, ...cohort, ok: cohort.paired >= cohort.of }));
 const incomplete = rows.filter(row => !row.ok);
 const chip = (row: (typeof rows)[number]) => <StatusChip key={row.metric} tone={row.ok ? 'done' : 'wait'}>{row.metric}: paired {row.paired} of {row.of}</StatusChip>;
 const complete = rows.length - incomplete.length;
 return <>
  <div className="compare-chips"><StatusChip tone={incomplete.length ? 'wait' : 'done'}>{complete} of {rows.length} complete</StatusChip>{incomplete.slice(0, SHOWN_INCOMPLETE).map(chip)}</div>
  {incomplete.length > 0 && rows.length > Math.min(incomplete.length, SHOWN_INCOMPLETE) && <Disclosure label="Show all"><div className="compare-chips">{[...incomplete.slice(SHOWN_INCOMPLETE), ...rows.filter(row => row.ok)].map(chip)}</div></Disclosure>}
 </>;
}

/** Title, partial badge and four compact summary cards. Full coverage sits behind "Show all"; Config opens the saved-configuration popup. */
export function ComparisonHeader({ api, data, run, runId, navigate, legend, cohorts }: {
 api: Pick<EvalApi, 'engineChangelog'>; data: ReportMeta; run?: RunDetail; runId?: string; navigate: CompareNavigate; legend: ComboLegendEntry[];
 cohorts?: ReportMeta['cohorts'];
}) {
 const [config, setConfig] = useState<RunDetail | null>(null);
 const trigger = useRef<HTMLElement | null>(null);
 const [showChanges, setShowChanges] = useState(false);
 const changesTrigger = useRef<HTMLButtonElement>(null);
 const versions = data.combos.map(combo => combo.engine_version);
 const after = Math.min(...versions);
 const upto = Math.max(...versions);
 const enginesDiffer = after < upto;
 const cov = data.coverage;
 const failed = failedCombos(data);
 const letter = (key: string) => legend.find(item => item.combo.combo_key === key)?.letter ?? key;
 const otherExcluded = data.excluded.filter(item => !(item.combo_key && item.reason.startsWith('failed:')));
 const excludedItems = [...failed.map(item => ({ key: item.combo_key, text: `${letter(item.combo_key)}: ${item.code}`, tone: 'failed' as const })),
  ...[...new Map(otherExcluded.map(item => [`${item.session_id}|${item.combo_key}|${item.reason}`, item])).values()].map(item => ({ key: `${item.session_id}|${item.combo_key}|${item.reason}`, text: `${item.combo_key ? `${letter(item.combo_key)}: ` : `${sessionLabel(data.session_labels, item.session_id)}: `}${item.reason}`, tone: 'muted' as const }))];
 const total = failed.length + otherExcluded.length;
 const sub = failed.length ? (failed.every(item => item.all) ? 'all runs failed' : 'some runs failed') : excludedItems.length ? 'not compared' : 'Nothing excluded';
 return <header className="compare-header">
  <div className="compare-title">
   <div className="compare-title-row"><EvalLink state={runId ? { view: 'run', run: runId } : { view: 'history' }} navigate={navigate} className="compare-back"><span aria-hidden="true">←</span> {runId ? 'Back to run' : 'Back to history'}</EvalLink>
    <h1>{runId ? `Compare - ${data.header.name || runId}` : 'Compare runs'}</h1>
    <PartialBadge run={{ status: cov.eval_status, cancelled_at: cov.cancelled_at, ...data.header.progress }}/>
    {data.header.pairing.paired < data.header.pairing.of && <StatusChip tone="muted">paired on {data.header.pairing.paired} of {data.header.pairing.of} sessions</StatusChip>}
    {enginesDiffer && <>
     <StatusChip tone="wait">Engine differs: {engineVersionLabel(after)} to {engineVersionLabel(upto)}</StatusChip>
     <Button type="button" variant="outline" size="sm" ref={changesTrigger} onClick={() => setShowChanges(true)}>Show changes</Button>
    </>}
    {run && <Button type="button" variant="outline" size="sm" onClick={event => { trigger.current = event.currentTarget; setConfig(run); }}>Config</Button>}</div>
  </div>
  <div className="compare-cards">
   <SummaryCard title="Sessions" value={data.header.sessions} sub={runId ? `${data.header.repeats} attempts each` : `${data.combos.length} runs compared`}/>
   <SummaryCard title="Human labels" value={<span className="compare-chips"><Labels data={data}/></span>}/>
   <SummaryCard title="Coverage" value={<CoverageChips cohorts={cohorts ?? data.cohorts}/>} sub={`${cov.runs_done} of ${cov.runs_total} runs done`}/>
   <SummaryCard title="Excluded" value={total} sub={<>{excludedItems.length > 0 && <span className="compare-chips">{excludedItems.map(item => <StatusChip key={item.key} tone={item.tone}>{item.text}</StatusChip>)}</span>}<span>{sub}</span></>}/>
  </div>
  {enginesDiffer && <EngineChangesDialog load={api.engineChangelog} after={after} upto={upto} open={showChanges}
   onClose={() => setShowChanges(false)} returnFocus={changesTrigger} />}
  <RunConfigDialog run={config} returnFocus={trigger} onClose={() => setConfig(null)}/>
 </header>;
}
