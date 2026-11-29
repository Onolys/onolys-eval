import { expect, it, vi } from 'vitest';
import { createEvalApi, ApiError } from '../api';
import { ComparePayloadError } from './compareApi';
import reasoning from './fixtures/reasoning.json';
import lines from './fixtures/lines.json';
import turn from './fixtures/turn.json';
import { reportFixture } from './testReports';
it('loads the real compare drill-down projections through the authenticated request with opaque filters', async () => {
 const fetcher=vi.fn(); const api=createEvalApi('https://eval/',fetcher); const signal=new AbortController().signal;
 for (const [call,payload,suffix] of [
  [() => api.compareReasoning('r/1',{code:'question',combo:'opaque',cursor:'next'},signal),reasoning,'reasoning'],
  [() => api.compareLines('r/1','s/1',{},signal),lines,'sessions/s%2F1/lines'],
  [() => api.compareTurn('r/1','s/1','t/1',{},signal),turn,'sessions/s%2F1/lines/t%2F1'],
 ] as const) {
  fetcher.mockResolvedValueOnce(new Response(JSON.stringify(payload)));
  expect(await call()).toEqual(payload);
  const [url,init]=fetcher.mock.calls.at(-1)!; expect(String(url)).toContain(`/v1/eval-runs/r%2F1/compare/${suffix}`); expect(init.signal).toBe(signal);
 }
});
it.each([[404,'not_found'],[409,'transcript_changed'],[409,'no_completed_runs'],[409,'not_finished']])('retains HTTP %s and error code %s',async (status,code)=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify({detail:{code,message:'saved message'}}),{status:Number(status)})));
 await expect(api.compareReport('r','overview')).rejects.toMatchObject({name:'ApiError',status,code,message:'saved message'});
 try {await api.compareReport('r','overview');} catch(error) {expect(error).toBeInstanceOf(ApiError);}
});
it('aborts only the supplied request and preserves AbortError',async()=>{
 const fetcher=vi.fn((_url,init)=>new Promise((_resolve,reject)=>init.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')))));
 const api=createEvalApi('',fetcher as unknown as typeof fetch); const first=new AbortController(), second=new AbortController();
 const a=api.compareReport('r','overview',{},first.signal); const b=api.compareReport('r','analysis',{},second.signal); const checked=expect(a).rejects.toMatchObject({name:'AbortError'});
 first.abort(); await checked; expect(second.signal.aborted).toBe(false); const checkedB=expect(b).rejects.toMatchObject({name:'AbortError'}); second.abort(); await checkedB;
});
it.each(['reasoning','lines','turn'] as const)('rejects malformed %s containers before rendering', async kind => {
 const payloads={reasoning:{...reasoning,groups:{}},lines:{...lines,turns:{}},turn:{...turn,combos:[]}};
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payloads[kind]))));
 const calls={reasoning:()=>api.compareReasoning('r'),lines:()=>api.compareLines('r','s'),turn:()=>api.compareTurn('r','s','t')};
 await expect(calls[kind]()).rejects.toBeInstanceOf(ComparePayloadError);
});
it('retains normalized backend error envelopes too',async()=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify({error:{code:'not_found',message:'Run missing'}}),{status:404})));
 await expect(api.compareReport('r','overview')).rejects.toMatchObject({status:404,code:'not_found',message:'Run missing'});
});
it('loads matching sessions once using opaque combo and both confusion filters',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({session_ids:['synthetic-s01','synthetic-s02']})));
 const api=createEvalApi('https://eval',fetcher),signal=new AbortController().signal;
 expect(await api.compareLineMatches('r/1',{combos:['miti|m/t/e','other'],combo:'miti|m/t/e',code:'sr',metric:'cr'},signal)).toEqual({session_ids:['synthetic-s01','synthetic-s02']});
 expect(fetcher).toHaveBeenCalledTimes(1);const [url,init]=fetcher.mock.calls[0];const parsed=new URL(String(url));
 expect(parsed.pathname).toBe('/v1/eval-runs/r%2F1/compare/line-matches');expect(parsed.searchParams.get('combos')).toBe('miti|m/t/e,other');expect(parsed.searchParams.get('combo')).toBe('miti|m/t/e');expect(parsed.searchParams.get('code')).toBe('sr');expect(parsed.searchParams.get('metric')).toBe('cr');expect(init.signal).toBe(signal);
});
it.each([null,{}, {session_ids:[1]}, {session_ids:'bad'}])('rejects malformed matching session payload %j',async payload=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareLineMatches('r',{combo:'c',code:'multi',metric:'multi'})).rejects.toBeInstanceOf(ComparePayloadError);
});
it('scopes global reasoning by session and kind with the existing cursor',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify(reasoning))),api=createEvalApi('https://eval',fetcher),signal=new AbortController().signal;
 await api.compareReasoning('r',{session:'upload/1',kind:'global',combos:['opaque'],cursor:'next'},signal);
 const query=new URL(String(fetcher.mock.calls[0][0])).searchParams;
 expect(query.get('session')).toBe('upload/1');expect(query.get('kind')).toBe('global');expect(query.get('cursor')).toBe('next');expect(fetcher.mock.calls[0][1].signal).toBe(signal);
});
it.each([{session_id:'s',matched_lines:'5'},{session_id:1,matched_lines:0}])('rejects malformed line session choices %j',async row=>{
 const report=reportFixture('overview');
 const payload={...report,meta:{...report.meta,header:{...report.meta.header,line_sessions:[row]}}};
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareReport('r','overview')).rejects.toBeInstanceOf(ComparePayloadError);
});
it.each([null, {}, {done_units:'11',total_units:15}])('rejects malformed saved progress %j',async progress=>{
 const report=reportFixture('overview');
 const payload={...report,meta:{...report.meta,header:{...report.meta.header,progress}}};
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareReport('r','overview')).rejects.toBeInstanceOf(ComparePayloadError);
});
const malformedNested=[
 ['lines','missing global collections',()=>({...lines,globals:{}})],
 ['lines','invalid transcript text',()=>({...lines,turns:[{...lines.turns[0],text:{}}]})],
 ['lines','invalid repeat code array',()=>({...lines,lanes:{human:{},bad:{missing:null,n:1,repeats:1,turns:{t1:[{}]}}}})],
 ['lines','invalid human codes',()=>({...lines,gold:{...lines.gold,utterance_codes:[{turn_id:'t1',codes:[1],note:null}]}})],
 ['turn','invalid popup code array',()=>({...turn,combos:{bad:{missing:null,codes:{},rationales:[],agree:null}}})],
 ['turn','invalid agreement',()=>({...turn,combos:{bad:{missing:null,codes:[[]],rationales:[],agree:{k:null,r:1}}}})],
 ['reasoning','invalid snippet text',()=>({...reasoning,groups:[{code:'sr',snippets:[{session_id:'s',combo_key:'c',repeat:1,rationale:{},withheld:false}]}]})],
 ['reasoning','invalid evidence',()=>({...reasoning,groups:[{code:'sr',snippets:[{session_id:'s',combo_key:'c',repeat:1,rationale:'reason',withheld:false,evidence:[{turn_id:'t',quote:{}}]}]}]})],
 ['reasoning','invalid human note',()=>({...reasoning,groups:[{code:'sr',snippets:[],human_notes:[{session_id:'s',turn_id:'t',note:{}}]}]})],
] as const;
it.each(malformedNested)('rejects %s nested %s at the transport boundary',async(kind,_description,payload)=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload()))));
 const calls={lines:()=>api.compareLines('r','s'),turn:()=>api.compareTurn('r','s','t'),reasoning:()=>api.compareReasoning('r')};
 await expect(calls[kind]()).rejects.toBeInstanceOf(ComparePayloadError);
});
it.each([
 ['row value',(r:ReturnType<typeof reportFixture>)=>{(r.sections[0].rows[0] as unknown as {value:string}).value='1';}],
 ['row n',(r:ReturnType<typeof reportFixture>)=>{(r.sections[0].rows[0] as unknown as {n:null}).n=null;}],
 ['section rows',(r:ReturnType<typeof reportFixture>)=>{(r.sections[0] as unknown as {rows:object}).rows={};}],
 ['meta combos',(r:ReturnType<typeof reportFixture>)=>{(r.meta as unknown as {combos:object}).combos={};}],
 ['session labels',(r:ReturnType<typeof reportFixture>)=>{(r.meta as unknown as {session_labels:object}).session_labels={a:1};}],
 ['coverage runs',(r:ReturnType<typeof reportFixture>)=>{(r.meta.coverage as unknown as {runs_done:string}).runs_done='8';}],
])('rejects a report with a malformed %s',async(_what,mutate)=>{
 const report=reportFixture('overview');mutate(report);
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(report))));
 await expect(api.compareReport('r','overview')).rejects.toBeInstanceOf(ComparePayloadError);
});
it('loads a report through the authenticated request with the combos filter and rejects a malformed one', async () => {
 const fetcher=vi.fn(); const api=createEvalApi('https://eval/',fetcher); const signal=new AbortController().signal;
 const report=reportFixture('deep-dive');
 fetcher.mockResolvedValueOnce(new Response(JSON.stringify(report)));
 expect(await api.compareReport('r/1','deep-dive',{combos:['a|b','c']},signal)).toEqual(report);
 const [url,init]=fetcher.mock.calls.at(-1)!; const parsed=new URL(String(url));
 expect(parsed.pathname).toBe('/v1/eval-runs/r%2F1/reports/deep-dive');expect(parsed.searchParams.get('combos')).toBe('a|b,c');expect(init.signal).toBe(signal);
 const broken={...report,meta:{...report.meta,header:undefined}};
 fetcher.mockResolvedValueOnce(new Response(JSON.stringify(broken)));
 await expect(api.compareReport('r/1','deep-dive')).rejects.toBeInstanceOf(ComparePayloadError);
});

it('discovers report ids and titles through the authenticated transport',async()=>{
 const reports={evaluation:'miti',tabs:[{id:'custom-insights',title:'Custom insights'}],codes:[{id:'gi',label:'Giving information',definition:'Providing information.'}]};
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify(reports))),api=createEvalApi('https://eval',fetcher),signal=new AbortController().signal;
 expect(await api.compareReports('r/1',signal)).toEqual(reports);
 expect(fetcher.mock.calls[0][0]).toBe('https://eval/v1/eval-runs/r%2F1/reports');
 expect(fetcher.mock.calls[0][1].signal).toBe(signal);
});
it.each([null,{}, {evaluation:'miti',tabs:{} ,codes:[]}, {evaluation:'miti',tabs:[{id:'custom',title:1}],codes:[]}, {evaluation:'miti',tabs:[],codes:[{id:'gi',label:'Giving information',definition:1}]} , {reports:[]}])('rejects malformed discovery payload %j',async payload=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareReports('r')).rejects.toBeInstanceOf(ComparePayloadError);
});
