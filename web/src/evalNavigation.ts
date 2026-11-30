import { buildCompareUrl, type CompareUrlState } from './compare/compareUrl';

/** Query navigation shared by run links and Compare drill-downs. */
export function navigateEval(state: CompareUrlState) {
  const url = new URL(window.location.href);
  url.search = buildCompareUrl(state, url.searchParams);
  window.history.pushState({}, '', url);
  window.dispatchEvent(new PopStateEvent('popstate'));
}
