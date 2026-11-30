import { describe, expect, it } from 'vitest';
import fixture from '../../fixtures/selection_cases.json';
import type { EngineOption, ModelOption, Selection } from './api';
import { comboKey, countText, modelChoices, planCount, restrictSelection, tooLargeMessage, validateSelection } from './matrix';
import { MAX_UNITS } from './constants';

type Case = { name: string; selection: Selection; engines: string[]; sessions: number; repeats: number; expect: { error?: string; combos?: string[]; dropped?: string[]; units?: number } };

describe('client selection planning matches the shared server fixture', () => {
  it.each(fixture.cases as Case[])('$name', c => {
    const result = validateSelection(fixture.models, c.selection);
    const plan = result.error === undefined ? planCount(c.sessions, c.engines, result.combos.length, c.repeats) : undefined;
    if (result.error === undefined && plan && plan.units > MAX_UNITS) { expect(tooLargeMessage(plan.units)).toBe(c.expect.error); return; }
    if (c.expect.error) { expect(result.error).toBe(c.expect.error); return; }
    expect(result.error).toBeUndefined();
    if (result.error !== undefined) return;
    expect(result.combos.map(comboKey)).toEqual(c.expect.combos);
    expect(result.dropped.map(comboKey)).toEqual(c.expect.dropped);
    expect(plan?.units).toBe(c.expect.units);
  });
  it('formats the count text', () => {
    expect(countText(planCount(2, ['miti', 'oneshot-single'], 2, 3))).toBe('24 units = 2 sessions x 2 engines x 2 combos x 3 repeats');
  });
});

describe('engine and model kind compatibility', () => {
  const engines: EngineOption[] = [
    { id: 'miti', engine: 'miti', label: 'MITI', prod: true, model_kind: 'chat' },
    { id: 'oneshot-single', engine: 'oneshot-single', label: 'One-shot single', prod: false, model_kind: 'chat' },
    { id: 'miti-jev', engine: 'miti-jev', label: 'MITI Jev', prod: false, model_kind: 'classifier' },
  ];
  const models: ModelOption[] = [
    { id: 'claude', label: 'Claude', kind: 'chat', context_tokens: 1000, max_output_tokens: 100, tiers: [{ id: 'sonnet', efforts: ['none', 'low'], default_effort: 'low' }] },
    { id: 'typesafe', label: 'TypeSafe', kind: 'classifier', context_tokens: 1000, max_output_tokens: 100, tiers: [{ id: 'jev', efforts: ['none'], default_effort: 'none' }] },
  ];

  it.each([
    { engineIds: [], mixed: false, modelIds: ['claude', 'typesafe'] },
    { engineIds: ['miti', 'oneshot-single'], mixed: false, modelIds: ['claude'] },
    { engineIds: ['miti-jev'], mixed: false, modelIds: ['typesafe'] },
    { engineIds: ['miti', 'miti-jev'], mixed: true, modelIds: [] },
  ])('offers $modelIds for $engineIds', ({ engineIds, mixed, modelIds }) => {
    const choices = modelChoices({ engines, models }, engineIds);
    expect(choices.mixed).toBe(mixed);
    expect(choices.models.map(model => model.id)).toEqual(modelIds);
  });

  it('keeps the compatible model, tier and shared effort when the engine kind changes', () => {
    const choices = modelChoices({ engines, models }, ['miti-jev']);
    const selection = { models: ['claude', 'typesafe'], tiers: ['sonnet', 'jev'], efforts: ['none', 'low'] };
    expect(restrictSelection(choices.models, selection)).toEqual({ models: ['typesafe'], tiers: ['jev'], efforts: ['none'] });
  });
});
