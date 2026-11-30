import type { MouseEvent } from 'react';
import { DataTable, Disclosure, NOTE, type Column } from '@onolys/common';
import { NO_LINE_OUTPUT } from '../constants';
import type { CompareLineTable, LineAgreementCell, LineAgreementRow } from './compareApi';
import { EvalLink, type CompareNavigate } from './CompareLink';
import type { ComboLegendEntry } from './compareTypes';
import { ALL_SESSIONS, type CompareUrlState } from './compareUrl';
import { comboLetterOf, pct } from './report/helpers';
import { sessionLabel, type SessionLabels } from './sessionLabel';

const title = 'Agreement by session';
const count = (n: number) => `${n} ${n === 1 ? 'line' : 'lines'}`;

function Score({ cell }: { cell?: LineAgreementCell }) {
 if (cell?.value == null) {
  const reason = cell?.na?.reason;
  return <>n/a{reason && <> <small className={NOTE}>{reason === NO_LINE_OUTPUT ? 'no line output' : reason}</small></>}</>;
 }
 return <>{pct(cell.value)} <small className={NOTE}>{count(cell.aligned)}</small></>;
}

function followRow(event: MouseEvent<HTMLDivElement>) {
 if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
 if (!(event.target instanceof Element) || event.target.closest('a')) return;
 event.target.closest('tbody tr')?.querySelector<HTMLAnchorElement>('a')?.click();
}

export function LineTable({ data, state, labels, legend, navigate }: {
 data: CompareLineTable;
 state: CompareUrlState;
 labels?: SessionLabels;
 legend: ComboLegendEntry[];
 navigate: CompareNavigate;
}) {
 if (data.missing) return null;
 const label = ({ session_id }: LineAgreementRow) => session_id === ALL_SESSIONS ? 'All' : sessionLabel(labels, session_id);
 const columns: Column<LineAgreementRow>[] = [
  {
   key: 'session', header: 'Session', value: label,
   render: row => <EvalLink state={{ ...state, view: 'compare', tab: 'lines', session: row.session_id, turn: undefined }}
    navigate={navigate} aria-current={row.session_id === state.session ? 'true' : undefined}>{label(row)}</EvalLink>,
  },
  { key: 'human', header: 'Human', value: row => row.human.aligned, render: row => count(row.human.aligned) },
  ...(state.runs ?? []).map((key, index): Column<LineAgreementRow> => ({
   key: `run:${key}`, header: `Combo ${comboLetterOf(legend, key)}`,
   priority: index === 0 ? undefined : 'low',
   value: row => row.runs[key]?.value,
   render: row => <Score cell={row.runs[key]} />,
  })),
 ];
 return <Disclosure label={title}>
  {/* Pointer clicks anywhere in a row use the same link as keyboard navigation. */}
  <div className="line-agreement" role="presentation" onClick={followRow}>
   <DataTable rows={data.rows} columns={columns} rowKey={row => row.session_id} ariaLabel={title} searchLabel="Search sessions" />
  </div>
 </Disclosure>;
}
