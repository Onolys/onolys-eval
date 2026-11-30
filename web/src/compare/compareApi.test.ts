import { expect, it, vi } from 'vitest';
import { createEvalApi, ApiError } from '../api';
import { ComparePayloadError } from './compareApi';
import reasoning from './fixtures/reasoning.json';
import lines from './fixtures/lines.json';
import turn from './fixtures/turn.json';
import { reportFixture } from './testReports';
const runs = ['r1', 'r2'];

it('loads the drill-down projections with the selected runs and endpoint-specific filters', async () => {
 const fetcher=vi.fn(); const api=createEvalApi('https://eval/',fetcher); const signal=new AbortController().signal;
 for (const [call,payload,path,filters] of [
  [() => api.compareReasoning(runs,{code:'question',combo:'r1',cursor:'next'},signal),reasoning,'reasoning',{code:'question',combo:'r1',cursor:'next'}],
  [() => api.compareLines(runs,'s/1',signal),lines,'lines',{session:'s/1'}],
  [() => api.compareTurn(runs,'s/1','t/1',signal),turn,'turn',{session:'s/1',turn_id:'t/1'}],
 ] as const) {
  fetcher.mockResolvedValueOnce(new Response(JSON.stringify(payload)));
  expect(await call()).toEqual(payload);
  const [url,init]=fetcher.mock.calls.at(-1)!;
  const parsed=new URL(String(url));
  expect(parsed.pathname).toBe(`/v1/compare/${path}`);
  expect(Object.fromEntries(parsed.searchParams)).toEqual({runs:'r1,r2',...filters});
  expect(init.signal).toBe(signal);
 }
});

it('loads compact line matches for the selected cohort', async () => {
 const payload={sessions:[{session_id:'s1',matched_lines:7},{session_id:'s2',matched_lines:null}]};
 const fetcher=vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(payload)));
 const api=createEvalApi('https://eval/',fetcher);
 expect(await api.compareLineMatches(runs)).toEqual(payload);
 const url=new URL(String(fetcher.mock.calls[0][0]));
 expect(url.pathname).toBe('/v1/compare/line-matches');
 expect(url.searchParams.get('runs')).toBe('r1,r2');
});
it.each([[404,'not_found'],[409,'transcript_changed'],[409,'no_completed_runs'],[409,'not_finished'],[422,'runs_not_comparable'],[422,'too_many_runs']])('retains HTTP %s and error code %s',async (status,code)=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify({detail:{code,message:'saved message'}}),{status:Number(status)})));
 await expect(api.compareReport(runs,'overview')).rejects.toMatchObject({name:'ApiError',status,code,message:'saved message'});
 try {await api.compareReport(runs,'overview');} catch(error) {expect(error).toBeInstanceOf(ApiError);}
});
it('aborts only the supplied request and preserves AbortError',async()=>{
 const fetcher=vi.fn((_url,init)=>new Promise((_resolve,reject)=>init.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')))));
 const api=createEvalApi('',fetcher as unknown as typeof fetch); const first=new AbortController(), second=new AbortController();
 const a=api.compareReport(runs,'overview',first.signal); const b=api.compareReport(runs,'analysis',second.signal); const checked=expect(a).rejects.toMatchObject({name:'AbortError'});
 first.abort(); await checked; expect(second.signal.aborted).toBe(false); const checkedB=expect(b).rejects.toMatchObject({name:'AbortError'}); second.abort(); await checkedB;
});
it.each(['reasoning','lines','turn'] as const)('rejects malformed %s containers before rendering', async kind => {
 const payloads={reasoning:{...reasoning,groups:{}},lines:{...lines,turns:{}},turn:{...turn,combos:[]}};
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payloads[kind]))));
 const calls={reasoning:()=>api.compareReasoning(runs),lines:()=>api.compareLines(runs,'s'),turn:()=>api.compareTurn(runs,'s','t')};
 await expect(calls[kind]()).rejects.toBeInstanceOf(ComparePayloadError);
});
it('retains normalized backend error envelopes too',async()=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify({error:{code:'not_found',message:'Run missing'}}),{status:404})));
 await expect(api.compareReport(runs,'overview')).rejects.toMatchObject({status:404,code:'not_found',message:'Run missing'});
});
it('loads every session\'s lines from /compare/lines and checks each payload',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({sessions:[lines]})));
 const api=createEvalApi('https://eval',fetcher);
 expect((await api.compareAllLines(runs)).sessions).toHaveLength(1);
 const parsed=new URL(String(fetcher.mock.calls[0][0]));expect(parsed.pathname).toBe('/v1/compare/lines');expect(Object.fromEntries(parsed.searchParams)).toEqual({runs:'r1,r2',session:'all'});
});
it.each([null,{}, {sessions:'bad'}, {sessions:[{}]}])('rejects malformed all-lines payload %j',async payload=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareAllLines(runs)).rejects.toBeInstanceOf(ComparePayloadError);
});
it('scopes global reasoning by session and kind with the existing cursor',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify(reasoning))),api=createEvalApi('https://eval',fetcher),signal=new AbortController().signal;
 await api.compareReasoning(runs,{session:'upload/1',kind:'global',cursor:'next'},signal);
 const query=new URL(String(fetcher.mock.calls[0][0])).searchParams;
 expect(query.get('session')).toBe('upload/1');expect(query.get('kind')).toBe('global');expect(query.get('cursor')).toBe('next');expect(fetcher.mock.calls[0][1].signal).toBe(signal);
});
it.each([{session_id:'s',matched_lines:'5'},{session_id:1,matched_lines:0}])('rejects malformed line session choices %j',async row=>{
 const report=reportFixture('overview');
 const payload={...report,meta:{...report.meta,header:{...report.meta.header,line_sessions:[row]}}};
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareReport(runs,'overview')).rejects.toBeInstanceOf(ComparePayloadError);
});
it.each([null, {}, {done_units:'11',total_units:15}])('rejects malformed saved progress %j',async progress=>{
 const report=reportFixture('overview');
 const payload={...report,meta:{...report.meta,header:{...report.meta.header,progress}}};
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareReport(runs,'overview')).rejects.toBeInstanceOf(ComparePayloadError);
});
const malformedNested=[
 ['lines','missing global collections',()=>({...lines,globals:{}})],
 ['lines','invalid transcript text',()=>({...lines,turns:[{...lines.turns[0],text:{}}]})],
 ['lines','invalid repeat code array',()=>({...lines,lanes:{human:{},bad:{missing:null,n:1,repeats:1,repeat_indices:[0],turns:{t1:[{}]},supports_reasons:true,reasons:{}}}})],
 ['lines','invalid reason capability',()=>({...lines,lanes:{bad:{missing:null,n:1,repeats:1,repeat_indices:[0],turns:{},supports_reasons:1,reasons:{}}}})],
 ['lines','invalid inline reason',()=>({...lines,lanes:{bad:{missing:null,n:1,repeats:1,repeat_indices:[0],turns:{},supports_reasons:true,reasons:{t1:[[{code:'sr',quote:null,rationale:0,withheld:false}]]}}}})],
 ['lines','invalid human codes',()=>({...lines,gold:{...lines.gold,utterance_codes:[{turn_id:'t1',codes:[1],note:null}]}})],
 ['turn','invalid popup code array',()=>({...turn,combos:{bad:{missing:null,codes:{},rationales:[],agree:null}}})],
 ['turn','invalid agreement',()=>({...turn,combos:{bad:{missing:null,codes:[[]],rationales:[],agree:{k:null,r:1}}}})],
 ['reasoning','invalid snippet text',()=>({...reasoning,groups:[{code:'sr',snippets:[{session_id:'s',combo_key:'c',repeat:1,rationale:{},withheld:false}]}]})],
 ['reasoning','invalid evidence',()=>({...reasoning,groups:[{code:'sr',snippets:[{session_id:'s',combo_key:'c',repeat:1,rationale:'reason',withheld:false,evidence:[{turn_id:'t',quote:{}}]}]}]})],
 ['reasoning','invalid human note',()=>({...reasoning,groups:[{code:'sr',snippets:[],human_notes:[{session_id:'s',turn_id:'t',note:{}}]}]})],
] as const;
it.each(malformedNested)('rejects %s nested %s at the transport boundary',async(kind,_description,payload)=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload()))));
 const calls={lines:()=>api.compareLines(runs,'s'),turn:()=>api.compareTurn(runs,'s','t'),reasoning:()=>api.compareReasoning(runs)};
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
 await expect(api.compareReport(runs,'overview')).rejects.toBeInstanceOf(ComparePayloadError);
});
it('loads a report through the authenticated request with the selected runs and rejects a malformed one', async () => {
 const fetcher=vi.fn(); const api=createEvalApi('https://eval/',fetcher); const signal=new AbortController().signal;
 const report=reportFixture('deep-dive');
 fetcher.mockResolvedValueOnce(new Response(JSON.stringify(report)));
 expect(await api.compareReport(runs,'deep-dive',signal)).toEqual(report);
 const [url,init]=fetcher.mock.calls.at(-1)!; const parsed=new URL(String(url));
 expect(parsed.pathname).toBe('/v1/compare/reports/deep-dive');expect(Object.fromEntries(parsed.searchParams)).toEqual({runs:'r1,r2'});expect(init.signal).toBe(signal);
 const broken={...report,meta:{...report.meta,header:undefined}};
 fetcher.mockResolvedValueOnce(new Response(JSON.stringify(broken)));
 await expect(api.compareReport(runs,'deep-dive')).rejects.toBeInstanceOf(ComparePayloadError);
});

it('discovers report ids and titles through the authenticated transport',async()=>{
 const reports={evaluation:'miti',tabs:[{id:'custom-insights',title:'Custom insights'}],codes:[{id:'gi',label:'Giving information',definition:'Providing information.'}]};
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify(reports))),api=createEvalApi('https://eval',fetcher),signal=new AbortController().signal;
 expect(await api.compareReports(runs,signal)).toEqual(reports);
 expect(fetcher.mock.calls[0][0]).toBe('https://eval/v1/compare/reports?runs=r1%2Cr2');
 expect(fetcher.mock.calls[0][1].signal).toBe(signal);
});
it.each([null,{}, {evaluation:'miti',tabs:{} ,codes:[]}, {evaluation:'miti',tabs:[{id:'custom',title:1}],codes:[]}, {evaluation:'miti',tabs:[],codes:[{id:'gi',label:'Giving information',definition:1}]} , {reports:[]}])('rejects malformed discovery payload %j',async payload=>{
 const api=createEvalApi('',vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareReports(runs)).rejects.toBeInstanceOf(ComparePayloadError);
});

it('loads the agreement table for the selected runs with the supplied signal', async () => {
 const payload = { rows: [{ session_id: 'all', human: { aligned: 4 }, runs: {
  r1: { value: 0.75, aligned: 4 }, r2: { value: null, aligned: 0, na: { reason: 'no result' } },
 } }] };
 const fetcher = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(payload)));
 const api = createEvalApi('https://eval/', fetcher);
 const signal = new AbortController().signal;
 expect(await api.compareLineTable(runs, signal)).toEqual(payload);
 const [url, init] = fetcher.mock.calls[0];
 expect(url).toBe('https://eval/v1/compare/line-table?runs=r1%2Cr2');
 expect(init.signal).toBe(signal);
});

it('accepts the agreement table missing note', async () => {
 const payload = { rows: [], missing: 'human' };
 const api = createEvalApi('', vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 expect(await api.compareLineTable(runs)).toEqual(payload);
});

it.each([
 { rows: {} },
 { rows: [], missing: false },
 { rows: [{ session_id: 's1', human: { aligned: '4' }, runs: {} }] },
 { rows: [{ session_id: 's1', human: { aligned: 4 }, runs: { r1: { value: '0.75', aligned: 4 } } }] },
])('rejects malformed agreement table payload %j', async payload => {
 const api = createEvalApi('', vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareLineTable(runs)).rejects.toBeInstanceOf(ComparePayloadError);
});

it('requests saved global repeats for the supplied session and globals', async () => {
 const repeat = { repeat: 0, globals: { cct: 3 }, reasons: { cct: { evidence: [{ turn_id: 't1', quote: 'Verified' }] } }, tips: [] };
 const payload = { sessions: [{ session_id: 's/1', human: { cct: 4 }, runs: { r1: [repeat], r2: [] } }] };
 const fetcher = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(payload)));
 const api = createEvalApi('https://eval', fetcher);
 const signal = new AbortController().signal;
 expect(await api.compareGlobals(runs, 's/1', 'cct,empathy', signal)).toEqual(payload);
 const [url, init] = fetcher.mock.calls[0];
 const parsed = new URL(String(url));
 expect(parsed.pathname).toBe('/v1/compare/globals');
 expect(Object.fromEntries(parsed.searchParams)).toEqual({ runs: 'r1,r2', session: 's/1', globals: 'cct,empathy' });
 expect(init.signal).toBe(signal);
});

it('rejects a malformed saved global tip', async () => {
 const payload = { sessions: [{ session_id: 's1', human: {}, runs: { r1: [{ repeat: 0, globals: {}, reasons: {}, tips: [{ rank: 1 }] }] } }] };
 const api = createEvalApi('', vi.fn().mockResolvedValue(new Response(JSON.stringify(payload))));
 await expect(api.compareGlobals(runs, 'all', 'cct')).rejects.toBeInstanceOf(ComparePayloadError);
});
