import type { EvalApi } from '../api';
import type { CompareCombo } from './compareApi';
import type { ReportMeta } from './report/types';
import type { CompareUrlState } from './compareUrl';
import type { CompareNavigate } from './CompareLink';
export interface ComboLegendEntry { letter:string; index?:number; label:string; combo:CompareCombo }
/** Tab components render their projection; shell owns fetch, cache and URL navigation. */
export interface CompareTabProps<T> {
 data:T;
 meta:ReportMeta;
 state:CompareUrlState;
 navigate:CompareNavigate;
 legend:ComboLegendEntry[];
 api:EvalApi;
}
