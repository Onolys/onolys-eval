// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiError, createEvalApi } from '../api';
import { CompareApp, comboLetter } from './CompareApp';
import type { Report, ReportMeta } from './report/types';
import { parseCompareUrl } from './compareUrl';
import { reportFixture } from './testReports';
import linesFixture from './fixtures/lines.json';
import type { CompareLines } from './compareApi';
afterEach(cleanup);
const css=readFileSync(`${import.meta.dirname}/compare.css`,'utf8');
const state = (tab = 'overview') => parseCompareUrl(`?run=r1&view=compare&tab=${tab}`);
const overview = () => reportFixture('overview');
const withMeta = (patch: (meta: ReportMeta) => void): Report => { const report = overview(); patch(report.meta); return report; };
const discovered = {evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'deep-dive',title:'Deep dive'},{id:'more-analysis',title:'More analysis'}],codes:[]};
const api = () => ({...createEvalApi('',vi.fn()), compareReports:vi.fn().mockResolvedValue(discovered), run:vi.fn().mockRejectedValue(new Error('detail unavailable')), compareReport:vi.fn(async(_r:string,id:string)=>reportFixture(id==='more-analysis'?'analysis':id as 'overview'))});
const calls = (client:ReturnType<typeof api>, id:string) => client.compareReport.mock.calls.filter(c=>c[1]===id);
it('renders overview header, cohorts and stable letters beyond Z',async()=>{
 const partial=withMeta(meta=>{meta.header.progress={done_units:11,total_units:15};Object.assign(meta.coverage,{eval_status:'partial',runs_done:3,runs_total:8});meta.excluded=[{session_id:'s1',combo_key:null,reason:'cancelled'}];});
 const client={...api(),compareReport:vi.fn().mockResolvedValue(partial)};
 render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 expect(screen.getByRole('status').textContent).toContain('Loading');
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 expect(screen.getByText('2 attempts each · 2 combos')).toBeTruthy();
 expect(screen.getByText('All 10 counts')).toBeTruthy();
 expect(screen.getByText('4 globals')).toBeTruthy();
 expect(screen.getByText(/Partial — 11 of 15 runs done/)).toBeTruthy();
 expect(screen.getByText('3 of 8 runs done')).toBeTruthy();
 expect(screen.getByText('s1: cancelled')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Back to run'}).getAttribute('href')).toBe('?run=r1');
 expect(screen.getByText('20 of 20 complete')).toBeTruthy();
 expect([0,25,26,27,51,52].map(comboLetter)).toEqual(['A','Z','AA','AB','AZ','BA']);
});
it('draws the overview through its report and fetches only that report on load',async()=>{
 const client=api();render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('table',{name:'Ranked combos'});
 expect(client.compareReport).toHaveBeenCalledTimes(1);expect(client.compareReport).toHaveBeenCalledWith('r1','overview',{},expect.any(AbortSignal));
});
it('navigates tabs by arrow key, caches completed tabs, and keeps tab errors local with Retry',async()=>{
 const client=api();client.compareReport.mockImplementation(async(_r:string,id:string)=>{if(id==='deep-dive'&&calls(client,'deep-dive').length===1)throw new Error('deep failed');return reportFixture(id==='more-analysis'?'analysis':id as 'overview');});
 const navigate=vi.fn(); const view=render(<CompareApp api={client} runId="r1" state={state()} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 fireEvent.keyDown(screen.getByRole('tab',{name:'Overview'}),{key:'ArrowRight'});
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'deep-dive',combos:overview().meta.combos.map(combo=>combo.combo_key)}));
 view.rerender(<CompareApp api={client} runId="r1" state={state('deep-dive')} navigate={navigate}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('deep failed');
 fireEvent.click(screen.getByRole('button',{name:'Retry'})); await act(async()=>{});
 expect(screen.queryByRole('alert')).toBeNull(); expect(calls(client,'deep-dive')).toHaveLength(2);
 view.rerender(<CompareApp api={client} runId="r1" state={state('more-analysis')} navigate={navigate}/>);await act(async()=>{});
 view.rerender(<CompareApp api={client} runId="r1" state={state('deep-dive')} navigate={navigate}/>);await act(async()=>{});
 expect(calls(client,'deep-dive')).toHaveLength(2);expect(calls(client,'overview')).toHaveLength(1);expect(client.run).toHaveBeenCalledTimes(1);
});
it.each([[404,'not_found','Run not found'],[409,'no_completed_runs','No completed runs to compare yet'],[409,'not_finished','No completed runs to compare yet']])('shows HTTP %s %s despite detail failure',async(status,code,text)=>{
 const client={...api(),compareReport:vi.fn().mockRejectedValue(new ApiError('server',Number(status),String(code)))};
 render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 expect(await screen.findByText(text)).toBeTruthy(); expect(screen.getByRole('link',{name:status===404?'History':'Back to run'})).toBeTruthy();
});
it('refetches a new combo cohort, reuses its cache, and preserves overview legend order',async()=>{
 const client=api(),[first,second]=overview().meta.combos.map(c=>c.combo_key);const navigate=vi.fn();
 const view=render(<CompareApp api={client} runId="r1" state={{...state('deep-dive'),combos:[second]}} navigate={navigate}/>);await act(async()=>{});
 expect(client.compareReport).toHaveBeenLastCalledWith('r1','deep-dive',{combos:[second]},expect.any(AbortSignal));
 view.rerender(<CompareApp api={client} runId="r1" state={{...state('deep-dive'),combos:[first,second]}} navigate={navigate}/>);await act(async()=>{});
 expect(calls(client,'deep-dive')).toHaveLength(2);expect(screen.getAllByRole('button',{name:/^Combo [AB]/}).map(b=>b.getAttribute('aria-pressed'))).toEqual(['true','true']);
 view.rerender(<CompareApp api={client} runId="r1" state={{...state('deep-dive'),combos:[second]}} navigate={navigate}/>);await act(async()=>{});
 expect(calls(client,'deep-dive')).toHaveLength(2);
});
it('handles a tab-local transcript conflict and aborts in-flight requests on unmount',async()=>{
 const client={...api(),compareLines:vi.fn().mockRejectedValue(new ApiError('conflict',409,'transcript_changed'))};
 const view=render(<CompareApp api={client} runId="r1" state={{...state('lines'),session:'s1'}} navigate={vi.fn()}/>);
 expect(await screen.findByText('The saved transcript changed since this run; lines cannot be shown.')).toBeTruthy();
 view.unmount();expect((client.compareLines.mock.calls[0] as unknown as [string,string,unknown,AbortSignal])[3].aborted).toBe(true);
 expect((client.compareReport.mock.calls[0] as unknown as [string,string,unknown,AbortSignal])[3].aborted).toBe(true);
});
it('retries an overview failure and keeps exact saved combo labels with distinct engines',async()=>{
 const client={...api(),run:vi.fn().mockResolvedValue({input:{dataset_id:'saved',session_ids:['s1']},combo_labels:{[overview().meta.combos[0].combo_key]:'Saved model / tier / effort'}})};
 client.compareReport.mockRejectedValueOnce(new Error('temporary'));
 render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('temporary');
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 expect(await screen.findByRole('button',{name:/miti · Saved model \/ tier \/ effort/})).toBeTruthy();expect(client.run).toHaveBeenCalledTimes(1);
});
it('uses saved progress for the cancelled partial badge while retaining AI coverage',async()=>{
 const cancelled_at='2026-11-25T01:00:00Z';
 const partial=withMeta(meta=>{meta.header.progress={done_units:11,total_units:15};Object.assign(meta.coverage,{eval_status:'partial',cancelled_at,runs_done:7,runs_total:10});});
 const client={...api(),compareReport:vi.fn().mockResolvedValue(partial)};
 const view=render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 const badge=view.container.querySelector('[data-partial-badge]')!;
 expect(badge.textContent).toContain(`Partial — cancelled at ${new Date(cancelled_at).toLocaleString()}, 11 of 15 runs done`);
 expect(screen.getByText('7 of 10 runs done')).toBeTruthy();
});
it('rejects malformed report payloads with local Retry and keeps other tabs usable',async()=>{
 const {default:lines}=await import('./fixtures/lines.json');let lineAttempts=0;
 const fetcher=vi.fn(async(input:RequestInfo|URL)=>{
  const path=new URL(String(input),'https://eval').pathname;
  if(path.endsWith('/reports'))return new Response(JSON.stringify(discovered));
  if(path.endsWith('/reports/overview'))return new Response(JSON.stringify(reportFixture('overview')));
  if(path.endsWith('/reports/more-analysis'))return new Response(JSON.stringify(reportFixture('analysis')));
  if(path.endsWith('/lines'))return new Response(JSON.stringify(++lineAttempts===1?{...lines,globals:{}}:lines));
  if(path.endsWith('/reasoning'))return new Response(JSON.stringify({...lines,groups:[],next_cursor:null}));
  return new Response(JSON.stringify({detail:{code:'not_found'}}),{status:404});
 });
 const client=createEvalApi('https://eval',fetcher),navigate=vi.fn(),lineState={...state('lines'),session:'synthetic-s01'};
 const view=render(<CompareApp api={client} runId="r1" state={lineState} navigate={navigate}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('invalid compare response');expect(screen.getByRole('button',{name:'Retry'})).toBeTruthy();
 view.rerender(<CompareApp api={client} runId="r1" state={state('more-analysis')} navigate={navigate}/>);await screen.findByRole('heading',{name:'More analysis'});expect(screen.queryByRole('alert')).toBeNull();
 view.rerender(<CompareApp api={client} runId="r1" state={lineState} navigate={navigate}/>);fireEvent.click(screen.getByRole('button',{name:'Retry'}));await screen.findByRole('button',{name:'Inspect turn t5'});expect(screen.queryByRole('alert')).toBeNull();
 expect(fetcher.mock.calls.filter(([input])=>String(input).includes('/reports/overview'))).toHaveLength(1);
});
it('rejects a report whose rows are malformed',async()=>{
 const bad=reportFixture('overview');(bad.sections[0].rows[0] as unknown as {n:string}).n='two';
 const fetcher=vi.fn(async()=>new Response(JSON.stringify(bad)));
 render(<CompareApp api={createEvalApi('https://eval',fetcher)} runId="r1" state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('invalid compare response');
});
it('renders the combo picker once above the tabs on every tab and uses a wrapping tablist',async()=>{
 const client=api();
 const view=render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 expect(screen.getAllByRole('group',{name:'Combos to compare'})).toHaveLength(1);
 expect(screen.queryByRole('region',{name:'Combo legend'})).toBeNull();
 const picker=screen.getByRole('group',{name:'Combos to compare'}),tablist=screen.getByRole('tablist',{name:'Compare screens'});
 expect(picker.compareDocumentPosition(tablist)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 expect(within(tablist).getAllByRole('tab').map(tab=>tab.textContent)).toEqual(['Overview','Deep dive','More analysis','Line view']);
 view.rerender(<CompareApp api={client} runId="r1" state={state('deep-dive')} navigate={vi.fn()}/>);await act(async()=>{});
 expect(screen.getAllByRole('group',{name:'Combos to compare'})).toHaveLength(1);
 expect(screen.getByRole('tab',{name:'Deep dive'}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('false');
 expect(screen.getByRole('tab',{name:'Deep dive'}).getAttribute('aria-controls')).toBe('compare-panel');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe('compare-tab-deep-dive');
});
it('shows the picker chips on all four tabs, including Line view and More analysis',async()=>{
 const client={...api(),compareLines:vi.fn().mockResolvedValue(structuredClone(linesFixture))};
 const view=render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 for(const tab of ['overview','deep-dive','more-analysis','lines']){
  view.rerender(<CompareApp api={client} runId="r1" state={{...state(tab),session:'synthetic-s01'}} navigate={vi.fn()}/>);await act(async()=>{});
  const group=screen.getByRole('group',{name:'Combos to compare'});
  expect(within(group).getAllByRole('button')).toHaveLength(overview().meta.combos.length+1);
 }
});
it('changing a chip navigates with the new shared selection on the current tab',async()=>{
 const client=api(),navigate=vi.fn(),[first,second]=overview().meta.combos.map(c=>c.combo_key);
 render(<CompareApp api={client} runId="r1" state={{...state('deep-dive'),combos:[first]}} navigate={navigate}/>);await act(async()=>{});
 const chips=screen.getAllByRole('button',{name:/^Combo [AB]/});
 expect(chips[0].getAttribute('aria-pressed')).toBe('true');expect(chips[0]).toHaveProperty('disabled',true);expect(chips[1].getAttribute('aria-pressed')).toBe('false');
 fireEvent.click(chips[1]);
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'deep-dive',combos:[first,second]}));
});
it('Line view never exceeds four lanes: trims extra shared selections with a visible note and disables unselected chips at four',async()=>{
 const report=overview(),base=report.meta.combos[0];
 report.meta.combos=Array.from({length:6},(_,i)=>({...base,combo_key:`c${i}`}));
 const lines=structuredClone(linesFixture) as CompareLines,lane=lines.lanes[lines.combos[0].combo_key];
 lines.combos=report.meta.combos;for(const combo of lines.combos)lines.lanes[combo.combo_key]=structuredClone(lane);
 const client={...api(),compareReport:vi.fn().mockResolvedValue(report),compareLines:vi.fn().mockResolvedValue(lines)};
 const view=render(<CompareApp api={client} runId="r1" state={{...state('lines'),session:lines.session_id,combos:['c0','c1','c2','c3','c4','c5']}} navigate={vi.fn()}/>);
 await screen.findByRole('button',{name:'Inspect turn t5'});
 expect(client.compareLines).toHaveBeenLastCalledWith('r1',lines.session_id,expect.objectContaining({combos:['c0','c1','c2','c3']}),expect.any(AbortSignal));
 expect(screen.getByRole('status',{name:''}).textContent).toMatch(/at most 4 combos; 2 selected combos are hidden/);
 const chips=within(screen.getByRole('group',{name:'Combos to compare'})).getAllByRole('button').slice(1);
 expect(chips.filter(c=>c.getAttribute('aria-pressed')==='true')).toHaveLength(4);
 expect(chips.filter(c=>c.getAttribute('aria-pressed')==='false').every(c=>(c as HTMLButtonElement).disabled)).toBe(true);
 expect(view.container.querySelectorAll('.line-view thead [role=img]')).toHaveLength(4);
});
it('Line view keeps every requested combo in navigation state so other tabs still see all of them',async()=>{
 const report=overview(),base=report.meta.combos[0];
 report.meta.combos=Array.from({length:6},(_,i)=>({...base,combo_key:`c${i}`}));
 const lines=structuredClone(linesFixture) as CompareLines,lane=lines.lanes[lines.combos[0].combo_key];
 lines.combos=report.meta.combos;for(const combo of lines.combos)lines.lanes[combo.combo_key]=structuredClone(lane);
 const client={...api(),compareReport:vi.fn().mockResolvedValue(report),compareLines:vi.fn().mockResolvedValue(lines)},navigate=vi.fn();
 const all=['c0','c1','c2','c3','c4','c5'];
 render(<CompareApp api={client} runId="r1" state={{...state('lines'),session:lines.session_id,combos:all}} navigate={navigate}/>);
 await screen.findByRole('button',{name:'Inspect turn t5'});
 fireEvent.click(screen.getByRole('tab',{name:'Overview'}));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'overview',combos:all}));
 fireEvent.click(screen.getByRole('button',{name:'Inspect turn t5'}));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'lines',turn:'t5',combos:all}));
 const chips=within(screen.getByRole('group',{name:'Combos to compare'})).getAllByRole('button').slice(1);
 fireEvent.click(chips.find(c=>c.getAttribute('aria-pressed')==='true')!);
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({combos:expect.arrayContaining(['c4','c5'])}));
});
it('flags a combo whose runs all failed on its chip, disabled',async()=>{
 const key=overview().meta.combos[0].combo_key;
 const failed=withMeta(meta=>{meta.excluded=[0,1].flatMap(repeat=>['synthetic-s01','synthetic-s02'].map(session_id=>({session_id,combo_key:key,repeat,reason:'failed:invalid_parameters'})));});
 render(<CompareApp api={{...api(),compareReport:vi.fn().mockResolvedValue(failed)}} runId="r1" state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 const chip=within(screen.getByRole('group',{name:'Combos to compare'})).getByRole('button',{name:/failed: invalid_parameters/});
 expect(chip).toHaveProperty('disabled',true);expect(chip.getAttribute('aria-pressed')).toBe('false');
});
it('tabs never scroll horizontally: wrap with no overflow-x',()=>{
 const rule=css.match(/\[role="tablist"\]\s*\{([^}]*)\}/)![1];
 expect(rule).toMatch(/flex-wrap:\s*wrap/);
 expect(rule).not.toMatch(/overflow/);
});

it.each(['click','deep link'])('renders a discovered custom report via %s with combo filters and drill-down links',async(mode)=>{
 const custom={...overview(),title:'Custom insights'};
 const client={...api(),compareReports:vi.fn().mockResolvedValue({...discovered,tabs:[...discovered.tabs,{id:'custom-insights',title:custom.title}]})};
 client.compareReport.mockImplementation(async(_run,id)=>id==='custom-insights'?custom:reportFixture(id==='more-analysis'?'analysis':id as 'overview'));
 const selected=custom.meta.combos[1].combo_key;
 const customState={...state('custom-insights'),combos:[selected]};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} runId="r1" state={mode==='click'?state():customState} navigate={navigate}/>);
 const tab=await screen.findByRole('tab',{name:'Custom insights'});
 if(mode==='click'){
  fireEvent.click(tab);expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'custom-insights'}));
  view.rerender(<CompareApp api={client} runId="r1" state={customState} navigate={navigate}/>);
 }
 await screen.findByRole('heading',{name:'Custom insights'});
 expect(tab.getAttribute('aria-selected')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledWith('r1','custom-insights',{combos:[selected]},expect.any(AbortSignal));
 expect(screen.getByRole('table',{name:'Ranked combos'})).toBeTruthy();
 expect(screen.getAllByRole('link').some(link=>link.getAttribute('href')?.includes('tab=deep-dive'))).toBe(true);
 fireEvent.keyDown(tab,{key:'End'});expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'lines'}));
});
it('retries report discovery errors with the comparison error handling',async()=>{
 const client=api();client.compareReports.mockRejectedValueOnce(new Error('Discovery failed'));
 render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('Discovery failed');
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 await screen.findByRole('tab',{name:'Deep dive'});expect(client.compareReports).toHaveBeenCalledTimes(2);
});

it.each([['deep-dive','Deep dive','deep-dive'],['more-analysis','More analysis','more-analysis']])('opens report-id link %s with its shipped controls',async(id,title,tab)=>{
 const client=api();render(<CompareApp api={client} runId="r1" state={state(id)} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:title});
 expect(screen.getByRole('tab',{name:title}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe(`compare-tab-${tab}`);
 expect(client.compareReport).toHaveBeenCalledWith('r1',id,expect.any(Object),expect.any(AbortSignal));
});

it('falls back to Overview for an unknown URL tab once discovery resolves',async()=>{
 let finish!:(value:typeof discovered)=>void;
 const client={...api(),compareReports:vi.fn(()=>new Promise<typeof discovered>(resolve=>{finish=resolve;}))};
 render(<CompareApp api={client} runId="r1" state={state('missing-report')} navigate={vi.fn()}/>);
 expect(screen.getByRole('status').textContent).toContain('Loading Compare');
 await act(async()=>finish(discovered));
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe('compare-tab-overview');
 expect(client.compareReport).toHaveBeenCalledTimes(1);
});

it.each(['deep','more','analysis','report:deep-dive'])('does not recognise old tab id %s',async tab=>{
 const client=api();render(<CompareApp api={client} runId="r1" state={state(tab)} navigate={vi.fn()}/>);
 await screen.findByRole('tab',{name:'Overview'});
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledTimes(1);
});
it('uses the API tab order without a built-in report order',async()=>{
 const client={...api(),compareReports:vi.fn().mockResolvedValue({...discovered,tabs:[...discovered.tabs].reverse()})};
 render(<CompareApp api={client} runId="r1" state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('tab',{name:'Overview'});
 expect(screen.getAllByRole('tab').map(tab=>tab.textContent)).toEqual(['More analysis','Deep dive','Overview','Line view']);
});
it('keeps a single URL selection across every report tab, including a filtered overview',async()=>{
 const client=api(),selected=[overview().meta.combos[1].combo_key],navigate=vi.fn();
 client.compareReport.mockImplementation(async(_run,id,options?:{combos?:string[]})=>id==='overview'&&options?.combos?.length?{...overview(),title:'Selected overview'}:reportFixture(id==='more-analysis'?'analysis':id as 'overview'));
 const view=render(<CompareApp api={client} runId="r1" state={{...state(),combos:selected}} navigate={navigate}/>);
 await act(async()=>{});
 expect(screen.getByRole('heading',{name:'Selected overview'})).toBeTruthy();
 expect(calls(client,'overview')).toHaveLength(2);
 expect(client.compareReport).toHaveBeenLastCalledWith('r1','overview',{combos:selected},expect.any(AbortSignal));
 for(const [tab,title] of [['deep-dive','Deep dive'],['more-analysis','More analysis'],['overview','Overview']]){
  fireEvent.click(screen.getByRole('tab',{name:title}));
  expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab,combos:selected}));
  view.rerender(<CompareApp api={client} runId="r1" state={{...state(tab),combos:selected}} navigate={navigate}/>);await act(async()=>{});
 }
 expect(calls(client,'overview')).toHaveLength(2);
 expect(client.compareReport).toHaveBeenCalledWith('r1','deep-dive',{combos:selected},expect.any(AbortSignal));
 expect(client.compareReport).toHaveBeenCalledWith('r1','more-analysis',{combos:selected},expect.any(AbortSignal));
});
it('defaults to all combos up to four ranked by Count error and puts that selection in tab navigation',async()=>{
 const report=overview(),base=report.meta.combos[0],row=report.sections[0].rows.find(row=>row.metric==='count_error')!;
 report.meta.combos=Array.from({length:6},(_,i)=>({...base,combo_key:`c${i}`}));
 report.sections[0].rows=report.meta.combos.map((combo,i)=>({...row,combo:combo.combo_key,value:[9,1,2,3,0,4][i]}));
 const client={...api(),compareReport:vi.fn().mockResolvedValue(report)},navigate=vi.fn();
 const view=render(<CompareApp api={client} runId="r1" state={state()} navigate={navigate}/>);await act(async()=>{});
 const selected=['c4','c1','c2','c3'];
 expect(client.compareReport).toHaveBeenLastCalledWith('r1','overview',{combos:selected},expect.any(AbortSignal));
 expect(client.compareReport).toHaveBeenCalledTimes(2);
 fireEvent.click(screen.getByRole('tab',{name:'Deep dive'}));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'deep-dive',combos:selected}));
 view.rerender(<CompareApp api={client} runId="r1" state={state('more-analysis')} navigate={navigate}/>);await act(async()=>{});
 expect(client.compareReport).toHaveBeenLastCalledWith('r1','more-analysis',{combos:selected},expect.any(AbortSignal));
});
