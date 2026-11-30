import type { CodedSpan, RunStatus } from '../api';
import type { Report } from './report/types';
/** Relative to the existing authenticated /v1 request transport. */
export const COMPARE_PREFIX = '/compare';
export type NA = { reason: string } | null;
export interface CompareCoverage {
 eval_status: RunStatus; cancelled_at: string | null; runs_done: number; runs_total: number;
}
export interface ComparePairing { paired: number; of: number }
export interface CompareCombo {
 combo_key:string; label:string; engine:string; engine_version:number; status:RunStatus; failed_units:number;
 model:string|null; tier:string|null; effort:string|null;
}
export interface CompareCommon {
 run_ids:string[];pairing:ComparePairing;has_human:boolean;combos:CompareCombo[];coverage:CompareCoverage;
 /** Display name (dataset session id) per internal session id; absent on older servers, so use `sessionLabel`. */
 session_labels?:Record<string,string>;
 excluded:{session_id:string;combo_key:string|null;reason:string;repeat?:number;metric?:string}[];
}
export interface Snippet {session_id:string;combo_key:string;repeat:number;rationale:string;withheld:boolean;turn_id?:string;quote?:string|null;quote_verified?:boolean;evidence?:{turn_id:string;quote:string}[]}
export interface CompareReasoning extends CompareCommon {groups:{code:string;snippets:Snippet[];human_notes?:{session_id:string;turn_id:string;note:string}[]}[];next_cursor:string|null}
export interface TranscriptTurn {id:string;speaker:string;is_clinician:boolean;text:string;start_ms?:number|null;end_ms?:number|null}
export interface LaneReason {code:string;quote:string|null;rationale?:string;withheld?:boolean}
export interface ModelLane {
 missing:string|null;n:number;repeats:number;repeat_indices:number[];turns:Record<string,string[][]>;
 supports_reasons:boolean;reasons:Record<string,LaneReason[][]>;
}
export interface CompareLines extends CompareCommon {
 session_id:string;turns:TranscriptTurn[];gold:{coded_span?:CodedSpan|null;counts:Record<string,number>;globals:Record<string,number>;quality_label:string|null;utterance_codes:{turn_id:string;codes:string[];note:string|null}[]|null};missing:string|null;
 // The human lane is a turn-to-code map; model lanes contain repeat code sets.
 lanes:{human?:Record<string,string[]>} & Record<string,ModelLane|Record<string,string[]>|undefined>;
 disagreement:Record<string,boolean>;globals:{human:Record<string,number>;combos:Record<string,Record<string,number>[]>};dataset_notes:string[];
}
/** `GET /compare/lines`: every session's line payload, same shape as the per-session route. */
export interface CompareAllLines {sessions:CompareLines[]}
export interface GlobalReason {
 reason?: string;
 withheld?: boolean;
 evidence: {turn_id: string; quote: string}[];
}
export interface GlobalTip {
 rank: number;
 title?: string;
 item_id: string;
 observation: string;
 quote: {turn_id: string; start: number; end: number; text: string};
 alternative: string;
 why_it_matters: string;
}
export interface GlobalRepeat {
 repeat: number;
 globals: Record<string, number>;
 reasons: Record<string, GlobalReason>;
 tips: GlobalTip[];
 na?: {reason: string};
}
export interface GlobalSession {
 session_id: string;
 human: Record<string, number>;
 runs: Record<string, GlobalRepeat[]>;
}
export interface CompareGlobals { sessions: GlobalSession[] }
export interface LineMatch { session_id: string; matched_lines: number | null }
export interface CompareLineMatches { sessions: LineMatch[] }
export interface LineAgreementCell { value: number | null; aligned: number; na?: { reason: string } }
export interface LineAgreementRow {
 session_id: string;
 human: { aligned: number };
 runs: Record<string, LineAgreementCell>;
}
export interface CompareLineTable { rows: LineAgreementRow[]; missing?: string }
/** Unlike the other projections, the popup's `combos` is a keyed lane map. */
export interface CompareTurn extends Omit<CompareCommon,'combos'> {
 session_id:string;turn_id:string;text:string;human:{codes:string[];note:string|null}|null;missing:string|null;
 combos:Record<string,{missing:string|null;codes:string[][];rationales:Snippet[];agree:{k:number;r:number}|null}>;
}
export interface CompareOptions {code?:string;combo?:string;cursor?:string;session?:string;kind?:'global'}
export interface ReportSummary {id:string;title:string}
export interface ReportCode {id:string;label:string;definition:string}
export interface Reports {evaluation:string;tabs:ReportSummary[];codes:ReportCode[]}
export interface CompareApi {
 compareReports(runIds:string[],signal?:AbortSignal):Promise<Reports>;
 compareReport(runIds:string[],reportId:string,signal?:AbortSignal):Promise<Report>;
 compareGlobals(runIds:string[],sessionId:string,globals:string,signal?:AbortSignal):Promise<CompareGlobals>;
 compareLineMatches(runIds:string[],signal?:AbortSignal):Promise<CompareLineMatches>;
 compareLineTable(runIds:string[],signal?:AbortSignal):Promise<CompareLineTable>;
 compareReasoning(runIds:string[],options?:CompareOptions,signal?:AbortSignal):Promise<CompareReasoning>;
 compareLines(runIds:string[],sessionId:string,signal?:AbortSignal):Promise<CompareLines>;
 compareAllLines(runIds:string[],signal?:AbortSignal):Promise<CompareAllLines>;
 compareTurn(runIds:string[],sessionId:string,turnId:string,signal?:AbortSignal):Promise<CompareTurn>;
}
export class ComparePayloadError extends Error {constructor(){super('The server returned an invalid compare response. Please retry.');this.name='ComparePayloadError';}}
const object = (v:unknown): v is Record<string,unknown> => v !== null && typeof v === 'object' && !Array.isArray(v);
/** Validate the collections and scalar types used by renderers, without deriving metrics. */
type Check = (value:unknown)=>boolean;
const string:Check=value=>typeof value==='string';
const number:Check=value=>typeof value==='number'&&Number.isFinite(value);
const boolean:Check=value=>typeof value==='boolean';
const nullable=(check:Check):Check=>value=>value===null||check(value);
const array=(check:Check):Check=>value=>Array.isArray(value)&&value.every(check);
const record=(check:Check):Check=>value=>object(value)&&Object.values(value).every(check);
const shape=(required:Record<string,Check>,optional:Record<string,Check>={}):Check=>value=>object(value)&&Object.entries(required).every(([key,check])=>check(value[key]))&&Object.entries(optional).every(([key,check])=>value[key]===undefined||check(value[key]));
const strings=array(string), numericRecord=record(number);
const na=nullable(shape({reason:string}));
const coverage=shape({eval_status:string,cancelled_at:nullable(string),runs_done:number,runs_total:number});
const combo=shape({combo_key:string,label:string,engine:string,engine_version:number,status:string,failed_units:number,model:nullable(string),tier:nullable(string),effort:nullable(string)});
const excluded=array(shape({session_id:string,combo_key:nullable(string),reason:string},{repeat:number,metric:string}));
const pairing=shape({paired:number,of:number});
const cohorts=record(pairing);
const lineMatch=shape({session_id:string,matched_lines:nullable(number)});
const lineAgreementCell=shape({value:nullable(number),aligned:number},{na:shape({reason:string})});
const lineAgreementTable=shape({
 rows:array(shape({session_id:string,human:shape({aligned:number}),runs:record(lineAgreementCell)})),
},{missing:string});
const globalReason=shape({evidence:array(shape({turn_id:string,quote:string}))},{reason:string,withheld:boolean});
const globalTip=shape({
 rank:number,item_id:string,observation:string,quote:shape({turn_id:string,start:number,end:number,text:string}),
 alternative:string,why_it_matters:string,
},{title:string});
const globalRepeat=shape({
 repeat:number,globals:numericRecord,reasons:record(globalReason),tips:array(globalTip),
},{na:shape({reason:string})});
const globalResults=shape({sessions:array(shape({session_id:string,human:numericRecord,runs:record(array(globalRepeat))}))});
const note=shape({turn_id:string,codes:strings,note:nullable(string)});
const snippet=shape({session_id:string,combo_key:string,repeat:number,rationale:string,withheld:boolean},{turn_id:string,quote:nullable(string),quote_verified:boolean,evidence:array(shape({turn_id:string,quote:string}))});
const popupLane=shape({missing:nullable(string),codes:array(strings),rationales:array(snippet),agree:nullable(shape({k:number,r:number}))});
const laneReason=shape({code:string,quote:nullable(string)},{rationale:string,withheld:boolean});
const modelLane=shape({missing:nullable(string),n:number,repeats:number,repeat_indices:array(number),turns:record(array(strings)),supports_reasons:boolean,reasons:record(array(array(laneReason)))});
const lineLanes:Check=value=>object(value)&&Object.entries(value).every(([key,lane])=>key==='human'?record(strings)(lane):modelLane(lane));
const common=shape({run_ids:strings,pairing,has_human:boolean,coverage,excluded},{session_labels:record(string)});
const progress=shape({done_units:number,total_units:number});

const projections:Record<'reasoning'|'lines'|'turn',Check>={
 reasoning:shape({groups:array(shape({code:string,snippets:array(snippet)},{human_notes:array(shape({session_id:string,turn_id:string,note:string}))})),next_cursor:nullable(string)}),
 lines:shape({
  session_id:string,missing:nullable(string),dataset_notes:strings,
  turns:array(shape({id:string,speaker:string,is_clinician:boolean,text:string},{start_ms:nullable(number),end_ms:nullable(number)})),
  gold:shape({counts:numericRecord,globals:numericRecord,quality_label:nullable(string),utterance_codes:nullable(array(note))}),
  lanes:lineLanes,disagreement:record(boolean),globals:shape({human:numericRecord,combos:record(array(numericRecord))}),
 }),
 turn:shape({session_id:string,turn_id:string,text:string,human:nullable(shape({codes:strings,note:nullable(string)})),missing:nullable(string),combos:record(popupLane)}),
};
const reportRow=shape({metric:string,combo:string,item:nullable(string),session:nullable(string),value:nullable(number),n:number,of:number,repeats:number,na,best:boolean,extra:object});
const reportMeta=shape({
 header:shape({name:nullable(string),dataset_id:nullable(string),sessions:number,repeats:number,progress,pairing,label_coverage:nullable(shape({counts:strings,globals:strings,line_labels:boolean})),coverage},{line_sessions:array(lineMatch)}),
 cohorts,
});
const reportShape=shape({title:string,sections:array(shape({id:string,title:string,caption:string,chart:shape({use:string,with:object}),collapsed:boolean,rows:array(reportRow),cohort:nullable(pairing),notes:strings})),meta:value=>common(value)&&reportMeta(value)&&object(value)&&array(combo)(value.combos)});
function checked<T>(value:unknown,kind:keyof typeof projections):T {
 if(!common(value)||!projections[kind](value)||!object(value)||(kind!=='turn'&&!array(combo)(value.combos)))throw new ComparePayloadError();
 return value as T;
}
export function createCompareApi(request:<T>(path:string,init?:RequestInit)=>Promise<T>):CompareApi {
 const fetchCompare = (runs:string[],path:string,options:CompareOptions & {turn_id?:string;globals?:string}={},signal?:AbortSignal):Promise<unknown> => {
  const query = new URLSearchParams({runs:runs.join(',')});
  for (const key of ['code','combo','cursor','session','kind','turn_id','globals'] as const) {
   const value = options[key];
   if (value) query.set(key,value);
  }
  return request<unknown>(`${COMPARE_PREFIX}/${path}?${query}`,{signal});
 };
 return {
  compareReports:async(runs,signal)=>{
   const value=await fetchCompare(runs,'reports',{},signal);
   if(!shape({evaluation:string,tabs:array(shape({id:string,title:string})),codes:array(shape({id:string,label:string,definition:string}))})(value))throw new ComparePayloadError();
   return value as unknown as Reports;
  },
  compareReport:async(runs,id,signal)=>{
   const value=await fetchCompare(runs,`reports/${encodeURIComponent(id)}`,{},signal);
   if(!reportShape(value))throw new ComparePayloadError();
   return value as Report;
  },
  compareGlobals:async(runs,session,globals,signal)=>{
   const value=await fetchCompare(runs,'globals',{session,globals},signal);
   if(!globalResults(value))throw new ComparePayloadError();
   return value as CompareGlobals;
  },
  compareLineMatches:async(runs,signal)=>{
   const value=await fetchCompare(runs,'line-matches',{},signal);
   if(!shape({sessions:array(lineMatch)})(value))throw new ComparePayloadError();
   return value as CompareLineMatches;
  },
  compareLineTable:async(runs,signal)=>{
   const value=await fetchCompare(runs,'line-table',{},signal);
   if(!lineAgreementTable(value))throw new ComparePayloadError();
   return value as CompareLineTable;
  },
  compareAllLines:async(runs,signal)=>{
   const value=await fetchCompare(runs,'lines',{session:'all'},signal);
   if(!object(value)||!Array.isArray(value.sessions))throw new ComparePayloadError();
   return {sessions:value.sessions.map(item=>checked<CompareLines>(item,'lines'))};
  },
  compareReasoning:async(runs,options,signal)=>checked<CompareReasoning>(await fetchCompare(runs,'reasoning',options,signal),'reasoning'),
  compareLines:async(runs,session,signal)=>checked<CompareLines>(await fetchCompare(runs,'lines',{session},signal),'lines'),
  compareTurn:async(runs,session,turn_id,signal)=>checked<CompareTurn>(await fetchCompare(runs,'turn',{session,turn_id},signal),'turn'),
 };
}
