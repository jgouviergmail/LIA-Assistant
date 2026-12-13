/**
 * Chat types for LIA AI Assistant
 */

import type { BrowserTakeoverCard } from '@/lib/browser-takeover';
import type { ExecutionEngine } from '@/lib/execution-mode';
import type { RegistryItemType } from '@/lib/registry-items';
import type { SkillProposalCard } from '@/lib/skill-proposals/types';
import type { PerformedEffect } from '@/types/performed-effects';
import type { ExecutionTrace } from './execution-trace';
import type { CardActionsProjection } from './card-actions';

export type MessageRole = 'user' | 'assistant' | 'system';

/**
 * Attachment metadata stored in message.metadata.attachments.
 * Used for rendering attachment thumbnails in chat messages.
 */
export interface MessageAttachmentMeta {
  id: string;
  filename: string;
  mime_type: string;
  size: number;
  content_type: 'image' | 'document';
  /** Client-side Object URL for immediate preview (available during send, absent on reload). */
  previewUrl?: string;
}

/**
 * One AI-generated image attached to an assistant turn.
 *
 * Declared ONCE and imported everywhere it travels — the live SSE action
 * payload, the `done` metadata, the message model, the reducer and the archived
 * history mapper. The shape used to be written inline at each of those points,
 * and when `expires_at` was added the copy in `chat-state.ts` was missed: the
 * wire carried the field, one type said it did not, and the mismatch was
 * invisible because an optional field makes the narrower shape assignable to
 * the wider one. A single declaration removes the possibility.
 */
export interface GeneratedImage {
  /** Relative attachment URL, e.g. `/api/v1/attachments/{id}`. */
  url: string;
  /** Alt text (the sanitized prompt). */
  alt: string;
  /**
   * ISO-8601 instant after which the cleanup scheduler deletes the attachment
   * (`attachments_ttl_hours`). Absent on history predating the feature — the UI
   * then says nothing rather than guess a duration.
   */
  expires_at?: string | null;
  /** The person kept the file from the gallery: no cleanup will remove it.
   *  Stated by the history read path from the file's row (ADR-319). */
  kept?: boolean;
  /** The file no longer exists (expired and swept, or deleted by the person).
   *  Stated by the history read path from the file's row (ADR-319). */
  gone?: boolean;
}

/**
 * One AI-generated document attached to an assistant turn (ADR-226).
 *
 * Same single-declaration rule as {@link GeneratedImage}: this shape travels
 * on the `done` metadata, the archived `message_metadata`, the message model
 * and the reducer — declared once so the two emission paths cannot drift.
 */
export interface GeneratedDocument {
  /** Relative attachment URL, e.g. `/api/v1/attachments/{id}`. */
  url: string;
  /** Human-meaningful download filename (e.g. "modeles-llm.csv"). */
  filename: string;
  /** Format: csv | xlsx | docx | pptx | pdf | md | txt. */
  doc_type: string;
  /** Rendered file size in bytes. */
  size_bytes: number;
  /** ISO-8601 purge deadline; absent/null → the UI says nothing (N2 rule). */
  expires_at?: string | null;
  /** Kept from the gallery — see {@link GeneratedImage.kept} (ADR-319). */
  kept?: boolean;
  /** No longer exists — see {@link GeneratedImage.gone} (ADR-319). */
  gone?: boolean;
}

export interface Message {
  id: string;
  content: string;
  role: MessageRole;
  timestamp: Date;
  avatar?: string;
  // Token usage metadata (only for assistant messages)
  tokensIn?: number;
  tokensOut?: number;
  tokensCache?: number;
  costEur?: number;
  googleApiRequests?: number;
  // Skill activation metadata (only for assistant messages)
  skillName?: string;
  // AI-generated images (only for assistant messages with image generation)
  generatedImages?: GeneratedImage[];
  // AI-generated documents (only for assistant messages with document generation)
  generatedDocuments?: GeneratedDocument[];
  // Skills the chat wrote, waiting for the person's click (ADR-327)
  skillProposals?: SkillProposalCard[];
  // Browser screenshot card (only for assistant messages with browser automation)
  browserScreenshot?: { url: string; alt: string };
  // Voice input metadata (only for user messages)
  source?: 'text' | 'voice';
  audioDurationSeconds?: number;
  // Per-message STT cost (only for user messages produced by a remote
  // transcription provider, e.g. ElevenLabs Scribe). Surfaced as a discreet
  // badge on the user bubble. NULL/absent for typed text and local Sherpa.
  sttProvider?: string | null;
  sttAudioDurationSeconds?: number | null;
  sttCostEur?: number | null;
  // Per-message TTS cost (only for assistant messages synthesised by a
  // paid TTS provider — Edge stays NULL/absent). Mirror of STT pattern
  // surfaced as a discreet badge on the assistant bubble (🔊 N chars).
  ttsProvider?: string | null;
  ttsModel?: string | null;
  ttsCharacters?: number | null;
  ttsCostEur?: number | null;
  // Execution trace (Lot 2 P2-V1): the backstage record of the agentic work
  // (steps + reasoning + duration) captured at the progress→answer flip and
  // attached here so it survives the response. Rendered as a collapsed
  // disclosure under the assistant bubble. Session-only in V1.
  executionTrace?: ExecutionTrace;
  /** What the turn actually performed, from the effect register (ADR-263). */
  performedEffects?: PerformedEffect[];
  // Message metadata (HITL responses, run_id, etc.)
  metadata?: Record<string, unknown>;
}

// SSE (Server-Sent Events) types
export type SSEStatus = 'connecting' | 'connected' | 'disconnected' | 'error';

/**
 * SSE chunk types — MUST mirror the backend ChatStreamChunk `type` Literal
 * (apps/api/src/domains/agents/api/schemas.py), which Pydantic enforces at
 * runtime on every emission path. Symmetry is guarded by
 * lib/sse-handlers/__tests__/sse-symmetry.test.ts. Phantom entries that were
 * never part of the wire contract were removed in the 2026-07 cleanup.
 */
export type SSEChunkType =
  | 'token'
  | 'router_decision'
  | 'error'
  | 'done'
  | 'hitl_interrupt'
  // HITL Streaming (Phase 4): Progressive question rendering
  | 'hitl_interrupt_metadata'
  | 'hitl_question_token'
  | 'hitl_interrupt_complete'
  | 'hitl_streaming_fallback'
  // Phase 5.5: Post-processing streaming (photo HTML injection, etc.)
  | 'content_replacement'
  // Phase 6: Execution step tracking (generic node/tool display)
  | 'execution_step'
  // LARS: Registry-First Architecture (side-channel data)
  | 'registry_update'
  | 'application_state_changed'
  // Legacy diagnostic frames are ignored without reading their metadata.
  | 'debug_metrics'
  | 'debug_metrics_update'
  // Voice TTS: Voice comment audio streaming
  | 'voice_comment_start'
  | 'voice_audio_chunk'
  | 'voice_complete'
  | 'voice_error'
  // Browser screenshots: progressive screenshot overlay
  | 'browser_screenshot';

export interface ChatStreamChunk {
  type: SSEChunkType;
  content: string;
  metadata?:
    | RouterMetadata
    | DoneMetadata
    | ToolApprovalMetadata
    | RegistryUpdateMetadata
    | Record<string, unknown>
    | null;
  error?: string;
  error_code?: string;
}

export interface DoneMetadata {
  run_id?: string;
  lia_card_actions?: CardActionsProjection;
  duration_ms?: number;
  total_tokens?: number;
  // ADR-117 Lot 3: synthesized done of a user-cancelled run — the partial
  // bubble is kept and badged "interrupted" (same flag as archived rows).
  cancelled?: boolean;
  // QW-5 (ADR-138): DB id of the archived assistant row so the live bubble
  // can target the feedback endpoint immediately. Absent on synthesized
  // dones (cancelled runs) — the buttons then appear after reload.
  archived_message_id?: string;
  // ADR-320: DB id of the turn's archived question, so a later sync of
  // the thread recognises the live user bubble instead of adding its row.
  archived_user_message_id?: string;
  // UXR Lot 4 (A2): tappable follow-up chips of the Initiative node —
  // 0-3 short user-language requests; also persisted in the archived
  // message_metadata so the chips survive a reload while latest.
  followup_suggestions?: string[];
  // Lot 1-A3: provenance line of the chips — the initiative's own stated
  // trigger, persisted in the archived message_metadata like the chips.
  initiative_motivation?: string;
  // ADR-375: the habit proposal this answer shows, as facts; untyped on
  // purpose, read through the door (`useChatProposal`) like the archived row.
  habit_proposal?: unknown;
  // ADR-390: the engine an AUTOMATIC turn ran on — absent when the person
  // chose the mode. Same key as the archived row, read through
  // `executionEngineOf`.
  execution_engine?: ExecutionEngine;
  // Token tracking metadata
  tokens_in?: number;
  tokens_out?: number;
  tokens_cache?: number;
  cost_eur?: number;
  message_count?: number;
  google_api_requests?: number;
  // Per-message TTS attribution (paid providers only — Edge stays absent).
  // Surfaces the 🔊 badge on the assistant bubble immediately at stream end
  // without requiring a page reload.
  tts_provider?: string;
  tts_model?: string;
  tts_characters?: number;
  tts_cost_eur?: number;
  // Skill activation
  skill_name?: string;
  // AI-generated images
  generated_images?: GeneratedImage[];
  // AI-generated documents (ADR-226)
  generated_documents?: GeneratedDocument[];
  // Skills proposed in the chat (ADR-327)
  skill_proposals?: SkillProposalCard[];
  application_interactions?: unknown;
  // Browser screenshot card
  browser_screenshot?: { url: string; alt: string };
  // Pages the agent handed to the person (ADR-403)
  browser_takeovers?: BrowserTakeoverCard[];
  /** Expressivity (ADR-253): the register the answering model declared
   * for THIS answer, for the avatar to overplay. Live-only — it is not
   * persisted, because a reloaded history must not re-perform. */
  expressivity?: {
    register: string;
    intensity: number;
    accent: string;
  };
  // Psyche Engine: mood state summary from post-response processing
  psyche_state?: {
    mood_label: string;
    mood_color: string;
    mood_pleasure: number;
    mood_arousal: number;
    mood_dominance: number;
    active_emotion: string | null;
    emotion_intensity: number;
    relationship_stage: string;
  };
}

export interface RouterMetadata {
  intention: string;
  confidence: number;
  context_label: string;
  next_node: string;
  reasoning?: string | null;
  router_decision?: {
    intention: string;
    confidence: number;
    selected_agent: string;
  };
}

// Phase 6: Execution step tracking metadata
export interface ExecutionStepMetadata {
  type: 'execution_step';
  step_type: 'tool' | 'node';
  step_name: string;
  status: 'started' | 'completed' | 'failed';
  emoji: string;
  i18n_key: string;
  category: 'system' | 'agent' | 'tool' | 'context';
}

// === LARS: Registry-First Architecture Types ===

/**
 * RegistryItemType - Types of items stored in LARS registry. Declared once, in
 * `lib/registry-items.ts`, held to the backend enum by a guard (native semantics lot 7).
 */
export type { RegistryItemType };

/**
 * RegistryItemMeta - Metadata for registry items
 */
export interface RegistryItemMeta {
  source: string; // Data source (e.g., "google_contacts")
  domain?: string; // Domain name (e.g., "contacts")
  tool_name?: string; // Tool that created this item
  step_id?: string; // Execution step ID
  ttl_seconds?: number; // Time-to-live in seconds
  timestamp: string; // ISO timestamp
}

/**
 * RegistryItem - Single item in LARS registry
 * Frontend resolves IDs in LLM content to these items
 */
export interface RegistryItem {
  id: string; // Unique ID (e.g., "contact_abc123")
  type: RegistryItemType; // Item type
  payload: Record<string, unknown>; // Actual data (contact details, email content, etc.)
  meta?: RegistryItemMeta; // Metadata — absent from some archived widgets (lib/registry-decode.ts)
  restored?: boolean; // Read back from history rather than received from the live stream
}

/**
 * RegistryUpdateMetadata - SSE metadata for registry_update events
 * Sent BEFORE tokens to ensure frontend has data to resolve IDs
 */
export interface RegistryUpdateMetadata {
  items: Record<string, RegistryItem>; // Map of id → RegistryItem
  count: number; // Number of items in this update
}

// === HITL (Human-in-the-Loop) Tool Approval Types ===
// Aligned with LangChain v1.0 HumanInTheLoopMiddleware format

/**
 * ActionRequest - Format from LangChain v1.0 HumanInTheLoopMiddleware
 * This is the official structure sent by the middleware when a tool requires approval
 */
export interface ActionRequest {
  name: string; // Tool name (e.g., "search_contacts_tool")
  args: Record<string, unknown>; // Tool arguments (renamed from 'arguments' for clarity)
  description: string; // Description of what the tool does
  // Note: The backend sends 'arguments' but we rename to 'args' for consistency
}

/**
 * ReviewConfig - Configuration for how to handle approval decisions
 * From LangChain v1.0 HumanInTheLoopMiddleware
 */
export interface ReviewConfig {
  action_name: string; // Tool name being reviewed
  allowed_decisions: ('approve' | 'edit' | 'reject')[]; // Allowed decision types
}

/**
 * ToolApprovalMetadata - SSE metadata payload from backend
 * Contains action_requests and review_configs from HumanInTheLoopMiddleware
 */
export interface ToolApprovalMetadata {
  type: 'tool_approval_request';
  action_requests: ActionRequest[]; // LangChain v1.0 format
  review_configs: ReviewConfig[]; // LangChain v1.0 format
  count?: number; // Optional count for convenience
  message_id?: string; // HITL Streaming: message ID for tracking
  generated_question?: string; // HITL Streaming: fallback question if streaming fails
}

/**
 * Browser geolocation data sent with chat requests.
 * Automatically captured when user grants permission.
 */
export interface BrowserGeolocation {
  lat: number;
  lon: number;
  accuracy?: number | null;
  timestamp?: number | null;
}

/**
 * Browser context data sent with chat requests.
 * Contains optional browser-side information that enriches the request.
 */
export interface BrowserContext {
  card_composition?: import('@/types/card-actions').CardCompositionWire;
  /** One of LIA's messages the request replies to, by id (ADR-381 amendment 2026-12-11). */
  reply_to?: import('@/types/reply').ReplyToWire;
  geolocation?: BrowserGeolocation | null;
  /** LIA avatar gender preference: 'male' or 'female' (affects TTS voice) */
  lia_gender?: 'male' | 'female' | null;
  /** Screen width in pixels for responsive rendering */
  viewport_width?: number | null;
}

export interface ChatRequest {
  message: string;
  user_id: string;
  session_id: string;
  context?: BrowserContext | null;
  /** IDs of uploaded file attachments to include in this message */
  attachment_ids?: string[] | null;
}

// === Voice TTS Types ===

/**
 * VoiceAudioChunk - Audio chunk for voice comment streaming.
 * Contains base64-encoded audio data and metadata for playback.
 */
/**
 * BrowserScreenshotData - Progressive screenshot data from browser automation.
 * Sent via SSE during browsing to show real-time page captures.
 */
export interface BrowserScreenshotData {
  image_base64: string;
  url: string;
  title: string;
}

export interface VoiceAudioChunk {
  audio_base64: string; // Base64-encoded audio data (MP3)
  phrase_index: number; // Index of the phrase (0-based)
  phrase_text?: string; // Text of the phrase (for debugging)
  is_last: boolean; // True if this is the last audio chunk
  duration_ms?: number | null; // Estimated duration in milliseconds
  mime_type: string; // MIME type (default: "audio/mpeg")
}

/**
 * VoiceMetadata - SSE metadata for voice events.
 */
export interface VoiceMetadata {
  run_id?: string;
  chunk_count?: number;
  error_type?: string;
}
