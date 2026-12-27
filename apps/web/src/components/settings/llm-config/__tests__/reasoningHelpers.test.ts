/**
 * Pure unit tests for the reasoning coherence helpers the admin dialog uses to
 * keep `form.reasoning_effort` valid for the selected model. Frontend twin of
 * ``apps/api/tests/unit/domains/llm_config/test_reasoning_validation.py``.
 *
 * What this file stopped testing (ADR-245): a cross-product of four stored
 * SHAPES against four widget types. There is one shape now. What can still be
 * wrong is a level the model does not offer, a budget a level-based family
 * cannot express, or one outside the published range — and the regression that
 * motivated the original file is still here, generalised: a value that fits the
 * previous model must not travel to a model that refuses it (prod 2026-08-14,
 * 422 on every save attempt).
 */
import { describe, expect, it } from 'vitest';

import type { ModelCapabilities, ReasoningEffortValue } from '@/types/llm-config';
import {
  EMPTY_INTENT,
  formatReasoningValue,
  modelReasons,
  reasoningEffortAsServed,
  reasoningEffortMatchesModel,
  reasoningIsActive,
  withBudget,
  withExclude,
  withLevel,
} from '../reasoningHelpers';

/** Minimal caps stub: the helpers read only the resolved reasoning profile. */
function caps(partial: Partial<ModelCapabilities>): ModelCapabilities {
  return {
    reasoning_family: 'none',
    reasoning_levels: [],
    reasoning_can_disable: true,
    reasoning_supports_budget: false,
    reasoning_supports_exclude: false,
    reasoning_budget_range: null,
    ...partial,
  } as ModelCapabilities;
}

const LADDER = caps({
  reasoning_family: 'openai',
  reasoning_levels: ['none', 'low', 'medium', 'high', 'xhigh'],
});

const BUDGETED = caps({
  reasoning_family: 'anthropic_budget',
  reasoning_levels: ['none', 'low', 'medium', 'high'],
  reasoning_supports_budget: true,
  reasoning_budget_range: { min: 1024, max: 128000 },
});

describe('withLevel / withBudget / withExclude', () => {
  it('never mutate the intent they are given', () => {
    const before = { ...EMPTY_INTENT };
    withLevel(EMPTY_INTENT, 'high');
    withBudget(EMPTY_INTENT, 8192);
    withExclude(EMPTY_INTENT, true);
    expect(EMPTY_INTENT).toEqual(before);
  });

  it('change one field and keep the others', () => {
    const intent = withExclude(withBudget(withLevel(EMPTY_INTENT, 'high'), 8192), true);
    expect(intent).toEqual({ level: 'high', budget_tokens: 8192, exclude_from_output: true });
  });
});

describe('modelReasons', () => {
  it('is false for a model with an empty ladder, and for an unknown one', () => {
    expect(modelReasons(caps({}))).toBe(false);
    expect(modelReasons(undefined)).toBe(false);
    expect(modelReasons(LADDER)).toBe(true);
  });
});

describe('reasoningEffortMatchesModel', () => {
  it('null is valid for every model, reasoning or not', () => {
    expect(reasoningEffortMatchesModel(null, caps({}))).toBe(true);
    expect(reasoningEffortMatchesModel(undefined, LADDER)).toBe(true);
    expect(reasoningEffortMatchesModel(null, undefined)).toBe(true);
  });

  it('refuses any intent on a model that does not reason', () => {
    expect(reasoningEffortMatchesModel(withLevel(EMPTY_INTENT, 'low'), caps({}))).toBe(false);
  });

  it('accepts a level on the ladder and refuses one that is off it', () => {
    expect(reasoningEffortMatchesModel(withLevel(EMPTY_INTENT, 'high'), LADDER)).toBe(true);
    expect(reasoningEffortMatchesModel(withLevel(EMPTY_INTENT, 'minimal'), LADDER)).toBe(false);
  });

  it('always accepts provider_default on a reasoning model', () => {
    expect(reasoningEffortMatchesModel(EMPTY_INTENT, LADDER)).toBe(true);
  });

  it('refuses a budget the family cannot express', () => {
    expect(reasoningEffortMatchesModel(withBudget(EMPTY_INTENT, 8192), LADDER)).toBe(false);
    expect(reasoningEffortMatchesModel(withBudget(EMPTY_INTENT, 8192), BUDGETED)).toBe(true);
  });

  it('refuses a budget outside the published range', () => {
    expect(reasoningEffortMatchesModel(withBudget(EMPTY_INTENT, 1023), BUDGETED)).toBe(false);
    expect(reasoningEffortMatchesModel(withBudget(EMPTY_INTENT, 128001), BUDGETED)).toBe(false);
    expect(reasoningEffortMatchesModel(withBudget(EMPTY_INTENT, 1024), BUDGETED)).toBe(true);
  });

  it('refuses exclude_from_output where it would never reach the provider', () => {
    expect(reasoningEffortMatchesModel(withExclude(EMPTY_INTENT, true), LADDER)).toBe(false);
    const gemini = caps({
      reasoning_family: 'gemini_level',
      reasoning_levels: ['low', 'medium', 'high'],
      reasoning_supports_exclude: true,
    });
    expect(reasoningEffortMatchesModel(withExclude(EMPTY_INTENT, true), gemini)).toBe(true);
  });

  it('proves nothing for an unknown model, so keeps nothing', () => {
    expect(reasoningEffortMatchesModel(withLevel(EMPTY_INTENT, 'low'), undefined)).toBe(false);
  });
});

// The three profiles below are what `GET /llm-config/metadata` publishes for
// real models (read 2026-12-22): `reasoning_applied_levels` is the runtime's
// own coercion, so no case here states a rule the page would have to hold.

/** `claude-sonnet-5-6`: thinking cannot be switched off. */
const ALWAYS_ON = caps({
  reasoning_family: 'anthropic_adaptive_display',
  reasoning_levels: ['low', 'medium', 'high', 'xhigh', 'max'],
  reasoning_can_disable: false,
  reasoning_supports_exclude: true,
  reasoning_applied_levels: {
    provider_default: 'provider_default',
    none: 'low',
    minimal: 'low',
    low: 'low',
    medium: 'medium',
    high: 'high',
    xhigh: 'xhigh',
    max: 'max',
  },
});

/** `deepseek-v4-flash`: a ladder with gaps. */
const GAPPED = caps({
  reasoning_family: 'deepseek_toggle',
  reasoning_levels: ['none', 'low', 'high', 'max'],
  reasoning_applied_levels: {
    provider_default: 'provider_default',
    none: 'none',
    minimal: 'low',
    low: 'low',
    medium: 'high',
    high: 'high',
    xhigh: 'max',
    max: 'max',
  },
});

/** `qwen3.8-max`: levels and a token budget. */
const WITH_BUDGET = caps({
  reasoning_family: 'qwen_toggle_budget',
  reasoning_levels: ['none', 'minimal', 'low', 'medium', 'high'],
  reasoning_supports_budget: true,
  reasoning_budget_range: { min: 0, max: 32768 },
  reasoning_applied_levels: {
    provider_default: 'provider_default',
    none: 'none',
    minimal: 'minimal',
    low: 'low',
    medium: 'medium',
    high: 'high',
    xhigh: 'high',
    max: 'high',
  },
});

describe('reasoningEffortAsServed', () => {
  it('keeps an intent the model serves as asked', () => {
    const asked: ReasoningEffortValue = withLevel(EMPTY_INTENT, 'high');
    expect(reasoningEffortAsServed(asked, ALWAYS_ON)).toEqual(asked);
  });

  it('gives a slot asking for no thinking the cheapest depth of a model that cannot stop', () => {
    // The admin screen, 2026-12-22: a slot moved to such a model kept « none »,
    // which the dropdown could not show and the model never ran.
    expect(reasoningEffortAsServed(withLevel(EMPTY_INTENT, 'none'), ALWAYS_ON)).toEqual(
      withLevel(EMPTY_INTENT, 'low')
    );
  });

  it('reads a level the ladder lacks as the server does', () => {
    expect(reasoningEffortAsServed(withLevel(EMPTY_INTENT, 'medium'), GAPPED)?.level).toBe('high');
    expect(reasoningEffortAsServed(withLevel(EMPTY_INTENT, 'xhigh'), WITH_BUDGET)?.level).toBe(
      'high'
    );
  });

  it('keeps a budget where the family expresses one, and drops it elsewhere', () => {
    const asked = withBudget(withLevel(EMPTY_INTENT, 'xhigh'), 8192);
    expect(reasoningEffortAsServed(asked, WITH_BUDGET)).toEqual({
      level: 'high',
      budget_tokens: 8192,
      exclude_from_output: false,
    });
    expect(reasoningEffortAsServed(asked, ALWAYS_ON)).toEqual(withLevel(EMPTY_INTENT, 'xhigh'));
  });

  it('keeps a budget outside the range: the widget shows it with its bounds', () => {
    const asked = withBudget(withLevel(EMPTY_INTENT, 'high'), 999_999);
    expect(reasoningEffortAsServed(asked, WITH_BUDGET)).toEqual(asked);
  });

  it('keeps the flag only where it reaches the provider', () => {
    const asked = withExclude(withLevel(EMPTY_INTENT, 'high'), true);
    expect(reasoningEffortAsServed(asked, ALWAYS_ON)).toEqual(asked);
    expect(reasoningEffortAsServed(asked, GAPPED)).toEqual(withLevel(EMPTY_INTENT, 'high'));
  });

  it('asks nothing of a model that does not reason, and proves nothing for an unknown one', () => {
    expect(reasoningEffortAsServed(withLevel(EMPTY_INTENT, 'low'), caps({}))).toBeNull();
    expect(reasoningEffortAsServed(withLevel(EMPTY_INTENT, 'low'), undefined)).toBeNull();
  });

  it('leaves « nothing asked » as it is', () => {
    expect(reasoningEffortAsServed(null, ALWAYS_ON)).toBeNull();
  });

  it('keeps only what the ladder proves when the answer carries no map', () => {
    // A page open across a deployment may read an answer older than itself.
    const offered = withLevel(EMPTY_INTENT, 'high');
    expect(reasoningEffortAsServed(offered, LADDER)).toEqual(offered);
    expect(reasoningEffortAsServed(withLevel(EMPTY_INTENT, 'max'), LADDER)).toBeNull();
    expect(reasoningEffortAsServed(withBudget(EMPTY_INTENT, 4096), BUDGETED)).toEqual(
      withBudget(EMPTY_INTENT, 4096)
    );
  });
});

describe('reasoningIsActive', () => {
  it('is false for absent, none, and a bare provider_default', () => {
    expect(reasoningIsActive(null)).toBe(false);
    expect(reasoningIsActive(undefined)).toBe(false);
    expect(reasoningIsActive(withLevel(EMPTY_INTENT, 'none'))).toBe(false);
    expect(reasoningIsActive(EMPTY_INTENT)).toBe(false);
  });

  it('is true for any depth, and for a budget asked without a depth', () => {
    expect(reasoningIsActive(withLevel(EMPTY_INTENT, 'minimal'))).toBe(true);
    expect(reasoningIsActive(withLevel(EMPTY_INTENT, 'max'))).toBe(true);
    expect(reasoningIsActive(withBudget(EMPTY_INTENT, 8192))).toBe(true);
  });

  it('is false for an explicit zero budget with no depth', () => {
    expect(reasoningIsActive(withBudget(EMPTY_INTENT, 0))).toBe(false);
  });
});

describe('formatReasoningValue', () => {
  it('renders the tile badge without inventing a value', () => {
    expect(formatReasoningValue(null)).toBe('-');
    expect(formatReasoningValue(EMPTY_INTENT)).toBe('auto');
    expect(formatReasoningValue(withLevel(EMPTY_INTENT, 'high'))).toBe('high');
    expect(formatReasoningValue(withBudget(EMPTY_INTENT, 8192))).toBe('8192t');
    expect(formatReasoningValue(withBudget(withLevel(EMPTY_INTENT, 'low'), 2048))).toBe(
      'low/2048t'
    );
  });
});
