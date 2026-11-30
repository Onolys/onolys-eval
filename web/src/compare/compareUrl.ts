/** Show all sessions in Line view or Global view. */
export const ALL_SESSIONS = 'all';
export interface CompareUrlState {
 run?: string;
 runs?: string[];
 view: 'run' | 'compare' | 'history' | 'new';
 tab?: string;
 combo?: string;
 code?: string;
 metric?: string;
 session?: string;
 globals?: string;
 turn?: string;
 only?: string;
}

const drilldown = ['combo', 'code', 'metric', 'session', 'globals', 'turn', 'only'] as const;
const keys = ['run', 'runs', 'view', 'tab', 'combos', ...drilldown] as const;
const uniqueRuns = (runs: string[]) => [...new Set(runs.filter(Boolean))];

export function parseCompareUrl(search: string | URLSearchParams): CompareUrlState {
 const params = new URLSearchParams(search);
 const view = params.get('view');
 if (view === 'compare') {
  const runs = uniqueRuns((params.get('runs') ?? '').split(','));
  if (runs.length === 0) return { view: 'new' };
  const state: CompareUrlState = { view, runs, tab: params.get('tab') || 'overview' };
  for (const key of drilldown) {
   const value = params.get(key);
   if (value) state[key] = value;
  }
  return state;
 }
 const run = params.get('run');
 if (run) return { view: 'run', run };
 return { view: view === 'history' ? 'history' : 'new' };
}

/** Builds a query string, retaining unrelated query parameters and clearing stale navigation. */
export function buildCompareUrl(state: CompareUrlState, base: string | URLSearchParams = ''): string {
 const params = new URLSearchParams(base);
 keys.forEach(key => params.delete(key));
 if (state.view === 'compare' && state.runs?.length) {
  params.set('view', 'compare');
  params.set('runs', uniqueRuns(state.runs).join(','));
  if (state.tab) params.set('tab', state.tab);
  for (const key of drilldown) if (state[key]) params.set(key, state[key]);
 } else if (state.view === 'run' && state.run) params.set('run', state.run);
 else if (state.view === 'history') params.set('view', 'history');
 return params.size ? `?${params}` : '';
}
