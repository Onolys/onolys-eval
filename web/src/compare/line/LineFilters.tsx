import { ALL_SESSIONS, type CompareUrlState } from '../compareUrl';
import { sessionLabel, type SessionLabels } from '../sessionLabel';
import { StatusChip } from '@onolys/common';
import type { LineMatch, ReportCode } from '../compareApi';
import { codeText } from '../CodeLegend';

/** Line view filters, reason visibility, and the differing-lines count. */
export function LineFilters({ state, sessionId, sessions, labels, codes, differing, comboLabel, reasons, change }: {
 state: CompareUrlState; sessionId: string; labels?: SessionLabels; sessions: LineMatch[]; codes: ReportCode[];
 differing: number; comboLabel?: string; reasons?: { shown: boolean; setShown: (shown: boolean) => void };
 change: (next: Partial<CompareUrlState>) => void;
}) {
 return <div className="line-filters">
   <label>Session<select value={state.session ?? sessionId} onChange={event => change({ session: event.target.value })}><option value={ALL_SESSIONS}>All sessions</option>{sessions.map(item => <option key={item.session_id} value={item.session_id}>{sessionLabel(labels, item.session_id)} · {item.matched_lines === null ? 'unavailable' : `${item.matched_lines} matched lines`}</option>)}</select></label>
   <label>Human code<select value={state.code ?? ''} onChange={event => change({ code: event.target.value || undefined })}><option value="">All codes</option>{codes.map(code => <option key={code.id} value={code.id}>{codeText(code)}</option>)}</select></label>
   <label>Prediction code<select value={state.metric ?? ''} onChange={event => change({ metric: event.target.value || undefined })}><option value="">All predictions</option>{codes.map(code => <option key={code.id} value={code.id}>{codeText(code)}</option>)}</select></label>
   <label><input type="checkbox" checked={state.only === 'disagree'} onChange={event => change({ only: event.target.checked ? 'disagree' : undefined })}/>Only disagreements</label>
   {reasons && <label><input type="checkbox" role="switch" checked={reasons.shown} onChange={event => reasons.setShown(event.target.checked)} />Show reasons</label>}
   {state.combo && <span className="line-combo-filter">Combo {comboLabel ?? state.combo}<button type="button" aria-label="Clear combo filter" onClick={() => change({ combo: undefined })}>×</button></span>}
   <span className="line-differing"><StatusChip tone={differing > 0 ? 'flagged' : 'muted'}>{differing} differing {differing === 1 ? 'line' : 'lines'}</StatusChip></span>
  </div>;
}
