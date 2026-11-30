import type { CompareCombo } from './compareApi';
import type { Report, ReportRow } from './report/types';
import overviewReport from './fixtures/report-overview.json';
import deepReport from './fixtures/report-deep-dive.json';
import analysisReport from './fixtures/report-analysis.json';

type FixtureCombo = Pick<CompareCombo, 'combo_key' | 'engine' | 'model' | 'tier' | 'effort'>;

/** Supply run metadata for historical checked-in compare fixtures. */
export function compareFixture<T extends { combos: FixtureCombo[] | Record<string, unknown> }>(payload: T) {
 const pairing = { paired: 2, of: 2 };
 const combos = Array.isArray(payload.combos) ? payload.combos.map(combo => ({
  ...combo, label: [combo.engine, combo.model, combo.tier, combo.effort].filter(Boolean).join(' · '),
  engine_version: 1, status: 'done' as const, failed_units: 0,
 })) : payload.combos;
 const run_ids = Array.isArray(combos) ? combos.map(combo => combo.combo_key) : Object.keys(combos);
 return { ...structuredClone(payload), combos, run_ids, pairing };
}

export function reportFixture(id: 'overview' | 'deep-dive' | 'analysis'): Report {
 const report = structuredClone({ overview: overviewReport, 'deep-dive': deepReport, analysis: analysisReport }[id]);
 const meta = compareFixture(report.meta);
 return { ...report, meta: { ...meta, header: { ...meta.header, pairing: meta.pairing } } } as Report;
}

/** Replace the overview's Count error rows, in place: one row per combo in `cells`, each a copy of the first existing row with `patch` applied. */
export function setCountError(report: Report, cells: Record<string, Partial<ReportRow>>): void {
  const rows = report.sections.flatMap(section => section.rows);
  const template = rows.find(row => row.metric === 'count_error') as ReportRow;
  for (const section of report.sections) section.rows = section.rows.filter(row => row.metric !== 'count_error');
  report.sections[0].rows.push(...Object.entries(cells).map(([combo, patch]) => ({ ...structuredClone(template), combo, ...patch })));
}
