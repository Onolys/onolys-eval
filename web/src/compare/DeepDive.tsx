import { ReasoningRollup } from './charts/ReasoningRollup';
import type { CompareTabProps } from './compareTypes';
import { failedCombos } from './failedCombos';
import { ReportView } from './report/ReportView';
import type { ReportCode } from './compareApi';
import type { Report } from './report/types';
import './deepDive.css';

/** Deep dive report with its on-demand reasoning roll-up. */
export function DeepDive(props:CompareTabProps<Report>&{codes:ReportCode[]}) {
 const {data,meta,legend,state,navigate,runId,api,codes:legendCodes}=props;
 const selected=state.combos?.length?state.combos:data.meta.combos.map(combo=>combo.combo_key);
 const failedAll=new Set(failedCombos(meta).filter(item=>item.all).map(item=>item.combo_key));
 const shown=selected.filter(key=>!failedAll.has(key)&&data.meta.combos.some(combo=>combo.combo_key===key));
 const letter=(key:string)=>legend.find(item=>item.combo.combo_key===key)?.letter??key;
 const rows=data.sections.flatMap(section=>section.rows);
 // The roll-up lists the evaluation's count codes (from `/reports`); `none` and `multi` are line-view buckets with no reasoning.
 const codes=legendCodes.map(code=>code.id).filter(id=>id!=='none'&&id!=='multi');
 const rationaleCounts:Record<string,Record<string,number>>={};
 for(const row of rows)if(row.metric==='rationale_count'&&row.item)(rationaleCounts[row.item]??={})[row.combo]=row.value??0;
 if(!meta.has_human)return <div className="deep-dive"><h2>Deep dive</h2><p>no human reference</p></div>;
 return <div className="deep-dive"><ReportView report={data} legend={legend} runId={runId} state={state} navigate={navigate}
  footer={<ReasoningRollup codes={codes} rationaleCounts={rationaleCounts} combos={shown} letter={letter} api={api} runId={runId} selected={selected} labels={meta.session_labels}/>}/></div>;
}
