import type { CompareUrlState } from '../compareUrl';
import { sessionLabel, type SessionLabels } from '../sessionLabel';
import { StatusChip } from '@onolys/common';
import { LINE_MULTI, LINE_NONE } from '../../constants';

export const LINE_CODES = ['affirm', 'confront', 'cr', 'emphasize_autonomy', 'gi', 'persuade', 'persuade_permission', 'question', 'seek_collab', 'sr', LINE_NONE, LINE_MULTI];

export interface LineSessionOption { session_id: string; matched_lines: number | null }

/** Line view filter bar: session, human/prediction code, combo, only-disagreements, plus the differing-lines count chip. */
export function LineFilters({ state, sessionId, sessions, labels, differing, change }: {
 state: CompareUrlState; sessionId: string; labels?: SessionLabels; sessions: LineSessionOption[];
 differing: number; change: (next: Partial<CompareUrlState>) => void;
}) {
 return <div className="line-filters">
   <label>Session<select value={state.session ?? sessionId} onChange={event => change({ session: event.target.value })}>{sessions.map(item => <option key={item.session_id} value={item.session_id}>{sessionLabel(labels, item.session_id)} · {item.matched_lines === null ? 'unavailable' : `${item.matched_lines} matched lines`}</option>)}</select></label>
   <label>Human code<select value={state.code ?? ''} onChange={event => change({ code: event.target.value || undefined })}><option value="">All codes</option>{LINE_CODES.map(code => <option key={code}>{code}</option>)}</select></label>
   <label>Prediction code<select value={state.metric ?? ''} onChange={event => change({ metric: event.target.value || undefined })}><option value="">All predictions</option>{LINE_CODES.map(code => <option key={code}>{code}</option>)}</select></label>
   <label><input type="checkbox" checked={state.only === 'disagree'} onChange={event => change({ only: event.target.checked ? 'disagree' : undefined })}/>Only disagreements</label>
   <span className="line-differing"><StatusChip tone={differing > 0 ? 'flagged' : 'muted'}>{differing} differing {differing === 1 ? 'line' : 'lines'}</StatusChip></span>
  </div>;
}
