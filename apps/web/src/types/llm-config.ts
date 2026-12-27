/**
 * LLM Configuration Admin types.
 * Mirrors backend Pydantic schemas for type safety.
 *
 * reasoning_effort is ONE shape for every provider (ADR-245): an ordinal level,
 * an optional token budget and an orthogonal exclude-from-output flag. It
 * replaced a four-member discriminated union dispatched on the model's
 * reasoning_widget column — three authorities that had to agree, and did not.
 * What a given model accepts now travels with the model, in the resolved
 * profile ModelCapabilities publishes.
 */

// --- Provider Keys ---

export interface ProviderKeyStatus {
  provider: string;
  display_name: string;
  has_db_key: boolean;
  masked_key: string | null;
  updated_at: string | null;
}

export interface ProviderKeysResponse {
  providers: ProviderKeyStatus[];
}

export interface ProviderKeyUpdate {
  key: string;
}

// --- Reasoning Effort ---

/** The ordinal ladder, ascending. Mirrors backend `core.reasoning_intent.LEVELS`.
 * `provider_default` is the identity — it asks for nothing and produces no
 * kwarg on any provider — which is why it sits at the bottom and is never a
 * coercion target. */
export const REASONING_LEVELS = [
  'provider_default',
  'none',
  'minimal',
  'low',
  'medium',
  'high',
  'xhigh',
  'max',
] as const;

export type ReasoningLevel = (typeof REASONING_LEVELS)[number];

/** Numeric budget range a model accepts, as RESOLVED by the backend profile —
 * the same bounds its validator enforces. Mirrors backend ReasoningBudgetRange. */
export interface ReasoningBudgetRange {
  min: number;
  max: number;
}

/** The single stored shape of reasoning_effort. Mirrors backend
 * `ReasoningIntent`. `null` means no override: the model's own default applies. */
export interface ReasoningIntentValue {
  level: ReasoningLevel;
  budget_tokens: number | null;
  exclude_from_output: boolean;
}

/** What the form and the API carry: an intent, or nothing. */
export type ReasoningEffortValue = ReasoningIntentValue | null;

// --- LLM Agent Config ---

export interface LLMAgentConfig {
  provider: string;
  provider_config: string;
  model: string;
  temperature: number;
  top_p: number;
  frequency_penalty: number;
  presence_penalty: number;
  max_tokens: number;
  writing_input_tokens?: number | null;
  writing_framing_tokens?: number | null;
  timeout_seconds: number | null;
  reasoning_effort: ReasoningEffortValue;
  /**
   * Context window THIS slot works with, in tokens (ADR-278). `null` = the
   * model's own. For Ollama it is also the `num_ctx` requested on every call,
   * because what LIA accounts with is what LIA asks for.
   */
  context_window: number | null;
}

// --- LLM Type Config ---

/** The weight of the model a slot needs, declared per slot by the API registry (never
 * read from the model configured) and drawn as the admin card's tint. */
export type PowerTier = 'low' | 'medium' | 'high';

/** Kind of model an LLM type expects. Drives the ?kinds= query param when
 * the frontend fetches /llm-config/metadata. */
export type LLMModelKind =
  'chat' | 'image' | 'audio' | 'realtime' | 'tts' | 'embedding' | 'decision';

export interface LLMTypeInfo {
  llm_type: string;
  display_name: string;
  category: string;
  description_key: string;
  required_capabilities: string[];
  power_tier: PowerTier | null;
  required_kind: LLMModelKind;
}

export interface LLMTypeConfig {
  llm_type: string;
  info: LLMTypeInfo;
  effective: LLMAgentConfig;
  overrides: Record<string, unknown>;
  defaults: LLMAgentConfig;
  is_overridden: boolean;
}

export interface LLMTypeConfigUpdate {
  provider?: string | null;
  model?: string | null;
  temperature?: number | null;
  top_p?: number | null;
  frequency_penalty?: number | null;
  presence_penalty?: number | null;
  max_tokens?: number | null;
  writing_input_tokens?: number | null;
  writing_framing_tokens?: number | null;
  timeout_seconds?: number | null;
  reasoning_effort?: ReasoningEffortValue;
  provider_config?: string | null;
  /** `null` clears the override and returns the slot to the model's own. */
  context_window?: number | null;
}

export interface LLMConfigListResponse {
  configs: LLMTypeConfig[];
}

// --- Metadata ---

export interface ModelCapabilities {
  model_id: string;
  kind: LLMModelKind;
  max_output_tokens: number;
  /** The output cap a request is held to: the figure a curated catalogue row
   * vouches for, from the same rule the backend enforces. Null when nobody
   * vouched for one — `max_output_tokens` may then be an uncurated column
   * default, and this rule adds no cap (a provider branch may keep its own). */
  vouched_max_output_tokens: number | null;
  supports_tools: boolean;
  supports_structured_output: boolean;
  supports_vision: boolean;
  /** The model's own server says it takes audio in (Ollama's `audio`
   * capability): a chat model that does may fill a transcription slot. */
  supports_audio_input?: boolean;
  is_reasoning_model: boolean;

  // The RESOLVED reasoning profile (ADR-245), never the catalogue's own
  // columns: the backend derives these from the same function its validator
  // and its runtime translator use, so what this UI offers is exactly what the
  // API accepts. Publishing the raw columns instead is how the dropdown came
  // to offer `minimal` on a model whose API refused it.
  /** Translator family; 'none' when the model does not reason. */
  reasoning_family: string;
  /** The accepted ladder, ascending. Empty = no reasoning control at all. */
  reasoning_levels: ReasoningLevel[];
  /** Whether reasoning can be turned off ('none' is offered). */
  reasoning_can_disable: boolean;
  /** For every level of the ladder, the level this model serves it at: the
   * runtime's own coercion, published so the page holds no rule of its own. A
   * slot keeps its level when its model changes, and this says what it then
   * runs. Absent from an answer older than this page (one open across a
   * deployment): only the ladder is proven then. */
  reasoning_applied_levels?: Partial<Record<ReasoningLevel, ReasoningLevel>>;
  /** Whether an explicit token budget is expressible. */
  reasoning_supports_budget: boolean;
  /** Whether exclude_from_output actually reaches this family's provider. */
  reasoning_supports_exclude: boolean;
  reasoning_budget_range: ReasoningBudgetRange | null;
  reasoning_doc_i18n_key: string | null;
  // Per-model sampling support — drives conditional rendering of
  // temperature / top_p / frequency_penalty / presence_penalty inputs.
  // Mirrors llm_models.supports_* columns. Philosophy A: the UI shows
  // only what the API accepts.
  supports_temperature: boolean;
  supports_top_p: boolean;
  supports_frequency_penalty: boolean;
  supports_presence_penalty: boolean;
  cost_input: number | null;
  cost_output: number | null;
}

export interface ProviderModelsMetadata {
  providers: Record<string, ModelCapabilities[]>;
  /** Providers whose catalogue is their own server's (Ollama), when configured,
   * each with the kinds a model it holds could be of. Such a provider is offered
   * to a slot of one of those kinds even with no model listed: what the server
   * holds is asked once it is chosen. */
  live_catalogues?: Record<string, LLMModelKind[]>;
}

// --- Voice picker (admin TTS) ---

/** One voice exposed to the admin TTS picker. Mirrors the backend
 * ``VoiceOptionPayload`` from src/domains/voice/admin_router.py. */
export interface VoiceOption {
  voice_id: string;
  label: string;
  gender: string | null;
  language: string | null;
  /** Where a live voice comes from (Fish Audio: own, pinned or licensed). */
  source?: string | null;
}

/** Response shape for ``GET /admin/voice/voices?provider=X``. */
export interface VoicesResponse {
  provider: 'edge' | 'openai' | 'elevenlabs' | 'gemini' | 'fishaudio' | 'ollama';
  voices: VoiceOption[];
  source: 'static' | 'live';
}

// --- Ollama dynamic discovery ---

export interface OllamaModelCapabilities extends ModelCapabilities {
  size: string | null;
  family: string | null;
  /**
   * The model runs on Ollama's cloud — declared by the server (`remote_host`),
   * never inferred from a `-cloud` suffix. A cloud tag keeps its whole window;
   * a local one is capped, because the cap protects the HOST's VRAM.
   */
  is_cloud: boolean;
  /** What LIA requests for this tag today — pre-fills the slot's own field. */
  context_window: number;
  /** The model's OWN maximum, shown as the ceiling. Null when unreported. */
  max_context_window: number | null;
}

export interface OllamaModelsResponse {
  models: OllamaModelCapabilities[];
  source: 'live' | 'fallback';
  /**
   * Tags the server listed but described nothing about. They carry no
   * capabilities rather than a guess (ADR-278: silence is not a declaration),
   * so they are not offered in the picker — the model field still accepts one
   * typed by hand.
   */
  undescribed: string[];
}

// --- UI helpers ---

/** The order the admin screen draws the categories in (the backend's own order). */
export const LLM_CATEGORIES_ORDER: readonly string[] = [
  'pipeline',
  'query_response',
  'domain_agents',
  'hitl',
  'memory',
  'proactivity',
  'briefing',
  'tools',
  'inform',
  'document',
  'training',
  'creation',
  'voice',
  'radio',
  'world',
  'platform',
  'jev',
];

/**
 * The categories to draw: the declared ones in their order, then any category a
 * type carries that this list does not know yet — drawn LAST, never lost. Keyed
 * on the declared list alone, a new backend category made its types vanish from
 * the screen in silence.
 */
export function orderedCategories(present: Iterable<string>): string[] {
  const unknown = [...new Set(present)].filter(
    category => !LLM_CATEGORIES_ORDER.includes(category)
  );
  return [...LLM_CATEGORIES_ORDER, ...unknown];
}
