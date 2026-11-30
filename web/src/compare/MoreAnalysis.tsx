import type { Report } from './report/types';
import type { CompareTabProps } from './compareTypes';
import { ReportView } from './report/ReportView';

/** More analysis: the `analysis` report; its optional sections are collapsed by the report itself. */
export function MoreAnalysis({data,state,navigate,legend}:CompareTabProps<Report>) {
 return <ReportView report={data} legend={legend} state={state} navigate={navigate}/>;
}
