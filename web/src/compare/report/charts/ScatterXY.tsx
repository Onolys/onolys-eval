import { useState } from 'react';
import { ComboTag, SHAPES } from '../../../ui/ComboTag';
import { Axis, CHART_COLORS, CHART_GUTTER, comboColor, comboShape, linearScale, plotBox } from '../../../ui/chart';
import { useReportContext } from '../context';
import { comboIndex, comboLetterOf, flatColumns, naText, num, round2, usd } from '../helpers';
import { layoutLabels } from '../labelLayout';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';
import { StatusChip } from '@onolys/common';

type Options = { x?: 'turns' | 'words' };
const W = 640, H = 340;

function Frontier({ rows, combos }: ChartProps<Options>) {
  const { failed, skipped } = useReportContext();
  const name = (k: string) => `${comboLetterOf(combos, k)}${skipped.has(k) ? ' (skipped)' : ''}`;
  const status = (r: ReportRow) => r.extra.status as string;
  const all = rows.filter(r => r.metric === 'frontier');
  const plotted = all.filter(r => (status(r) === 'points' || status(r) === 'dominated') && r.value !== null && !failed.has(r.combo));
  const line = plotted.filter(r => status(r) === 'points').sort((a, b) => a.value! - b.value!);
  const off = (r: ReportRow) => num(r.extra.count_error)!;
  const notPlotted = [...[...failed.values()].map(f => ({ key: f.combo_key, note: `all runs failed: ${f.code}`, failed: true })),
    ...all.filter(r => !plotted.includes(r) && !failed.has(r.combo)).map(r => ({ key: r.combo, note: `${naText(r.na)}${num(r.extra.count_error) !== null ? ` · Count error ${num(r.extra.count_error)}` : ''} · n=${r.n}`, failed: false }))];
  const box = plotBox(W, H);
  const maxX = Math.max(0, ...plotted.map(r => r.value!)) || 1, maxY = Math.max(0, ...plotted.map(off)) || 1;
  const x = linearScale({ domain: [0, maxX * 1.1], range: [box.left, box.left + box.width] });
  const y = linearScale({ domain: [0, maxY * 1.15], range: [box.top + box.height, box.top] });
  const labels = layoutLabels(plotted.map(r => ({ id: r.combo, px: x(r.value!), py: y(off(r)), w: Math.max(10, name(r.combo).length * 8), h: 14 })), { left: box.left, top: box.top, right: box.left + box.width, bottom: box.top + box.height });
  const step = line.map((r, i) => `${i === 0 ? 'M' : `H${x(r.value!)}V`}${i === 0 ? `${x(r.value!)},${y(off(r))}` : y(off(r))}`).join(' ');
  const gridY = y.ticks(5);
  return <>
    {plotted.length ? <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Cost vs accuracy scatter" className="chart-svg">
      {gridY.map(t => <line key={t} x1={box.left} x2={box.left + box.width} y1={y(t)} y2={y(t)} stroke={CHART_COLORS.grid} strokeDasharray="3 4" />)}
      <Axis orientation="left" scale={y} tickValues={gridY} left={CHART_GUTTER.left} label="Count error (lower is better)" />
      <Axis orientation="bottom" scale={x} top={box.top + box.height} left={0} numTicks={5} tickFormat={usd} label="Cost per run (lower is better)" />
      {line.length > 1 && <path data-frontier-combos={line.map(r => r.combo).join(',')} d={step} fill="none" stroke={CHART_COLORS.primary} strokeWidth={2} strokeDasharray="5 4" />}
      {plotted.map(r => { const frontier = status(r) === 'points', i = comboIndex(combos, r.combo);
        return <g key={r.combo} data-cost-point={r.combo} data-frontier={frontier} data-shape={comboShape(i)} transform={`translate(${x(r.value!) - 8} ${y(off(r)) - 8}) scale(1.33)`} color={comboColor(i)}>
          <title>{`${name(r.combo)}: cost ${r.value} USD, cost n=${r.extra.cost_n}; Count error ${off(r)}, n=${r.n}; ${frontier ? 'Frontier' : 'Dominated'}`}</title>
          <path d={SHAPES[comboShape(i)]} fill="currentColor" stroke={frontier ? CHART_COLORS.ink : 'none'} strokeWidth={frontier ? 0.8 : 0} fillOpacity={frontier ? 1 : 0.8} /></g>; })}
      {plotted.map((r, k) => <text key={r.combo} data-cost-label={r.combo} x={labels[k].x} y={labels[k].y + labels[k].h - 3} fill={comboColor(comboIndex(combos, r.combo))} fontSize={12} fontWeight={700}>{name(r.combo)}</text>)}
    </svg> : <p className="chart-empty">No priced results available</p>}
    {notPlotted.length > 0 && <ul className="chart-excluded" aria-label="Not plotted">{notPlotted.map(r => <li key={r.key}><ComboTag index={comboIndex(combos, r.key)} letter={comboLetterOf(combos, r.key)} />{r.failed && <StatusChip tone="failed">failed</StatusChip>}<span>{r.note}</span></li>)}</ul>}
  </>;
}

function ErrorVsLength({ rows, combos, options }: ChartProps<Options>) {
  const { failed, skipped, labels } = useReportContext();
  const [axis, setAxis] = useState<'turns' | 'words'>(options.x ?? 'turns');
  const pts = rows.filter(r => r.metric === 'error_vs_length' && r.value !== null && !failed.has(r.combo));
  const at = (r: ReportRow) => num(r.extra[axis]) ?? 0;
  const keys = [...new Set(pts.map(r => r.combo))];
  const series = keys.map(key => ({ key, points: pts.filter(r => r.combo === key).sort((a, b) => at(a) - at(b)) }));
  const box = plotBox(W, 300);
  const xs = pts.map(at), minX = Math.min(...xs), maxX = Math.max(...xs), pad = (maxX - minX) * 0.06 || 1;
  const maxY = Math.max(0, ...pts.map(r => r.value!)) || 1;
  const x = linearScale({ domain: [Math.max(0, minX - pad), maxX + pad], range: [box.left, box.left + box.width] });
  const y = linearScale({ domain: [0, maxY * 1.15], range: [box.top + box.height, box.top] });
  const yTicks = y.ticks(5);
  const nm = (k: string) => `${comboLetterOf(combos, k)}${skipped.has(k) ? ' (skipped)' : ''}`;
  return <>
    <div className="chart-toggles" role="group" aria-label="Length axis">{(['turns', 'words'] as const).map(a => <button type="button" key={a} className="chart-toggle" aria-pressed={axis === a} onClick={() => setAxis(a)}>{a === 'turns' ? 'Turns' : 'Words'}</button>)}</div>
    {pts.length ? <svg viewBox={`0 0 ${W} 300`} role="img" aria-label="Error vs length scatter" className="chart-svg">
      {yTicks.map(t => <line key={t} x1={box.left} x2={box.left + box.width} y1={y(t)} y2={y(t)} stroke={CHART_COLORS.grid} strokeDasharray="3 4" />)}
      <Axis orientation="left" scale={y} tickValues={yTicks} left={CHART_GUTTER.left} label="Count error (lower is better)" />
      <Axis orientation="bottom" scale={x} top={box.top + box.height} left={0} numTicks={6} label={`Interview length (${axis})`} />
      {series.map(s => <g key={s.key} data-length-series={s.key} color={comboColor(comboIndex(combos, s.key))}>
        {s.points.length > 1 && <polyline points={s.points.map(p => `${x(at(p))},${y(p.value!)}`).join(' ')} fill="none" stroke="currentColor" strokeOpacity={0.4} strokeWidth={2} />}
        {s.points.map(p => <g key={p.session} data-length-point={`${p.session}-${p.combo}`} data-x={at(p)} data-shape={comboShape(comboIndex(combos, s.key))} transform={`translate(${x(at(p)) - 8} ${y(p.value!) - 8}) scale(1.33)`}>
          <title>{`${labels?.[p.session!] ?? p.session}, ${nm(p.combo)}: ${at(p)} ${axis}, Count error ${p.value}, n=${p.n}, ${p.repeats} repeats`}</title>
          <path d={SHAPES[comboShape(comboIndex(combos, s.key))]} fill="currentColor" fillOpacity={0.85} /></g>)}
      </g>)}
    </svg> : <p className="chart-empty">No session length results available</p>}
    {failed.size > 0 && <ul className="chart-excluded" aria-label="Not plotted">{[...failed.values()].map(f => <li key={f.combo_key}><ComboTag index={comboIndex(combos, f.combo_key)} letter={comboLetterOf(combos, f.combo_key)} /><StatusChip tone="failed">failed</StatusChip><span>all runs failed: {f.code}</span></li>)}</ul>}
  </>;
}

function ScatterXY(props: ChartProps<Options>) {
  if (props.rows.length === 0) return <p className="chart-empty">No results available</p>;
  return props.rows.some(r => r.metric === 'error_vs_length') ? <ErrorVsLength {...props} /> : <Frontier {...props} />;
}

registerChart<Options>({
  id: 'scatter.xy', Component: ScatterXY,
  columns: ({ combos }) => flatColumns(combos, undefined, [
    { key: 'status', header: 'Status', value: r => (r.extra.status as string | undefined) ?? null },
    { key: 'count_error', header: 'Count error', value: r => (r.metric === 'frontier' ? num(r.extra.count_error) : r.value === null ? null : round2(r.value)) },
    { key: 'turns', header: 'Turns', value: r => num(r.extra.turns) },
    { key: 'words', header: 'Words', value: r => num(r.extra.words) },
  ]),
});
