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
afterEach(cleanup);
const css=readFileSync(`${import.meta.dirname}/compare.css`,'utf8');
const overview = () => reportFixture('overview');
const runs = overview().meta.run_ids.sort();
const state = (tab = 'overview', selected = runs) => ({ ...parseCompareUrl(`?view=compare&runs=r1&tab=${tab}`), runs: selected });
const withMeta = (patch: (meta: ReportMeta) => void): Report => { const report = overview(); patch(report.meta); return report; };
const discovered = {evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'deep-dive',title:'Deep dive'},{id:'more-analysis',title:'More analysis'}],codes:[]};
const api = () => ({...createEvalApi('',vi.fn()), compareReports:vi.fn().mockResolvedValue(discovered), run:vi.fn().mockRejectedValue(new Error('detail unavailable')), compareReport:vi.fn(async(_r:string[],id:string)=>reportFixture(id==='more-analysis'?'analysis':id as 'overview')), compareLineTable:vi.fn().mockResolvedValue({rows:[],missing:'human'})});
const calls = (client:ReturnType<typeof api>, id:string) => client.compareReport.mock.calls.filter(c=>c[1]===id);
it('renders overview header, cohorts and stable letters beyond Z',async()=>{
 const partial=withMeta(meta=>{meta.header.progress={done_units:11,total_units:15};Object.assign(meta.coverage,{eval_status:'partial',runs_done:3,runs_total:8});meta.excluded=[{session_id:'s1',combo_key:null,reason:'cancelled'}];});
 const client={...api(),compareReport:vi.fn().mockResolvedValue(partial)};
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect(screen.getByRole('status').textContent).toContain('Loading');
 await screen.findByRole('heading',{name:'Compare runs'});
 expect(screen.getByText('2 runs compared')).toBeTruthy();
 expect(screen.getByText('All 10 counts')).toBeTruthy();
 expect(screen.getByText('4 globals')).toBeTruthy();
 expect(screen.getByText(/Partial — 11 of 15 runs done/)).toBeTruthy();
 expect(screen.getByText('3 of 8 runs done')).toBeTruthy();
 expect(screen.getByText('s1: cancelled')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Back to history'}).getAttribute('href')).toBe('?view=history');
 expect(screen.getByText('20 of 20 complete')).toBeTruthy();
 expect([0,25,26,27,51,52].map(comboLetter)).toEqual(['A','Z','AA','AB','AZ','BA']);
});
it('draws the overview through its report and fetches only that report on load',async()=>{
 const client=api();render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('table',{name:'Ranked combos'});
 expect(client.compareReport).toHaveBeenCalledTimes(1);expect(client.compareReport).toHaveBeenCalledWith(runs,'overview',expect.any(AbortSignal));
});
it('navigates tabs by arrow key, caches completed tabs, and keeps tab errors local with Retry',async()=>{
 const client=api();client.compareReport.mockImplementation(async(_r:string[],id:string)=>{if(id==='deep-dive'&&calls(client,'deep-dive').length===1)throw new Error('deep failed');return reportFixture(id==='more-analysis'?'analysis':id as 'overview');});
 const navigate=vi.fn(); const view=render(<CompareApp api={client} state={state()} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 fireEvent.keyDown(screen.getByRole('tab',{name:'Overview'}),{key:'ArrowRight'});
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'deep-dive',runs}));
 view.rerender(<CompareApp api={client} state={state('deep-dive')} navigate={navigate}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('deep failed');
 fireEvent.click(screen.getByRole('button',{name:'Retry'})); await act(async()=>{});
 expect(screen.queryByRole('alert')).toBeNull(); expect(calls(client,'deep-dive')).toHaveLength(2);
 view.rerender(<CompareApp api={client} state={state('more-analysis')} navigate={navigate}/>);await act(async()=>{});
 view.rerender(<CompareApp api={client} state={state('deep-dive')} navigate={navigate}/>);await act(async()=>{});
 expect(calls(client,'deep-dive')).toHaveLength(2);expect(calls(client,'overview')).toHaveLength(1);expect(client.run).not.toHaveBeenCalled();
});
it.each([[404,'not_found','Run not found'],[409,'no_completed_runs','No completed runs to compare yet'],[409,'not_finished','No completed runs to compare yet']])('shows HTTP %s %s despite detail failure',async(status,code,text)=>{
 const client={...api(),compareReport:vi.fn().mockRejectedValue(new ApiError('server',Number(status),String(code)))};
 render(<CompareApp api={client} state={state('overview',['r1'])} navigate={vi.fn()}/>);
 expect(await screen.findByText(text)).toBeTruthy(); expect(screen.getByRole('link',{name:status===404?'History':'Back to run'})).toBeTruthy();
});

it('handles a tab-local transcript conflict and aborts in-flight requests on unmount',async()=>{
 const client={...api(),compareLines:vi.fn().mockRejectedValue(new ApiError('conflict',409,'transcript_changed'))};
 const view=render(<CompareApp api={client} state={{...state('lines'),session:linesFixture.session_id}} navigate={vi.fn()}/>);
 expect(await screen.findByText('The saved transcript changed since this run; lines cannot be shown.')).toBeTruthy();
 view.unmount();expect((client.compareLines.mock.calls[0] as unknown as [string[],string,AbortSignal])[2].aborted).toBe(true);
 expect((client.compareReport.mock.calls[0] as unknown as [string[],string,AbortSignal])[2].aborted).toBe(true);
});
it('retries an overview failure and uses the report model when saved details omit labels',async()=>{
 const client={...api(),run:vi.fn().mockResolvedValue({input:{dataset_id:'saved',session_ids:['s1']}})};
 client.compareReport.mockRejectedValueOnce(new Error('temporary'));
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('temporary');
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 const combo = overview().meta.combos[0];
 expect(await screen.findByRole('button',{name:new RegExp(combo.label)})).toBeTruthy();
 expect(client.run).not.toHaveBeenCalled();
});
it('uses saved progress for the cancelled partial badge while retaining AI coverage',async()=>{
 const cancelled_at='2026-11-25T01:00:00Z';
 const partial=withMeta(meta=>{meta.header.progress={done_units:11,total_units:15};Object.assign(meta.coverage,{eval_status:'partial',cancelled_at,runs_done:7,runs_total:10});});
 const client={...api(),compareReport:vi.fn().mockResolvedValue(partial)};
 const view=render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 const badge=view.container.querySelector('[data-partial-badge]')!;
 expect(badge.textContent).toContain(`Partial — cancelled at ${new Date(cancelled_at).toLocaleString()}, 11 of 15 runs done`);
 expect(screen.getByText('7 of 10 runs done')).toBeTruthy();
});
it('rejects malformed report payloads with local Retry and keeps other tabs usable',async()=>{
 const lines=structuredClone(linesFixture);let lineAttempts=0;
 const fetcher=vi.fn(async(input:RequestInfo|URL)=>{
  const path=new URL(String(input),'https://eval').pathname;
  if(path.endsWith('/reports'))return new Response(JSON.stringify(discovered));
  if(path.endsWith('/reports/overview'))return new Response(JSON.stringify(reportFixture('overview')));
  if(path.endsWith('/reports/more-analysis'))return new Response(JSON.stringify(reportFixture('analysis')));
  if(path.endsWith('/line-table'))return new Response(JSON.stringify({rows:[],missing:'human'}));
  if(path.endsWith('/lines'))return new Response(JSON.stringify(++lineAttempts===1?{...lines,globals:{}}:lines));
  if(path.endsWith('/reasoning'))return new Response(JSON.stringify({...lines,groups:[],next_cursor:null}));
  return new Response(JSON.stringify({detail:{code:'not_found'}}),{status:404});
 });
 const client=createEvalApi('https://eval',fetcher),navigate=vi.fn(),lineState={...state('lines'),session:linesFixture.session_id};
 const view=render(<CompareApp api={client} state={lineState} navigate={navigate}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('invalid compare response');expect(screen.getByRole('button',{name:'Retry'})).toBeTruthy();
 view.rerender(<CompareApp api={client} state={state('more-analysis')} navigate={navigate}/>);await screen.findByRole('heading',{name:'More analysis'});expect(screen.queryByRole('alert')).toBeNull();
 view.rerender(<CompareApp api={client} state={lineState} navigate={navigate}/>);fireEvent.click(screen.getByRole('button',{name:'Retry'}));await screen.findByRole('button',{name:'Inspect turn t5'});expect(screen.queryByRole('alert')).toBeNull();
 expect(fetcher.mock.calls.filter(([input])=>String(input).includes('/reports/overview'))).toHaveLength(1);
});
it('rejects a report whose rows are malformed',async()=>{
 const bad=reportFixture('overview');(bad.sections[0].rows[0] as unknown as {n:string}).n='two';
 const fetcher=vi.fn(async()=>new Response(JSON.stringify(bad)));
 render(<CompareApp api={createEvalApi('https://eval',fetcher)} state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('invalid compare response');
});
it('renders the combo picker once above the tabs on every tab and uses a wrapping tablist',async()=>{
 const client=api();
 const view=render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 expect(screen.getAllByRole('group',{name:'Runs to compare'})).toHaveLength(1);
 expect(screen.queryByRole('region',{name:'Combo legend'})).toBeNull();
 const picker=screen.getByRole('group',{name:'Runs to compare'}),tablist=screen.getByRole('tablist',{name:'Compare screens'});
 expect(picker.compareDocumentPosition(tablist)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 expect(within(tablist).getAllByRole('tab').map(tab=>tab.textContent)).toEqual(['Overview','Deep dive','More analysis','Line view','Global view']);
 view.rerender(<CompareApp api={client} state={state('deep-dive')} navigate={vi.fn()}/>);await act(async()=>{});
 expect(screen.getAllByRole('group',{name:'Runs to compare'})).toHaveLength(1);
 expect(screen.getByRole('tab',{name:'Deep dive'}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('false');
 expect(screen.getByRole('tab',{name:'Deep dive'}).getAttribute('aria-controls')).toBe('compare-panel');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe('compare-tab-deep-dive');
});
it('shows the picker chips on every tab',async()=>{
 const client={...api(),compareLines:vi.fn().mockResolvedValue(structuredClone(linesFixture)),compareGlobals:vi.fn().mockResolvedValue({sessions:[]})};
 const view=render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:'Compare runs'});
 for(const tab of ['overview','deep-dive','more-analysis','lines','global']){
  view.rerender(<CompareApp api={client} state={{...state(tab),session:linesFixture.session_id}} navigate={vi.fn()}/>);await act(async()=>{});
  const group=screen.getByRole('group',{name:'Runs to compare'});
  expect(within(group).getAllByRole('button')).toHaveLength(overview().meta.combos.length+1);
 }
});




it('tabs never scroll horizontally: wrap with no overflow-x',()=>{
 const rule=css.match(/\[role="tablist"\]\s*\{([^}]*)\}/)![1];
 expect(rule).toMatch(/flex-wrap:\s*wrap/);
 expect(rule).not.toMatch(/overflow/);
});

it.each(['click','deep link'])('renders a discovered custom report via %s with the selected runs and drill-down links',async(mode)=>{
 const custom={...overview(),title:'Custom insights'};
 const client={...api(),compareReports:vi.fn().mockResolvedValue({...discovered,tabs:[...discovered.tabs,{id:'custom-insights',title:custom.title}]})};
 client.compareReport.mockImplementation(async(_run,id)=>id==='custom-insights'?custom:reportFixture(id==='more-analysis'?'analysis':id as 'overview'));
 const customState=state('custom-insights');
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={mode==='click'?state():customState} navigate={navigate}/>);
 const tab=await screen.findByRole('tab',{name:'Custom insights'});
 if(mode==='click'){
  fireEvent.click(tab);expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'custom-insights'}));
  view.rerender(<CompareApp api={client} state={customState} navigate={navigate}/>);
 }
 await screen.findByRole('heading',{name:'Custom insights'});
 expect(tab.getAttribute('aria-selected')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledWith(runs,'custom-insights',expect.any(AbortSignal));
 expect(screen.getByRole('table',{name:'Ranked combos'})).toBeTruthy();
 expect(screen.getAllByRole('link').some(link=>link.getAttribute('href')?.includes('tab=deep-dive'))).toBe(true);
 fireEvent.keyDown(tab,{key:'End'});expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({tab:'global'}));
});
it('retries report discovery errors with the comparison error handling',async()=>{
 const client=api();client.compareReports.mockRejectedValueOnce(new Error('Discovery failed'));
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 expect((await screen.findByRole('alert')).textContent).toContain('Discovery failed');
 fireEvent.click(screen.getByRole('button',{name:'Retry'}));
 await screen.findByRole('tab',{name:'Deep dive'});expect(client.compareReports).toHaveBeenCalledTimes(2);
});

it.each([['deep-dive','Deep dive','deep-dive'],['more-analysis','More analysis','more-analysis']])('opens report-id link %s with its shipped controls',async(id,title,tab)=>{
 const client=api();render(<CompareApp api={client} state={state(id)} navigate={vi.fn()}/>);
 await screen.findByRole('heading',{name:title});
 expect(screen.getByRole('tab',{name:title}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe(`compare-tab-${tab}`);
 expect(client.compareReport).toHaveBeenCalledWith(runs,id,expect.any(AbortSignal));
});

it('falls back to Overview for an unknown URL tab once discovery resolves',async()=>{
 let finish!:(value:typeof discovered)=>void;
 const client={...api(),compareReports:vi.fn(()=>new Promise<typeof discovered>(resolve=>{finish=resolve;}))};
 render(<CompareApp api={client} state={state('missing-report')} navigate={vi.fn()}/>);
 expect(screen.getByRole('status').textContent).toContain('Loading Compare');
 await act(async()=>finish(discovered));
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true');
 expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe('compare-tab-overview');
 expect(client.compareReport).toHaveBeenCalledTimes(1);
});

it.each(['deep','more','analysis','report:deep-dive'])('does not recognise old tab id %s',async tab=>{
 const client=api();render(<CompareApp api={client} state={state(tab)} navigate={vi.fn()}/>);
 await screen.findByRole('tab',{name:'Overview'});
 expect(screen.getByRole('tab',{name:'Overview'}).getAttribute('aria-selected')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledTimes(1);
});
it('uses the API tab order without a built-in report order',async()=>{
 const client={...api(),compareReports:vi.fn().mockResolvedValue({...discovered,tabs:[...discovered.tabs].reverse()})};
 render(<CompareApp api={client} state={state()} navigate={vi.fn()}/>);
 await screen.findByRole('tab',{name:'Overview'});
 expect(screen.getAllByRole('tab').map(tab=>tab.textContent)).toEqual(['More analysis','Deep dive','Overview','Line view','Global view']);
});
it('refetches a narrowed cohort, keeps deselected chips and reuses the restored cohort',async()=>{
 const [first,second]=runs;
 const report=overview();
 report.meta.combos=report.meta.combos.map(combo=>({...combo,label:combo.combo_key===first?'same model (engine-v1)':'same model (engine-v2)'}));
 report.meta.pairing=report.meta.header.pairing={paired:1,of:2};
 const narrowed=structuredClone(report);
 narrowed.meta.run_ids=[second];
 narrowed.meta.combos=narrowed.meta.combos.filter(combo=>combo.combo_key===second).map(combo=>({...combo,label:'same model'}));
 narrowed.meta.pairing=narrowed.meta.header.pairing={paired:2,of:2};
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>ids.length===1?narrowed:report)};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={state()} navigate={navigate}/>);
 const group=await screen.findByRole('group',{name:'Runs to compare'});
 const firstChip=()=>within(screen.getByRole('group',{name:'Runs to compare'})).getByRole('button',{name:/same model \(engine-v1\)/});
 const secondChip=()=>within(screen.getByRole('group',{name:'Runs to compare'})).getByRole('button',{name:/same model \(engine-v2\)/});
 expect(within(group).getAllByRole('button').map(chip=>chip.getAttribute('aria-pressed'))).toEqual(['true','true','true']);
 expect(screen.getByText('paired on 1 of 2 sessions')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Back to history'})).toBeTruthy();
 expect(client.run).not.toHaveBeenCalled();
 fireEvent.click(firstChip());
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second]}));
 view.rerender(<CompareApp api={client} state={state('overview',[second])} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Compare - Synthetic lines'});
 expect(client.compareReport).toHaveBeenLastCalledWith([second],'overview',expect.any(AbortSignal));
 expect(screen.queryByText(/paired on/)).toBeNull();
 expect(firstChip().getAttribute('aria-pressed')).toBe('false');
 expect(within(group).getByRole('button',{name:/same model$/})).toHaveProperty('disabled',true);
 expect(client.run).toHaveBeenCalledWith(second,expect.any(AbortSignal));
 fireEvent.click(firstChip());
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second,first]}));
 view.rerender(<CompareApp api={client} state={state('overview',[second,first])} navigate={navigate}/>);
 expect(await screen.findByText('paired on 1 of 2 sessions')).toBeTruthy();
 expect(secondChip().getAttribute('aria-pressed')).toBe('true');
 expect(client.compareReport).toHaveBeenCalledTimes(2);
});

it('renumbers selected duplicate runs in chips and reports while keeping their markers',async()=>{
 const [first,second]=runs;
 const third='eval-lines-2';
 const label=(number:number)=>`same model (engine-v1) · Run ${number}`;
 const reportFor=(ids:string[])=>{
  const report=overview();
  const [combo]=report.meta.combos;
  report.meta.run_ids=ids;
  report.meta.combos=ids.map((id,index)=>({...combo,combo_key:id,label:label(index+1)}));
  const leaderboard=report.sections.find(section=>section.id==='leaderboard')!;
  const rankedRows=leaderboard.rows.filter(row=>row.combo===second);
  leaderboard.rows=ids.flatMap(id=>rankedRows.map(row=>({...row,combo:id})));
  const verdict=report.sections.find(section=>section.id==='verdict')!;
  const winner=label(ids.indexOf(second)+1);
  verdict.rows[0].extra.text=`Lowest Count error: ${winner}.`;
  report.sections=[leaderboard,verdict];
  return report;
 };
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>reportFor(ids))};
 const navigate=vi.fn();
 const original=[first,second,third];
 const view=render(<CompareApp api={client} state={state('overview',original)} navigate={navigate}/>);
 const group=await screen.findByRole('group',{name:'Runs to compare'});
 const chip=(letter:string)=>within(group).getByRole('img',{name:`Combo ${letter}`}).closest('button')!;
 expect(within(chip('A')).getByText(label(1))).toBeTruthy();
 expect(within(chip('B')).getByText(label(2))).toBeTruthy();
 expect(within(chip('C')).getByText(label(3))).toBeTruthy();

 fireEvent.click(chip('A'));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second,third]}));
 view.rerender(<CompareApp api={client} state={navigate.mock.lastCall![0]} navigate={navigate}/>);
 expect(await screen.findByText(`Lowest Count error: ${label(1)}.`)).toBeTruthy();
 expect(screen.getByTitle(`count_error: ${label(1)}`)).toBeTruthy();
 expect(within(chip('B')).getByText(label(1))).toBeTruthy();
 expect(within(chip('C')).getByText(label(2))).toBeTruthy();
 const table=within(screen.getByRole('table',{name:'Ranked combos'}));
 expect(within(table.getByText(label(1)).closest('td')!).getByRole('img',{name:'Combo B'})).toBeTruthy();
 expect(within(table.getByText(label(2)).closest('td')!).getByRole('img',{name:'Combo C'})).toBeTruthy();
 expect(chip('A').getAttribute('aria-pressed')).toBe('false');
 expect(within(chip('A')).getByText('same model (engine-v1)')).toBeTruthy();
 expect(within(group).getAllByText(label(1))).toHaveLength(1);

 fireEvent.click(chip('A'));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[second,third,first]}));
 view.rerender(<CompareApp api={client} state={navigate.mock.lastCall![0]} navigate={navigate}/>);
 expect(await screen.findByText(`Lowest Count error: ${label(2)}.`)).toBeTruthy();
 expect(chip('A').getAttribute('aria-pressed')).toBe('true');
 expect(within(chip('A')).getByText(label(1))).toBeTruthy();
 expect(within(chip('B')).getByText(label(2))).toBeTruthy();
 expect(within(chip('C')).getByText(label(3))).toBeTruthy();
 expect(client.compareReport).toHaveBeenCalledTimes(2);
});

it('replaces a stale line session and turn when the selected runs change the session IDs',async()=>{
 const prior=overview(), next=overview();
 prior.meta.header.line_sessions=[{session_id:'previous-id',matched_lines:2}];
 next.meta.header.line_sessions=[{session_id:'current-id',matched_lines:2}];
 const lines=structuredClone(linesFixture);
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>ids.length===1?next:prior),compareLines:vi.fn().mockResolvedValue(lines),compareTurn:vi.fn()};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={{...state('lines'),session:'previous-id'}} navigate={navigate}/>);
 await screen.findByLabelText('Session');
 view.rerender(<CompareApp api={client} state={{...state('lines',[runs[1]]),session:'previous-id',turn:'t5'}} navigate={navigate}/>);
 await screen.findByRole('heading',{name:'Line view'});
 expect(client.compareLines).toHaveBeenLastCalledWith([runs[1]],'current-id',expect.any(AbortSignal));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[runs[1]],session:undefined,turn:undefined}),true);
 expect(client.compareTurn).not.toHaveBeenCalled();
});

it('keeps the displayed interview when removing a run changes the default interview',async()=>{
 const selected=linesFixture.session_id;
 const other='item:other-interview';
 const prior=overview(), next=overview();
 prior.meta.header.line_sessions=[{session_id:selected,matched_lines:5},{session_id:other,matched_lines:2}];
 next.meta.header.line_sessions=[{session_id:selected,matched_lines:5},{session_id:other,matched_lines:8}];
 const client={...api(),compareReport:vi.fn(async(ids:string[])=>ids.length===1?next:prior),compareLines:vi.fn().mockResolvedValue(linesFixture)};
 const navigate=vi.fn();
 const view=render(<CompareApp api={client} state={state('lines')} navigate={navigate}/>);
 await screen.findByLabelText('Session');
 const chips=within(screen.getByRole('group',{name:'Runs to compare'}));
 fireEvent.click(chips.getByRole('button',{name:new RegExp(prior.meta.combos.find(combo=>combo.combo_key===runs[0])!.label)}));
 expect(navigate).toHaveBeenLastCalledWith(expect.objectContaining({runs:[runs[1]],session:selected}));
 view.rerender(<CompareApp api={client} state={navigate.mock.lastCall![0]} navigate={navigate}/>);
 await screen.findByLabelText('Session');
 expect(client.compareLines).toHaveBeenLastCalledWith([runs[1]],selected,expect.any(AbortSignal));
});

it('loads the Global view independently of reports and Line view with the shared session and run selection', async () => {
 const selected = { ...state('global'), session: linesFixture.session_id, globals: 'empathy' };
 const client = {
  ...api(),
  compareGlobals: vi.fn().mockResolvedValue({ sessions: [] }),
  compareLines: vi.fn().mockResolvedValue(linesFixture),
 };
 const navigate = vi.fn();
 const view = render(<CompareApp api={client} state={selected} navigate={navigate} />);
 await screen.findByText('No sessions available');
 expect(screen.getByRole('tab', { name: 'Global view' }).getAttribute('aria-selected')).toBe('true');
 expect(screen.getAllByRole('group', { name: 'Runs to compare' })).toHaveLength(1);
 expect(client.compareGlobals).toHaveBeenCalledWith(runs, selected.session, 'empathy', expect.any(AbortSignal));
 expect(client.compareReport).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole('tab', { name: 'Line view' }));
 expect(navigate).toHaveBeenLastCalledWith({ ...selected, tab: 'lines' });
 view.rerender(<CompareApp api={client} state={{ ...selected, tab: 'lines' }} navigate={navigate} />);
 await screen.findByLabelText('Session');
 expect(client.compareLines).toHaveBeenCalledWith(runs, selected.session, expect.any(AbortSignal));
 view.rerender(<CompareApp api={client} state={{ ...selected, session: 'all', globals: undefined }} navigate={navigate} />);
 await screen.findByText('No sessions available');
 expect(client.compareGlobals).toHaveBeenLastCalledWith(runs, 'all', 'cct,sst,partnership,empathy', expect.any(AbortSignal));
});
