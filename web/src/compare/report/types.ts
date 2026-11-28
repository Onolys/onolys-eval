import type { ComponentType } from 'react';
import type { RunStatus } from '../../api';
import type { Column } from '../../ui/DataTable';
import type { ComboLegendEntry } from '../compareTypes';

export type NA = { reason: string } | null;
/** One uniform metric row, exactly as the backend serves it. Raw per-row data (dots, grids, confusion) rides in `extra`. */
export interface ReportRow {
  metric: string; combo: string; item: string | null; session: string | null;
  value: number | null; n: number; of: number; repeats: number; na: NA; best: boolean;
  extra: Record<string, unknown>;
}
export interface Cohort { paired: number; of: number }
export interface ReportSection {
  id: string; title: string; caption: string; chart: { use: string; with: Record<string, unknown> };
  collapsed: boolean; rows: ReportRow[]; cohort: Cohort | null; notes: string[];
}
export interface ReportCoverage {
  eval_status: RunStatus; cancelled_at: string | null; runs_done: number; runs_total: number; runs_skipped: number;
  skipped_providers: { provider: string; after_failures: number }[];
}
export interface ReportCombo { combo_key: string; engine: string; model: string | null; tier: string | null; effort: string | null }
/** Run-level fields the tabs still need (header, combos, coverage, exclusions, labels). */
export interface ReportMeta {
  eval_run_id: string; has_human: boolean; combos: ReportCombo[]; coverage: ReportCoverage;
  /** Display name (dataset session id) per internal session id. */
  session_labels?: Record<string, string>;
  excluded: { session_id: string; combo_key: string | null; reason: string; repeat?: number; metric?: string }[];
  header: {
    name: string | null; dataset_id: string | null; sessions: number; repeats: number;
    progress: { done_units: number; total_units: number; skipped_units: number };
    line_sessions?: { session_id: string; matched_lines: number | null }[];
    label_coverage: { counts: string[]; globals: string[]; line_labels: boolean } | null;
    coverage: ReportCoverage;
  };
  skipped_combos: string[];
  cohorts: Record<string, Cohort>;
}
export interface Report { title: string; sections: ReportSection[]; meta: ReportMeta }

/** What every chart receives: the section's rows, its `with` options, the combo legend, the cohort and notes. */
export interface ChartProps<O = Record<string, unknown>> {
  rows: ReportRow[]; options: O; combos: ComboLegendEntry[]; cohort: Cohort | null; notes: string[];
}
export interface ChartDef<O = Record<string, unknown>> {
  id: string;
  Component: ComponentType<ChartProps<O>>;
  /** Columns of the "Show data" table twin; the card builds the table from the same rows. */
  columns: (props: ChartProps<O>) => Column<ReportRow>[];
}
