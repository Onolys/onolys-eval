import { ReasoningRollup } from './charts/ReasoningRollup';
import type { CompareTabProps } from './compareTypes';
import { failedCombos } from './failedCombos';
import { ReportView } from './report/ReportView';
import type { Report } from './report/types';
import './deepDive.css';

/** Deep dive report with its on-demand reasoning roll-up. */
export function DeepDive(props:CompareTabProps<Report>) {
 const {data,meta,legend,state,navigate,runId,api}=props;
 const selected=state.combos?.length?state.combos:data.meta.combos.map(combo=>combo.combo_key);
 const failedAll=new Set(failedCombos(meta).filter(item=>item.all).map(item=>item.combo_key));
 const shown=selected.filter(key=>!failedAll.has(key)&&data.meta.combos.some(combo=>combo.combo_key===key));
 const letter=(key:string)=>legend.find(item=>item.combo.combo_key===key)?.letter??key;
 const rows=data.sections.flatMap(section=>section.rows);
 const miss=rows.filter(row=>row.metric==='item_miss'&&row.item&&row.extra.kind==='count');
 const codes=[...new Set(miss.map(row=>row.item as string))];
 const human=Object.fromEntries(miss.map(row=>[row.item as string,row.extra.paired_human as {value:number|null;n:number;na:{reason:string}|null}]));
 const rationaleCounts:Record<string,Record<string,number>>={};
 for(const row of rows)if(row.metric==='rationale_count'&&row.item)(rationaleCounts[row.item]??={})[row.combo]=row.value??0;
 if(!meta.has_human)return <div className="deep-dive"><h2>Deep dive</h2><p>no human reference</p></div>;
 return <div className="deep-dive"><ReportView report={data} legend={legend} runId={runId} state={state} navigate={navigate}
  footer={<ReasoningRollup codes={codes} human={human} rationaleCounts={rationaleCounts} combos={shown} letter={letter} api={api} runId={runId} selected={selected} labels={meta.session_labels}/>}/></div>;
}
