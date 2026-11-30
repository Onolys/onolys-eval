import type { AnchorHTMLAttributes, MouseEvent, ReactNode } from 'react';
import type { RunSummary } from '../api';
import { buildCompareUrl, type CompareUrlState } from './compareUrl';
export type CompareNavigate = (state: CompareUrlState, replace?: boolean) => void;
export function EvalLink({ state, navigate, children, ...props }: { state: CompareUrlState; navigate: CompareNavigate; children: ReactNode } & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
 const href = buildCompareUrl(state, window.location.search);
 const activate = (event: MouseEvent<HTMLAnchorElement>) => {
  if (event.button === 0 && !event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey) { event.preventDefault(); navigate(state); }
 };
 return <a {...props} href={href} onClick={activate}>{children}</a>;
}
export function CompareLink({ run, navigate, ...props }: { run: Pick<RunSummary,'run_id'>; navigate: CompareNavigate } & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href' | 'children'>) {
 return <EvalLink state={{runs:[run.run_id],view:'compare',tab:'overview'}} navigate={navigate} {...props}>Compare</EvalLink>;
}
