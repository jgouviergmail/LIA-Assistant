"""
API schemas for agents domain.
HTTP contract models for FastAPI endpoints (requests/responses).

These schemas are specific to the API layer and represent HTTP contracts.
Domain schemas (RouterOutput, etc.) are in domain_schemas.py.
"""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.core.application_device_snapshot import RecordingDeviceSnapshot
from src.core.card_composition import CardCompositionRequest
from src.core.constants import (
    CHAT_MESSAGE_MAX_LENGTH,
    ENTITY_RESOLUTION_MAX_CANDIDATES_CAP,
    HITL_EDIT_INSTRUCTIONS_MAX_CHARS,
)
from src.core.conversation_selection import ConversationSelection
from src.core.reply_context import ReplyToRequest
from src.domains.agents.capability_directives import DirectiveCapability


class BrowserGeolocation(BaseModel):
    """
    Browser geolocation data from navigator.geolocation API.

    Sent automatically with each message when user has granted permission.
    Used for "nearby", "around me" queries and as fallback for home location.
    """

    lat: float = Field(ge=-90, le=90, description="Latitude coordinate")
    lon: float = Field(ge=-180, le=180, description="Longitude coordinate")
    accuracy: float | None = Field(default=None, ge=0, description="Accuracy in meters (optional)")
    timestamp: int | None = Field(
        default=None, description="Timestamp in milliseconds since epoch (optional)"
    )


class BrowserContext(BaseModel):
    """
    Browser context data sent with chat requests.

    Contains optional browser-side information that enriches the request:
    - geolocation: User's current position (if permission granted)
    - lia_gender: LIA avatar gender preference (affects TTS voice selection)
    - viewport: Device viewport type (affects response formatting)
    """

    card_composition: CardCompositionRequest | None = None
    reply_to: ReplyToRequest | None = Field(
        default=None,
        description=(
            "LIA's archived message the person replies to; the server reads what it says "
            "(ADR-381 amendment 2026-12-11)."
        ),
    )
    geolocation: BrowserGeolocation | None = Field(
        default=None, description="Browser geolocation (if permission granted)"
    )
    lia_gender: Literal["male", "female"] | None = Field(
        default=None,
        description="LIA avatar gender preference: 'male' or 'female' (affects TTS voice selection)",
    )
    viewport: Literal["mobile", "tablet", "desktop"] | None = Field(
        default=None,
        description="Device viewport type: 'mobile' (<=430px), 'desktop' (>430px). "
        "'tablet' accepted for compatibility but renders as desktop. "
        "Breakpoint configured via V3_DISPLAY_VIEWPORT_MOBILE_MAX_WIDTH in .env",
    )
    viewport_width: int | None = Field(
        default=None,
        description="Screen width in pixels. If provided, server uses env breakpoints to determine viewport. "
        "Takes precedence over 'viewport' string if both are provided.",
    )


def composition_request(context: BrowserContext | None) -> CardCompositionRequest | None:
    return context.card_composition if context else None


def reply_request(context: BrowserContext | None) -> ReplyToRequest | None:
    """The archived message a request replies to, as the browser named it, if any."""
    return context.reply_to if context else None


class HitlDecisionRequest(BaseModel):
    """Structured one-click HITL decision (Lot 1 option B).

    Sent by the frontend approval card INSTEAD of a natural-language reply.
    When present (and a matching interrupt is pending), the resume path maps
    it deterministically — no LLM classifier call. The natural-language
    channel stays fully functional in parallel (voice, typed replies).

    Scope: ``confirm``/``cancel`` (V1) plus ``edit`` with modification
    instructions on a draft card (P1-V2 — routes the live draft_modifier
    loop, classifier bypassed).
    """

    message_id: str = Field(
        min_length=1,
        max_length=200,
        description="HITL session identifier of the card the user acted on.",
    )
    action: str = Field(
        min_length=1,
        max_length=32,
        description=(
            "Selected action id ('confirm', 'cancel', 'edit'; 'select' or 'none' on a "
            "« which of these? » card)."
        ),
    )
    modification_instructions: str | None = Field(
        default=None,
        max_length=HITL_EDIT_INSTRUCTIONS_MAX_CHARS,
        description=(
            "Free-text draft modification instructions. Required when action "
            "is 'edit' on a draft card; ignored otherwise."
        ),
    )
    selected_index: int | None = Field(
        default=None,
        ge=1,
        le=ENTITY_RESOLUTION_MAX_CANDIDATES_CAP,
        description=(
            "The 1-based option a « which of these? » card's button names (ADR-367). "
            "Required when action is 'select'; ignored otherwise."
        ),
    )


class CapabilityDirectiveRequest(BaseModel):
    """A capability the user invoked directly, alongside the displayed prose.

    Same doctrine as :class:`HitlDecisionRequest`: a click carries certainty,
    and re-deriving that certainty from a French sentence is how it gets lost.
    Measured 2026-08-01 — the 360° tool scored 0.853, the catalogue's best, and
    the plan named ``get_emails_tool`` (ADR-191).

    ``capability`` is a CLOSED literal, so this endpoint can never be used to
    name an arbitrary tool: the browser asks for a capability, the server
    decides which read-only tool implements it
    (``domains/agents/capability_directives.py``). The message itself is still
    what the user sees and what the assistant answers.

    The directive does two things and only two: it guarantees the capability is
    part of the plan, and it removes the steps that capability already answers
    (``supersedes``) — a lookup that ignores the subject contradicts the
    overview instead of enriching it. Everything else the planner produced is
    kept.
    """

    capability: DirectiveCapability = Field(
        description="User-invocable capability (closed allowlist).",
    )
    subject: str = Field(
        min_length=2,
        max_length=120,
        description="Subject the capability applies to (e.g. the person's name).",
    )


class ChatRequest(ConversationSelection):
    """
    Request to send a message to the agent.

    HTTP contract for POST /agents/chat/stream endpoint.

    Attributes:
        message: User message content.
        user_id: User UUID (from session).
        session_id: Session identifier for conversation context.
        context: Browser context (geolocation, etc.) - sent automatically.
        attachment_ids: Optional list of uploaded attachment UUIDs.
        hitl_decision: Optional structured one-click HITL decision — bypasses
            the reply classifier when it matches the pending interrupt.
        directive: Optional capability the user invoked directly (the 360°
            button); guarantees it reaches the plan (ADR-191).
    """

    message: str = Field(
        min_length=1,
        max_length=CHAT_MESSAGE_MAX_LENGTH,
        description="User message content",
    )
    user_id: uuid.UUID = Field(description="User UUID")
    recording_device: RecordingDeviceSnapshot | None = None
    session_id: str = Field(description="Session identifier")
    context: BrowserContext | None = Field(
        default=None,
        description="Browser context (geolocation, etc.) - sent automatically by frontend",
    )
    # Optional STT cost metadata forwarded by the frontend after a successful
    # remote transcription (ElevenLabs Scribe). The voice WebSocket handler
    # has already updated user_statistics; the backend simply persists these
    # values on the user ConversationMessage so the per-message cost is
    # auditable. None for text-only or local-Sherpa user messages.
    stt_provider: str | None = Field(
        default=None,
        max_length=50,
        description="STT provider that produced this message (e.g. 'elevenlabs').",
    )
    stt_audio_duration_seconds: float | None = Field(
        default=None,
        ge=0.0,
        description="Authoritative audio duration in seconds returned by the STT provider.",
    )
    stt_cost_usd: float | None = Field(
        default=None,
        ge=0.0,
        description="STT cost in USD computed from the audio-priced model.",
    )
    stt_cost_eur: float | None = Field(
        default=None,
        ge=0.0,
        description="STT cost in EUR computed from the audio-priced model.",
    )
    attachment_ids: list[uuid.UUID] | None = Field(
        default=None,
        max_length=10,
        description="IDs of uploaded file attachments to include in this message",
    )
    hitl_decision: HitlDecisionRequest | None = Field(
        default=None,
        description=(
            "Structured one-click HITL decision (Lot 1 option B). When present "
            "and matching the pending interrupt, the resume path bypasses the "
            "reply classifier. Ignored by channels (NL-only surfaces)."
        ),
    )
    directive: CapabilityDirectiveRequest | None = Field(
        default=None,
        description=(
            "Capability the user invoked directly (ADR-191). When present, the "
            "planner guarantees it is part of the plan and drops the steps it "
            "already answers; every other step is kept. Absent = unchanged "
            "prose path."
        ),
    )
    live_session_id: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{32}$",
        description=(
            "Live mode (ADR-299): the session this request was spoken in. Stamped on "
            "the archived user row so the session's end can add up its turns."
        ),
    )
    spoken_text: str | None = Field(
        default=None,
        max_length=CHAT_MESSAGE_MAX_LENGTH,
        description=(
            "Live mode: the person's words as transcribed, kept beside the delegated request."
        ),
    )


class PendingHitlResponse(BaseModel):
    """Pending HITL interrupt exposed for card rehydration (Lot 1 T1.4).

    Returned by GET /agents/hitl/pending so a reloaded page can rebuild the
    approval card: the ``hitl_interrupt_metadata`` SSE chunk is not part of
    the archived history, only this Redis-backed state survives a refresh.
    """

    message_id: str | None = Field(
        default=None,
        description="HITL session identifier (None for legacy pendings stored before persistence).",
    )
    action_requests: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Interrupt action requests, verbatim per-type payloads (same shapes as the SSE chunk).",
    )
    interrupt_ts: str | None = Field(
        default=None,
        description="ISO timestamp of the interrupt (drives frontend expiry display).",
    )
    generated_question: str | None = Field(
        default=None,
        description="The question streamed at interrupt time (already archived in history; provided for context).",
    )


class ChatStreamChunk(BaseModel):
    """
    SSE stream chunk for real-time chat responses.

    HTTP contract for SSE (Server-Sent Events) streaming.

    Chunk Types:
        - token: Individual response token (for streaming text)
        - content_replacement: Full content replacement after post-processing (Phase 5.5)
        - router_decision: Router metadata (intention, confidence, etc.)
        - execution_step: Execution step tracking (node/tool with emoji and i18n)
        - hitl_interrupt: HITL interrupt (used in resumption strategies)
        - hitl_interrupt_metadata: HITL streaming metadata (step 1: immediate)
        - hitl_question_token: HITL streaming question token (step 2: progressive)
        - hitl_interrupt_complete: HITL streaming completion (step 3: finalize)
        - error: Error message
        - done: Completion signal with final metadata

    This Literal is the single source of truth for the SSE wire contract:
    Pydantic enforces it at runtime on every emission path (including the
    LangGraph custom-mode passthrough), and the frontend symmetry test
    (apps/web/src/lib/sse-handlers/__tests__/sse-symmetry.test.ts) re-parses
    it to guarantee every type has a frontend handler. Never-emitted entries
    (planner_metadata, planner_error, hitl_clarification_*, hitl_question,
    hitl_rejection*) were removed in the 2026-07 contract cleanup — add a
    type back only together with its emission site and frontend handler.

    Attributes:
        type: Chunk type (see above for full list).
        content: Content of the chunk (varies by type).
        metadata: Optional metadata (routing info, plan details, validation errors,
                  token count, tool approvals, action_requests, etc.).
    """

    type: Literal[
        "token",
        "content_replacement",  # Phase 5.5: Post-processed content replacement
        "router_decision",
        "execution_step",  # Phase 6: Execution step tracking (nodes/tools)
        # Data Registry: Registry-First Architecture (side-channel data)
        "registry_update",  # Data Registry: Registry items for frontend rendering (emitted BEFORE tokens)
        "application_state_changed",  # Addressed hints; clients reread current authorized values.
        # Debug Panel: Scoring metrics for threshold tuning (only emitted when DEBUG=true)
        "hitl_interrupt",  # HITL interrupt (used in resumption strategies)
        "hitl_interrupt_metadata",  # HITL Streaming: Step 1 - Metadata chunk (immediate)
        "hitl_question_token",  # HITL Streaming: Step 2 - Progressive question tokens
        "hitl_interrupt_complete",  # HITL Streaming: Step 3 - Completion signal
        "hitl_streaming_fallback",  # HITL Streaming: Fallback event when LLM streaming fails
        # Voice TTS: Voice comment audio streaming
        "voice_comment_start",  # Voice: Start of voice comment generation
        "voice_audio_chunk",  # Voice: Audio chunk (base64 MP3)
        "voice_complete",  # Voice: Voice comment completed
        "voice_error",  # Voice: TTS error (graceful degradation)
        # Browser: Progressive screenshot side-channel
        "browser_screenshot",  # Browser: Progressive screenshot thumbnail (base64 JPEG)
        "error",
        "done",
    ] = Field(description="Type of stream chunk")
    content: str | dict = Field(description="Content of the chunk")
    metadata: dict | None = Field(
        default=None,
        description="Optional metadata (routing info, token count, tool approvals, etc.)",
    )


#: The notices a turn streams while it waits for the person's servers (spec 2026-10-21 §5.6).
#: ``mcp_preparation`` is a progress step (``execution.steps.*``, drawn by the step
#: accumulator like every other step); the four others are per-server notices.
MCPPreparationKey = Literal[
    "mcp_preparation",
    "chat.mcp_preparation.slow",
    "chat.mcp_preparation.deferred",
    "chat.mcp_preparation.ready",
    "chat.mcp_preparation.failed",
]


class MCPPreparationNotice(BaseModel):
    """The metadata of one ``execution_step`` chunk about a personal server's preparation.

    Structured data and a label key only: the browser words it in the person's
    language. Never part of the state, the archive or the answer's timing.
    """

    step_type: Literal["mcp_preparation"] = Field(
        default="mcp_preparation", description="Routes the chunk to the preparation notices."
    )
    i18n_key: MCPPreparationKey = Field(description="The label key the browser translates.")
    emoji: str | None = Field(
        default=None, description="The progress step's glyph; None on a per-server notice."
    )
    server_key: str | None = Field(
        default=None,
        description="The server's id — stable across one turn's notices; None for the generic step.",
    )
    server_name: str | None = Field(
        default=None, description="The server's name as the person wrote it, shown as text."
    )
    phase: Literal["discovering", "slow", "ready", "failed", "timed_out", "deferred"] = Field(
        description="The preparation phase the notice reports."
    )
    elapsed_ms: int = Field(ge=0, description="Milliseconds since the turn started preparing.")
