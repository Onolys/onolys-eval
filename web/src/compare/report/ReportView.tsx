import { useEffect, useMemo, type ReactNode } from 'react';
import { Disclosure } from '../../ui/Disclosure';
import { failedCombos } from '../failedCombos';
import type { CompareNavigate } from '../CompareLink';
import type { ComboLegendEntry } from '../compareTypes';
import type { CompareUrlState } from '../compareUrl';
import { ChartCard } from './ChartCard';
import { ReportCtx, type ReportContext } from './context';
import './registerCharts';
import { getChart } from './registry';
import type { Report } from './types';

/** Draws a report: one card per section, looping the sections; the chart comes from the registry by `chart.use`. No per-report code. */
export function ReportView({ report, legend, runId, state, navigate, header, footer }: { report: Report; legend: ComboLegendEntry[]; runId: string; state: CompareUrlState; navigate: CompareNavigate; header?: ReactNode; footer?: ReactNode }) {
  const { meta } = report;
  const ctx = useMemo<ReportContext>(() => ({
    runId, state, navigate, labels: meta.session_labels, hasHuman: meta.has_human, skipped: new Set(meta.skipped_combos),
    failed: new Map(failedCombos(meta).filter(f => f.all).map(f => [f.combo_key, f])),
  }), [runId, state, navigate, meta]);
  useEffect(() => { if (state.metric) document.querySelector(`[data-item="${CSS.escape(state.metric)}"]`)?.scrollIntoView?.({ block: 'start' }); }, [state.metric, report]);
  return <ReportCtx.Provider value={ctx}><div className="report-view" data-report={report.title}>
    <h2>{report.title}</h2>
    {header}
    {report.sections.map(section => {
      const chart = getChart(section.chart.use);
      if (!chart) return <p key={section.id} role="alert">Unknown chart {section.chart.use}</p>;
      const props = { rows: section.rows, options: section.chart.with, combos: legend, cohort: section.cohort, notes: section.notes };
      const card = <section key={section.id} data-section={section.id} className="report-section">
        <ChartCard title={section.title} caption={section.caption} props={props} columns={chart.columns(props)}><chart.Component {...props} /></ChartCard>
      </section>;
      return section.collapsed ? <Disclosure key={section.id} label={`Show ${section.title.toLowerCase()}`}>{card}</Disclosure> : card;
    })}
    {footer}
  </div></ReportCtx.Provider>;
}
