"""
Centralized field names for database models, API responses, and state management.

This module provides constants for commonly used field names to:
- Prevent typos (IDE autocomplete)
- Enable easy refactoring (rename globally)
- Provide centralized documentation

Usage:
    from core.field_names import FIELD_USER_ID, FIELD_STATUS

    query = {"user_id": FIELD_USER_ID}  # Old
    query = {FIELD_USER_ID: user_value}  # New (typo-safe)

Author: Claude Code (Sonnet 4.5)
Date: 2025-11-15
"""

# ============================================================
# DATABASE / MODEL FIELD NAMES
# ============================================================

# Identity & Authentication
FIELD_USER_ID = "user_id"
FIELD_SESSION_ID = "session_id"
FIELD_THREAD_ID = "thread_id"
FIELD_CONVERSATION_ID = "conversation_id"
FIELD_CONVERSATION_REVISION = "conversation_revision"
FIELD_CONVERSATION_KIND = "conversation_kind"
FIELD_STREAM_ID = "stream_id"
FIELD_RUNTIME_ID = "runtime_id"
FIELD_RUNTIME_SCOPE = "runtime_scope"
FIELD_EXECUTION_SCOPE = "execution_scope"
FIELD_ACTIVITY_ID = "activity_id"
FIELD_WORKER_ID = "worker_id"
FIELD_OWNER_TOKEN = "owner_token"
FIELD_FENCE = "fence"

# Agents & LangGraph
FIELD_RUN_ID = "run_id"
# ADR-390: the engine an « auto » turn ran in, on its answer (the badge reads it).
FIELD_EXECUTION_ENGINE = "execution_engine"
FIELD_TURN_ID = "turn_id"
FIELD_STEP_ID = "step_id"
# ADR-367: a step another step of the plan depends on — a means, not what was shown.
FIELD_INTERMEDIATE_STEP = "intermediate_step"
FIELD_WAVE_ID = "wave_id"
FIELD_PLAN_ID = "plan_id"
#: The tool parameter the executor fills with a ``ToolRuntime``. It is
#: plumbing, not intent: the effect ledger excludes it from the evidence,
#: because ``str()`` of a fresh object carries its ADDRESS and two identical
#: calls would then digest differently.
FIELD_INJECTED_RUNTIME = "runtime"

FIELD_AGENT_NAME = "agent_name"
FIELD_AGENT_TYPE = "agent_type"
FIELD_NODE_NAME = "node_name"
FIELD_TOOL_NAME = "tool_name"
# RunnableConfig.configurable flag: True for automated runs (e.g. scheduled
# actions) so response_node skips long-term memory / interest / journal / psyche
# extraction. Only direct user inputs (web chat, channels, voice) feed those.
FIELD_IS_AUTOMATED_SOURCE = "is_automated_source"
# Live mode (ADR-299): the session a delegated turn was spoken in, and what the
# person actually said (the request is the model's transcription of it).
FIELD_LIVE_SESSION_ID = "live_session_id"
# The closing card's figures block (ADR-299/ADR-301). Its OWN key, never an origin
# kind: `with_origin_stamp` writes `metadata[origin.kind]`, and a relayed turn's
# origin is `live_session` — a card archived under that origin would have had
# its figures REPLACED by the stamp (review 2026-09-20).
FIELD_LIVE_SUMMARY = "live_summary"
FIELD_SPOKEN_TEXT = "spoken_text"
# Archive metadata: the message of LIA's a person's request replies to — its id, its
# instant and a display excerpt (ADR-381 amendment 2026-12-11). The row's content
# stays the person's words; the chat shows the excerpt on their bubble.
FIELD_REPLY_TO = "reply_to"
# Archive metadata: the person's note, read by the loop while the answer was being
# written (ADR-385). A turn's fourth kind of row: a predicate over a turn's person
# rows names it, or a note would be taken for the turn's request.
FIELD_TURN_NOTE = "turn_note"
# Archive metadata: the row belongs to an out-of-turn run and must not be read
# back into the chat (ADR-276). Declared here because TWO sides depend on the
# same spelling — the stamp that writes it (`agents/api/run_origin.py`) and the
# ONE archive write that turns it into the `hidden` COLUMN
# (`ConversationRepository.create_message`). Proved necessary the hard way: the
# stamp wrote the metadata, nothing wrote the column, and both rows of a real
# run showed up in the chat with every test green.
FIELD_HIDDEN = "hidden"
# Message metadata: the person's own device a row came through (external access,
# spec 2026-11-29): the key's grant id and its kind, never its secret.
FIELD_EXTERNAL_ACCESS = "external_access"
# Connector metadata: the address of the provider account a grant belongs to.
FIELD_OAUTH_ACCOUNT_EMAIL = "oauth_account_email"
# Connector metadata of LIA's own mailbox (spec 2026-12-23): where its history is read
# from next, when that position was last written, and whether the person's own sending
# identities could be read when it was connected (``clear`` | ``unknown``).
FIELD_LIA_MAILBOX_HISTORY_ID = "lia_mailbox_history_id"
FIELD_LIA_MAILBOX_HISTORY_AT = "lia_mailbox_history_at"
FIELD_LIA_MAILBOX_IDENTITY_CHECK = "lia_mailbox_identity_check"
# Message metadata: the e-mail of the person's a turn answers (spec 2026-12-23) — the id
# of its ledger row, never an address nor a word of it.
FIELD_LIA_MAILBOX = "lia_mailbox"
# Message metadata: the session of a lived-in account's holder — a model — that started
# the turn (spec 2026-12-22): its id in the administrator's journal, never a word.
FIELD_RESIDENT = "resident"
# RunnableConfig.configurable: normalized person names resolved for the turn
# (from memory reference resolution), consumed by the runtime semantic
# parameter guard in the parallel executor.
FIELD_RESOLVED_PERSON_NAMES = "resolved_person_names"
# RunnableConfig.configurable: the person's request for the turn, which the
# same guard hands to the value-kind judgment (ADR-120 amendment 2026-10-11).
FIELD_GUARD_REQUEST = "guard_request"

# LLM & Tokens
FIELD_TOKENS_IN = "tokens_in"
FIELD_TOKENS_OUT = "tokens_out"
FIELD_TOKENS_CACHE = "tokens_cache"
FIELD_COST_EUR = "cost_eur"
FIELD_MODEL_NAME = "model_name"

# Status & State
FIELD_STATUS = "status"
FIELD_ROLE = "role"
FIELD_ERROR_CODE = "error_code"
#: A refusal of a tool's own rate window, before the tool ran: re-running it cannot
#: repeat an act; ``retry_after_seconds`` beside it says when (ADR-017 amendment).
FIELD_REFUSED_BEFORE_RUN = "refused_before_run"
#: The seconds a refused call waits before its window frees a slot.
FIELD_RETRY_AFTER_SECONDS = "retry_after_seconds"

# ADR-303: the shape a failed step takes in ``completed_steps`` is WRITTEN and
# READ through these names. The reader that once looked for ``status`` found
# nothing for the whole life of the pipeline — writer and reader must share the
# constant, not a convention.
FIELD_SUCCESS = "success"
FIELD_ERROR = "error"
#: The words of a connector refusal that declares its failure by its code alone
#: (``mailbox_draft_base.refusal``), read by the failure net (ADR-347).
FIELD_MESSAGE = "message"
FIELD_FAILED_STEPS = "failed_steps"
#: Stamped by the FOR_EACH aggregator on the entry it writes under the original
#: step id: a reader listing failures skips it — its items are listed one by one.
FIELD_FOR_EACH_AGGREGATE = "_for_each_aggregate"
#: The items of a FOR_EACH that failed, carried by its aggregate (``step_id``,
#: ``error``, ``error_code`` each): the aggregate is built from the items that
#: succeeded, and the mapper lists one failed step per entry (ADR-347).
FIELD_FOR_EACH_FAILED_ITEMS = "_for_each_failed_items"
#: What a FOR_EACH left of its list, carried by its aggregate: ``found`` items in the
#: list, ``left`` of them never run, and the ``reason``. Written by
#: ``orchestration/for_each_aggregation``, told by the turn's honesty block: ten mails out
#: of twenty-five are never told as « your mails » (ADR-185).
FIELD_FOR_EACH_LEFT_OUT = "_for_each_left_out"
#: A payload's own word that it is a part of what was asked, one of those
#: ``core/tool_outcome.declared_completeness`` reads: a FOR_EACH's aggregate says it when
#: one of its items did.
FIELD_PARTIAL = "partial"
#: The data blocks a read step's tool projected for the pipeline's response
#: model, one record per tool call (a FOR_EACH concatenates its items'). Written
#: by ``orchestration/tool_data_projection`` alone, read by the response's tool
#: data section, removed from every persisted copy that is not the turn's own
#: (ADR-347).
FIELD_TOOL_DATA = "_tool_data"
#: What a tool's step accomplished, shown under its line in the live trace
#: (2026-10-24): the items a read returned and the ones that reached the model,
#: written on the ReAct ``ToolMessage`` and read by the stream's step outcomes.
FIELD_ITEMS_FOUND = "items_found"
FIELD_ITEMS_SHOWN = "items_shown"
#: One tool call's identity across its « started » and « finished » steps.
FIELD_STEP_KEY = "step_key"
#: A step's counts — calls, found, shown, failed: integers, never words.
FIELD_OUTCOME = "outcome"
FIELD_ERROR_MESSAGE = "error_message"
FIELD_ERROR_TYPE = "error_type"
FIELD_IS_ACTIVE = "is_active"

# Content & Data
FIELD_CONTENT = "content"
FIELD_QUERY = "query"
FIELD_OUTPUT = "output"
FIELD_RESOURCE_NAME = "resource_name"
FIELD_INDEX = "index"  # Item index in lists (1-based)
FIELD_METADATA = "metadata"  # Metadata dictionaries (LangChain, LangGraph, custom)
# The configured slot and provider of a model call, in callback metadata. The
# factory stamps both on every model it builds (a model's own metadata wins over
# the caller's config, whose graph-level value is « agent_graph »), the
# instrumented config writes the slot too, and the token callback reads both.
FIELD_LLM_TYPE = "llm_type"
FIELD_LLM_PROVIDER = "llm_provider"
FIELD_PARAMETERS = "parameters"  # Tool/function parameters
FIELD_RESULT = "result"  # Tool/agent result data
# A stored step's words beside a result of its tool's own (ADR-074 amendment 2026-12-12):
# reserved and internal, so no tool's data can be read as a step's words.
FIELD_STEP_WORDS = "_step_words"
FIELD_REACT_SYNTHESIS = "react_synthesis"  # ReAct loop's final answer (response passthrough key)
# E-mail message body and its pagination (ADR-287): the clean text, the part
# served, the number of parts — read by the detail levels and the digest step.
FIELD_BODY = "body"
FIELD_BODY_PART = "body_part"
FIELD_BODY_PARTS = "body_parts"
# Payload fields a tool withholds from the model but the card still draws (the
# e-mail body under ``metadata`` — ADR-287 amendment). Transient: the tool puts
# them under this key, ``create_registry_item`` moves them to
# ``RegistryItemMeta.display`` before any copy of the payload is taken.
FIELD_DISPLAY_ONLY = "_display_only"
# The handle of a draft in the person's MAILBOX (ADR-344): Gmail's draft
# resource id, the message id on Graph, the UID on IMAP. Never a confirmation
# card's ``draft_id``, which outcome evidence reads as « awaiting confirmation ».
FIELD_MAILBOX_DRAFT_ID = "mailbox_draft_id"
# Provider version of the complete draft, including MIME and file bytes.
# Never inferred from the plain-text card or its attachment names alone.
FIELD_MAILBOX_DRAFT_REVISION = "mailbox_draft_revision"
FIELD_MAILBOX_DRAFT_HTML = "mailbox_draft_html"

# Connectors & OAuth
FIELD_CONNECTOR = "connector"
FIELD_CONNECTOR_TYPE = "connector_type"

# Timestamps
FIELD_CREATED_AT = "created_at"
FIELD_CACHED_AT = "cached_at"
FIELD_TIMESTAMP = "timestamp"

# Counts & Totals
FIELD_TOTAL = "total"
FIELD_TOTAL_COUNT = "total_count"
FIELD_MESSAGE_COUNT = "message_count"
FIELD_USER_MESSAGE_COUNT = "user_message_count"
# How many messages of a listing PAGE a check the provider's search could not
# carry set aside (RC3.1): the page holds fewer than asked while more may
# follow. Written by the client, read by the tools that publish the page.
FIELD_SET_ASIDE_ON_PAGE = "set_aside_on_page"
# Whether the token a listing PAGE names counts places, where every other says where the
# page ended: what leaves the mailbox before it is followed hides as many messages from the
# next page. Written by the client (Graph's word searches), read by ``readable_mail``.
FIELD_PAGE_TOKEN_COUNTS_PLACES = "page_token_counts_places"
# How many hits of a listing PAGE the provider listed but could not be read
# (F11): the page is partial, never presented as whole. Written by the client
# that reads each hit, read by every reader that publishes the page.
FIELD_SKIPPED_HITS = "skipped_hits"
# Whether a search of the mailbox stopped before the number asked while more may match
# (``connectors/readable_mail``): written by the tool that lists, never read as an end.
FIELD_SEARCH_TRUNCATED = "search_truncated"
# The most messages one request of the mail tool serves, when a page reached it and the
# mailbox names a next one: a count the person asked above it was brought down to it before
# the call, and the answer says so (ADR-185) — never that these are all the e-mails.
FIELD_PAGE_CEILING = "page_ceiling"

# Token Aggregation (conversation totals)
FIELD_TOTAL_TOKENS_IN = "total_tokens_in"
FIELD_TOTAL_TOKENS_OUT = "total_tokens_out"
FIELD_TOTAL_TOKENS_CACHE = "total_tokens_cache"
FIELD_TOTAL_COST_EUR = "total_cost_eur"

# Google API Tracking (Maps Platform)
FIELD_GOOGLE_API_REQUESTS = "google_api_requests"
FIELD_GOOGLE_API_COST_EUR = "google_api_cost_eur"
FIELD_GOOGLE_API_COST_USD = "google_api_cost_usd"

# Google API Aggregation (user statistics)
FIELD_TOTAL_GOOGLE_API_REQUESTS = "total_google_api_requests"
FIELD_TOTAL_GOOGLE_API_COST_EUR = "total_google_api_cost_eur"

# Google API Billing Cycle
FIELD_CYCLE_GOOGLE_API_REQUESTS = "cycle_google_api_requests"
FIELD_CYCLE_GOOGLE_API_COST_EUR = "cycle_google_api_cost_eur"

# HITL (Human-in-the-Loop)
FIELD_ACTION_REQUESTS = "action_requests"
FIELD_DECISION = "decision"
FIELD_INTERRUPT_DATA = "interrupt_data"
FIELD_TYPE = "type"  # Generic type field (HITL action type, etc.)
FIELD_DRAFT_ID = "draft_id"  # Draft identifier for draft_critique HITL
# A new request abandoning the question still pending (ADR-367 amendment)
FIELD_ABANDON_PENDING = "abandon_pending"
# ADR-418 — a person's grants (« stop asking before this act toward this target »):
# what a draft card's « Stop asking… » would grant (on its action request);
FIELD_STANDING_OFFER = "standing_offer"
# the decision field the card's own click alone sets (confirmed AND granted);
FIELD_STANDING_GRANT = "standing_grant"
# the act whose grants answered a draft in a run nobody can answer (on the draft);
FIELD_STANDING_APPROVAL = "standing_approval"
# where the effect gate stamps those acts, by draft id, on the output that built them.
FIELD_STANDING_APPROVALS = "standing_approvals"

# Proactive Messages Metadata (interest/heartbeat notifications archived in
# conversation_messages.message_metadata JSONB)
FIELD_TARGET_ID = "target_id"  # Reference to the source entity (interest_id, heartbeat_id, ...)
FIELD_FEEDBACK_ENABLED = "feedback_enabled"  # Whether feedback buttons should be shown
# Whether the open app shows the live notification as a toast (ADR-406): stamped once, server-side,
# in the live event and the push data, so every surface obeys the person's ONE choice.
FIELD_TOAST = "toast"
# Whether a notification speaks to its reader as an ADMINISTRATOR of the instance (ADR-276
# amendment 2026-12-24): declared by its producer, read by the archive (the exchange history
# keeps none, ADR-416) and by whatever speaks to the person or describes them.
FIELD_ADMINISTRATION_NOTICE = "administration_notice"
FIELD_FEEDBACK_SUBMITTED = "feedback_submitted"  # Persisted after user submits feedback
FIELD_FEEDBACK_VALUE = "feedback_value"  # Feedback kind (thumbs_up/thumbs_down/block)

# Execution trace persisted with the assistant message (ADR-133 V2).
# Value shape: {"steps": [{"emoji", "i18n_key", "category"}], "duration_ms": int | None}
FIELD_EXECUTION_TRACE = "execution_trace"

# Response feedback persisted on ordinary assistant messages (QW-5, ADR-138).
# Value shape: {"verdict": "thumbs_up"|"thumbs_down", "comment": str | None}
FIELD_RESPONSE_FEEDBACK = "response_feedback"
# Journal entry IDs injected into the turn's context (IDs only — no content).
# Written at archive so a later 👍/👎 can feed the evidence/contradiction
# counters of exactly the entries that shaped the answer.
FIELD_INJECTED_JOURNAL_IDS = "injected_journal_ids"
FIELD_INJECTED_JOURNAL_REVISIONS = "injected_journal_revisions"

# Tappable follow-up suggestions of the Initiative node (UXR Lot 4, A2) —
# carried in BOTH the SSE done chunk and the archived message metadata so the
# chips render live and survive a reload while the answer stays the latest.
FIELD_FOLLOWUP_SUGGESTIONS = "followup_suggestions"
FIELD_INITIATIVE_MOTIVATION = "initiative_motivation"
# The habit proposal a chat answer shows (ADR-375): the proposal's FACTS, on the
# same two roads as the chips, phrased by the card in the reader's language.
FIELD_HABIT_PROPOSAL = "habit_proposal"

# Data Registry & Correlation (Correlated Display)
FIELD_REGISTRY_ID = "_registry_id"  # Internal registry item ID (enriched in structured_data)
FIELD_CORRELATION_PARENT_ID = "_correlation_parent_id"  # System param for FOR_EACH correlation
FIELD_CORRELATED_TO = "correlated_to"  # RegistryItemMeta field linking child to parent

# ============================================================
# USAGE LIMITS (per-user quotas)
# ============================================================
FIELD_TOKEN_LIMIT_PER_CYCLE = "token_limit_per_cycle"
FIELD_MESSAGE_LIMIT_PER_CYCLE = "message_limit_per_cycle"
FIELD_COST_LIMIT_PER_CYCLE = "cost_limit_per_cycle"
FIELD_TOKEN_LIMIT_ABSOLUTE = "token_limit_absolute"
FIELD_MESSAGE_LIMIT_ABSOLUTE = "message_limit_absolute"
FIELD_COST_LIMIT_ABSOLUTE = "cost_limit_absolute"
FIELD_IS_USAGE_BLOCKED = "is_usage_blocked"
FIELD_BLOCKED_REASON = "blocked_reason"
FIELD_USAGE_LIMIT_STATUS = "usage_limit_status"

# ============================================================
# IMAGE GENERATION (cost tracking)
# ============================================================
FIELD_IMAGE_GENERATION_REQUESTS = "image_generation_requests"
FIELD_IMAGE_GENERATION_COST_EUR = "image_generation_cost_eur"

# ============================================================
# TTS (per-message cost on conversation_messages, mirror STT)
# ============================================================
FIELD_TTS_PROVIDER = "tts_provider"
FIELD_TTS_MODEL = "tts_model"
FIELD_TTS_CHARACTERS = "tts_characters"
FIELD_TTS_COST_USD = "tts_cost_usd"
FIELD_TTS_COST_EUR = "tts_cost_eur"
FIELD_TTS_USD_TO_EUR_RATE = "tts_usd_to_eur_rate"

# ============================================================
# HEALTH METRICS (iPhone Shortcuts ingestion)
# ============================================================
FIELD_HEART_RATE = "heart_rate"
FIELD_STEPS = "steps"

# ============================================================
# PROACTIVE DISCUSSIONS (ADR-358)
# ============================================================
# The pause an opening's "not now" reaction promises, written into its message
# when it is published and applied by the reaction: the label states exactly
# what the click does, whatever the setting became since.
FIELD_DISCUSSION_PAUSE_HOURS = "discussion_pause_hours"

# ============================================================
# TASKS READ ACROSS LISTS (2026-11-10)
# ============================================================
# What a task carries once it stands among the tasks of other lists: its own
# list's real id (where an act on it runs, where the Tools open it) and that
# list's name (what a card shows). Written by the one walk
# (`connectors/clients/task_lists`), read by the assistant's tools and cards.
FIELD_TASK_LIST_ID = "tasklist_id"
FIELD_TASK_LIST_NAME = "taskListName"

# A calendar's structured physical destination, distinct from its free location label.
FIELD_EVENT_LOCATION_ADDRESS = "location_address"
# Where an entity is, as ONE text a person and a geocoder read: its name, then its
# address, each said once (``core.place_text``) — an event's, a place's (ADR-335).
FIELD_WHERE = "where"

# A message's place in its conversation (ADR-379): what a mailbox itself says of a
# message, beside the e-mail vocabulary's own fields (ADR-287). The mark a provider
# keeps on a message it answered (Graph's last verb, IMAP's \Answered; Gmail keeps
# none), the instant it dates that mark with (epoch milliseconds, as
# `internalDate`), and the Message-ID a message says it answers. Written by the
# normalisers, read by the one decider (`connectors/clients/conversation_replies`).
FIELD_MAIL_ANSWERED = "answered"
FIELD_MAIL_ANSWERED_AT = "answered_at"
FIELD_MAIL_IN_REPLY_TO = "in_reply_to"

# ============================================================
# FIELD GROUPS (for validation, serialization)
# ============================================================

# Identity fields (PII - sensitive data)
IDENTITY_FIELDS = frozenset(
    [
        FIELD_USER_ID,
        FIELD_SESSION_ID,
        FIELD_CONVERSATION_ID,
    ]
)

# LangGraph state fields
LANGGRAPH_STATE_FIELDS = frozenset(
    [
        FIELD_RUN_ID,
        FIELD_TURN_ID,
        FIELD_STEP_ID,
        FIELD_WAVE_ID,
        FIELD_PLAN_ID,
        FIELD_AGENT_NAME,
        FIELD_NODE_NAME,
    ]
)

# Token/Cost fields (metrics)
TOKEN_FIELDS = frozenset(
    [
        FIELD_TOKENS_IN,
        FIELD_TOKENS_OUT,
        FIELD_TOKENS_CACHE,
        FIELD_COST_EUR,
    ]
)

# Google API fields (metrics)
GOOGLE_API_FIELDS = frozenset(
    [
        FIELD_GOOGLE_API_REQUESTS,
        FIELD_GOOGLE_API_COST_EUR,
        FIELD_GOOGLE_API_COST_USD,
        FIELD_TOTAL_GOOGLE_API_REQUESTS,
        FIELD_TOTAL_GOOGLE_API_COST_EUR,
        FIELD_CYCLE_GOOGLE_API_REQUESTS,
        FIELD_CYCLE_GOOGLE_API_COST_EUR,
    ]
)

# Timestamp fields (for sorting, filtering)
TIMESTAMP_FIELDS = frozenset(
    [
        FIELD_CREATED_AT,
        FIELD_CACHED_AT,
        FIELD_TIMESTAMP,
    ]
)

# ============================================================
# VALIDATION HELPERS
# ============================================================


def is_identity_field(field_name: str) -> bool:
    """Check if field contains identity/PII data."""
    return field_name in IDENTITY_FIELDS


def is_token_field(field_name: str) -> bool:
    """Check if field contains token/cost metrics."""
    return field_name in TOKEN_FIELDS


def is_timestamp_field(field_name: str) -> bool:
    """Check if field is a timestamp."""
    return field_name in TIMESTAMP_FIELDS


def is_google_api_field(field_name: str) -> bool:
    """Check if field contains Google API metrics."""
    return field_name in GOOGLE_API_FIELDS


# ============================================================
# EXPORT
# ============================================================

__all__ = [
    # Field names
    "FIELD_USER_ID",
    "FIELD_SESSION_ID",
    "FIELD_THREAD_ID",
    "FIELD_CONVERSATION_ID",
    "FIELD_CONVERSATION_REVISION",
    "FIELD_CONVERSATION_KIND",
    "FIELD_STREAM_ID",
    "FIELD_TURN_NOTE",
    "FIELD_RUNTIME_ID",
    "FIELD_RUNTIME_SCOPE",
    "FIELD_RUN_ID",
    "FIELD_HIDDEN",
    "FIELD_TURN_ID",
    "FIELD_STEP_ID",
    "FIELD_INTERMEDIATE_STEP",
    "FIELD_WAVE_ID",
    "FIELD_PLAN_ID",
    "FIELD_AGENT_NAME",
    "FIELD_AGENT_TYPE",
    "FIELD_NODE_NAME",
    "FIELD_TOOL_NAME",
    "FIELD_TOKENS_IN",
    "FIELD_TOKENS_OUT",
    "FIELD_TOKENS_CACHE",
    "FIELD_COST_EUR",
    "FIELD_MODEL_NAME",
    "FIELD_STATUS",
    "FIELD_ROLE",
    "FIELD_ERROR_CODE",
    "FIELD_ERROR_MESSAGE",
    "FIELD_ERROR_TYPE",
    "FIELD_IS_ACTIVE",
    "FIELD_CONTENT",
    "FIELD_QUERY",
    "FIELD_OUTPUT",
    "FIELD_RESOURCE_NAME",
    "FIELD_INDEX",
    "FIELD_CONNECTOR",
    "FIELD_CONNECTOR_TYPE",
    "FIELD_CREATED_AT",
    "FIELD_CACHED_AT",
    "FIELD_TIMESTAMP",
    "FIELD_TOTAL",
    "FIELD_TOTAL_COUNT",
    "FIELD_MESSAGE_COUNT",
    "FIELD_USER_MESSAGE_COUNT",
    "FIELD_SET_ASIDE_ON_PAGE",
    "FIELD_PAGE_TOKEN_COUNTS_PLACES",
    "FIELD_SKIPPED_HITS",
    "FIELD_SEARCH_TRUNCATED",
    "FIELD_PAGE_CEILING",
    "FIELD_TOTAL_TOKENS_IN",
    "FIELD_TOTAL_TOKENS_OUT",
    "FIELD_TOTAL_TOKENS_CACHE",
    "FIELD_TOTAL_COST_EUR",
    "FIELD_GOOGLE_API_REQUESTS",
    "FIELD_GOOGLE_API_COST_EUR",
    "FIELD_GOOGLE_API_COST_USD",
    "FIELD_TOTAL_GOOGLE_API_REQUESTS",
    "FIELD_TOTAL_GOOGLE_API_COST_EUR",
    "FIELD_CYCLE_GOOGLE_API_REQUESTS",
    "FIELD_CYCLE_GOOGLE_API_COST_EUR",
    "FIELD_METADATA",
    "FIELD_PARAMETERS",
    "FIELD_RESULT",
    "FIELD_REACT_SYNTHESIS",
    "FIELD_ACTION_REQUESTS",
    "FIELD_DECISION",
    "FIELD_ABANDON_PENDING",
    "FIELD_INTERRUPT_DATA",
    "FIELD_TYPE",
    "FIELD_DRAFT_ID",
    "FIELD_REGISTRY_ID",
    "FIELD_CORRELATION_PARENT_ID",
    "FIELD_CORRELATED_TO",
    # Field groups
    "IDENTITY_FIELDS",
    "LANGGRAPH_STATE_FIELDS",
    "TOKEN_FIELDS",
    "GOOGLE_API_FIELDS",
    "TIMESTAMP_FIELDS",
    # Usage Limits
    "FIELD_TOKEN_LIMIT_PER_CYCLE",
    "FIELD_MESSAGE_LIMIT_PER_CYCLE",
    "FIELD_COST_LIMIT_PER_CYCLE",
    "FIELD_TOKEN_LIMIT_ABSOLUTE",
    "FIELD_MESSAGE_LIMIT_ABSOLUTE",
    "FIELD_COST_LIMIT_ABSOLUTE",
    "FIELD_IS_USAGE_BLOCKED",
    "FIELD_BLOCKED_REASON",
    "FIELD_USAGE_LIMIT_STATUS",
    # Image Generation
    "FIELD_IMAGE_GENERATION_REQUESTS",
    "FIELD_IMAGE_GENERATION_COST_EUR",
    # TTS (per-message)
    "FIELD_TTS_PROVIDER",
    "FIELD_TTS_MODEL",
    "FIELD_TTS_CHARACTERS",
    "FIELD_TTS_COST_USD",
    "FIELD_TTS_COST_EUR",
    "FIELD_TTS_USD_TO_EUR_RATE",
    # Health Metrics
    "FIELD_HEART_RATE",
    "FIELD_STEPS",
    # Proactive discussions
    "FIELD_DISCUSSION_PAUSE_HOURS",
    # Tasks read across lists
    "FIELD_TASK_LIST_ID",
    "FIELD_TASK_LIST_NAME",
    "FIELD_EVENT_LOCATION_ADDRESS",
    "FIELD_WHERE",
    # A message's place in its conversation
    "FIELD_MAIL_ANSWERED",
    "FIELD_MAIL_ANSWERED_AT",
    "FIELD_MAIL_IN_REPLY_TO",
    "FIELD_OAUTH_ACCOUNT_EMAIL",
    "FIELD_LIA_MAILBOX",
    "FIELD_LIA_MAILBOX_HISTORY_ID",
    "FIELD_LIA_MAILBOX_HISTORY_AT",
    "FIELD_LIA_MAILBOX_IDENTITY_CHECK",
    # Helpers
    "is_identity_field",
    "is_token_field",
    "is_google_api_field",
    "is_timestamp_field",
]
