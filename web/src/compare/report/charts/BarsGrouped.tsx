import { ComboTag } from '../../../ui/ComboTag';
import { HUMAN_COLOR, comboColor } from '../../../ui/chart';
import { useReportContext } from '../context';
import { comboIndex, comboLetterOf, itemLabel, metricLabel, naText, num, pct, pivotRows, round2, uniq } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps, ReportRow } from '../types';
import { StatusChip, type ChipTone, NOTE } from '@onolys/common';

interface Options { mode?: 'counts' | 'buckets' | 'pairs' | 'items'; stack?: boolean }
const BUCKETS = [{ id: 'same', label: 'same' }, { id: 'off1', label: 'off by 1' }, { id: 'off2plus', label: 'off by 2+' }] as const;
type Buckets = Record<(typeof BUCKETS)[number]['id'], number>;

/** Bias tone: green up to 10%, amber 10-20%, red above 20% (on the rounded percent shown in the chip). */
export function biasTone(p: number | null | undefined): ChipTone {
  if (p === null || p === undefined) return 'muted';
  const size = Math.round(Math.abs(p));
  return size <= 10 ? 'agree' : size <= 20 ? 'flagged' : 'differs';
}
export function biasText(p: number): string {
  const size = Math.round(Math.abs(p));
  return size === 0 ? 'no count bias' : `${p > 0 ? 'over' : 'under'}-counts ${size}%`;
}
/** Largest-remainder rounding so the displayed percents always total 100. */
export function bucketPcts(b: Buckets): Record<keyof Buckets, string> {
  const raw = BUCKETS.map(x => b[x.id] * 100), floors = raw.map(Math.floor);
  let left = Math.round(raw.reduce((x, y) => x + y, 0)) - floors.reduce((x, y) => x + y, 0);
  const order = raw.map((v, i) => [v - floors[i], i] as const).sort((x, y) => y[0] - x[0] || x[1] - y[1]);
  for (const [, i] of order) { if (left <= 0) break; floors[i] += 1; left -= 1; }
  return Object.fromEntries(BUCKETS.map((x, i) => [x.id, `${floors[i]}%`])) as Record<keyof Buckets, string>;
}

const itemsOf = (rows: ReportRow[], metric: string) => uniq(rows.filter(r => r.metric === metric && r.item).map(r => r.item as string));

function Counts({ rows, combos }: ChartProps<Options>) {
  const { failed } = useReportContext();
  const miss = rows.filter(r => r.metric === 'item_miss');
  const series = uniq(miss.map(r => r.combo)).filter(k => !failed.has(k));
  const biasOf = (item: string, key: string) => rows.find(r => r.metric === 'count_bias' && r.item === item && r.combo === key);
  return <div className="chart-bars-grid">{itemsOf(rows, 'item_miss').map(item => {
    const cells = series.map(k => miss.find(r => r.item === item && r.combo === k)).filter((r): r is ReportRow => Boolean(r));
    const human = cells[0]?.extra.paired_human as { value: number | null; n: number; na: { reason: string } | null } | undefined;
    const max = Math.max(0, human?.value ?? 0, ...cells.map(r => num(r.extra.mean) ?? 0));
    const width = (v: number | null) => `${max > 0 && v ? Math.min(100, (v / max) * 100) : 0}%`;
    return <section key={item} data-item={item} className="chart-bars-card"><h4>{itemLabel(item)}</h4>
      <div className="chart-bar-row" data-human-count={item}><span className="chart-bar-label"><span className="chart-human-swatch" aria-hidden="true" />Human</span>
        <div className="chart-bar-track"><span data-count-fill="human" style={{ width: width(human?.value ?? null), background: HUMAN_COLOR }} /></div>
        <span className="chart-bar-value"><strong>{human?.value == null ? naText(human?.na) : round2(human.value)}</strong> <small>n={human?.n ?? 0}</small></span></div>
      {cells.map(r => { const b = biasOf(item, r.combo), mean = num(r.extra.mean), bad = r.na || mean === null;
        return <div key={r.combo} className="chart-bar-row"><span className="chart-bar-label"><ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} /></span>
          <div className="chart-bar-track"><span data-count-fill={r.combo} style={{ width: width(mean), background: comboColor(comboIndex(combos, r.combo)) }} /></div>
          <span className="chart-bar-value"><strong>{bad ? naText(r.na) : round2(mean)}</strong> <small>n={r.n}</small></span>
          <span className="chart-bar-bias">{!b || b.na || b.value === null ? <StatusChip tone="muted">{naText(b?.na)}</StatusChip> : <StatusChip tone={biasTone(b.value)}>{biasText(b.value)}</StatusChip>}</span></div>; })}
    </section>; })}
    <p className={`${NOTE} mt-2`}>Counts are averages over the paired sessions. Bias chip: green within 10%, amber 10-20%, red over 20%.</p></div>;
}

function Stacked({ segments, label }: { segments: { id: string; text: string; share: number; cls: string }[]; label: string }) {
  return <div className="chart-stack" role="img" aria-label={label}>{segments.map(s => <span key={s.id} data-bucket={s.id} className={`chart-seg ${s.cls}`} style={{ width: `${s.share * 100}%` }} title={`${s.text}`}>{s.share > 0 ? s.text : ''}</span>)}</div>;
}

function BucketBars({ rows, combos, options }: ChartProps<Options>) {
  const { failed } = useReportContext();
  const miss = rows.filter(r => r.metric === 'item_miss' && !failed.has(r.combo));
  return <div className="chart-bars-grid">{itemsOf(rows, 'item_miss').map(item => <section key={item} data-item={item} className="chart-bars-card"><h4>{itemLabel(item)}</h4>
    <div className="chart-bucket-legend" role="group" aria-label="Miss bucket legend">{BUCKETS.map(b => <span key={b.id} className="chart-legend-item"><span className={`chart-swatch chart-${b.id}`} aria-hidden="true" />{b.label}</span>)}</div>
    {miss.filter(r => r.item === item).map(r => { const b = r.extra.buckets as Buckets | undefined, p = b ? bucketPcts(b) : undefined, within = num(r.extra.within_1);
      return <div key={r.combo} className="chart-bucket-row"><ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} />
        {!b || r.na || !p ? <StatusChip tone="muted">{naText(r.na)}</StatusChip> : <>
          {options.stack === false ? <div className="chart-bar-track"><span style={{ width: `${Math.min(100, (r.value ?? 0) * 50)}%`, background: comboColor(comboIndex(combos, r.combo)) }} /></div>
            : <Stacked label={`${comboLetterOf(combos, r.combo)}: same ${p.same}, off by 1 ${p.off1}, off by 2+ ${p.off2plus}`} segments={BUCKETS.map(x => ({ id: x.id, text: p[x.id], share: b[x.id], cls: `chart-${x.id}` }))} />}
          <div className="chart-bucket-stats"><strong>miss {r.value === null ? 'n/a' : round2(r.value)}</strong><span>within ±1: {within === null ? 'n/a' : pct(within)}</span></div></>}
      </div>; })}
  </section>)}</div>;
}

function Pairs({ rows, combos, options }: ChartProps<Options>) {
  const { failed } = useReportContext();
  const pairs = rows.filter(r => r.item && !failed.has(r.combo) && !failed.has(r.item));
  if (!pairs.length) return <p className="chart-empty">No pairs to compare</p>;
  return <div className="chart-pairs">{pairs.map(r => { const bCloser = num(r.extra.b_closer) ?? 0, ties = num(r.extra.ties) ?? 0, a = r.value ?? 0, total = a + bCloser + ties || 1;
    const A = comboLetterOf(combos, r.combo), B = comboLetterOf(combos, r.item!);
    return <div key={`${r.combo}|${r.item}`} className="chart-pair" data-pair={`${r.combo}|${r.item}`}>
      <span className="chart-pair-label"><ComboTag index={comboIndex(combos, r.combo)} letter={A} /> vs <ComboTag index={comboIndex(combos, r.item!)} letter={B} /></span>
      {r.na ? <StatusChip tone="muted">{naText(r.na)} · n={r.n}</StatusChip> : <>
        {options.stack === false ? <span>{A} closer on {a} of {r.n} sessions</span> : <Stacked label={`${A} closer on ${a} of ${r.n} sessions, ${B} closer on ${bCloser}, ${ties} ties`} segments={[
          { id: 'a', text: `${A} ${a}`, share: a / total, cls: 'chart-same' }, { id: 'ties', text: `ties ${ties}`, share: ties / total, cls: 'chart-off1' }, { id: 'b', text: `${B} ${bCloser}`, share: bCloser / total, cls: 'chart-off2plus' }]} />}
        <small>{A} closer on {a} of {r.n} sessions · {B} on {bCloser} · {ties} {ties === 1 ? 'tie' : 'ties'}</small></>}
    </div>; })}
    <p className={`${NOTE} mt-2`}>Ties count for neither combo. Counts are sessions both combos completed.</p></div>;
}

function Items({ rows, combos }: ChartProps<Options>) {
  const items = uniq(rows.map(r => r.item).filter((v): v is string => Boolean(v)));
  const max = Math.max(0, ...rows.map(r => r.value ?? 0)) || 1;
  if (!items.length) return <p className="chart-empty">No results available</p>;
  return <div className="chart-bars-grid">{items.map(item => <section key={item} data-item={item} className="chart-bars-card"><h4>{itemLabel(item)}</h4>
    {rows.filter(r => r.item === item).map(r => <div key={r.combo} className="chart-bar-row"><span className="chart-bar-label"><ComboTag index={comboIndex(combos, r.combo)} letter={comboLetterOf(combos, r.combo)} /></span>
      <div className="chart-bar-track"><span style={{ width: `${Math.min(100, ((r.value ?? 0) / max) * 100)}%`, background: comboColor(comboIndex(combos, r.combo)) }} /></div>
      <span className="chart-bar-value"><strong>{r.value === null ? naText(r.na) : round2(r.value)}</strong></span></div>)}
  </section>)}</div>;
}

function BarsGrouped(props: ChartProps<Options>) {
  if (props.rows.length === 0) return <p className="chart-empty">No results available</p>;
  switch (props.options.mode) {
    case 'counts': return <Counts {...props} />;
    case 'buckets': return <BucketBars {...props} />;
    case 'pairs': return <Pairs {...props} />;
    default: return <Items {...props} />;
  }
}

registerChart<Options>({
  id: 'bars.grouped', Component: BarsGrouped,
  pivot: ({ rows, combos, options }) => pivotRows(rows, combos, {
    itemHeader: options.mode === 'pairs' ? 'Metric versus' : 'Metric',
    item: r => ({ key: `${r.metric}|${r.item ?? ''}|${r.session ?? ''}`, label: `${metricLabel(r)}${options.mode === 'pairs' && r.item ? ` vs ${comboLetterOf(combos, r.item)}` : ''}${r.session ? ` · ${r.session}` : ''}` }),
    note: r => {
      const b = r.extra.buckets as Buckets | undefined;
      if (b) return `same ${pct(b.same)}, off by 1 ${pct(b.off1)}, off by 2+ ${pct(b.off2plus)}`;
      if (r.metric === 'head_to_head') return `ties ${num(r.extra.ties)}, other closer ${num(r.extra.b_closer)}`;
      const mean = num(r.extra.mean); return mean === null ? null : `mean ${round2(mean)}`;
    },
  }),
});
