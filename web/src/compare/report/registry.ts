import type { ChartDef } from './types';

// Plain map: a duplicate id fails at import, an unknown id is reported by ReportView.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const CHARTS = new Map<string, ChartDef<any>>();

export function registerChart<O>(def: ChartDef<O>): void {
  if (CHARTS.has(def.id)) throw new Error(`duplicate chart id ${def.id}`);
  CHARTS.set(def.id, def);
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const getChart = (id: string): ChartDef<any> | undefined => CHARTS.get(id);
export const hasChart = (id: string): boolean => CHARTS.has(id);
