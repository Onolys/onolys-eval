import { createContext, useContext } from 'react';
import type { CompareNavigate } from '../CompareLink';
import type { CompareUrlState } from '../compareUrl';
import type { FailedCombo } from '../failedCombos';
import type { SessionLabels } from '../sessionLabel';

/** Run-level facts charts read without prop drilling: links, labels, failed combos. */
export interface ReportContext {
  runId: string; state: CompareUrlState; navigate: CompareNavigate; labels?: SessionLabels;
  failed: ReadonlyMap<string, FailedCombo>; hasHuman: boolean;
}
export const defaultContext: ReportContext = {
  runId: '', state: { view: 'compare' }, navigate: () => undefined, failed: new Map(), hasHuman: true,
};
export const ReportCtx = createContext<ReportContext>(defaultContext);
export const useReportContext = () => useContext(ReportCtx);
