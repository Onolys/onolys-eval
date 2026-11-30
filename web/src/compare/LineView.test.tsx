// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEvalApi } from '../api';
import { LineView } from './LineView';
import { CompareApp } from './CompareApp';
import type { CompareLines, CompareTurn, ModelLane } from './compareApi';
import linesFixture from './fixtures/lines.json';
import jevFixture from './fixtures/miti-jev.json';
import partsFixture from './fixtures/miti-parts.json';
import { reportFixture, setCountError } from './testReports';
import turnFixture from './fixtures/turn.json';
afterEach(cleanup);
const cssFile='lineView.css'; // variable so Vite does not rewrite new URL() into an asset URL
const lineCss=readFileSync(new URL(cssFile,import.meta.url),'utf8');
const openRatings=()=>fireEvent.click(screen.getByRole('button',{name:'Show global ratings'}));
const openReasoning=async()=>fireEvent.click(await screen.findByRole('button',{name:'Show reasoning'}));
const testCodes=['affirm','confront','cr','emphasize_autonomy','gi','persuade','persuade_permission','question','seek_collab','sr','none','multi'].map(id=>({id,label:id,definition:''}));
function props() {
 const data=structuredClone(linesFixture) as CompareLines, report=reportFixture('overview');
 report.meta.header.line_sessions=[{session_id:linesFixture.session_id,matched_lines:5},{session_id:'uploaded-real-id',matched_lines:8}];
 const second={...structuredClone(data),session_id:'uploaded-real-id'} as CompareLines;
 const popup=structuredClone(turnFixture) as CompareTurn;
 popup.turn_id='t5';popup.text='Saved text.\n  Spaces preserved.';popup.human={codes:['sr'],note:'Human note.'};
 popup.combos[data.combos[0].combo_key]={missing:null,codes:[['sr'],['cr'],['sr']],rationales:[{session_id:data.session_id,combo_key:data.combos[0].combo_key,repeat:1,rationale:'',withheld:true}],agree:{k:2,r:3}};
 const api={...createEvalApi('',vi.fn()),compareReports:vi.fn().mockResolvedValue({evaluation:'miti',tabs:[{id:'overview',title:'Overview'},{id:'deep-dive',title:'Deep dive'},{id:'more-analysis',title:'More analysis'}],codes:[]}),compareLineTable:vi.fn().mockResolvedValue({rows:[],missing:'human'}),run:vi.fn().mockRejectedValue(new Error('unused')),compareReport:vi.fn(async()=>report),compareLines:vi.fn().mockResolvedValue(data),compareAllLines:vi.fn().mockResolvedValue({sessions:[data,second]}),compareTurn:vi.fn().mockResolvedValue(popup),compareReasoning:vi.fn().mockResolvedValue({...linesFixture,groups:[{code:'empathy',snippets:[{session_id:data.session_id,combo_key:data.combos[0].combo_key,repeat:1,rationale:'Exact global reason.\nMore.',withheld:false,evidence:[{turn_id:'t3',quote:'Synthetic clinician turn 3.'}]}]}],next_cursor:null})};
 return {data,second,report,get meta(){return report.meta;},api,state:{view:'compare' as const,runs:data.run_ids,tab:'lines' as const,session:data.session_id},navigate:vi.fn(),legend:data.combos.map((combo,index)=>({combo,letter:String.fromCharCode(65+index),label:combo.combo_key})),codes:testCodes};
}
it('shows inline reasons in repeat order and toggles them locally without changing the popup', async () => {
 const p=props(), [key,quoteKey]=p.state.runs;
 const lane=p.data.lanes[key] as ModelLane, quoteLane=p.data.lanes[quoteKey] as ModelLane;
 lane.supports_reasons=true;
 lane.repeats=3;
 lane.repeat_indices=[0,1,2];
 lane.reasons={t5:[
  [{code:'sr',rationale:'Reflects the client.',quote:null,withheld:false}],
  [{code:'cr',rationale:'',quote:'Saved evidence',withheld:true}],
  [{code:'sr',rationale:'Restates the goal.',quote:null,withheld:false}],
 ]};
 quoteLane.supports_reasons=false;
 quoteLane.repeats=1;
 quoteLane.repeat_indices=[0];
 quoteLane.reasons={t5:[[{code:'sr',quote:'Verified text'}]]};
 const view=render(<LineView {...p}/>);
 const toggle=screen.getByRole('switch',{name:'Show reasons'}) as HTMLInputElement;
 expect(toggle.checked).toBe(true);
 expect(screen.getByText('r1 sr: Reflects the client.')).toBeTruthy();
 expect(screen.getByText('r2 cr: reason withheld')).toBeTruthy();
 expect(screen.getByText('r3 sr: Restates the goal.')).toBeTruthy();
 expect(screen.getByText('sr: "Verified text"')).toBeTruthy();
 fireEvent.click(toggle);
 expect(screen.queryByText(/Reflects the client|reason withheld|Restates the goal|Verified text/)).toBeNull();
 expect(p.navigate).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'Inspect turn t5'}));
 expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({turn:'t5'}));
 view.rerender(<LineView {...p} state={{...p.state,turn:'t5'}}/>);
 await within(await screen.findByRole('dialog')).findByText('withheld');
});

it('labels reasons by the saved repeat when the first planned repeat failed', () => {
 const p=props(), [key]=p.state.runs;
 const lane=p.data.lanes[key] as ModelLane;
 lane.repeat_indices=[1,2];
 lane.reasons={t5:[
  [{code:'sr',rationale:'Evidence from repeat two.',quote:null,withheld:false}],
  [{code:'cr',rationale:'Evidence from repeat three.',quote:null,withheld:false}],
 ]};
 render(<LineView {...p}/>);
 expect(screen.getByText('r2 sr: Evidence from repeat two.')).toBeTruthy();
 expect(screen.getByText('r3 cr: Evidence from repeat three.')).toBeTruthy();
});

it.each(['miti-parts','miti-jev'])('keeps only verified quotes and omits the switch for %s', evaluation => {
 const p=props(), [key,normalKey]=p.state.runs;
 p.data.combos[0].engine=evaluation;
 const lane=p.data.lanes[key] as ModelLane, normalLane=p.data.lanes[normalKey] as ModelLane;
 lane.supports_reasons=false;
 lane.reasons={t5:[[{code:'sr',quote:'Verified text'},{code:'cr',quote:null},{code:'question',quote:''}]]};
 lane.repeats=1;
 lane.repeat_indices=[0];
 normalLane.supports_reasons=true;
 const view=render(<LineView {...p}/>);
 fireEvent.click(screen.getByRole('switch',{name:'Show reasons'}));
 view.rerender(<LineView {...p} state={{...p.state,runs:[key]}}/>);
 expect(screen.queryByRole('switch',{name:'Show reasons'})).toBeNull();
 const row=screen.getByRole('button',{name:'Inspect turn t5'}).closest('tr')!;
 const cell=within(row).getAllByRole('cell').at(-1)!;
 expect(within(cell).getByText('sr: "Verified text"')).toBeTruthy();
 expect(within(cell).queryByText(/cr:|question:|reason withheld/)).toBeNull();
});

it.each([['miti-parts', partsFixture], ['miti-jev', jevFixture]])(
 'shows saved %s codes and quotes without reasons in the lane or turn popup', async (_, fixture) => {
 const p = props();
 const data = fixture.lines as CompareLines;
 const popup = fixture.turn as CompareTurn;
 const state = { ...p.state, runs: data.run_ids, session: data.session_id };
 const legend = [{ combo: data.combos[0], letter: 'A', label: data.combos[0].label }];
 p.api.compareTurn.mockResolvedValue(popup);
 const view = render(<LineView {...p} data={data} state={state} legend={legend}/>);

 const trigger = screen.getByRole('button', { name: 'Inspect turn t1' });
 const lane = within(trigger.closest('tr')!).getAllByRole('cell').at(-1)!;
 expect(within(lane).getByText('affirm, question')).toBeTruthy();
 expect(within(lane).getByText('question: "What has helped?"')).toBeTruthy();
 expect(within(lane).getByText('affirm: "You have worked hard."')).toBeTruthy();
 expect(within(lane).queryByText(/withheld/)).toBeNull();
 expect(screen.queryByRole('switch', { name: 'Show reasons' })).toBeNull();
 if ('global_reasoning' in fixture) {
  p.api.compareReasoning.mockResolvedValue(fixture.global_reasoning);
  openRatings();
  await waitFor(() => expect(screen.queryByText('Loading global reasons…')).toBeNull());
  expect(screen.getByRole('table', { name: 'Session global ratings' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Show reasoning' })).toBeNull();
 }

 fireEvent.click(trigger);
 expect(p.navigate).toHaveBeenCalledWith({ ...state, turn: 't1' });
 view.rerender(<LineView {...p} data={data} state={{ ...state, turn: 't1' }} legend={legend}/>);
 const dialog = within(await screen.findByRole('dialog'));
 await dialog.findByText('What has helped?', { selector: 'blockquote' });
 expect(dialog.getAllByRole('blockquote').map(quote => quote.textContent)).toEqual([
  'What has helped?', 'You have worked hard.',
 ]);
 expect(dialog.queryAllByText(/withheld/)).toHaveLength(0);
});

it('keeps verified global quotes for a quote-only lane alongside saved reasons for another lane', async () => {
 const p = props(), [reasonKey, quoteKey] = p.state.runs;
 (p.data.lanes[quoteKey] as ModelLane).supports_reasons = false;
 const response = await p.api.compareReasoning();
 response.groups[0].snippets.push({
  session_id: p.data.session_id, combo_key: quoteKey, repeat: 1,
  rationale: '', withheld: false, evidence: [{ turn_id: 't3', quote: 'Verified quote only.' }],
 });
 render(<LineView {...p}/>);
 openRatings();
 await openReasoning();
 const quote = await screen.findByText('Verified quote only.');
 expect(within(quote.closest('article')!).queryByText('withheld')).toBeNull();
 expect(await screen.findByText(/Exact global reason/)).toBeTruthy();
 expect(p.api.compareReasoning).toHaveBeenLastCalledWith(
  [reasonKey, quoteKey], { session: p.data.session_id, kind: 'global' }, expect.any(AbortSignal),
 );
});

it('preserves transcript, absent Human vs labelled none, missing lanes and scoped globals',async()=>{
 const p=props();p.data.lanes.human!.t3=[];const view=render(<LineView {...p}/>);
 expect(view.container.querySelector('[data-turn="t2"] [data-human]')?.textContent).toBe('');expect(view.container.querySelector('[data-turn="t3"] [data-human]')?.textContent).toBe('none');
 expect(view.container.querySelector('[data-turn="t5"] [data-transcript]')?.textContent).toBe(p.data.turns[3].text);expect(screen.getAllByText('no line-level output').length).toBeGreaterThan(0);
 openRatings();await openReasoning();expect(await screen.findByText(/Exact global reason/)).toHaveProperty('textContent','Exact global reason.\nMore.');
 expect(p.api.compareReasoning).toHaveBeenCalledWith(p.state.runs,{session:linesFixture.session_id,kind:'global'},expect.any(AbortSignal));expect(p.api.compareTurn).not.toHaveBeenCalled();
 expect(screen.getByRole('option',{name:'uploaded-real-id · 8 matched lines'})).toBeTruthy();
});
it('opens URL popup, preserves rationale and repeats, Escape restores focus',async()=>{
 const p=props();const view=render(<LineView {...p}/>);const trigger=screen.getByRole('button',{name:'Inspect turn t5'});trigger.focus();fireEvent.click(trigger);expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({turn:'t5'}));
 view.rerender(<LineView {...p} state={{...p.state,turn:'t5'}}/>);const dialog=await screen.findByRole('dialog');await within(dialog).findByText('withheld');
 expect(within(dialog).getByText(/Saved text/)).toHaveProperty('textContent','Saved text.\n  Spaces preserved.');expect(within(dialog).getByText('2 of 3 repeats agree')).toBeTruthy();expect(within(dialog).getByText('Human note.')).toBeTruthy();
 fireEvent.keyDown(dialog,{key:'Escape'});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({turn:undefined}));view.rerender(<LineView {...p}/>);await waitFor(()=>expect(document.activeElement).toBe(trigger));
});
it('caps lanes at four combo columns with ComboTag headers and has no lane checkboxes or combo select',()=>{
 const p=props(),first=p.data.combos[0],lane=p.data.lanes[first.combo_key];p.data.combos=Array.from({length:4},(_,i)=>({...first,combo_key:`c${i}`}));p.legend=p.data.combos.map((combo,i)=>({combo,letter:String.fromCharCode(65+i),label:combo.combo_key}));for(const combo of p.data.combos)p.data.lanes[combo.combo_key]=structuredClone(lane);
 p.state.runs=p.data.combos.map(combo=>combo.combo_key);
 const view=render(<LineView {...p}/>);const heads=[...view.container.querySelectorAll('thead th')].slice(4);
 expect(heads.map(h=>h.getAttribute('aria-label')??h.querySelector('[role=img]')?.getAttribute('aria-label'))).toEqual(['Combo A','Combo B','Combo C','Combo D']);
 const row=view.container.querySelector('[data-turn="t3"]') as HTMLElement;expect(row.querySelectorAll('td[data-label^="Combo "]')).toHaveLength(4);expect(within(row).queryByRole('button',{name:/agree/})).toBeNull();
 expect(screen.queryByRole('group',{name:/Combo lanes/})).toBeNull();expect(screen.queryByLabelText('Combo')).toBeNull();
});
it('uses legend index for ComboTag in headers, popup and ratings when selection order differs from the legend',async()=>{
 const p=props(),[a,b]=p.data.combos.map(c=>c.combo_key);const popup=await p.api.compareTurn();popup.combos[b]={missing:null,codes:[['sr']],rationales:[],agree:{k:1,r:1}};
 const state={...p.state,runs:[b,a],turn:'t5'};const view=render(<LineView {...p} state={state}/>);
 const shapeOf=(el:Element)=>el.querySelector('svg')?.getAttribute('data-shape');const colourOf=(el:Element)=>(el as HTMLElement).style.color;
 const ref=(letter:string)=>{const t=view.container.querySelector('.line-view thead [aria-label="Combo '+letter+'"]') as Element;return {shape:shapeOf(t),color:colourOf(t)};};
 const {shape:shapeA,color:colorA}=ref('A'),{shape:shapeB,color:colorB}=ref('B');expect(shapeA).not.toBe(shapeB);expect(colorA).not.toBe(colorB);
 const heads=[...view.container.querySelectorAll('thead [role=img]')];expect(heads.map(h=>h.getAttribute('aria-label'))).toEqual(['Combo B','Combo A']);
 const dialog=await screen.findByRole('dialog');await within(dialog).findByText('1 of 1 repeats agree');
 const inDialogB=within(dialog).getByRole('img',{name:'Combo B'}),inDialogA=within(dialog).getByRole('img',{name:'Combo A'});
 expect(shapeOf(inDialogB)).toBe(shapeB);expect(colourOf(inDialogB)).toBe(colorB);expect(shapeOf(inDialogA)).toBe(shapeA);expect(colourOf(inDialogA)).toBe(colorA);
 fireEvent.click(screen.getByRole('button',{name:'Show global ratings',hidden:true}));const table=await screen.findByRole('table',{name:'Session global ratings',hidden:true});
 for(const [letter,shape,color] of [['A',shapeA,colorA],['B',shapeB,colorB]] as const){const tags=within(table).queryAllByRole('img',{name:'Combo '+letter,hidden:true});for(const tag of tags){expect(shapeOf(tag)).toBe(shape);expect(colourOf(tag)).toBe(color);}}
});
it('keeps human none/multi, prediction and disagreement filters in URL',()=>{
 const p=props();render(<LineView {...p}/>);fireEvent.change(screen.getByLabelText('Human code'),{target:{value:'multi'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({code:'multi',turn:undefined}));fireEvent.change(screen.getByLabelText('Prediction code'),{target:{value:'none'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({metric:'none'}));fireEvent.click(screen.getByLabelText('Only disagreements'));expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({only:'disagree'}));
});
it.each(['human','both'])('replaces unavailable %s labels',missing=>{const p=props();p.data.missing=missing;render(<LineView {...p}/>);expect(screen.getByText('no line-level output (human)')).toBeTruthy();expect(screen.queryByRole('button',{name:'Inspect turn t5'})).toBeNull();});
it('defaults to the most matched real uploaded session',async()=>{
 const p=props();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines'}} navigate={p.navigate}/>);await screen.findByRole('button',{name:'Inspect turn t5'});expect(p.api.compareLines).toHaveBeenCalledWith([...p.state.runs].sort(),'uploaded-real-id',expect.any(AbortSignal));
});
it('paginates global reasons once per page, preserves old pages and isolates a retry',async()=>{
 const p=props(),payload=await p.api.compareReasoning();p.api.compareReasoning.mockReset().mockRejectedValueOnce(new Error('Global reasons unavailable')).mockResolvedValueOnce({...payload,next_cursor:'page2'}).mockResolvedValueOnce({...payload,groups:[{code:'empathy',snippets:[{...payload.groups[0].snippets[0],rationale:'Second page'}]}]});
 render(<LineView {...p}/>);openRatings();expect(await screen.findByText('Global reasons unavailable')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Retry'}));await openReasoning();await screen.findByText(/Exact global reason/);fireEvent.click(screen.getByRole('button',{name:'Load more global reasons'}));await screen.findByText('Second page');expect(screen.getByText(/Exact global reason/)).toBeTruthy();expect(p.api.compareReasoning).toHaveBeenLastCalledWith(p.state.runs,expect.objectContaining({session:linesFixture.session_id,kind:'global',cursor:'page2'}),expect.any(AbortSignal));expect(p.api.compareTurn).not.toHaveBeenCalled();
});
it('filters none and multi against explicit Human labels and selected prediction repeats',()=>{
 const p=props();p.data.lanes.human!.t3=[];
 const view=render(<LineView {...p} state={{...p.state,code:'none'}}/>);expect(screen.getByRole('button',{name:'Inspect turn t3'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Inspect turn t2'})).toBeNull();
 view.rerender(<LineView {...p} state={{...p.state,code:'multi',metric:'multi',combo:p.data.combos[0].combo_key}}/>);expect(screen.getByRole('button',{name:'Inspect turn t7'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Inspect turn t3'})).toBeNull();
 view.rerender(<LineView {...p} state={{...p.state,code:'sr',metric:'cr',combo:p.data.combos[0].combo_key,only:'disagree'}}/>);expect(screen.getByRole('button',{name:'Inspect turn t5'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Inspect turn t7'})).toBeNull();
});
it('aborts global and popup requests when scope changes and shows the transcript conflict locally',async()=>{
 const p=props();const {ApiError}=await import('../api');p.api.compareTurn.mockRejectedValueOnce(new ApiError('changed',409,'transcript_changed'));
 const view=render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);fireEvent.click(screen.getByRole('button',{name:'Show global ratings',hidden:true}));expect(await screen.findByText('The saved transcript changed since this run; lines cannot be shown.')).toBeTruthy();expect(screen.getByRole('heading',{name:'Line view',hidden:true})).toBeTruthy();
 const turnSignal=p.api.compareTurn.mock.calls[0][3] as AbortSignal,reasonSignal=p.api.compareReasoning.mock.calls[0][2] as AbortSignal;view.unmount();expect(turnSignal.aborted).toBe(true);expect(reasonSignal.aborted).toBe(true);
});
it('shows no human reference with no global request',()=>{
 const p=props();p.data.has_human=false;render(<LineView {...p}/>);expect(screen.getByText('no human reference')).toBeTruthy();expect(p.api.compareReasoning).not.toHaveBeenCalled();
});
it('preserves nonempty popup rationale and verified quote verbatim',async()=>{
 const p=props(),popup=await p.api.compareTurn(),key=p.data.combos[0].combo_key;
 popup.combos[key].rationales=[{session_id:p.data.session_id,combo_key:key,repeat:2,rationale:'Exact reason.\n  whitespace.',withheld:false,quote:'Saved text.',quote_verified:true}];p.api.compareTurn.mockResolvedValue(popup);
 render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);expect(await screen.findByText(/Exact reason/)).toHaveProperty('textContent','Exact reason.\n  whitespace.');expect(screen.getByText('Saved text.',{selector:'blockquote'})).toBeTruthy();
});
it('keeps cancelled, failed and empty turn lanes out of agreement ',()=>{
 const p=props(),first=p.data.combos[0];p.data.combos=Array.from({length:3},(_,i)=>({...first,combo_key:`c${i}`}));p.legend=p.data.combos.map((combo,i)=>({combo,letter:String.fromCharCode(65+i),label:combo.combo_key}));p.data.lanes.human!.t3=[];
 for(const combo of p.data.combos)p.data.lanes[combo.combo_key]={missing:null,n:1,repeats:1,repeat_indices:[0],reasons:{},supports_reasons:true,turns:{t3:[[]]}};
 p.data.lanes.c0={missing:null,n:0,repeats:0,repeat_indices:[],reasons:{},supports_reasons:true,turns:{t3:[]}};p.data.lanes.c1={missing:null,n:0,repeats:0,repeat_indices:[],reasons:{},supports_reasons:true,turns:{}};p.data.lanes.c2={missing:null,n:1,repeats:1,repeat_indices:[0],reasons:{},supports_reasons:true,turns:{t3:[]}};
 p.state.runs=p.data.combos.map(combo=>combo.combo_key);
 p.data.excluded=[{session_id:p.data.session_id,combo_key:'c0',reason:'cancelled'},{session_id:p.data.session_id,combo_key:'c1',reason:'failed: provider error'}];
 const view=render(<LineView {...p}/>),row=view.container.querySelector('[data-turn="t3"]') as HTMLElement;
 expect(within(row).getByText('cancelled')).toBeTruthy();expect(within(row).getByText('failed: provider error')).toBeTruthy();expect(within(row).getByText('no line-level output for this turn')).toBeTruthy();
});
it('filters and marks disagreement for the selected combo instead of another combo',()=>{
 const p=props(),a=p.data.combos[0].combo_key,b=p.data.combos[1].combo_key;
 p.data.lanes[b]={missing:null,n:1,repeats:1,repeat_indices:[0],reasons:{},supports_reasons:true,turns:{t5:[['sr']]}};
 const view=render(<LineView {...p} state={{...p.state,combo:b,only:'disagree'}}/>);expect(screen.queryByRole('button',{name:'Inspect turn t5'})).toBeNull();
 view.rerender(<LineView {...p} state={{...p.state,combo:a,only:'disagree'}}/>);expect(screen.getByRole('button',{name:'Inspect turn t5'})).toBeTruthy();
 view.rerender(<LineView {...p} state={{...p.state,combo:b}}/>);const row=view.container.querySelector('[data-turn="t5"]') as HTMLElement;expect(within(row).queryByLabelText('Disagreement')).toBeNull();
});
it('shows the active combo filter as a removable chip that clears it',()=>{
 const p=props(),key=p.data.combos[0].combo_key;
 const view=render(<LineView {...p} state={{...p.state,combo:key,code:'sr',metric:'cr'}}/>);
 expect(view.container.querySelector('.line-combo-filter')?.textContent).toContain(`Combo ${p.legend[0].letter}`);
 fireEvent.click(screen.getByRole('button',{name:'Clear combo filter'}));
 expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({combo:undefined,code:'sr',metric:'cr'}));
 view.rerender(<LineView {...p}/>);expect(view.container.querySelector('.line-combo-filter')).toBeNull();
});
it('shows differing-lines chip count for the selected scope',()=>{
 const p=props();const view=render(<LineView {...p}/>);const n=p.data.turns.filter(t=>p.data.disagreement[t.id]).length;
 expect(view.container.querySelector('.line-differing')?.textContent).toBe(`${n} differing ${n===1?'line':'lines'}`);
 view.rerender(<LineView {...p} state={{...p.state,only:'disagree'}}/>);expect(view.container.querySelector('.line-differing')?.textContent).toBe(`${n} differing ${n===1?'line':'lines'}`);
});
it('filters by session, human code and prediction code through the URL',()=>{
 const p=props();render(<LineView {...p}/>);
 fireEvent.change(screen.getByLabelText('Session'),{target:{value:'uploaded-real-id'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({session:'uploaded-real-id',turn:undefined}));
 fireEvent.change(screen.getByLabelText('Human code'),{target:{value:'sr'}});expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({code:'sr'}));
});
it('marks disagreeing rows with a warning chip and text, others unmarked; muted note present',()=>{
 const p=props();const view=render(<LineView {...p}/>);
 const flagged=[...view.container.querySelectorAll('tr.line-disagree')];expect(flagged.length).toBeGreaterThan(0);
 for(const row of flagged){const mark=within(row as HTMLElement).getByLabelText('Disagreement');expect(mark.textContent).toMatch(/Disagrees/);expect(mark.querySelector('[data-tone="differs"]')).toBeTruthy();}
 const rows=[...view.container.querySelectorAll('tbody tr')];expect(rows.length-flagged.length).toBeGreaterThan(0);
 expect(view.container.querySelector('p.text-muted-foreground')?.textContent).toMatch(/^How to read:/);
});
it('renders speaker chips, a human lane and one lane chip per combo in a fixed, non-scrolling layout',()=>{
 const p=props();const view=render(<LineView {...p}/>);const row=view.container.querySelector('[data-turn="t5"]') as HTMLElement;
 expect(row.querySelector('td[data-label="Speaker"] [data-slot="badge"]')?.textContent).toBe('Speaker A');expect(row.querySelector('[data-human]')).toBeTruthy();
 expect(row.querySelectorAll('td[data-label^="Combo "] .line-chip')).toHaveLength(p.data.combos.length);expect([...view.container.querySelectorAll('thead th')].slice(4)).toHaveLength(p.data.combos.length);
 expect(view.container.querySelector('.line-lanes .table-scroll')).toBeNull();
 const css=lineCss;expect(css).toMatch(/table-layout:\s*fixed/);expect(css).not.toMatch(/overflow(-x)?\s*:\s*(auto|scroll)/);expect(css).toMatch(/@media \(max-width: 760px\)[\s\S]*display: block/);
});
it('wraps long unbroken transcript text in a wrapping cell',()=>{
 const p=props();p.data.turns[3].text='x'.repeat(500);const view=render(<LineView {...p}/>);
 const cell=view.container.querySelector('[data-turn="t5"] [data-transcript]') as HTMLElement;expect(cell.textContent).toBe('x'.repeat(500));expect(cell.className).toContain('line-verbatim');
 expect(lineCss).toMatch(/\.line-verbatim[^}]*overflow-wrap:\s*anywhere/);
});
it('composes filters, lanes, one verbatim note, ratings toggle and popup in spec order with ratings closed',()=>{
 const p=props();const view=render(<LineView {...p}/>);
 const root=view.container.querySelector('.line-view') as HTMLElement;
 const at=(sel:string)=>{const node=root.querySelector(sel);expect(node,sel).toBeTruthy();return node as Element;};
 const before=(a:Element,b:Element)=>expect(a.compareDocumentPosition(b)&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 const filters=at('.line-filters'),lanes=at('.line-lanes'),ratings=at('.line-ratings');
 before(filters,lanes);before(lanes,ratings);
 expect(screen.getByRole('button',{name:'Show global ratings'}).getAttribute('aria-expanded')).toBe('false');
 expect(screen.queryByRole('table',{name:'Session global ratings'})).toBeNull();expect(p.api.compareReasoning).not.toHaveBeenCalled();
 expect(screen.queryByRole('dialog')).toBeNull();expect(root.querySelectorAll('.line-lanes p.text-muted-foreground')).toHaveLength(1);
});
function fourCombos() {
 const p=props(),first=p.data.combos[0],keys=['c0','c1','c2','c3'];
 const combos=keys.map(key=>({...first,combo_key:key}));
 p.state.runs=keys;p.data.combos=combos;p.report.meta.combos=combos;
 setCountError(p.report,Object.fromEntries(keys.map(key=>[key,{}])));
 return p;
}
it('sends the shared four-combo default selection to the line endpoint',async()=>{
 const p=fourCombos();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines',session:linesFixture.session_id,only:'disagree'}} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith(['c0','c1','c2','c3'],linesFixture.session_id,expect.any(AbortSignal));
});
it('keeps the shared selection when navigating to a particular combo',async()=>{
 const p=fourCombos();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines',session:linesFixture.session_id,combo:'c3'}} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith(['c0','c1','c2','c3'],linesFixture.session_id,expect.any(AbortSignal));
});

it('renders popup codes as chips; combo codes disagreeing with the human code are warning chips with text',async()=>{
 const p=props();render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);
 const dialog=await screen.findByRole('dialog');await within(dialog).findByText('withheld');
 const chips=[...dialog.querySelectorAll('[data-slot="badge"]')];const sr=chips.filter(c=>c.textContent==='sr'),cr=chips.filter(c=>c.textContent==='cr');
 expect(sr.length).toBeGreaterThanOrEqual(3);expect(sr.every(c=>(c as HTMLElement).dataset.tone!=='differs')).toBe(true);
 expect(cr).toHaveLength(1);expect((cr[0] as HTMLElement).dataset.tone==='differs').toBe(true);expect(cr[0].textContent).toBe('cr');
 expect(dialog.querySelectorAll('.line-dialog-heading').length).toBeGreaterThanOrEqual(2);expect(dialog.querySelector('h3:not(.line-dialog-heading)')).toBeNull();
});
it('uses all four combos by default when their count fits the shared limit',async()=>{
 const p=fourCombos();const err=(value:number|null)=>({value,na:value===null?{reason:'failed'}:null});
 setCountError(p.report,{c0:err(9),c1:err(2),c2:err(5),c3:err(null)});
 render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines',session:linesFixture.session_id}} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith(['c0','c1','c2','c3'],linesFixture.session_id,expect.any(AbortSignal));
});
it('keeps an explicit combo selection over the shared default',async()=>{
 const p=fourCombos();const err=(value:number)=>({value,na:null});
 setCountError(p.report,{c0:err(9),c1:err(2),c2:err(5),c3:err(1)});
 render(<CompareApp api={p.api} state={{view:'compare',runs:['c0','c1'],tab:'lines',session:linesFixture.session_id}} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith(['c0','c1'],linesFixture.session_id,expect.any(AbortSignal));
});

it('speaker chips differ from combo tag letters and use a compact label',()=>{
 const p=props();const view=render(<LineView {...p}/>);
 const speakers=[...view.container.querySelectorAll('td[data-label="Speaker"] [data-slot="badge"]')].map(c=>c.textContent??'');
 const letters=new Set(p.legend.map(l=>l.letter));expect(speakers.length).toBeGreaterThan(0);
 for(const text of speakers){expect(letters.has(text)).toBe(false);expect(text).toMatch(/^Speaker /);}
 expect(lineCss.replace(/@media[^{]*/g,"")).not.toMatch(/(^|[^-])width:\s*\d+px/);
});
it('does not warn when combo codes equal the human codes in a different order',async()=>{
 const p=props(),popup=await p.api.compareTurn(),key=p.data.combos[0].combo_key;
 popup.human={codes:['sr','cr'],note:null};popup.combos[key]={missing:null,codes:[['cr','sr'],['cr']],rationales:[],agree:{k:1,r:2}};
 render(<LineView {...p} state={{...p.state,turn:'t5'}}/>);
 const dialog=await screen.findByRole('dialog');await within(dialog).findByText('cr, sr');
 const chips=[...dialog.querySelectorAll('[data-slot="badge"]')];
 expect((chips.find(c=>c.textContent==='cr, sr') as HTMLElement).dataset.tone==='differs').toBe(false);
 expect((chips.find(c=>c.textContent==='cr') as HTMLElement).dataset.tone==='differs').toBe(true);
});
it('lists sessions by dataset session name, falling back to the id, while option values stay ids',()=>{
 const p=props();render(<LineView {...p}/>);
 const options=Array.from((screen.getByLabelText('Session') as HTMLSelectElement).options);
 expect(options.map(o=>[o.value,o.textContent])).toEqual([['all','All sessions'],[linesFixture.session_id,'syn-01 · 5 matched lines'],['uploaded-real-id','uploaded-real-id · 8 matched lines']]);
});

const allProps=()=>{const p=props();return {...p,state:{...p.state,session:'all'}};};
const allData=(p:ReturnType<typeof props>)=>({sessions:[p.data,p.second]});
it('All lists lines from every session under a session heading',()=>{
 const p=allProps();render(<LineView {...p} data={allData(p)}/>);
 expect(screen.getAllByRole('table')).toHaveLength(2);expect(screen.getByRole('heading',{name:'syn-01'})).toBeTruthy();expect(screen.getByRole('heading',{name:'uploaded-real-id'})).toBeTruthy();
 expect(screen.getAllByRole('button',{name:'Inspect turn t5'})).toHaveLength(2);
 const reason='r1 gi: Synthetic rationale for gi at t11.';
 expect(screen.getAllByText(reason)).toHaveLength(2);
 fireEvent.click(screen.getByRole('switch',{name:'Show reasons'}));
 expect(screen.queryByText(reason)).toBeNull();
 expect((screen.getByLabelText('Session') as HTMLSelectElement).value).toBe('all');expect(screen.getByRole('option',{name:'All sessions'})).toBeTruthy();
});
it('All applies code, prediction and disagreement filters across every session',()=>{
 const p=allProps();const key=p.data.combos[0].combo_key,lane=p.second.lanes[key] as {turns:Record<string,string[][]>};
 lane.turns.t11=[['gi'],['gi']];// session 2 predicts gi on its gi line, so only session 1 has a gi/none mismatch
 const view=render(<LineView {...p} data={allData(p)} state={{...p.state,code:'gi',metric:'none',combo:key,only:'disagree'}}/>);
 expect(view.container.querySelectorAll('[data-turn]')).toHaveLength(1);expect(screen.getByRole('heading',{name:'syn-01'})).toBeTruthy();expect(screen.queryByRole('heading',{name:'uploaded-real-id'})).toBeNull();
 view.rerender(<LineView {...p} data={allData(p)} state={{...p.state,code:'sr',metric:'cr',combo:key,only:'disagree'}}/>);
 expect(screen.getAllByRole('button',{name:'Inspect turn t5'})).toHaveLength(2);expect(screen.queryByRole('button',{name:'Inspect turn t7'})).toBeNull();
});
it('All popup link carries session and turn in the URL',()=>{
 const p=allProps();render(<LineView {...p} data={allData(p)}/>);
 fireEvent.click(screen.getAllByRole('button',{name:'Inspect turn t5'})[1]);
 expect(p.navigate).toHaveBeenLastCalledWith(expect.objectContaining({session:'uploaded-real-id',turn:'t5',tab:'lines'}));
});
it('a confusion-cell jump lands on All and loads every session at once',async()=>{
 const p=props();render(<CompareApp api={p.api} state={{view:'compare',runs:p.state.runs,tab:'lines',code:'sr',metric:'cr',combo:p.data.combos[0].combo_key}} navigate={p.navigate}/>);
 await screen.findAllByRole('table');expect(p.api.compareAllLines).toHaveBeenCalledWith([...p.state.runs].sort(),expect.any(AbortSignal));expect(p.api.compareLines).not.toHaveBeenCalled();
});

it('keeps the transcript lanes available for report families without agreement by session', async () => {
 const p = props();
 p.api.compareReports.mockResolvedValue({ evaluation: 'miti-parts', tabs: [{ id: 'overview', title: 'Overview' }], codes: [] });
 render(<CompareApp api={p.api} state={p.state} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 expect(p.api.compareLines).toHaveBeenCalledWith([...p.state.runs].sort(), p.state.session, expect.any(AbortSignal));
 expect(p.api.compareLineTable).not.toHaveBeenCalled();
 expect(screen.queryByRole('button', { name: 'Agreement by session' })).toBeNull();
});

it('keeps the agreement panel open while navigating from its rows to a session or All', async () => {
 const p = props();
 const agreement = { rows: [p.data.session_id, p.second.session_id, 'all'].map(session_id => ({
  session_id, human: { aligned: 4 }, runs: Object.fromEntries(p.state.runs.map(key => [key, { value: 0.75, aligned: 4 }])),
 })) };
 const api = {
  ...p.api,
  compareLineTable: vi.fn().mockResolvedValue(agreement),
  compareLines: vi.fn(async (_runs: string[], session: string) => session === p.second.session_id ? p.second : p.data),
 };
 const view = render(<CompareApp api={api} state={p.state} navigate={p.navigate}/>);
 await screen.findByLabelText('Session');
 const toggle = await screen.findByRole('button', { name: 'Agreement by session' });
 fireEvent.click(toggle);
 const table = screen.getByRole('table', { name: 'Agreement by session' });
 expect(toggle.compareDocumentPosition(screen.getByLabelText('Session')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 expect(within(table).getByRole('link', { name: 'syn-01' }).getAttribute('aria-current')).toBe('true');
 fireEvent.click(within(table).getByRole('link', { name: p.second.session_id }));
 const next = { ...p.state, session: p.second.session_id, turn: undefined };
 expect(p.navigate).toHaveBeenLastCalledWith(next);
 view.rerender(<CompareApp api={api} state={next} navigate={p.navigate}/>);
 expect(toggle.getAttribute('aria-expanded')).toBe('true');
 expect(within(table).getByRole('link', { name: p.second.session_id }).getAttribute('aria-current')).toBe('true');
 await screen.findByLabelText('Session');
 expect(api.compareLines).toHaveBeenLastCalledWith([...p.state.runs].sort(), p.second.session_id, expect.any(AbortSignal));
 fireEvent.click(within(table).getByRole('link', { name: 'All' }));
 const all = { ...next, session: 'all' };
 expect(p.navigate).toHaveBeenLastCalledWith(all);
 view.rerender(<CompareApp api={api} state={all} navigate={p.navigate}/>);
 await screen.findByRole('heading', { name: 'syn-01' });
 expect(within(table).getByRole('link', { name: 'All' }).getAttribute('aria-current')).toBe('true');
 expect(api.compareAllLines).toHaveBeenCalledWith([...p.state.runs].sort(), expect.any(AbortSignal));
 expect(api.compareLineTable).toHaveBeenCalledExactlyOnceWith([...p.state.runs].sort(), expect.any(AbortSignal));
});
