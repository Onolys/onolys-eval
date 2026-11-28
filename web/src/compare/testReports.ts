import type { CompareOverview } from './compareApi';
import type { Report, ReportRow } from './report/types';
import overviewReport from './fixtures/report-overview.json';
import deepReport from './fixtures/report-deep-dive.json';
import analysisReport from './fixtures/report-analysis.json';

/** Report responses the real backend served for the synthetic `lines` scenario (see fixtures/README.md). */
export const reportFixture = (id: 'overview' | 'deep-dive' | 'analysis'): Report =>
  structuredClone({ overview: overviewReport, 'deep-dive': deepReport, analysis: analysisReport }[id]) as unknown as Report;

/** A minimal overview report built from an old-style overview payload: its Count error cells become rows, the rest is `meta`. */
export function reportFromOverview(o: CompareOverview): Report {
  const rows: ReportRow[] = Object.entries(o.count_error).map(([combo, c]) => ({
    metric: 'count_error', combo, item: null, session: null, value: c.off, n: c.n, of: c.of, repeats: c.repeats, na: c.na, best: c.best, extra: {},
  }));
  const { eval_run_id, has_human, combos, coverage, session_labels, excluded, header, cohorts } = o;
  return {
    title: 'Overview', meta: { eval_run_id, has_human, combos, coverage, session_labels, excluded, header, cohorts, skipped_combos: [] },
    sections: [{ id: 'leaderboard', title: 'Leaderboard', caption: '', chart: { use: 'table.ranked', with: {} }, collapsed: false, rows, cohort: null, notes: [] }],
  };
}
