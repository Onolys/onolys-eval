import { useEffect, useRef, useState } from 'react';
import { Button } from '@onolys/common';
import { ApiError, type EvalApi, type RunDetail } from '../api';
import type { CompareAllLines, CompareGlobals, CompareLines, CompareLineTable, Reports } from './compareApi';
import { LINE_TABLE_EVALUATION } from '../constants';
import type { Report } from './report/types';
import { EvalLink, type CompareNavigate } from './CompareLink';
import type { ComboLegendEntry } from './compareTypes';
import { ALL_SESSIONS, type CompareUrlState } from './compareUrl';
import { ComboSelector } from './ComboSelector';
import { failedCombos, type FailedCombo } from './failedCombos';
import { ComparisonHeader } from './ComparisonHeader';
import { Overview } from './Overview';
import { DeepDive } from './DeepDive';
import { MoreAnalysis } from './MoreAnalysis';
import { ReportView } from './report/ReportView';
import { CodeLegend } from './CodeLegend';
import { GlobalView, selectedGlobals } from './GlobalView';
import { LineView } from './LineView';
import './compare.css';

type Projection = Report | CompareLines | CompareAllLines | CompareGlobals;
type Entry<T> = {data?:T;error?:unknown};
type Cohort = { overview: Report; reports: Reports };
type Candidate = { legend: ComboLegendEntry; failure?: FailedCombo };

export function comboLetter(index:number):string {
 let result='';for(let n=index+1;n>0;n=Math.floor((n-1)/26))result=String.fromCharCode(65+(n-1)%26)+result;return result;
}
function Failure({error,runId,navigate,retry}:{error:unknown;runId?:string;navigate:CompareNavigate;retry:()=>void}) {
 if(error instanceof ApiError && error.status===404)return <div role="alert"><p>Run not found</p><EvalLink state={{view:'history'}} navigate={navigate}>History</EvalLink></div>;
 if(error instanceof ApiError && error.status===409 && ['no_completed_runs','not_finished'].includes(error.code??''))return <div role="alert"><p>No completed runs to compare yet</p>{runId?<EvalLink state={{view:'run',run:runId}} navigate={navigate}>Back to run</EvalLink>:<EvalLink state={{view:'history'}} navigate={navigate}>History</EvalLink>}</div>;
 if(error instanceof ApiError && error.status===409 && error.code==='transcript_changed')return <div role="alert"><p>The saved transcript changed since this run; lines cannot be shown.</p></div>;
 return <div role="alert"><p>{error instanceof Error ? error.message : 'Could not load comparison. Please try again.'}</p><Button onClick={retry}>Retry</Button></div>;
}

/** Keep the chips and completed requests available while navigating within Compare. */
export function CompareApp({api,state,navigate}:{api:EvalApi;state:CompareUrlState;navigate:CompareNavigate}) {
 const runs=state.runs??[];
 const runsKey=JSON.stringify([...runs].sort());
 const runId=runs.length===1?runs[0]:undefined;
 const [cohorts,setCohorts]=useState<Record<string,Entry<Cohort>>>({});
 const [candidates,setCandidates]=useState<Candidate[]>([]);
 const [run,setRun]=useState<RunDetail>();
 const [cache,setCache]=useState<Record<string,Entry<Projection>>>({});
 const [agreementCache,setAgreementCache]=useState<Record<string,Entry<CompareLineTable>>>({});
 const tabRefs=useRef<(HTMLButtonElement|null)[]>([]);
 const cohort=cohorts[runsKey];
 const data=cohort?.data?.overview;
 const reports=cohort?.data?.reports;
 const tabs=[...(reports?.tabs.map(report=>({id:report.id,label:report.title}))??[]),{id:'lines',label:'Line view'},{id:'global',label:'Global view'}];
 const requestedTab=state.tab??'overview';
 const tab=data&&!tabs.some(item=>item.id===requestedTab)?'overview':requestedTab;
 const sessions=data?.meta.header.line_sessions??[];
 const defaultSession=[...sessions].sort((a,b)=>(b.matched_lines??-1)-(a.matched_lines??-1))[0]?.session_id;
 const staleSession=Boolean(data&&state.session&&state.session!==ALL_SESSIONS&&!sessions.some(item=>item.session_id===state.session));
 // A confusion-cell jump has no session and shows all matching lines.
 const filtered=Boolean(state.code&&state.metric&&state.combo);
 const pickedSession=staleSession?undefined:state.session;
 const session=pickedSession??(tab==='global'||filtered?ALL_SESSIONS:defaultSession);
 const globals=tab==='global'?selectedGlobals(state.globals).join(','):undefined;
 const activeState={...state,tab,...(staleSession?{session:undefined,turn:undefined}:{})};
 const cacheKey=JSON.stringify([runsKey,tab,tab==='lines'||tab==='global'?session:null,globals]);
 const entry=cache[cacheKey];
 const agreement=agreementCache[runsKey];
 const showAgreement=tab==='lines'&&reports?.evaluation===LINE_TABLE_EVALUATION;

 useEffect(()=>{
  if(cohort)return;
  const controller=new AbortController();
  const selected=JSON.parse(runsKey) as string[];
  Promise.all([api.compareReport(selected,'overview',controller.signal),api.compareReports(selected,controller.signal)]).then(([overview,reports])=>{
   if(controller.signal.aborted)return;
   const failures=new Map(failedCombos(overview.meta).filter(failure=>failure.all).map(failure=>[failure.combo_key,failure]));
   setCandidates(previous=>{
    const next=[...previous];
    for(const combo of overview.meta.combos){
     const index=next.findIndex(item=>item.legend.combo.combo_key===combo.combo_key);
     if(index===-1)next.push({legend:{letter:comboLetter(next.length),index:next.length,combo,label:combo.label},failure:failures.get(combo.combo_key)});
    }
    return next;
   });
   setCohorts(previous=>({...previous,[runsKey]:{data:{overview,reports}}}));
  }).catch(error=>{if(!controller.signal.aborted)setCohorts(previous=>({...previous,[runsKey]:{error}}));});
  return ()=>controller.abort();
 },[api,cohort,runsKey]);
 useEffect(()=>{
  if(!runId)return;
  const controller=new AbortController();
  api.run(runId,controller.signal).then(value=>{if(!controller.signal.aborted)setRun(value);}).catch(()=>{/* Supplemental run details do not block comparison. */});
  return ()=>controller.abort();
 },[api,runId]);
 useEffect(()=>{
  if(tab==='overview'||entry||!data||(tab==='lines'&&!session))return;
  const controller=new AbortController();
  const selected=JSON.parse(runsKey) as string[];
  let request:Promise<Projection>;
  if(tab==='lines')request=session===ALL_SESSIONS?api.compareAllLines(selected,controller.signal):api.compareLines(selected,session!,controller.signal);
  else if(tab==='global')request=api.compareGlobals(selected,session??ALL_SESSIONS,globals!,controller.signal);
  else request=api.compareReport(selected,tab,controller.signal);
  request.then(data=>{if(!controller.signal.aborted)setCache(previous=>({...previous,[cacheKey]:{data}}));}).catch(error=>{if(!controller.signal.aborted)setCache(previous=>({...previous,[cacheKey]:{error}}));});
  return ()=>controller.abort();
 },[api,runsKey,tab,entry,data,session,globals,cacheKey]);
 useEffect(()=>{
  if(staleSession)navigate({...state,session:undefined,turn:undefined},true);
 },[navigate,staleSession,state]);
 useEffect(()=>{
  if(!showAgreement||agreement)return;
  const controller=new AbortController();
  const selected=JSON.parse(runsKey) as string[];
  api.compareLineTable(selected,controller.signal)
   .then(data=>{if(!controller.signal.aborted)setAgreementCache(previous=>({...previous,[runsKey]:{data}}));})
   .catch(error=>{if(!controller.signal.aborted)setAgreementCache(previous=>({...previous,[runsKey]:{error}}));});
  return ()=>controller.abort();
 },[api,runsKey,showAgreement,agreement]);

 const changeRuns=(next:string[])=>{
  const clear=state.combo&&!next.includes(state.combo);
  navigate({...activeState,runs:next,turn:undefined,...(tab==='lines'?{session}:{}),...(clear?{combo:undefined,code:undefined,metric:undefined,only:undefined}:{})});
 };
 const cohortCombos=new Map(data?.meta.combos.map(combo=>[combo.combo_key,combo]));
 const candidateLegend=candidates.map(({legend})=>{
  const combo=cohortCombos.get(legend.combo.combo_key);
  if(combo)return {...legend,combo,label:combo.label};
  // Duplicate run numbers belong to the cohort that assigned them.
  return {...legend,label:legend.label.replace(/ · Run \d+$/,'')};
 });
 const pick=candidateLegend.length>0&&<ComboSelector legend={candidateLegend} failed={candidates.flatMap(item=>item.failure?[item.failure]:[])} selected={runs} onChange={changeRuns}/>;
 const retryOverview=()=>setCohorts(previous=>{const next={...previous};delete next[runsKey];return next;});
 const active=tab==='overview'?data:entry?.data;
 const legend=candidateLegend.filter(item=>runs.includes(item.combo.combo_key));
 const props={state:tab==='lines'||tab==='global'?{...activeState,session}:activeState,navigate,legend,api};
 const coverage=tab==='deep-dive'&&active&&'meta' in active?active.meta.cohorts:data?.meta.cohorts;
 const retryTab=()=>setCache(previous=>{const next={...previous};delete next[cacheKey];return next;});
 const retryAgreement=()=>setAgreementCache(previous=>{const next={...previous};delete next[runsKey];return next;});
 const tabFailure=entry?.error?<Failure error={entry.error} runId={runId} navigate={navigate} retry={retryTab}/>:undefined;
 const loadingTab=<p role="status">Loading {tabs.find(item=>item.id===tab)?.label}…</p>;
 const lineView=data&&tab==='lines'&&<LineView {...props} meta={data.meta} codes={reports?.codes??[]}
  data={entry?.data as CompareLines|CompareAllLines|undefined}
  agreement={agreement?.data}
  agreementFailure={agreement?.error?<Failure error={agreement.error} runId={runId} navigate={navigate} retry={retryAgreement}/>:undefined}
  fallback={tabFailure??(session?loadingTab:<p>No sessions available</p>)}/>;

 const globalView=data&&tab==='global'&&<GlobalView {...props} meta={data.meta}
  data={entry?.data as CompareGlobals|undefined} fallback={tabFailure??loadingTab}/>;

 return <section className="compare-app">{data&&<ComparisonHeader key={runsKey} api={api} data={data.meta} run={run?.run_id===runId?run:undefined} runId={runId} navigate={navigate} legend={legend} cohorts={coverage}/>}
 {pick}
 {data?<>
 <div role="tablist" aria-label="Compare screens">{tabs.map((item,index)=><button key={item.id} ref={node=>{tabRefs.current[index]=node;}} type="button" role="tab" id={`compare-tab-${item.id}`} aria-selected={tab===item.id} aria-controls="compare-panel" tabIndex={tab===item.id?0:-1} onClick={()=>navigate({...activeState,tab:item.id})} onKeyDown={event=>{
  let next:number;if(event.key==='ArrowRight')next=(index+1)%tabs.length;else if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;
  event.preventDefault();tabRefs.current[next]?.focus();navigate({...activeState,tab:tabs[next].id});
 }}>{item.label}</button>)}</div>
 <CodeLegend codes={reports?.codes??[]}/>
 <div role="tabpanel" id="compare-panel" aria-labelledby={`compare-tab-${tab}`} tabIndex={0}>{lineView||globalView||tabFailure||(tab==='overview'&&active?<Overview {...props} meta={data.meta} data={active as Report}/>:!active?loadingTab:tab==='deep-dive'?<DeepDive {...props} meta={data.meta} codes={reports?.codes??[]} data={active as Report}/>:tab==='more-analysis'?<MoreAnalysis {...props} meta={data.meta} data={active as Report}/>:<ReportView report={active as Report} legend={legend} state={activeState} navigate={navigate}/>)}</div></>:cohort?.error?<Failure error={cohort.error} runId={runId} navigate={navigate} retry={retryOverview}/>:<p role="status">Loading Compare…</p>}</section>;
}
