import type { Report, ReportRow } from './report/types';
import overviewReport from './fixtures/report-overview.json';
import deepReport from './fixtures/report-deep-dive.json';
import analysisReport from './fixtures/report-analysis.json';

/** Report responses the real backend served for the synthetic `lines` scenario (see fixtures/README.md). */
export const reportFixture = (id: 'overview' | 'deep-dive' | 'analysis'): Report =>
  structuredClone({ overview: overviewReport, 'deep-dive': deepReport, analysis: analysisReport }[id]) as unknown as Report;

/** Replace the overview's Count error rows, in place: one row per combo in `cells`, each a copy of the first existing row with `patch` applied. */
export function setCountError(report: Report, cells: Record<string, Partial<ReportRow>>): void {
  const rows = report.sections.flatMap(section => section.rows);
  const template = rows.find(row => row.metric === 'count_error') as ReportRow;
  for (const section of report.sections) section.rows = section.rows.filter(row => row.metric !== 'count_error');
  report.sections[0].rows.push(...Object.entries(cells).map(([combo, patch]) => ({ ...structuredClone(template), combo, ...patch })));
}
