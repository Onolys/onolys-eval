import { readdirSync, readFileSync } from 'node:fs';
import { load } from 'js-yaml';
import { expect, it } from 'vitest';
import './registerCharts';
import { hasChart, registerChart } from './registry';

const dir = `${import.meta.dirname}/../../../../backend/src/onolys_eval_backend/reports`;

it('every chart.use in the shipped reports/*.yaml is a registered chart', () => {
  const files = readdirSync(dir).filter(name => name.endsWith('.yaml'));
  expect(files).toEqual(expect.arrayContaining(['analysis.yaml', 'deep-dive.yaml', 'overview.yaml']));
  for (const file of files) {
    const report = load(readFileSync(`${dir}/${file}`, 'utf8')) as { sections: { id: string; chart: { use: string } }[] };
    for (const section of report.sections) expect(hasChart(section.chart.use), `${file}: ${section.id} uses ${section.chart.use}`).toBe(true);
  }
});
it('a duplicate chart id fails at registration', () => {
  expect(() => registerChart({ id: 'table.ranked', Component: () => null, pivot: () => ({ itemHeader: 'Item', items: [], combos: [], cell: () => undefined }) })).toThrow('duplicate chart id table.ranked');
});
