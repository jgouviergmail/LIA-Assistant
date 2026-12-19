"""
Users domain models.

Defines the ``User`` aggregate (profile, preferences, relationships) and
``AdminAuditLog``. The User model moved here from the auth domain (ADR-126:
auth = identity/session, users = account lifecycle & profile), which is why
the ``users`` table is the hub the per-user domain tables hang off.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.config import settings
from src.core.constants import (
    DEFAULT_LANGUAGE_DEFAULT,
    DEFAULT_USER_DISPLAY_TIMEZONE,
    HEARTBEAT_NOTIFY_END_HOUR_DEFAULT,
    HEARTBEAT_NOTIFY_START_HOUR_DEFAULT,
    INTEREST_NOTIFY_END_HOUR_DEFAULT,
    INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT,
    INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT,
    INTEREST_NOTIFY_START_HOUR_DEFAULT,
    JOURNAL_CONSOLIDATION_WITH_HISTORY_DEFAULT,
    JOURNAL_CONTEXT_MAX_CHARS_DEFAULT,
    JOURNAL_CONTEXT_MAX_RESULTS_DEFAULT,
    JOURNAL_MAX_ENTRY_CHARS_DEFAULT,
    JOURNAL_MAX_TOTAL_CHARS_DEFAULT,
)
from src.domains.users.display_preferences_columns import DisplayPreferencesColumns
from src.domains.users.document_preferences_columns import DocumentPreferencesColumns
from src.domains.users.feed_preferences_columns import FeedPreferencesColumns
from src.domains.users.image_generation_columns import ImageGenerationColumns
from src.domains.users.journal_lifecycle_columns import JournalLifecycleColumns
from src.domains.users.live_preferences_columns import LivePreferencesColumns
from src.domains.users.mcp_confirmation_columns import MCPConfirmationColumns
from src.domains.users.phone_identity_columns import PhoneIdentityColumns
from src.domains.users.retention_columns import RetentionColumns, retention_checks
from src.domains.users.turn_preferences_columns import TurnPreferencesColumns
from src.domains.users.voice_preferences_columns import VoicePreferencesColumns
from src.infrastructure.database.models import BaseModel, UUIDMixin
from src.infrastructure.database.session import Base

if TYPE_CHECKING:
    from src.domains.interests.models import UserInterest
    from src.domains.journals.models import JournalEntry
    from src.domains.memories.models import Memory
    from src.domains.notifications.models import UserFCMToken
    from src.domains.personalities.models import Personality
    from src.domains.psyche.models import PsycheState
    from src.domains.reminders.models import Reminder
    from src.domains.scheduled_actions.models import ScheduledAction
    from src.domains.skills.models import UserSkillState
    from src.domains.usage_limits.models import UserUsageLimit


class User(
    JournalLifecycleColumns,
    DisplayPreferencesColumns,
    DocumentPreferencesColumns,
    FeedPreferencesColumns,
    ImageGenerationColumns,
    LivePreferencesColumns,
    MCPConfirmationColumns,
    PhoneIdentityColumns,
    RetentionColumns,
    TurnPreferencesColumns,
    VoicePreferencesColumns,
    BaseModel,
):
    """
    User model for authentication and profile.
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "deletion_started_at IS NULL OR NOT is_active", name="ck_users_deletion_inactive"
        ),
        *retention_checks(),
    )

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )  # Nullable for OAuth-only users
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        default=False, nullable=False
    )  # Requires email verification
    is_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(default=False, nullable=False)

    # OAuth fields
    oauth_provider: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # 'google', 'github', etc.
    oauth_provider_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )  # Provider's user ID
    picture_url: Mapped[str | None] = mapped_column(
        String(2048), nullable=True
    )  # Profile picture URL - 2048 chars to handle OAuth provider URLs with parameters

    # User preferences
    timezone: Mapped[str] = mapped_column(
        String(50),
        default=DEFAULT_USER_DISPLAY_TIMEZONE,
        nullable=False,
        server_default=DEFAULT_USER_DISPLAY_TIMEZONE,
        comment="User timezone (IANA timezone name) for personalized timestamp display",
    )
    # Sign-up, sign-in and the admin bootstrap each write a language
    # (ADR-323). An ORM insert that names none takes the instance's CONFIGURED
    # default, read at insert time; the DDL default is the setting's own
    # constant because a schema default cannot read a setting.
    language: Mapped[str] = mapped_column(
        String(10),
        default=lambda: settings.default_language,
        nullable=False,
        server_default=DEFAULT_LANGUAGE_DEFAULT,
        comment="User preferred language (ISO 639-1 code: fr, en, es, de, it, zh-CN) for emails and notifications",
    )

    # Personality preference
    personality_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("personalities.id", ondelete="SET NULL"),
        nullable=True,
        comment="User's preferred LLM personality (NULL = use default)",
    )

    # Home location (encrypted for privacy)
    home_location_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Fernet-encrypted home location JSON: {address, lat, lon, place_id}",
    )

    # Last-known browser location (generalized 2026-08-16, originally ADR-073).
    # Opt-in, encrypted, not historized (overwritten on each update),
    # auto-wiped on opt-out or home deletion.
    last_known_location_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Fernet-encrypted last-known location JSON: {lat, lon, accuracy}",
    )
    last_known_location_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="UTC timestamp of the last last-known location update (TTL + throttle).",
    )
    use_last_known_location: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment=(
            "Opt-in for using the persisted browser geolocation across all "
            "features (chat tools, scheduled actions, proactive jobs) when the "
            "live position is unavailable. False = home-only (default)."
        ),
    )

    # Peer discovery opt-in (peer-connections program, Lot 1)
    discovery_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="Opt-in: this user can be found by peer discovery search. Default off.",
    )

    # What a "360° point" is allowed to read (relations program). JSONB
    # because it is a small STRUCTURE, not a flag — and rebuilt through
    # `RelationOverviewScope.from_stored`, which degrades an unreadable shape
    # to the default instead of handing the tool a half-payload.
    relation_overview_scope: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Sections/directions/roles/max the 360° chat tool applies. Null = defaults.",
    )

    # The daily relationship debrief. ON by default — it is only ever built
    # when the reader opens a card — but it spends LLM budget and reads a
    # relationship in full, so the decision belongs to the account, from the
    # Relations page where the result is shown.
    relation_debrief_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="User preference for the daily relationship debrief. True = enabled.",
    )

    # Drafts in the person's own voice (ADR-383). ON by default: the profile is
    # learned only when LIA first writes an e-mail for them, from their own sent
    # mail, and it can be read, forgotten or switched off from the settings.
    writing_style_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="User preference: drafts follow the style learned from the sent mail.",
    )

    # Peer email visibility opt-in (ADR-189). Separate from discovery on
    # purpose: being findable and handing your address over are two different
    # consents, and only ACCEPTED connections ever see it.
    peer_email_visible: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="Opt-in: accepted connections see this user's real email. Default off.",
    )

    # Long-term memory preference
    extraction_revision: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        server_default="0",
        nullable=False,
        comment="Fences background learning after explicit consent or personal-data management changes.",
    )
    memory_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="User preference for long-term memory (extraction + injection). True = enabled by default.",
    )

    ingestion_key_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Wrapped tenant HMAC key; never exported or projected to clients.",
    )

    sms_preferences: Mapped[dict[str, bool] | None] = mapped_column(
        JSONB, nullable=True, comment="Ingestion/assistant/push consent; never sender identifiers."
    )
    external_access_preferences: Mapped[dict[str, bool] | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
        comment="The person's external-access switch; unreadable reads as off.",
    )

    # Health Metrics — assistant integrations opt-in (v1.17.2)
    health_metrics_agents_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment=(
            "Opt-in for Health Metrics integrations with the assistant "
            "(agents, Heartbeat source, journal/memory context)."
        ),
    )

    # execution_mode and exchange_rhythm: TurnPreferencesColumns (turn_preferences_columns.py)

    # Voice comments (TTS) preference
    speaking_avatar_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="Opt-in for a persistent speaking avatar on the person's Simli key.",
    )

    voice_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="User preference for voice comments (TTS). False = disabled by default (opt-in).",
    )

    # Voice mode (wake word + STT input) preference
    voice_mode_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="User preference for voice mode (wake word + STT input). False = disabled by default (opt-in).",
    )

    # Voice STT provider preference: 'local' (Sherpa-onnx, free) or 'remote' (ElevenLabs Scribe, paid).
    voice_stt_mode: Mapped[str] = mapped_column(
        String(20),
        default="local",
        nullable=False,
        server_default="local",
        comment="Voice STT provider: 'local' (Sherpa-onnx) or 'remote' (ElevenLabs Scribe, billed per audio duration).",
    )

    # Tokens display preference (desktop only)
    tokens_display_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="User preference for displaying token usage and costs. False = disabled by default (opt-in).",
    )

    # Debug panel preference (opt-in, requires admin debug_panel_user_access_enabled)
    debug_panel_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="User preference for debug panel. False = disabled by default (opt-in). Requires admin debug_panel_user_access_enabled.",
    )

    # ADR-083 Phase 2 cleanup: per-user `sub_agents_enabled` column removed
    # (Option B). Delegation is gated by the global SUB_AGENTS_ENABLED flag.

    # Response display mode: cards, html, html_cards (rich HTML + selected cards), markdown.
    response_display_mode: Mapped[str] = mapped_column(
        String(20),
        default="cards",
        nullable=False,
        server_default="cards",
        comment="Response display mode: cards (HTML data cards), html (rich formatting), "
        "html_cards (rich HTML with selected data cards), markdown (plain text).",
    )

    # Last login tracking
    last_login: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        comment="Timestamp of last successful login (OAuth or password).",
    )

    # Account deletion (soft-delete with data purge)
    deletion_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        index=True,
        comment="Timestamp of account deletion. NULL = active/inactive. Non-NULL = deleted (data purged, row kept for billing).",
    )
    deleted_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
        comment="Admin-provided reason for account deletion.",
    )

    # Terms of use acceptance. Recorded at registration when the instance
    # requires it (public demonstrator). A consent with no version cannot be
    # defended later, so the two columns always travel together.
    terms_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        comment="When the user accepted the terms of use. NULL = never asked.",
    )
    terms_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        default=None,
        comment="Identifier of the terms version the user accepted.",
    )

    # Habit learning system preference (ADR-214) — gated by the global
    # HABITS_ENABLED flag; the user toggle covers learning AND consumption.
    habits_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Enable learned-habits profile and consumption.",
    )

    # Interest learning system preferences
    interests_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Enable proactive interest notifications.",
    )
    interests_notify_start_hour: Mapped[int] = mapped_column(
        default=INTEREST_NOTIFY_START_HOUR_DEFAULT,
        nullable=False,
        server_default=str(INTEREST_NOTIFY_START_HOUR_DEFAULT),
        comment="Start hour for interest notifications (0-23, user timezone).",
    )
    interests_notify_end_hour: Mapped[int] = mapped_column(
        default=INTEREST_NOTIFY_END_HOUR_DEFAULT,
        nullable=False,
        server_default=str(INTEREST_NOTIFY_END_HOUR_DEFAULT),
        comment="End hour for interest notifications (0-23, user timezone).",
    )
    interests_notify_min_per_day: Mapped[int] = mapped_column(
        default=INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT,
        nullable=False,
        server_default=str(INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT),
        comment="Minimum interest notifications per day (1-10).",
    )
    interests_notify_max_per_day: Mapped[int] = mapped_column(
        default=INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT,
        nullable=False,
        server_default=str(INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT),
        comment="Maximum interest notifications per day (1-10).",
    )

    # Heartbeat autonome settings (Notifications proactives)
    heartbeat_enabled: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="Enable proactive heartbeat notifications (opt-in).",
    )
    heartbeat_notify_start_hour: Mapped[int] = mapped_column(
        default=HEARTBEAT_NOTIFY_START_HOUR_DEFAULT,
        nullable=False,
        server_default=str(HEARTBEAT_NOTIFY_START_HOUR_DEFAULT),
        comment="Start hour (0-23) for heartbeat notification window.",
    )
    heartbeat_notify_end_hour: Mapped[int] = mapped_column(
        default=HEARTBEAT_NOTIFY_END_HOUR_DEFAULT,
        nullable=False,
        server_default=str(HEARTBEAT_NOTIFY_END_HOUR_DEFAULT),
        comment="End hour (0-23) for heartbeat notification window.",
    )
    # Sources the heartbeat may NOT interrupt from (ADR-197). Stored as the
    # refusal set so NULL keeps every existing account exactly as it was, and
    # a source added later is on until refused. Vocabulary + read/write rules
    # live in `domains/heartbeat/source_policy.py`.
    heartbeat_disabled_sources: Mapped[list[str] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Heartbeat sources the user refused; NULL = all enabled.",
    )

    # Kinds of anticipated moment the person refuses (ADR-281). Same doctrine
    # as the sources above: the REFUSAL set, so NULL keeps every existing
    # account exactly as it was and a kind shipped later is on until refused.
    # Vocabulary + read/write rules live in `domains/moments/preferences.py`.
    moment_kinds_disabled: Mapped[list[str] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Anticipated-moment kinds the user refused; NULL = all enabled.",
    )

    # Journal settings (Personal Journals — Carnets de Bord)
    journals_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Enable personal journals feature (user preference).",
    )
    journal_consolidation_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Enable periodic journal consolidation by the assistant.",
    )
    journal_consolidation_with_history: Mapped[bool] = mapped_column(
        default=JOURNAL_CONSOLIDATION_WITH_HISTORY_DEFAULT,
        nullable=False,
        server_default="true",
        comment="Let the consolidation read the last days of the exchange history.",
    )
    journal_max_total_chars: Mapped[int] = mapped_column(
        default=JOURNAL_MAX_TOTAL_CHARS_DEFAULT,
        nullable=False,
        server_default=str(JOURNAL_MAX_TOTAL_CHARS_DEFAULT),
        comment="Max total characters across all active journal entries.",
    )
    journal_context_max_chars: Mapped[int] = mapped_column(
        default=JOURNAL_CONTEXT_MAX_CHARS_DEFAULT,
        nullable=False,
        server_default=str(JOURNAL_CONTEXT_MAX_CHARS_DEFAULT),
        comment="Max characters for journal context injection into prompts.",
    )
    journal_max_entry_chars: Mapped[int] = mapped_column(
        default=JOURNAL_MAX_ENTRY_CHARS_DEFAULT,
        nullable=False,
        server_default=str(JOURNAL_MAX_ENTRY_CHARS_DEFAULT),  # 800 (directive format)
        comment="Max characters per individual journal entry.",
    )
    journal_context_max_results: Mapped[int] = mapped_column(
        default=JOURNAL_CONTEXT_MAX_RESULTS_DEFAULT,
        nullable=False,
        server_default=str(JOURNAL_CONTEXT_MAX_RESULTS_DEFAULT),
        comment="Max entries returned by semantic search for context injection.",
    )
    journal_last_consolidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of last journal consolidation for this user.",
    )
    journal_last_cost_tokens_in: Mapped[int | None] = mapped_column(
        nullable=True,
        comment="Input tokens of last journal background intervention, cache reads excluded.",
    )
    journal_last_cost_tokens_cache: Mapped[int | None] = mapped_column(
        nullable=True,
        comment="Cache-read input tokens of last journal background intervention.",
    )
    journal_last_cost_tokens_out: Mapped[int | None] = mapped_column(
        nullable=True,
        comment="Output tokens of last journal background intervention.",
    )
    journal_last_cost_eur: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 6),
        nullable=True,
        comment="Real cost in EUR of last journal background intervention.",
    )
    journal_last_cost_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp of last journal background intervention.",
    )
    journal_last_cost_source: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Source of last journal intervention: 'extraction' or 'consolidation'.",
    )

    # Compiled user-model portrait (ADR-079, ADR-343). Two formats produced by the
    # consolidation LLM in the same call, each from its own claims, under the token
    # targets JOURNAL_PORTRAIT_FULL_MAX_TOKENS / JOURNAL_PORTRAIT_BRIEF_MAX_TOKENS:
    # - full: conversation/planner — the analytical reading across the sources
    # - brief: secondary flows (notifications, voice, reminders, react)
    # Read everywhere LIA speaks via build_journal_user_model_block().
    journal_portrait_full: Mapped[str | None] = mapped_column(
        Text(),
        nullable=True,
        comment="Compiled portrait full format (analytical reading) — used by response/planner.",
    )
    journal_portrait_brief: Mapped[str | None] = mapped_column(
        Text(),
        nullable=True,
        comment="Compiled portrait brief format (its own claims) — used by secondary flows.",
    )
    journal_portrait_compiled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="UTC timestamp of the last portrait compilation by the consolidation service.",
    )
    # What the portrait was compiled from (2026-09-16 design, part B): the
    # entries' count and, per source, what it answered. Written WITH the
    # portrait and only then, so the words and their sources travel together.
    journal_portrait_sources: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Provenance of the compiled portrait: journal entries count and, per source "
            "(the nine of PORTRAIT_SOURCE_KEYS), status/used/total, plus the claims."
        ),
    )

    # Psyche Engine preferences
    psyche_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Enable Psyche Engine (dynamic mood, emotions, relationship tracking).",
    )
    psyche_display_avatar: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Display emotional avatar (personality + mood smiley) in chat messages.",
    )
    psyche_sensitivity: Mapped[int] = mapped_column(
        default=70,
        nullable=False,
        server_default="70",
        comment="Emotional expressiveness (0-100). Higher = more reactive to stimuli.",
    )
    psyche_stability: Mapped[int] = mapped_column(
        default=60,
        nullable=False,
        server_default="60",
        comment="Mood stability (0-100). Higher = slower mood changes, more resistant to transient stimuli.",
    )

    # Onboarding tutorial preference
    onboarding_completed: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
        server_default="false",
        comment="User has completed/dismissed the onboarding tutorial.",
    )

    # New-login notification preference (security program D2, arbitration A4)
    login_notifications_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        server_default="true",
        comment="Notify the user's devices (FCM) on logins from unattested devices.",
    )

    # Image generation preferences: ImageGenerationColumns (image_generation_columns.py)
    # Document preferences: DocumentPreferencesColumns (document_preferences_columns.py)

    # Admin MCP per-user toggle (evolution F2.5)
    admin_mcp_disabled_servers: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default="[]",
        nullable=False,
        comment="List of admin MCP server keys disabled by this user (e.g., ['google_flights'])",
    )

    # Owner-only world catalogue choices. Derived memories are never stored here.
    world_preferences: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    # Explicit finite avatar choices; only their public projection enters world snapshots.
    world_avatar_preferences: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    # Private route, introduction and season choices; never part of a public actor.
    world_experience_preferences: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )

    # Briefing grid preferences (UXR Lot 5, B4): {hidden: [...], order: [...]}.
    # NULL = all cards visible in canonical order (an account created before
    # 2026-10-22 whose grid was never saved); a new account starts with the
    # weather card alone (auth/new_account_columns.py). Writes are full NEW-dict replacements
    # (JSONB new-dict rule); the tolerant reader is
    # domains/briefing/preferences.sanitize_briefing_preferences.
    briefing_preferences: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Briefing grid preferences: {hidden: [...], order: [...]} — "
            "NULL = all cards visible in canonical order (UXR B4)."
        ),
    )

    # Starter checklist card state (UXR Lot 6, A10): {dismissed_at,
    # celebrated_at} ISO-UTC. Item states are DETECTED live, never stored.
    # Writes are full NEW-dict replacements (JSONB new-dict rule).
    onboarding_checklist: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Starter checklist card state: {dismissed_at, celebrated_at} "
            "ISO-UTC — item states are detected live, never stored (UXR A10)."
        ),
    )

    # User-defined chat slash shortcuts (UX Actions program, SLASH admin):
    # [{id, text}, ...]. NULL = none. Writes are full NEW-list replacements
    # (JSONB new-dict rule); the tolerant reader is
    # domains/chat/shortcuts.sanitize_chat_shortcuts.
    chat_shortcuts: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "User-defined chat slash shortcuts: [{id, text}, ...] — "
            "NULL = none (UX Actions program)."
        ),
    )

    # Settings sections pinned to the floating shortcuts dock (ADR-277):
    # ["theme", "font", ...]. NULL = none. Writes are full NEW-list
    # replacements (JSONB new-dict rule); the tolerant reader is
    # domains/shared/settings_shortcuts.sanitize_settings_shortcuts.
    settings_shortcuts: Mapped[list[str] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Settings section tokens pinned to the floating shortcuts dock: "
            "[token, ...] — NULL = none (ADR-277)."
        ),
    )

    # Per-user skill activation states (normalized in user_skill_states table)
    skill_states: Mapped[list[UserSkillState]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    # Relationships
    personality: Mapped[Personality | None] = relationship(
        back_populates="users",
        foreign_keys=[personality_id],
    )
    connectors: Mapped[list[Connector]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    reminders: Mapped[list[Reminder]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    fcm_tokens: Mapped[list[UserFCMToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    interests: Mapped[list[UserInterest]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    journal_entries: Mapped[list[JournalEntry]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memories: Mapped[list[Memory]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    scheduled_actions: Mapped[list[ScheduledAction]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    # ADR-083 Phase 2 cleanup: `sub_agents` ORM relationship + table + the
    # per-user `sub_agents_enabled` preference column were all removed
    # (Option B). Delegation is gated by the global SUB_AGENTS_ENABLED flag.
    # NOTE: No relationship to UserMCPServer — user_id FK + CASCADE handles
    # deletion. ORM relationship was unused and caused import-order issues
    # (UserMCPServer mapper configuration requires User to be loaded first).

    # Usage limits (1:1, optional — no record means unlimited)
    usage_limit: Mapped[UserUsageLimit | None] = relationship(
        back_populates="user", lazy="noload", cascade="all, delete-orphan"
    )

    # Psyche state (1:1, optional — created on first interaction when psyche_enabled)
    psyche_state: Mapped[PsycheState | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    @property
    def is_deleted(self) -> bool:
        """Whether the account has been soft-deleted (data purged, row kept for billing)."""
        return self.deleted_at is not None

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email})>"


class AdminAuditLog(Base, UUIDMixin):
    """
    Audit log for admin actions.
    Tracks all administrative operations for compliance and security.

    Note: This model intentionally does NOT include TimestampMixin (no updated_at).
    Audit logs are immutable by design and should never be modified after creation.
    Only created_at is tracked to record when the action occurred.
    """

    __tablename__ = "admin_audit_log"

    admin_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    resource_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamp - only created_at (audit logs are immutable)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    # Relationship
    admin_user: Mapped[User] = relationship()

    def __repr__(self) -> str:
        return f"<AdminAuditLog(action={self.action}, resource={self.resource_type}, admin={self.admin_user_id})>"


__all__ = ["AdminAuditLog", "User"]
