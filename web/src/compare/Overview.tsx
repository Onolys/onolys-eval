import type { Report } from './report/types';
import type { CompareTabProps } from './compareTypes';
import { ReportView } from './report/ReportView';

/** Overview: the `overview` report (leaderboard, verdict, collapsed heatmap) drawn by ReportView. */
export function Overview({data,state,navigate,legend,runId}:CompareTabProps<Report>) {
 return <ReportView report={data} legend={legend} runId={runId} state={state} navigate={navigate}/>;
}
