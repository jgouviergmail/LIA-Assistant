/**
 * Pure logic of the admin LLM-config dialog (audit F011).
 *
 * Extracted from AdminLLMConfigSection's LLMConfigDialog (formerly CC 86) so
 * the decision logic — override-diff building, model filtering, sampling-param
 * visibility, provider/model change semantics and the TTS provider_config
 * plumbing — is unit-testable without driving Radix widgets in jsdom.
 * Behavior is pinned by __tests__/configDialogHelpers.test.ts plus the RTL
 * characterization suite in ../__tests__/AdminLLMConfigSection.test.tsx.
 */

import type {
  LLMModelKind,
  LLMTypeConfig,
  LLMTypeConfigUpdate,
  ModelCapabilities,
  ProviderModelsMetadata,
  ReasoningEffortValue,
} from '@/types/llm-config';
import {
  modelReasons,
  reasoningEffortAsServed,
  reasoningEffortIsVisible,
  reasoningIsActive,
} from './reasoningHelpers';
import type { TextTranslator } from '@/i18n/types';

// --- TTS provider_config -----------------------------------------------------

/** Parsed shape of the ``provider_config`` JSONB blob stored on
 * ``llm_config_overrides.provider_config`` for the ``voice_tts`` LLM type.
 * Mirrors the structure documented in ``apps/api/src/domains/voice/factory.py``.
 * Each key is optional — only the ones relevant to the active provider are
 * populated when the admin saves. */
export interface TTSProviderConfig {
  voice_male?: string;
  voice_female?: string;
  // Edge-specific
  rate?: string;
  pitch?: string;
  volume?: string;
  // OpenAI and Fish Audio
  speed?: number;
  // OpenAI-specific
  response_format?: string;
  // ElevenLabs and Fish Audio
  output_format?: string;
  // ElevenLabs-specific
  voice_settings?: {
    stability?: number;
    similarity_boost?: number;
    style?: number;
    use_speaker_boost?: boolean;
  };
  // Fish Audio-specific: the latency/quality trade-off and how a request travels
  // (ADR-345). The public voices it may speak with are pinned once for every
  // slot, outside any slot's tuning (useFishPins).
  latency?: string;
  transport?: string;
}

/** Setter of one ``provider_config`` key, shared by every tuning block. */
export type SetTtsKey = <K extends keyof TTSProviderConfig>(
  key: K,
  value: TTSProviderConfig[K]
) => void;

export const DEFAULT_ELEVENLABS_VOICE_SETTINGS = {
  stability: 0.5,
  similarity_boost: 0.75,
  style: 0.0,
  use_speaker_boost: true,
};

export const OPENAI_RESPONSE_FORMATS = ['mp3', 'opus', 'aac', 'flac', 'wav', 'pcm'] as const;
export const ELEVENLABS_OUTPUT_FORMATS = [
  'mp3_44100_128',
  'mp3_44100_64',
  'mp3_44100_32',
  'mp3_22050_32',
  'pcm_16000',
  'pcm_22050',
  'pcm_24000',
  'pcm_44100',
  'ulaw_8000',
] as const;

// Fish Audio (ADR-345). These mirror ``apps/api/src/domains/voice/fishaudio/formats.py``
// and ``core/constants.py``; ``test_fish_tuning_parity_guard.py`` holds them equal,
// so the form offers exactly what the client accepts.
export const FISHAUDIO_OUTPUT_FORMATS = [
  'mp3_44100_128',
  'mp3_44100_64',
  'mp3_44100_192',
  'pcm_16000',
  'pcm_24000',
  'pcm_44100',
] as const;
export const DEFAULT_FISHAUDIO_OUTPUT_FORMAT = 'mp3_44100_128';
export const FISHAUDIO_LATENCIES = ['normal', 'balanced', 'low'] as const;
export const FISHAUDIO_TRANSPORTS = ['http', 'websocket'] as const;
export const DEFAULT_FISHAUDIO_TRANSPORT = 'http';
export const FISHAUDIO_SPEED_MIN = 0.5;
export const FISHAUDIO_SPEED_MAX = 2;
/** A library voice id: the 32 lowercase hex digits of a vendor model. */
export const FISHAUDIO_VOICE_ID_PATTERN = /^[0-9a-f]{32}$/;

export function parseProviderConfig(raw: string | null | undefined): TTSProviderConfig {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as TTSProviderConfig;
    }
  } catch {
    // Malformed override — start from blank rather than crash the form.
  }
  return {};
}

/** Stable JSON stringification (sorted keys, two-level deep) so the diff
 * against the default is order-independent. The backend stores JSONB so key
 * order does not matter semantically, but the LLMTypeConfigUpdate diff
 * compares strings — sort keys to avoid spurious "modified" badges. */
export function stableStringify(obj: unknown): string {
  const sortKeys = (v: unknown): unknown => {
    if (Array.isArray(v)) return v.map(sortKeys);
    if (v && typeof v === 'object') {
      return Object.keys(v as Record<string, unknown>)
        .sort()
        .reduce<Record<string, unknown>>((acc, k) => {
          acc[k] = sortKeys((v as Record<string, unknown>)[k]);
          return acc;
        }, {});
    }
    return v;
  };
  return JSON.stringify(sortKeys(obj));
}

/** The TTS providers the voice pickers / tuning blocks know about — every one
 * ``GET /admin/voice/voices`` lists (``VoiceProviderName``). */
export const TTS_PROVIDERS = [
  'edge',
  'openai',
  'elevenlabs',
  'gemini',
  'fishaudio',
  'ollama',
] as const;
export type TtsProvider = (typeof TTS_PROVIDERS)[number];

/** Provider whose TTS tuning block should render, or null (non-TTS type or
 * unsupported provider). */
export function resolveTtsProvider(
  isTts: boolean,
  provider: string | null | undefined
): TtsProvider | null {
  if (!isTts) return null;
  return TTS_PROVIDERS.find(known => known === provider) ?? null;
}

/** What the voice catalogue of a slot is asked with, or null while nothing can
 * be listed: the provider — and, for Ollama, the slot's model, whose voices are
 * its own. Only a speech model the server LISTED is asked about: no model chosen
 * yet, no list; and a name being typed (the server lists no speech model) is
 * never asked letter by letter — its pickers stay free-text. */
export function voiceCatalogueRequest(
  provider: TtsProvider | null,
  model: string | null | undefined,
  serverSpeechModels: readonly string[]
): { provider: TtsProvider; model?: string } | null {
  if (!provider) return null;
  if (provider !== 'ollama') return { provider };
  return model && serverSpeechModels.includes(model) ? { provider, model } : null;
}

/** The TTS tuning once the slot's MODEL changed. Kept as it is — a provider's
 * models share their voices — except on Ollama, where the voices are the model's:
 * a name of the former model is none of the new one's, and the pickers (which
 * list the new model's) would show no choice while the save still carried it. */
export function ttsConfigAfterModelChange(
  provider: TtsProvider | null,
  config: TTSProviderConfig
): TTSProviderConfig {
  if (provider !== 'ollama') return config;
  const kept = { ...config };
  delete kept.voice_male;
  delete kept.voice_female;
  return kept;
}

// --- Form lifecycle ------------------------------------------------------------

const WRITING_BUDGET_FIELDS = [
  'max_tokens',
  'writing_input_tokens',
  'writing_framing_tokens',
] as const;

export function hasWritingBudgets(config: LLMTypeConfig): boolean {
  return typeof config.defaults.writing_input_tokens === 'number';
}

/** The level a slot RUNS at on its model. A slot moved to another model keeps
 * its own default level, which that model serves through its ladder: on a
 * model whose capabilities are known and that reasons, the level is read as
 * served. Elsewhere it is the stored one, untouched. */
export function reasoningThatRuns(
  config: LLMTypeConfig,
  caps: ModelCapabilities | undefined
): ReasoningEffortValue {
  const stored = config.effective.reasoning_effort;
  return modelReasons(caps) ? reasoningEffortAsServed(stored, caps) : stored;
}

/** The form as the dialog reads it: what the slot asks, its reasoning level as
 * the SELECTED model runs it.
 *
 * The form keeps what is asked: the stored level, the administrator's pick, or
 * nothing, in which case a save inherits the slot default. The dialog shows and
 * saves what that becomes on the model in the list, derived here at every
 * render: no transition (opening, a model picked, a name typed, a provider
 * changed) can leave a level the model does not offer on screen, because none
 * of them decides it. A model that can stop reasoning shows « none » again
 * after one that cannot: the ask was never lost. */
export function formAsShown(
  form: LLMTypeConfigUpdate,
  caps: ModelCapabilities | undefined,
  slotDefault: ReasoningEffortValue
): LLMTypeConfigUpdate {
  if (!modelReasons(caps)) return form;
  return {
    ...form,
    reasoning_effort: reasoningEffortAsServed(form.reasoning_effort ?? slotDefault, caps),
  };
}

/** Fill the form from the effective config. Writing budgets expose stored overrides. */
export function formFromConfig(config: LLMTypeConfig): LLMTypeConfigUpdate {
  const form: LLMTypeConfigUpdate = {
    provider: config.effective.provider,
    model: config.effective.model,
    temperature: config.effective.temperature,
    top_p: config.effective.top_p,
    frequency_penalty: config.effective.frequency_penalty,
    presence_penalty: config.effective.presence_penalty,
    max_tokens: config.effective.max_tokens,
    timeout_seconds: config.effective.timeout_seconds,
    reasoning_effort: config.effective.reasoning_effort,
    context_window: config.effective.context_window,
  };
  if (hasWritingBudgets(config)) {
    for (const field of WRITING_BUDGET_FIELDS) {
      const override = config.overrides[field];
      form[field] = typeof override === 'number' ? override : null;
    }
  }
  return form;
}

/** Provider switch wipes the model, and the level with it: the next model is
 * picked from another provider's list, and is shown serving the slot default
 * (`formAsShown`). (The TTS provider_config wipe stays with the caller, which
 * owns that piece of state.) */
export function formAfterProviderChange(
  form: LLMTypeConfigUpdate,
  provider: string
): LLMTypeConfigUpdate {
  return { ...form, provider, model: '', reasoning_effort: null };
}

/** Model switch keeps what the slot asks. It used to empty a level the new
 * model lacks, « the model's own default » in its own words: an empty level is
 * the SLOT's default one, which the model may lack just as much (the admin
 * screen, 2026-12-22: « none » kept on a model that cannot stop reasoning).
 * What the new model makes of the ask is `formAsShown`'s to say. */
export function formAfterModelChange(
  form: LLMTypeConfigUpdate,
  modelId: string
): LLMTypeConfigUpdate {
  return { ...form, model: modelId };
}

/** Save-time reasoning coherence — the chokepoint that survives every way the
 * form can drift: stale metadata (a freshly created model absent from the
 * dialog's catalogue leaves ReasoningSection unrendered, silently carrying the
 * PREVIOUS model's value into the PUT — prod 2026-08-14, 422 on every
 * attempt), free-text models, dynamic Ollama tags. When the catalogue never
 * loaded there is nothing to prove against — the form is returned untouched.
 *
 * It touches only what the admin cannot see: `reasoningEffortIsVisible`, not
 * `reasoningEffortMatchesModel`. A value the widget IS showing — a budget
 * outside the published range, typically — stays in the payload so the backend
 * can say why in a message this dialog already surfaces; nulling it here threw
 * away the level too, silently, on a save the admin had just asked for.
 *
 * What it cannot show goes as the selected model serves it, and as nothing
 * only where nothing is proven (a model that does not reason, or unknown). */
export function formForSave(
  form: LLMTypeConfigUpdate,
  selectedModelCaps: ModelCapabilities | undefined,
  catalogueLoaded: boolean
): LLMTypeConfigUpdate {
  if (!catalogueLoaded) return form;
  if (reasoningEffortIsVisible(form.reasoning_effort, selectedModelCaps)) return form;
  return {
    ...form,
    reasoning_effort: reasoningEffortAsServed(form.reasoning_effort, selectedModelCaps),
  };
}

// --- Override diff ---------------------------------------------------------------

/** Scalar fields compared with plain !== when building the override diff. */
const SCALAR_OVERRIDE_FIELDS = [
  'provider',
  'model',
  'temperature',
  'top_p',
  'frequency_penalty',
  'presence_penalty',
  'max_tokens',
  'timeout_seconds',
  'context_window',
] as const;

/** Build the replacement override payload. Explicit Writing budgets stay
 * pinned when they equal the environment. Compare object settings without
 * considering key order. */
export function buildConfigUpdate(
  config: LLMTypeConfig,
  form: LLMTypeConfigUpdate,
  providerConfig: TTSProviderConfig
): LLMTypeConfigUpdate {
  const update: LLMTypeConfigUpdate = {};
  const d = config.defaults;

  if (config.info.required_kind === 'decision') {
    for (const field of ['provider', 'model', 'timeout_seconds'] as const) {
      if (form[field] !== d[field]) Object.assign(update, { [field]: form[field] });
    }
    return update;
  }

  for (const field of SCALAR_OVERRIDE_FIELDS) {
    if (form[field] !== d[field]) {
      Object.assign(update, { [field]: form[field] });
    }
  }
  if (hasWritingBudgets(config)) {
    delete update.max_tokens;
    for (const field of WRITING_BUDGET_FIELDS) {
      const value = form[field];
      if (typeof value === 'number') update[field] = value;
    }
  }
  if (
    stableStringify(form.reasoning_effort ?? null) !== stableStringify(d.reasoning_effort ?? null)
  ) {
    update.reasoning_effort = form.reasoning_effort;
  }

  if (config.info.required_kind === 'tts') {
    const currentSerialised = stableStringify(providerConfig);
    const defaultSerialised = stableStringify(parseProviderConfig(d.provider_config));
    if (currentSerialised !== defaultSerialised) {
      update.provider_config = currentSerialised;
    }
  }
  return update;
}

/** Report whether the form supplies an override for this field. */
export function isFieldModified(
  config: LLMTypeConfig,
  form: LLMTypeConfigUpdate,
  field: keyof LLMTypeConfigUpdate
): boolean {
  if (hasWritingBudgets(config) && WRITING_BUDGET_FIELDS.some(budget => budget === field)) {
    return typeof form[field] === 'number';
  }
  const defaultVal = config.defaults[field as keyof typeof config.defaults];
  // reasoning_effort is an object — key-order-insensitive comparison.
  if (field === 'reasoning_effort') {
    return stableStringify(form[field] ?? null) !== stableStringify(defaultVal ?? null);
  }
  return form[field] !== defaultVal;
}

// --- Model catalogue ---------------------------------------------------------------

/** Whether a model is of a kind the slot runs: its own kind — or, for a
 * transcription slot (`audio`), a chat model whose server says it takes audio in.
 * The web twin of the API's `serves_kind`, on the field the API publishes. */
export function modelIsOfKind(m: ModelCapabilities, requiredKind: LLMModelKind): boolean {
  return m.kind === requiredKind || (requiredKind === 'audio' && m.supports_audio_input === true);
}

/** The providers a slot may choose, in the catalogue's order: those listing a
 * model of its kind, then those whose own server holds their catalogue and
 * could hold one — nothing discovered it yet, it is asked once chosen. */
export function offeredProviders(
  metadata: ProviderModelsMetadata,
  requiredKind: LLMModelKind
): string[] {
  const listed = Object.entries(metadata.providers)
    .filter(([, models]) => models.some(m => modelIsOfKind(m, requiredKind)))
    .map(([provider]) => provider);
  const live = Object.entries(metadata.live_catalogues ?? {})
    .filter(([provider, kinds]) => kinds.includes(requiredKind) && !listed.includes(provider))
    .map(([provider]) => provider);
  return [...listed, ...live];
}

/** Backend-authoritative model gate: the slot's kind + every required
 * capability supported. Covers chat / image / audio / realtime / tts /
 * embedding (voice_transcription targets kind='audio'). */
export function modelMatchesRequirements(
  m: ModelCapabilities,
  requiredKind: LLMModelKind,
  requiredCaps: string[]
): boolean {
  if (!modelIsOfKind(m, requiredKind)) return false;
  if (requiredCaps.includes('vision') && !m.supports_vision) return false;
  if (requiredCaps.includes('tools') && !m.supports_tools) return false;
  if (requiredCaps.includes('structured_output') && !m.supports_structured_output) return false;
  return true;
}

/** Model ids selectable for the current provider: live Ollama catalogue when
 * available, static metadata otherwise, gated by kind + capabilities. */
export function computeAvailableModels(
  provider: string | null | undefined,
  metadataProviders: Record<string, ModelCapabilities[]>,
  ollamaModels: ModelCapabilities[],
  requiredKind: LLMModelKind,
  requiredCaps: string[]
): string[] {
  if (!provider) return [];
  const source =
    provider === 'ollama' && ollamaModels.length > 0
      ? ollamaModels
      : (metadataProviders[provider] ?? []);
  return source
    .filter(m => modelMatchesRequirements(m, requiredKind, requiredCaps))
    .map(m => m.model_id);
}

/** Capabilities of `modelId` — static metadata first, then the live Ollama
 * catalogue (a dynamic model is not in metadata). */
export function findModelCapabilities(
  metadataProviders: Record<string, ModelCapabilities[]>,
  ollamaModels: ModelCapabilities[],
  provider: string | null | undefined,
  modelId: string
): ModelCapabilities | undefined {
  return (
    (metadataProviders[provider ?? ''] ?? []).find(m => m.model_id === modelId) ??
    ollamaModels.find(m => m.model_id === modelId)
  );
}

// --- Output cap ----------------------------------------------------------------------

/** The output cap `budget` exceeds, or null when it fits or no cap is known.
 *
 * A stored budget outlives the model it was chosen for (production 2026-10-18:
 * 200 000 kept on a model capped at 128 000, every call refused). The backend
 * now holds the request to the cap a curated catalogue row vouches for, and
 * publishes that figure as `vouched_max_output_tokens`; the raw
 * `max_output_tokens` of a row nobody curated is a column default, and warning
 * against it would flag a correct budget. */
export function exceededOutputCap(
  budget: number | null | undefined,
  caps: ModelCapabilities | undefined
): number | null {
  const cap = caps?.vouched_max_output_tokens ?? null;
  if (cap === null || budget == null) return null;
  return budget > cap ? cap : null;
}

/** The budget a save will apply: the field, or the slot default once the field
 * is cleared (override semantics — an unset override inherits the default). */
export function budgetThatApplies(
  form: Pick<LLMTypeConfigUpdate, 'max_tokens'>,
  config: LLMTypeConfig
): number {
  return form.max_tokens ?? config.defaults.max_tokens;
}

// --- Sampling params -----------------------------------------------------------------

/** Anthropic extended thinking is incompatible with custom temperature/top_p
 * (API constraint — "temperature may only be set to 1 when thinking is
 * enabled"). One shape, one rule: anything that asks for thinking counts, and
 * `none` does not. Mirrors the backend lock in ``LLMConfigService``. */
export function isAnthropicThinkingActive(
  provider: string | null | undefined,
  reasoningEffort: ReasoningEffortValue | undefined
): boolean {
  return provider === 'anthropic' && reasoningIsActive(reasoningEffort);
}

export interface SamplingVisibility {
  showTemperature: boolean;
  showTopP: boolean;
  showFrequencyPenalty: boolean;
  showPresencePenalty: boolean;
}

/** Sampling-param visibility: each input is shown if and only if the selected
 * model accepts that specific parameter (Philosophy A: raw truth from
 * llm_models.supports_* columns). Falls back to permissive (all true) when the
 * model is not in metadata — e.g. dynamic Ollama. Temperature/top_p are
 * additionally hidden while Anthropic thinking is active. */
export function samplingVisibility(
  caps: ModelCapabilities | undefined,
  anthropicThinkingActive: boolean
): SamplingVisibility {
  return {
    showTemperature: (caps?.supports_temperature ?? true) && !anthropicThinkingActive,
    showTopP: (caps?.supports_top_p ?? true) && !anthropicThinkingActive,
    showFrequencyPenalty: caps?.supports_frequency_penalty ?? true,
    showPresencePenalty: caps?.supports_presence_penalty ?? true,
  };
}

// --- Structured save errors --------------------------------------------------

/** Pydantic-style structured detail carried by admin 422 responses
 * (backend ``raise_structured_validation_error`` — type/loc/msg/input/ctx). */
export interface StructuredErrorDetail {
  type?: string;
  msg?: string;
  ctx?: Record<string, unknown>;
}

/** Extract the structured validation detail from a failed save, if any.
 *
 * The backend rejects invalid LLM configs with an explicit, machine-readable
 * 422 body (reasoning matrix, thinking-budget floor). Swallowing it behind a
 * generic "save failed" toast is how the 2026-07-29 prod misconfiguration
 * (thinking enabled over a 600-token cap) stayed invisible — the caller must
 * surface ``msg``/``ctx`` to the admin instead. */
export function structuredErrorDetail(err: unknown): StructuredErrorDetail | null {
  if (!err || typeof err !== 'object' || !('data' in err)) return null;
  const data = (err as { data?: unknown }).data;
  if (!data || typeof data !== 'object' || !('detail' in data)) return null;
  const detail = (data as { detail?: unknown }).detail;
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return null;
  return detail as StructuredErrorDetail;
}

type ErrorTranslator = TextTranslator;

const VOICE_SAVE_REFUSALS = new Map([
  ['fishaudio_voice_unavailable', 'settings.voice_mode.lia_voices.errors.lia_voice_unknown'],
  [
    'lia_voice_catalogue_unavailable',
    'settings.voice_mode.lia_voices.errors.lia_voice_catalogue_unavailable',
  ],
]);

function thinkingBudgetMessage(detail: StructuredErrorDetail, t: ErrorTranslator): string {
  const implicitLevel = detail.ctx?.implicit_level;
  const budget = {
    maxTokens: String(detail.ctx?.effective_max_tokens ?? '?'),
    floor: String(detail.ctx?.floor ?? '?'),
  };
  return typeof implicitLevel === 'string'
    ? t('settings.admin.llmConfig.config.thinkingBudgetImplicitBelowFloor', {
        ...budget,
        level: t(`settings.admin.llmConfig.reasoningLevels.${implicitLevel}`),
      })
    : t('settings.admin.llmConfig.config.thinkingBudgetBelowFloor', budget);
}

function modelProviderMessage(detail: StructuredErrorDetail, t: ErrorTranslator): string {
  return t('settings.admin.llmConfig.config.modelProviderMismatch', {
    model: String(detail.ctx?.model ?? '?'),
    provider: String(detail.ctx?.provider ?? '?'),
  });
}

/** A refused save leaves the dialog open and says what the administrator can correct. */
export function configSaveError(
  err: unknown,
  t: ErrorTranslator
): { message: string; description?: string } {
  const detail = structuredErrorDetail(err);
  const voice = VOICE_SAVE_REFUSALS.get(detail?.type ?? '');
  if (voice) return { message: t(voice) };
  if (detail?.type === 'model_provider_mismatch') {
    return { message: modelProviderMessage(detail, t) };
  }
  if (detail?.type === 'thinking_budget_below_floor') {
    return { message: thinkingBudgetMessage(detail, t) };
  }
  return { message: t('settings.admin.llmConfig.config.error'), description: detail?.msg };
}
