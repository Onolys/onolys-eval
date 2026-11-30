import { fireEvent, render, screen } from '@testing-library/react';
import { vi } from 'vitest';
import type { ComboLegendEntry } from '../compareTypes';
import { reportFixture } from '../testReports';
import { ReportView } from './ReportView';
import type { Report, ReportRow, ReportSection } from './types';

export const legendOf = (report: Report): ComboLegendEntry[] => report.meta.combos.map((combo, i) => ({ combo, letter: String.fromCharCode(65 + i), label: combo.combo_key }));

/** Failed-run exclusions for one combo, as the backend reports them (every planned run failed). */
export const failAll = (report: Report, combo: string, code = 'invalid_parameters') => {
  const { sessions, repeats } = report.meta.header;
  report.meta.excluded = Array.from({ length: sessions * repeats }, (_, i) => ({ session_id: `s${i}`, combo_key: combo, reason: `failed:${code}` }));
};

/** Render one section of a shipped-shape report through ReportView (so the card, legend and table twin are included). */
export function showSection(id: 'overview' | 'deep-dive' | 'analysis', sectionId: string, tweak: (section: ReportSection, report: Report) => void = () => undefined) {
  const report = reportFixture(id);
  const section = report.sections.find(s => s.id === sectionId)!;
  section.collapsed = false;
  tweak(section, report);
  const navigate = vi.fn();
  const view = render(<ReportView report={{ ...report, sections: [section] }} legend={legendOf(report)} runId="r1" state={{ view: 'compare', run: 'r1' }} navigate={navigate} />);
  return { ...view, report, section, navigate };
}
export const openData = () => fireEvent.click(screen.getByRole('button', { name: 'Show data' }));
/** The opened "Show data" twin of a card must be the shared ComboValueTable (one per chart type). */
export const dataTwin = (title: string) => screen.getByRole('group', { name: `${title} data` }).querySelector('.combo-value-table');
export const rowsOf = (section: ReportSection, metric: string): ReportRow[] => section.rows.filter(r => r.metric === metric);
