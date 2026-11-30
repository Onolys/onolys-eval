import { useReportContext } from '../context';
import { comboLetterOf, pivotRows } from '../helpers';
import { registerChart } from '../registry';
import type { ChartProps } from '../types';
import { StatusChip, NOTE } from '@onolys/common';

type Claim = { metric: string; combo: string; n: number };
const claims = (v: unknown) => (Array.isArray(v) ? (v as Claim[]) : []);

/** Fixed sentences from the backend, each with the n it rests on. Failed combos are named as excluded. */
function TextClauses({ rows, combos }: ChartProps) {
  const { comboLabels, failed, hasHuman } = useReportContext();
  return <div className="chart-clauses">
    {rows.length ? rows.map((r, i) => <p key={i} className="chart-clause"><span>{String(r.extra.text ?? '')}</span>{claims(r.extra.claims).map((c, j) => {
      const label = comboLabels.get(c.combo);
      return <small className="chart-claim" key={j} title={label ? `${c.metric}: ${label}` : c.metric}>n={c.n}</small>;
    })}</p>)
      : <div className="chart-empty">{hasHuman ? <span>No verdict available</span> : <><StatusChip tone="neutral">No human reference in this run</StatusChip> <span>Only failures, cost and time are compared.</span></>}</div>}
    {failed.size > 0 && <p className={`${NOTE} mt-2`}>Excluded from best: {[...failed.values()].map(f => `${comboLetterOf(combos, f.combo_key)} (all runs failed: ${f.code})`).join(', ')}.</p>}
  </div>;
}

registerChart({ id: 'text.clauses', Component: TextClauses, pivot: ({ rows, combos }) => pivotRows(rows, combos, { itemHeader: 'Sentence', item: r => ({ key: String(r.extra.text ?? ''), label: String(r.extra.text ?? '') }) }) });
