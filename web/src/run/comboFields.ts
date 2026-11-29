import type { RunSummary } from '../api';

/** Model, tier and effort from the saved selection and immutable route snapshot. */
export function comboFields(run: RunSummary, key?: string | null) {
  const index = key ? run.combo_keys?.indexOf(key) : -1;
  const combo = index >= 0 ? run.combos?.[index] : undefined;
  const snapshot = (key ? run.resolved_combos?.[key] : undefined) as { route?: Record<string, unknown> } | undefined;
  const route = snapshot?.route;
  const extra = route?.extra_params as Record<string, unknown> | undefined;
  const string = (value: unknown) => typeof value === 'string' ? value : '';
  return {
    model: combo?.model || string(route?.litellm_id),
    tier: combo?.tier || '',
    effort: combo?.effort || string(extra?.reasoning_effort),
  };
}
