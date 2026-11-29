import { LINE_NONE, MAX_COMPARE_COMBOS } from '../../constants';
import { ComboTag } from '../../ui/ComboTag';
import type { ModelLane } from '../compareApi';
import '../lineView.css';
import { StatusChip, NOTE } from '@onolys/common';

export interface LaneTurn { id: string; speaker: string; is_clinician: boolean; text: string }
export const MAX_LANES = MAX_COMPARE_COMBOS;
/** Speaker chip text: a bare id like A/B becomes "Speaker A" so it is never mistaken for a combo tag letter; names/roles pass through. */
export const speakerLabel = (speaker: string) => (speaker.length <= 2 ? `Speaker ${speaker}` : speaker);
export const laneLabel = (value: string[]) => value.length ? value.join(', ') : LINE_NONE;

/**
 * Transcript lane table: turn, speaker chip, text, human lane, one column per combo lane (at most 4; the Combo lanes filter picks which).
 * Fixed layout (no horizontal scroll); rows stack as cards on narrow screens. Disagreeing rows are amber with a warning mark.
 */
export function LaneTable({ turns, selected, human, lane, letter, index, unavailable, isDisagreement, inspect, setTrigger }: {
 turns: LaneTurn[]; selected: string[]; index: (key: string) => number; human: Record<string, string[]>; lane: (key: string) => ModelLane | undefined;
 letter: (key: string) => string; unavailable: (key: string, turnId: string) => string | null;
 isDisagreement: (turnId: string) => boolean;
 inspect: (turnId: string, trigger: HTMLElement) => void; setTrigger: (turnId: string, node: HTMLButtonElement | null) => void;
}) {
 return <div className="line-lanes">
  <table>
   <caption>Transcript and saved line codes</caption>
   <thead><tr><th scope="col">Turn</th><th scope="col">Speaker</th><th scope="col">Transcript</th><th scope="col">Human</th>{selected.map(key => <th scope="col" key={key}><ComboTag index={index(key)} letter={letter(key)} /></th>)}</tr></thead>
   <tbody>{turns.map(turn => {
    const flagged = isDisagreement(turn.id);
    return <tr key={turn.id} data-turn={turn.id} className={flagged ? 'line-disagree' : undefined}>
     <th scope="row" data-label="Turn"><button type="button" ref={node => setTrigger(turn.id, node)} aria-label={`Inspect turn ${turn.id}`} onClick={event => inspect(turn.id, event.currentTarget)}>{turn.id}</button>{flagged && <span aria-label="Disagreement"> <StatusChip tone="differs">Disagrees</StatusChip></span>}</th>
     <td data-label="Speaker" className="line-verbatim"><StatusChip tone={turn.is_clinician ? 'progress' : 'neutral'}>{speakerLabel(turn.speaker)}</StatusChip></td>
     <td data-label="Transcript" data-transcript className="line-verbatim">{turn.text}</td>
     <td data-label="Human" data-human>{human[turn.id] === undefined ? '' : laneLabel(human[turn.id])}</td>
     {selected.map(key => <td key={key} data-label={`Combo ${letter(key)}`}><p className="line-chip">{unavailable(key, turn.id) ?? lane(key)?.turns[turn.id]?.map(laneLabel).join(' / ') ?? ''}</p></td>)}
    </tr>;
   })}</tbody>
  </table>
  {turns.length === 0 && <p>No matching lines</p>}
  <p className={`${NOTE} mt-2`}>How to read: Human cells are blank when no label was saved; none means an explicitly empty label. A warning mark flags a disagreement. Combo codes appear in repeat order.</p>
 </div>;
}
