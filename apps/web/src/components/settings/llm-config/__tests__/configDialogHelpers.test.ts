/**
 * configDialogHelpers — unit tests (audit F011).
 *
 * Complements the RTL characterization of AdminLLMConfigSection: these cover
 * the pure decision logic that jsdom cannot conveniently drive through Radix
 * widgets — provider/model switch semantics, the override diff builder, model
 * gating and sampling visibility.
 */

import { describe, it, expect } from 'vitest';

import {
  budgetThatApplies,
  buildConfigUpdate,
  computeAvailableModels,
  exceededOutputCap,
  findModelCapabilities,
  formAfterModelChange,
  formAfterProviderChange,
  formAsShown,
  formForSave,
  formFromConfig,
  isAnthropicThinkingActive,
  isFieldModified,
  modelIsOfKind,
  modelMatchesRequirements,
  offeredProviders,
  parseProviderConfig,
  reasoningThatRuns,
  resolveTtsProvider,
  samplingVisibility,
  stableStringify,
  structuredErrorDetail,
  ttsConfigAfterModelChange,
  voiceCatalogueRequest,
} from '../configDialogHelpers';
import type {
  LLMAgentConfig,
  LLMTypeConfig,
  ModelCapabilities,
  ProviderModelsMetadata,
  ReasoningIntentValue,
} from '@/types/llm-config';

/** One stored shape for every provider (ADR-245). */
const HIGH: ReasoningIntentValue = {
  level: 'high',
  budget_tokens: null,
  exclude_from_output: false,
};
const LOW: ReasoningIntentValue = { ...HIGH, level: 'low' };

function caps(overrides: Partial<ModelCapabilities> = {}): ModelCapabilities {
  return {
    model_id: 'm1',
    kind: 'chat',
    max_output_tokens: 4096,
    vouched_max_output_tokens: null,
    supports_tools: true,
    supports_structured_output: true,
    supports_vision: true,
    is_reasoning_model: false,
    reasoning_family: 'none',
    reasoning_levels: [],
    reasoning_can_disable: true,
    reasoning_supports_budget: false,
    reasoning_supports_exclude: false,
    reasoning_budget_range: null,
    reasoning_doc_i18n_key: null,
    supports_temperature: true,
    supports_top_p: true,
    supports_frequency_penalty: true,
    supports_presence_penalty: true,
    cost_input: null,
    cost_output: null,
    ...overrides,
  };
}

/** A second model that reasons, for the model-switch cases. */
const LADDER_CAPS = caps({
  model_id: 'm2',
  is_reasoning_model: true,
  reasoning_family: 'openai',
  reasoning_levels: ['none', 'low', 'medium', 'high'],
  reasoning_applied_levels: {
    provider_default: 'provider_default',
    none: 'none',
    minimal: 'low',
    low: 'low',
    medium: 'medium',
    high: 'high',
    xhigh: 'high',
    max: 'high',
  },
});

const NONE: ReasoningIntentValue = { ...HIGH, level: 'none' };

/** What the server publishes for `claude-sonnet-5-6`: thinking cannot be switched off. */
const ALWAYS_ON_CAPS = caps({
  model_id: 'always-on',
  is_reasoning_model: true,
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

function agentCfg(overrides: Partial<LLMAgentConfig> = {}): LLMAgentConfig {
  return {
    provider: 'openai',
    provider_config: '',
    model: 'm1',
    temperature: 0.7,
    top_p: 1,
    frequency_penalty: 0,
    presence_penalty: 0,
    max_tokens: 1000,
    timeout_seconds: null,
    reasoning_effort: null,
    context_window: null,
    ...overrides,
  };
}

function typeConfig(
  effective: Partial<LLMAgentConfig> = {},
  defaults: Partial<LLMAgentConfig> = {},
  requiredKind: LLMTypeConfig['info']['required_kind'] = 'chat'
): LLMTypeConfig {
  return {
    llm_type: 'router',
    info: {
      llm_type: 'router',
      display_name: 'Router',
      category: 'pipeline',
      description_key: 'desc.router',
      required_capabilities: [],
      power_tier: null,
      required_kind: requiredKind,
    },
    effective: agentCfg(effective),
    overrides: {},
    defaults: agentCfg(defaults),
    is_overridden: false,
  };
}

// A stored budget outlives the model it was chosen for: production
// 2026-10-18, 200 000 kept on a model the catalogue vouches caps at 128 000,
// every call refused. The screen warns against the figure the request is held
// to — the VOUCHED cap, never the raw column a row nobody curated defaults.
describe('exceededOutputCap', () => {
  it('names the cap a budget above it exceeds', () => {
    expect(exceededOutputCap(200_000, caps({ vouched_max_output_tokens: 128_000 }))).toBe(128_000);
  });

  it('says nothing for a budget at or below the cap', () => {
    const capped = caps({ vouched_max_output_tokens: 128_000 });
    expect(exceededOutputCap(128_000, capped)).toBeNull();
    expect(exceededOutputCap(5_000, capped)).toBeNull();
  });

  it('says nothing where nobody vouched for a cap, whatever the raw column holds', () => {
    // max_output_tokens 4 096 is the column default of an uncurated row.
    expect(exceededOutputCap(200_000, caps({ vouched_max_output_tokens: null }))).toBeNull();
  });

  it('says nothing without a budget or without the model in the catalogue', () => {
    expect(exceededOutputCap(null, caps({ vouched_max_output_tokens: 128_000 }))).toBeNull();
    expect(exceededOutputCap(200_000, undefined)).toBeNull();
  });
});

describe('budgetThatApplies', () => {
  it('is the field when it holds a value', () => {
    expect(budgetThatApplies({ max_tokens: 2_000 }, typeConfig({}, { max_tokens: 9_000 }))).toBe(
      2_000
    );
  });

  it('is the slot default once the field is cleared, as the save will apply it', () => {
    expect(budgetThatApplies({ max_tokens: null }, typeConfig({}, { max_tokens: 9_000 }))).toBe(
      9_000
    );
  });
});

describe('parseProviderConfig', () => {
  it('native decisions never serialize inherited generative parameters', () => {
    const config = typeConfig({}, {}, 'decision');
    const form = {
      ...formFromConfig(config),
      provider: 'typesafe',
      model: 'jev-1.13.0',
      temperature: 0.2,
      max_tokens: 900,
      context_window: 10000,
      reasoning_effort: HIGH,
      timeout_seconds: 2,
    };
    expect(buildConfigUpdate(config, form, {})).toEqual({
      provider: 'typesafe',
      model: 'jev-1.13.0',
      timeout_seconds: 2,
    });
  });
  it('returns {} for empty, malformed or non-object payloads', () => {
    expect(parseProviderConfig(null)).toEqual({});
    expect(parseProviderConfig('')).toEqual({});
    expect(parseProviderConfig('not json')).toEqual({});
    expect(parseProviderConfig('[1,2]')).toEqual({});
  });

  it('parses a valid blob', () => {
    expect(parseProviderConfig('{"rate":"+10%"}')).toEqual({ rate: '+10%' });
  });
});

describe('stableStringify', () => {
  it('is key-order independent (two levels deep)', () => {
    const a = stableStringify({ voice_male: 'x', voice_settings: { style: 1, stability: 0.2 } });
    const b = stableStringify({
      voice_settings: { stability: 0.2, style: 1 },
      voice_male: 'x',
    });
    expect(a).toBe(b);
  });
});

describe('resolveTtsProvider', () => {
  it('returns null for non-TTS types and unsupported providers', () => {
    expect(resolveTtsProvider(false, 'edge')).toBeNull();
    expect(resolveTtsProvider(true, 'anthropic')).toBeNull();
    expect(resolveTtsProvider(true, null)).toBeNull();
  });

  it('returns the provider for every engine the voice catalogue serves', () => {
    expect(resolveTtsProvider(true, 'edge')).toBe('edge');
    expect(resolveTtsProvider(true, 'openai')).toBe('openai');
    expect(resolveTtsProvider(true, 'elevenlabs')).toBe('elevenlabs');
    // Gemini's static voices and Fish Audio's live ones had no picker (ADR-345).
    expect(resolveTtsProvider(true, 'gemini')).toBe('gemini');
    expect(resolveTtsProvider(true, 'fishaudio')).toBe('fishaudio');
    // The instance's own Ollama server reads aloud too (ADR-267 amendment 2026-12-04).
    expect(resolveTtsProvider(true, 'ollama')).toBe('ollama');
  });
});

describe('voiceCatalogueRequest', () => {
  it('asks a provider for its voices, and Ollama for those of the chosen model', () => {
    expect(voiceCatalogueRequest('openai', 'tts-1', [])).toEqual({ provider: 'openai' });
    // An Ollama voice list is the MODEL's: the model travels with the request.
    expect(voiceCatalogueRequest('ollama', 'phonon', ['phonon', 'other'])).toEqual({
      provider: 'ollama',
      model: 'phonon',
    });
  });

  it('lists nothing while there is nothing to list', () => {
    expect(voiceCatalogueRequest(null, 'tts-1', [])).toBeNull();
    // No model chosen yet: no server could say whose voices are meant.
    expect(voiceCatalogueRequest('ollama', null, ['phonon'])).toBeNull();
  });

  it('never asks the server about a name being typed', () => {
    // The server lists no speech model, so the model field is free text: every
    // prefix of « phonon » would be a refused request and a warning in the log.
    for (const typed of ['p', 'pho', 'phonon']) {
      expect(voiceCatalogueRequest('ollama', typed, [])).toBeNull();
    }
    // Listed under another name: still not the server's.
    expect(voiceCatalogueRequest('ollama', 'phonon', ['phonon:latest'])).toBeNull();
  });
});

describe('ttsConfigAfterModelChange', () => {
  it('forgets the voices of the former model on Ollama, and nothing elsewhere', () => {
    const tuned = { voice_male: 'Zoey', voice_female: 'Freya', speed: 1.2 };
    // The pickers list the NEW model's voices: a kept name would be saved unseen.
    expect(ttsConfigAfterModelChange('ollama', tuned)).toEqual({ speed: 1.2 });
    // Every other provider's models share their voices: the choice survives.
    expect(ttsConfigAfterModelChange('openai', tuned)).toBe(tuned);
    expect(ttsConfigAfterModelChange(null, tuned)).toBe(tuned);
  });
});

describe('form lifecycle', () => {
  it('formFromConfig copies the EFFECTIVE config', () => {
    const cfg = typeConfig({ temperature: 1.5, model: 'm2' });
    expect(formFromConfig(cfg)).toMatchObject({
      temperature: 1.5,
      model: 'm2',
      provider: 'openai',
    });
  });

  it('provider switch wipes model and reasoning_effort, keeps the rest', () => {
    const next = formAfterProviderChange(
      { provider: 'openai', model: 'm1', reasoning_effort: HIGH, temperature: 1.2 },
      'anthropic'
    );
    expect(next).toEqual({
      provider: 'anthropic',
      model: '',
      reasoning_effort: null,
      temperature: 1.2,
    });
  });

  it('model switch keeps what the slot asks, whatever the new model offers', () => {
    // It used to empty a level the new model lacks, which the server reads as
    // the slot's default level: one the model may lack just as much.
    const asked = { ...HIGH, level: 'xhigh' } as const;
    const next = formAfterModelChange(
      { provider: 'openai', model: 'm1', reasoning_effort: asked, temperature: 1.2 },
      'm2'
    );
    expect(next).toEqual({
      provider: 'openai',
      model: 'm2',
      reasoning_effort: asked,
      temperature: 1.2,
    });
  });
});

describe('formAsShown (a model shows only the levels it runs)', () => {
  it('shows a level the selected model offers as it is', () => {
    const form = { model: 'm2', reasoning_effort: HIGH };
    expect(formAsShown(form, LADDER_CAPS, NONE).reasoning_effort).toEqual(HIGH);
  });

  it('shows a level the selected model lacks at the one it runs', () => {
    const form = { model: 'm2', reasoning_effort: { ...HIGH, level: 'xhigh' } as const };
    expect(formAsShown(form, LADDER_CAPS, NONE).reasoning_effort).toEqual(HIGH);
  });

  it('shows a slot asking for no thinking at the cheapest depth of a model that cannot stop', () => {
    // The admin screen, 2026-12-22: the model changed, nothing else touched.
    const form = { model: 'always-on', reasoning_effort: NONE };
    expect(formAsShown(form, ALWAYS_ON_CAPS, NONE).reasoning_effort).toEqual({
      ...NONE,
      level: 'low',
    });
  });

  it('shows what a save would inherit when the form holds no level', () => {
    // After a provider switch, or a name typed: the slot default is what runs.
    const form = { model: 'always-on', reasoning_effort: null };
    expect(formAsShown(form, ALWAYS_ON_CAPS, NONE).reasoning_effort).toEqual({
      ...NONE,
      level: 'low',
    });
    expect(formAsShown(form, LADDER_CAPS, HIGH).reasoning_effort).toEqual(HIGH);
  });

  it('never loses the ask: a model that can stop shows « none » again', () => {
    const form = { model: 'always-on', reasoning_effort: NONE };
    const elsewhere = formAfterModelChange(form, 'm2');
    expect(formAsShown(elsewhere, LADDER_CAPS, NONE).reasoning_effort).toEqual(NONE);
  });

  it('leaves the form alone where the model does not reason, or is unknown', () => {
    const form = { model: 'm1', reasoning_effort: HIGH };
    expect(formAsShown(form, caps(), NONE)).toBe(form);
    expect(formAsShown(form, undefined, NONE)).toBe(form);
  });

  it('changes nothing else in the form', () => {
    const form = { model: 'always-on', reasoning_effort: NONE, temperature: 0.2, max_tokens: 9 };
    expect(formAsShown(form, ALWAYS_ON_CAPS, NONE)).toEqual({
      ...form,
      reasoning_effort: { ...NONE, level: 'low' },
    });
  });
});

describe('reasoningThatRuns (the card)', () => {
  it('reads a level the slot inherited as its model serves it', () => {
    const cfg = typeConfig({ model: 'always-on', reasoning_effort: NONE });
    expect(reasoningThatRuns(cfg, ALWAYS_ON_CAPS)).toEqual({ ...NONE, level: 'low' });
  });

  it('reads the stored level where nothing is known of the model', () => {
    const cfg = typeConfig({ reasoning_effort: HIGH });
    expect(reasoningThatRuns(cfg, undefined)).toEqual(HIGH);
    expect(reasoningThatRuns(cfg, caps())).toEqual(HIGH);
  });
});

describe('buildConfigUpdate', () => {
  it('can pin a writing budget equal to the environment and clear another override', () => {
    const defaults = {
      max_tokens: 3200,
      writing_input_tokens: 8000,
      writing_framing_tokens: 1024,
    };
    const config = typeConfig({ ...defaults, writing_input_tokens: 64000 }, defaults);
    config.llm_type = 'writing_assist';
    config.overrides = { writing_input_tokens: 64000 };
    const form = formFromConfig(config);

    expect(form.max_tokens).toBeNull();
    expect(form.writing_input_tokens).toBe(64000);
    expect(form.writing_framing_tokens).toBeNull();
    expect(
      buildConfigUpdate(
        config,
        { ...form, max_tokens: 3200, writing_input_tokens: null, writing_framing_tokens: 1024 },
        {}
      )
    ).toEqual({ max_tokens: 3200, writing_framing_tokens: 1024 });
  });

  it('returns an empty diff when the form matches the defaults', () => {
    const cfg = typeConfig();
    expect(buildConfigUpdate(cfg, formFromConfig(cfg), {})).toEqual({});
  });

  it('includes only scalar fields that differ from the defaults', () => {
    const cfg = typeConfig();
    const form = { ...formFromConfig(cfg), max_tokens: 2222, temperature: 1.3 };
    expect(buildConfigUpdate(cfg, form, {})).toEqual({ max_tokens: 2222, temperature: 1.3 });
  });

  it('compares reasoning_effort by value (a fresh but equal object is NOT a diff)', () => {
    const cfg = typeConfig({ reasoning_effort: HIGH }, { reasoning_effort: HIGH });
    const form = { ...formFromConfig(cfg), reasoning_effort: { ...HIGH } };
    expect(buildConfigUpdate(cfg, form, {})).toEqual({});
  });

  it('is not fooled by key order between what the API sent and what the form rebuilt', () => {
    const cfg = typeConfig({ reasoning_effort: HIGH }, { reasoning_effort: HIGH });
    const reordered: ReasoningIntentValue = {
      exclude_from_output: false,
      budget_tokens: null,
      level: 'high',
    };
    const form = { ...formFromConfig(cfg), reasoning_effort: reordered };
    expect(buildConfigUpdate(cfg, form, {})).toEqual({});
  });

  it('sends reasoning_effort when it differs from the default', () => {
    const cfg = typeConfig();
    const form = { ...formFromConfig(cfg), reasoning_effort: LOW };
    expect(buildConfigUpdate(cfg, form, {})).toEqual({
      reasoning_effort: LOW,
    });
  });

  it('sends provider_config for TTS types only, stable-serialised', () => {
    const tts = typeConfig({}, {}, 'tts');
    expect(buildConfigUpdate(tts, formFromConfig(tts), { rate: '+25%' })).toEqual({
      provider_config: '{"rate":"+25%"}',
    });
    // Same tuning as the default blob → no diff (key order irrelevant).
    const withDefault = typeConfig(
      { provider_config: '{"rate":"+10%"}' },
      { provider_config: '{"rate":"+10%"}' },
      'tts'
    );
    expect(buildConfigUpdate(withDefault, formFromConfig(withDefault), { rate: '+10%' })).toEqual(
      {}
    );
    // Non-TTS types never send provider_config.
    const chat = typeConfig();
    expect(buildConfigUpdate(chat, formFromConfig(chat), { rate: '+25%' })).toEqual({});
  });
});

describe('formForSave', () => {
  const toggleCaps = caps({
    model_id: 'qwen3.8-max',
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

  it('sends a level the SELECTED model lacks as that model serves it', () => {
    // Prod 2026-08-14: the form carried the previous model's value into the
    // PUT, 422 on every save attempt. Save-time coherence is the chokepoint
    // that survives stale metadata, free-text models and any form drift; since
    // 2026-12-22 it sends what the model will run rather than nothing, because
    // « nothing » is the slot's default level, which may be just as foreign.
    const stale: ReasoningIntentValue = { ...HIGH, level: 'xhigh' };
    const form = { model: 'qwen3.8-max', reasoning_effort: stale };
    expect(formForSave(form, toggleCaps, true).reasoning_effort).toEqual(HIGH);
  });

  it('keeps a reasoning_effort the selected model accepts', () => {
    const form = { model: 'qwen3.8-max', reasoning_effort: { ...HIGH, budget_tokens: 8192 } };
    expect(formForSave(form, toggleCaps, true).reasoning_effort).toEqual({
      level: 'high',
      budget_tokens: 8192,
      exclude_from_output: false,
    });
  });

  it('does NOT wipe a value whose only fault is a budget the user can see', () => {
    // Regression: an out-of-range budget made save-time coercion null the WHOLE
    // override — silently discarding the level the admin had chosen, on a field
    // that is on screen with its bounds printed under it. The backend rejects
    // the same bound with an explicit message the dialog already surfaces, so
    // the honest answer is to let it speak.
    const typed: ReasoningIntentValue = { ...HIGH, budget_tokens: 999_999 }; // range is 0-32768
    const form = { model: 'qwen3.8-max', reasoning_effort: typed };
    expect(formForSave(form, toggleCaps, true).reasoning_effort).toEqual(typed);
  });

  it('still wipes a level the widget cannot display when nothing says what it becomes', () => {
    // An answer older than this page carries no map: only the ladder is proven.
    const unreachable: ReasoningIntentValue = { ...HIGH, level: 'xhigh' };
    const form = { model: 'qwen3.8-max', reasoning_effort: unreachable };
    const withoutMap = { ...toggleCaps, reasoning_applied_levels: undefined };
    expect(formForSave(form, withoutMap, true).reasoning_effort).toBeNull();
  });

  it('nulls the effort for a model absent from the loaded catalogue', () => {
    const form = { model: 'brand-new-model', reasoning_effort: LOW };
    expect(formForSave(form, undefined, true).reasoning_effort).toBeNull();
  });

  it('leaves the form untouched when the catalogue never loaded (cannot prove anything)', () => {
    const form = { model: 'm1', reasoning_effort: LOW };
    expect(formForSave(form, undefined, false)).toBe(form);
  });
});

describe('isFieldModified', () => {
  it('compares scalars with !== and reasoning_effort by value', () => {
    const cfg = typeConfig({}, { temperature: 0.7, reasoning_effort: HIGH });
    expect(isFieldModified(cfg, { temperature: 0.7 }, 'temperature')).toBe(false);
    expect(isFieldModified(cfg, { temperature: 1.2 }, 'temperature')).toBe(true);
    expect(isFieldModified(cfg, { reasoning_effort: { ...HIGH } }, 'reasoning_effort')).toBe(false);
    expect(isFieldModified(cfg, { reasoning_effort: LOW }, 'reasoning_effort')).toBe(true);
  });
});

describe('model gating', () => {
  it('rejects kind mismatches and missing required capabilities', () => {
    expect(modelMatchesRequirements(caps({ kind: 'tts' }), 'chat', [])).toBe(false);
    expect(modelMatchesRequirements(caps({ supports_vision: false }), 'chat', ['vision'])).toBe(
      false
    );
    expect(modelMatchesRequirements(caps({ supports_tools: false }), 'chat', ['tools'])).toBe(
      false
    );
    expect(
      modelMatchesRequirements(caps({ supports_structured_output: false }), 'chat', [
        'structured_output',
      ])
    ).toBe(false);
    expect(modelMatchesRequirements(caps(), 'chat', ['vision', 'tools'])).toBe(true);
  });

  it('lets a chat model that takes audio fill a transcription slot, and no other', () => {
    const listens = caps({ kind: 'chat', supports_audio_input: true });
    expect(modelIsOfKind(listens, 'audio')).toBe(true);
    expect(modelIsOfKind(listens, 'chat')).toBe(true);
    // Taking audio in never makes a model speak, and a deaf chat model never transcribes.
    expect(modelIsOfKind(listens, 'tts')).toBe(false);
    expect(modelIsOfKind(caps({ kind: 'chat' }), 'audio')).toBe(false);
    expect(modelMatchesRequirements(listens, 'audio', [])).toBe(true);
    expect(
      computeAvailableModels('ollama', {}, [listens, caps({ model_id: 'deaf' })], 'audio', [])
    ).toEqual(['m1']);
  });

  it('offers a provider that lists a model of the kind, then a configured server that could', () => {
    const providers = {
      elevenlabs: [caps({ model_id: 'eleven', kind: 'tts' })],
      openai: [caps({ model_id: 'gpt', kind: 'chat' })],
      ollama: [caps({ model_id: 'qwen', kind: 'chat' })],
    };
    const configured: ProviderModelsMetadata = {
      providers,
      live_catalogues: { ollama: ['audio', 'chat', 'tts'] },
    };
    // Nothing discovered the server's speech models yet: it is offered all the same.
    expect(offeredProviders(configured, 'tts')).toEqual(['elevenlabs', 'ollama']);
    // Already listed for the kind: offered once.
    expect(offeredProviders(configured, 'chat')).toEqual(['openai', 'ollama']);
    // A kind the server could never hold, or a server nobody configured.
    expect(offeredProviders(configured, 'image')).toEqual([]);
    expect(offeredProviders({ providers }, 'tts')).toEqual(['elevenlabs']);
  });

  it('computeAvailableModels: empty without a provider, prefers the live Ollama catalogue', () => {
    const metadata = { openai: [caps()], ollama: [caps({ model_id: 'static-ollama' })] };
    expect(computeAvailableModels(null, metadata, [], 'chat', [])).toEqual([]);
    expect(computeAvailableModels('openai', metadata, [], 'chat', [])).toEqual(['m1']);
    expect(
      computeAvailableModels('ollama', metadata, [caps({ model_id: 'live-1' })], 'chat', [])
    ).toEqual(['live-1']);
    // Empty live catalogue → fall back to static metadata.
    expect(computeAvailableModels('ollama', metadata, [], 'chat', [])).toEqual(['static-ollama']);
  });

  it('findModelCapabilities: metadata first, then the live Ollama catalogue', () => {
    const metadata = { openai: [caps({ model_id: 'm1', supports_vision: false })] };
    const live = [caps({ model_id: 'dyn-1' })];
    expect(findModelCapabilities(metadata, live, 'openai', 'm1')?.supports_vision).toBe(false);
    expect(findModelCapabilities(metadata, live, 'openai', 'dyn-1')?.model_id).toBe('dyn-1');
    expect(findModelCapabilities(metadata, live, 'openai', 'missing')).toBeUndefined();
  });
});

describe('sampling visibility', () => {
  it('isAnthropicThinkingActive reads the one intent, and only for Anthropic', () => {
    const off: ReasoningIntentValue = { ...HIGH, level: 'none' };
    const budgeted: ReasoningIntentValue = {
      ...HIGH,
      level: 'provider_default',
      budget_tokens: 1024,
    };
    expect(isAnthropicThinkingActive('openai', HIGH)).toBe(false);
    expect(isAnthropicThinkingActive('anthropic', null)).toBe(false);
    expect(isAnthropicThinkingActive('anthropic', undefined)).toBe(false);
    expect(isAnthropicThinkingActive('anthropic', off)).toBe(false);
    expect(isAnthropicThinkingActive('anthropic', HIGH)).toBe(true);
    // A budget asked without a depth still means "think", and still locks
    // temperature: the API constraint is about thinking, not about the word.
    expect(isAnthropicThinkingActive('anthropic', budgeted)).toBe(true);
  });

  it('defaults to permissive when the model is unknown, honours supports_* flags', () => {
    expect(samplingVisibility(undefined, false)).toEqual({
      showTemperature: true,
      showTopP: true,
      showFrequencyPenalty: true,
      showPresencePenalty: true,
    });
    expect(samplingVisibility(caps({ supports_frequency_penalty: false }), false)).toMatchObject({
      showFrequencyPenalty: false,
    });
  });

  it('locks temperature/top_p while Anthropic thinking is active', () => {
    expect(samplingVisibility(caps(), true)).toEqual({
      showTemperature: false,
      showTopP: false,
      showFrequencyPenalty: true,
      showPresencePenalty: true,
    });
  });
});

// --- structuredErrorDetail ---------------------------------------------------

describe('structuredErrorDetail', () => {
  it('extracts the Pydantic-style detail from an ApiError-shaped failure', () => {
    const detail = {
      type: 'thinking_budget_below_floor',
      msg: 'explicit backend message',
      ctx: { floor: 4000, effective_max_tokens: 600 },
    };
    expect(structuredErrorDetail({ data: { detail } })).toEqual(detail);
  });

  it('returns null for every non-structured failure shape', () => {
    expect(structuredErrorDetail(undefined)).toBeNull();
    expect(structuredErrorDetail(new Error('network down'))).toBeNull();
    expect(structuredErrorDetail({ data: 'Internal Server Error' })).toBeNull();
    // FastAPI's plain-string detail (non-structured 4xx)
    expect(structuredErrorDetail({ data: { detail: 'Not found' } })).toBeNull();
    // FastAPI's native RequestValidationError shape is a LIST — not ours
    expect(structuredErrorDetail({ data: { detail: [{ msg: 'field required' }] } })).toBeNull();
  });
});

// --- thinkingBudgetBelowFloor toast copy — real locales ----------------------
//
// The explicit message the admin sees on a rejected save is interpolated with
// {{floor}}/{{maxTokens}} from the backend ctx. Key parity alone does not
// guarantee the placeholders survive translation — pin them in all 6 locales.

describe('thinkingBudgetBelowFloor key resolves against real locales', () => {
  it.each(['en', 'fr', 'de', 'es', 'it', 'zh'])(
    '%s carries the key with both interpolation placeholders',
    async lng => {
      const bundle = (await import(`../../../../../locales/${lng}/translation.json`)).default as {
        settings: {
          admin: { llmConfig: { config: Record<string, string> } };
        };
      };
      const msg = bundle.settings.admin.llmConfig.config.thinkingBudgetBelowFloor;
      expect(typeof msg).toBe('string');
      expect(msg).toContain('{{floor}}');
      expect(msg).toContain('{{maxTokens}}');
    }
  );
});
