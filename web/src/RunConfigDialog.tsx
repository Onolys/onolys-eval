import { Copy } from 'lucide-react';
import { useState, type RefObject } from 'react';
import { Button, StatusChip, Disclosure } from '@onolys/common';
import type { RunSummary } from './api';
import { prettyJson } from './JsonViewer';
import { AppDialog } from './ui/AppDialog';
import { StatTile } from './ui/StatTile';

/** The saved public configuration, without unit output or private storage references. */
export function savedConfiguration(run: RunSummary) {
  return {
    name: run.name, description: run.description, input: run.input,
    change_goal: run.change_goal, language: run.language, coded_span: run.coded_span,
    engine: run.engine, combo: run.combo, combo_key: run.combo_key, repeats: run.repeats,
    engine_version: run.engine_version, engine_git_sha: run.engine_git_sha, eval_git_sha: run.eval_git_sha,
  };
}
const dash = '—';

/** Shared "Config" popup (run page, History): key-fact tiles, combo, raw JSON behind a disclosure, Copy. */
export function RunConfigDialog({ run, onClose, returnFocus }: { run: RunSummary | null; onClose: () => void; returnFocus: RefObject<HTMLElement | null> }) {
  const [status, setStatus] = useState('');
  const json = run ? prettyJson(savedConfiguration(run)) : '';
  const copy = () => { void Promise.resolve().then(() => navigator.clipboard.writeText(json)).then(() => setStatus('Copied.')).catch(() => setStatus('Could not copy. Expand the raw JSON and select it to copy manually.')); };
  const onOpenChange = (open: boolean) => { if (!open) { setStatus(''); onClose(); } };
  return <AppDialog open={run !== null} onOpenChange={onOpenChange} title="Run configuration" returnFocus={returnFocus}
    description={run ? <>Saved with run <code>{run.run_id}</code></> : undefined}
    footer={<><span role="status" className="ui-config-status">{status}</span><Button type="button" variant="outline" onClick={copy}><Copy aria-hidden="true" />Copy</Button></>}>
    {run && <div className="ui-config">
      <div className="ui-config-tiles">
        <StatTile label="Dataset" value={'dataset_id' in run.input ? run.input.dataset_id : 'Uploaded recording'} />
        <StatTile label="Sessions" value={'session_ids' in run.input ? run.input.session_ids.join(', ') || dash : dash} />
        <StatTile label="Attempts / cell" value={run.repeats} />
        <StatTile label="Change goal" value={run.change_goal || dash} />
        <StatTile label="Language" value={run.language || dash} />
        <StatTile label="Engine version" value={`v${run.engine_version} · ${run.engine_git_sha}`} />
      </div>
      <div><h3 className="ui-config-heading">Combo</h3><div className="ui-config-combo">
        <StatusChip className="font-mono">{run.engine}</StatusChip><strong>{run.combo.model}</strong>
        <StatusChip tone="neutral">{run.combo.tier}</StatusChip><StatusChip tone="neutral">{run.combo.effort}</StatusChip>
      </div></div>
      <Disclosure label="Show raw JSON"><div className="eval-config-json" role="textbox" aria-readonly="true" aria-multiline="true" tabIndex={0} aria-label="Run configuration (JSON)"><pre>{json}</pre></div></Disclosure>
    </div>}
  </AppDialog>;
}
