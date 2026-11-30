import { expect, it } from 'vitest';
import { buildCompareUrl, parseCompareUrl } from './compareUrl';

it('round trips selected runs and line drill-down state', () => {
 const state = { runs: ['r1', 'r2'], view: 'compare' as const, tab: 'lines', combo: 'r2', code: 'question', metric: 'empathy', session: 's/1', turn: '0', only: 'disagree' };
 const url = buildCompareUrl(state, '?other=keep');
 expect(parseCompareUrl(url)).toEqual(state);
 expect(new URLSearchParams(url).get('other')).toBe('keep');
});

it('recognizes run detail and history, and rejects compare links without runs', () => {
 expect(parseCompareUrl('?runs=r&view=compare&tab=custom')).toMatchObject({runs:['r'], view:'compare', tab:'custom'});
 expect(parseCompareUrl('?run=r&view=compare&combos=a,b')).toMatchObject({view:'new'});
 expect(parseCompareUrl('?run=r')).toMatchObject({view:'run', run:'r'});
 expect(parseCompareUrl('?view=history')).toMatchObject({view:'history'});
 expect(parseCompareUrl('?view=bad')).toMatchObject({view:'new'});
});

it('clears stale navigation and never emits the old compare selection', () => {
 const base = '?view=compare&tab=deep-dive&runs=a,b&combos=a,b&code=q&other=keep';
 expect(buildCompareUrl({run:'r',view:'run'}, base)).toBe('?other=keep&run=r');
 const url = buildCompareUrl({runs:['a','a','b'],view:'compare'}, base);
 expect(parseCompareUrl(url)).toMatchObject({runs:['a','b'],tab:'overview'});
 expect(new URLSearchParams(url).has('combos')).toBe(false);
});

it.each(['custom-insights','deep-dive','more-analysis'])('round trips report id %s',tab=>{
 expect(parseCompareUrl(buildCompareUrl({runs:['r'],view:'compare',tab})).tab).toBe(tab);
});

it('round trips global filters with the shared session and clears them outside Compare', () => {
 const state = { view: 'compare' as const, runs: ['r1', 'r2'], tab: 'global', session: 'all', globals: 'cct,empathy' };
 const url = buildCompareUrl(state, '?other=keep');
 expect(parseCompareUrl(url)).toEqual(state);
 expect(buildCompareUrl({ view: 'history' }, url)).toBe('?other=keep&view=history');
});
