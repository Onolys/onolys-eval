/** Run states that are still in progress; mirrors backend `ACTIVE_RUN_STATES` (constants.py). */
export const ACTIVE_RUN_STATES: readonly string[] = ['queued', 'running'];
/** Run states that are finished; mirrors backend `TERMINAL_RUN_STATES` (constants.py). */
export const TERMINAL_RUN_STATES: readonly string[] = ['done', 'partial', 'failed', 'cancelled'];
export const isActiveStatus = (status: string) => ACTIVE_RUN_STATES.includes(status);

/** Largest run the server accepts (units = sessions x combos x repeats); mirrors backend matrix.py. */
export const MAX_UNITS = 499;
