import { useEffect, useState, type RefObject } from 'react';
import { NOTE, Select, StatusChip } from '@onolys/common';
import type { EngineChangelog, EvalApi } from '../api';
import { engineVersionLabel } from '../run/engineVersion';
import { AppDialog } from '../ui/AppDialog';

type ChangelogRequest = EvalApi['engineChangelog'];

function Changelog({ load, after, upto }: { load: ChangelogRequest; after: number; upto: number }) {
 const [result, setResult] = useState<EngineChangelog>();
 const [error, setError] = useState('');
 const [selected, setSelected] = useState('');
 useEffect(() => {
  const controller = new AbortController();
  // Include the older version in the request to check whether its history is available.
  load(after - 1, upto, controller.signal).then(changelog => {
   if (!controller.signal.aborted) setResult(changelog);
  }).catch(failure => {
   if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Could not load engine changes.');
  });
  return () => controller.abort();
 }, [load, after, upto]);

 if (error) return <p role="alert">{error}</p>;
 if (!result) return <p role="status">Loading engine changes…</p>;

 const missingVersions = result.entries.length < upto - after + 1;
 const entries = result.entries.filter(entry => entry.version > after).sort((first, second) => second.version - first.version);
 const shown = selected ? entries.filter(entry => String(entry.version) === selected) : entries;
 return <div className="space-y-4">
  {entries.length > 0 && <label className="flex flex-wrap items-center gap-2">Version
   <Select className="min-w-0 max-w-full" value={selected} onChange={event => setSelected(event.target.value)}>
    <option value="">All changes</option>
    {entries.map(entry => <option key={entry.version} value={entry.version}>{engineVersionLabel(entry.version)}</option>)}
   </Select>
  </label>}
  {missingVersions && <p className={NOTE}>Some engine versions are missing from the changelog.</p>}
  {shown.map(entry => <section key={entry.version} className="space-y-2">
   <div className="flex flex-wrap items-baseline gap-x-2">
    <h3 className="font-semibold">{engineVersionLabel(entry.version)}</h3>
    <time className={NOTE} dateTime={entry.date}>{entry.date}</time>
   </div>
   <ul className="space-y-2">{entry.lines.map(({ tag, text }, index) =>
    <li key={index} className="flex flex-wrap items-baseline gap-x-2">
     <StatusChip tone={tag === 'Engine' ? 'neutral' : 'muted'}>{tag}</StatusChip><span className="min-w-0 [overflow-wrap:anywhere]">{text}</span>
    </li>)}</ul>
  </section>)}
 </div>;
}

export function EngineChangesDialog({ load, after, upto, open, onClose, returnFocus }: {
 load: ChangelogRequest; after: number; upto: number; open: boolean;
 onClose: () => void; returnFocus: RefObject<HTMLElement | null>;
}) {
 return <AppDialog open={open} onOpenChange={next => { if (!next) onClose(); }} title="Engine changes"
  description={`${engineVersionLabel(after)} to ${engineVersionLabel(upto)}`} returnFocus={returnFocus}>
  {open && <Changelog key={`${after}:${upto}`} load={load} after={after} upto={upto} />}
 </AppDialog>;
}
