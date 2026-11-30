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
 * The first selected combo stays visible at medium widths. On narrow screens all lanes are stacked in cards.
 */
export function LaneTable({ turns, selected, human, lane, showReasons, letter, index, unavailable, isDisagreement, inspect, setTrigger }: {
 turns: LaneTurn[]; selected: string[]; index: (key: string) => number; human: Record<string, string[]>; lane: (key: string) => ModelLane | undefined; showReasons: boolean;
 letter: (key: string) => string; unavailable: (key: string, turnId: string) => string | null;
 isDisagreement: (turnId: string) => boolean;
 inspect: (turnId: string, trigger: HTMLElement) => void; setTrigger: (turnId: string, node: HTMLButtonElement | null) => void;
}) {
 return <div className="line-lanes">
  <table>
   <caption>Transcript and saved line codes</caption>
   <thead><tr><th scope="col">Turn</th><th scope="col">Speaker</th><th scope="col">Transcript</th><th scope="col">Human</th>{selected.map((key, position) => (
    <th scope="col" key={key} className={position > 0 ? 'line-lane-low' : undefined}><ComboTag index={index(key)} letter={letter(key)} /></th>
   ))}</tr></thead>
   <tbody>{turns.map(turn => {
    const flagged = isDisagreement(turn.id);
    return <tr key={turn.id} data-turn={turn.id} className={flagged ? 'line-disagree' : undefined}>
     <th scope="row" data-label="Turn"><button type="button" ref={node => setTrigger(turn.id, node)} aria-label={`Inspect turn ${turn.id}`} onClick={event => inspect(turn.id, event.currentTarget)}>{turn.id}</button>{flagged && <span aria-label="Disagreement"> <StatusChip tone="differs">Disagrees</StatusChip></span>}</th>
     <td data-label="Speaker" className="line-verbatim"><StatusChip tone={turn.is_clinician ? 'progress' : 'neutral'}>{speakerLabel(turn.speaker)}</StatusChip></td>
     <td data-label="Transcript" data-transcript className="line-verbatim">{turn.text}</td>
     <td data-label="Human" data-human>{human[turn.id] === undefined ? '' : laneLabel(human[turn.id])}</td>
     {selected.map((key, position) => {
      const model = lane(key);
      return <td key={key} data-label={`Combo ${letter(key)}`} className={position > 0 ? 'line-lane-low' : undefined}>
       <p className="line-chip">{unavailable(key, turn.id) ?? model?.turns[turn.id]?.map(laneLabel).join(' / ') ?? ''}</p>
       {showReasons && model?.reasons[turn.id]?.flatMap((reasons, repeatIndex) => reasons.map((reason, reasonIndex) => {
        const text = model.supports_reasons ? reason.rationale || 'reason withheld' : reason.quote && `"${reason.quote}"`;
        if (!text) return null;
        const repeat = model.repeat_indices[repeatIndex];
        const prefix = model.repeats > 1 || repeat > 0 ? `r${repeat + 1} ` : '';
        return <div key={`${repeat}-${reasonIndex}`} className={`${NOTE} line-verbatim mt-1`}>{prefix}{reason.code}: {text}</div>;
       }))}
      </td>;
     })}
    </tr>;
   })}</tbody>
  </table>
  {turns.length === 0 && <p>No matching lines</p>}
  <p className={`${NOTE} mt-2`}>How to read: Human cells are blank when no label was saved; none means an explicitly empty label. A warning mark flags a disagreement. Combo codes appear in repeat order.</p>
 </div>;
}
