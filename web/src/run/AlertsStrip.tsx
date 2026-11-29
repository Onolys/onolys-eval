import { TriangleAlert } from 'lucide-react';
import type { RunDetail } from '../api';
import { CancellationNote, isActiveRun } from '../CancelRunDialog';
import { PartialBadge, RunErrorNote, runErrorMessage } from '../RunStatus';
import './run.css';

/** Merges run-level notices: cancel requested, partial, run error. Renders nothing when there are none. */
export function AlertsStrip({ run }: { run: RunDetail }) {
  const cancelRequested = run.cancel_requested === true && isActiveRun(run);
  const cancelledEmpty = run.status === 'cancelled' && run.done_units === 0;
  const any = cancelledEmpty || run.status === 'partial' || cancelRequested || runErrorMessage(run) != null;
  if (!any) return null;
  return <div className="run-alerts" aria-label="Run alerts">
    <TriangleAlert aria-hidden="true" className="run-alerts-icon" />
    <div className="run-alerts-body">
      <RunErrorNote run={run} />
      <CancellationNote run={run} />
      {cancelledEmpty && <p>Cancelled — no runs completed.</p>}
      <PartialBadge run={run} />
    </div>
  </div>;
}
