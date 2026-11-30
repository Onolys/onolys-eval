/** Run states that are still in progress; mirrors backend `ACTIVE_RUN_STATES` (constants.py). */
export const ACTIVE_RUN_STATES: readonly string[] = ['queued', 'running'];
/** Run states that are finished; mirrors backend `TERMINAL_RUN_STATES` (constants.py). */
export const TERMINAL_RUN_STATES: readonly string[] = ['done', 'partial', 'failed', 'cancelled'];
export const COMPARABLE_RUN_STATES: readonly string[] = ['done', 'partial', 'cancelled'];
export const isActiveStatus = (status: string) => ACTIVE_RUN_STATES.includes(status);

/** Largest run the server accepts (units = sessions x combos x repeats); mirrors backend matrix.py. */
export const MAX_UNITS = 499;

/** Line-view bucket ids for empty / multi-code label sets; mirror core `metrics/lines.py` NONE / MULTI. */
export const LINE_NONE = 'none';
export const LINE_MULTI = 'multi';

/** The report family that supports the per-session line agreement endpoint. */
export const LINE_TABLE_EVALUATION = 'miti';
/** Unavailable score reason returned by core `metrics/lines.py`. */
export const NO_LINE_OUTPUT = 'no line-level output';

/** Id of the human reference column / chip (never a real combo key). */
export const HUMAN = 'human';

/** Maximum default comparison selection. */
export const MAX_COMPARE_COMBOS = 4;

/** Global rating ids accepted by the compare endpoint. */
export const GLOBAL_RATING_IDS = ['cct', 'sst', 'partnership', 'empathy'] as const;
