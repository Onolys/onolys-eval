import { MAX_UNITS } from './constants';
import type { Combo, ModelOption, Options, Selection } from './api';

/** Client mirror of backend matrix.py (validate_selection / plan count). Server stays authoritative;
 * both are tested against fixtures/selection_cases.json. */
export type ModelMap = Record<string, Record<string, string[]>>;
export const tooLargeMessage = (count: number) => `Run has ${count} units; the maximum is ${MAX_UNITS}. Remove sessions, combos or repeats.`;
export const comboKey = (c: Combo) => `${c.model}/${c.tier}/${c.effort}`;
export const modelMap = (models: ModelOption[]): ModelMap => Object.fromEntries(models.map(m => [m.id, Object.fromEntries(m.tiers.map(t => [t.id, t.efforts]))]));

export type Validation = { combos: Combo[]; dropped: Combo[]; error?: undefined } | { error: string };

export function validateSelection(models: ModelMap, selection: Selection): Validation {
  const { models: selModels, tiers: selTiers, efforts: selEfforts } = selection;
  const owner: Record<string, string> = {};
  for (const [m, tiers] of Object.entries(models)) for (const t of Object.keys(tiers)) owner[t] = m;
  const known = new Set(Object.values(models).flatMap(tiers => Object.values(tiers).flat()));
  for (const m of selModels) if (!(m in models)) return { error: `Unknown model '${m}'.` };
  for (const t of selTiers) if (!(t in owner)) return { error: `Unknown tier '${t}'.` };
  for (const e of selEfforts) if (!known.has(e)) return { error: `Unknown effort '${e}'.` };
  for (const m of selModels) if (!selTiers.some(t => owner[t] === m)) return { error: `Model '${m}' has no selected tier.` };
  for (const t of selTiers) if (!selModels.includes(owner[t])) return { error: `Tier '${t}' belongs to model '${owner[t]}', which is not selected.` };
  if (selTiers.length) for (const e of selEfforts) if (!selTiers.some(t => models[owner[t]][t].includes(e))) return { error: `Effort '${e}' is not supported by any selected tier.` };
  const combos: Combo[] = [], dropped: Combo[] = [];
  for (const m of selModels) for (const t of selTiers) {
    if (owner[t] !== m) continue;
    for (const e of selEfforts) (models[m][t].includes(e) ? combos : dropped).push({ model: m, tier: t, effort: e });
  }
  if (!combos.length) return { error: 'Selection has no valid model, tier and effort combination.' };
  return { combos, dropped };
}

export interface Plan { units: number; engines: number; combos: number; sessions: number; repeats: number }
export function planCount(sessions: number, engines: string[], combos: number, repeats: number): Plan {
  return { units: sessions * engines.length * combos * repeats, engines: engines.length, combos, sessions, repeats };
}
export const countText = (p: Plan) => `${p.units} units = ${p.sessions} sessions x ${p.engines} engines x ${p.combos} combos x ${p.repeats} repeats`;
export const skippedText = (dropped: Combo[]) => dropped.map(c => `skipped: ${c.tier} has no ${c.effort}`);

/** Tiers offered for the selected models, and the union of their efforts (in catalog order). */
export const tiersFor = (models: ModelOption[], selected: string[]) => models.filter(m => selected.includes(m.id)).flatMap(m => m.tiers.map(t => ({ ...t, model: m.id })));
export const effortsFor = (models: ModelOption[], tiers: string[]) => {
  const out: string[] = [];
  for (const t of models.flatMap(m => m.tiers)) if (tiers.includes(t.id)) for (const e of t.efforts) if (!out.includes(e)) out.push(e);
  return out;
};

export function modelChoices(options: Pick<Options, 'engines' | 'models'> | undefined, engineIds: string[]) {
  const kinds = new Set(options?.engines.filter(engine => engineIds.includes(engine.id)).map(engine => engine.model_kind));
  const mixed = kinds.size > 1;
  const models = (options?.models ?? []).filter(model => kinds.size === 0 || (!mixed && kinds.has(model.kind)));
  return { mixed, models };
}

export function restrictSelection(allowedModels: ModelOption[], selection: Selection): Selection {
  const models = selection.models.filter(id => allowedModels.some(model => model.id === id));
  const availableTiers = tiersFor(allowedModels, models);
  const tiers = selection.tiers.filter(id => availableTiers.some(tier => tier.id === id));
  const availableEfforts = effortsFor(allowedModels, tiers);
  const efforts = selection.efforts.filter(id => availableEfforts.includes(id));
  return { models, tiers, efforts };
}
