"""
System Settings database models.

Stores application-wide settings controlled by administrators.
Follows the same pattern as ConnectorGlobalConfig for consistency.

Created: 2026-01-16
"""

import enum
import uuid

from sqlalchemy import BigInteger, CheckConstraint, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class SystemSettingKey(str, enum.Enum):
    """
    System setting keys.

    Each key represents a global application setting that can be
    modified by administrators.

    The legacy ``voice_tts_mode`` key was retired in v1.20.x — TTS
    provider/model selection now lives on ``llm_config_overrides``
    (LLM type ``voice_tts``).
    """

    # Fresh-install reference seed bundle marker (ADR-215): value is the
    # exact six-record bundle SHA-256 written by verify_reference_seeds.sql
    # in the same transaction as the seeds. Raw SQL uses the persisted
    # member-name token SELF_HOST_SEED_BUNDLE (Enum(native_enum=False)
    # stores names); the ORM round-trip is pinned by
    # test_reference_seed_bundle_contract.py.
    SELF_HOST_SEED_BUNDLE = "self_host_seed_bundle"

    # Debug panel: "true" or "false" (controls visibility in chat page)
    DEBUG_PANEL_ENABLED = "debug_panel_enabled"

    # Debug panel user access: "true" or "false" (controls whether non-admin users can toggle their own debug panel)
    DEBUG_PANEL_USER_ACCESS_ENABLED = "debug_panel_user_access_enabled"

    # Instance-wide daily spend ceiling in euros, e.g. "1" or "0.50".
    # Empty/absent = no operator ceiling; the deployment ceiling (environment)
    # still applies. An operator may only LOWER it, never raise it.
    INSTANCE_DAILY_BUDGET_EUR = "instance_daily_budget_eur"

    # Demonstrator instance marker: "true" only on the database of a public
    # demonstrator. The nightly account wipe requires it IN ADDITION to the
    # environment flag, so an environment variable alone can never authorize
    # mass deletion on a database that is not a demonstrator's. The condition
    # travels with the data it destroys.
    DEMO_INSTANCE_MARKER = "demo_instance_marker"

    # Administrable platform capabilities (live-demonstrator programme, lot 3).
    # One key per capability; their SettingSpecs are GENERATED from
    # domains/capabilities/registry.py, so a capability cannot ship with an
    # undeclared key. Value is "true"/"false"; absent = enabled, so a fresh
    # instance behaves exactly as before any switch existed.
    CAPABILITY_STT_ENABLED = "capability_stt_enabled"
    CAPABILITY_APPLICATION_TOOLS_ENABLED = "capability_application_tools_enabled"
    CAPABILITY_TTS_ENABLED = "capability_tts_enabled"
    CAPABILITY_IMAGE_GENERATION_ENABLED = "capability_image_generation_enabled"
    CAPABILITY_DOCUMENT_GENERATION_ENABLED = "capability_document_generation_enabled"
    CAPABILITY_INTERACTIVE_PAGES_ENABLED = "capability_interactive_pages_enabled"
    CAPABILITY_TOOL_ASSISTS_ENABLED = "capability_tool_assists_enabled"
    CAPABILITY_ATTACHMENTS_ENABLED = "capability_attachments_enabled"
    CAPABILITY_RAG_SPACES_ENABLED = "capability_rag_spaces_enabled"
    CAPABILITY_WEB_SEARCH_ENABLED = "capability_web_search_enabled"
    CAPABILITY_BROWSER_ENABLED = "capability_browser_enabled"
    CAPABILITY_SKILLS_ENABLED = "capability_skills_enabled"
    CAPABILITY_MCP_ENABLED = "capability_mcp_enabled"
    CAPABILITY_COMPOSIO_ENABLED = "capability_composio_enabled"
    CAPABILITY_TELEPHONY_ENABLED = "capability_telephony_enabled"
    CAPABILITY_MEETINGS_ENABLED = "capability_meetings_enabled"
    CAPABILITY_SMS_ENABLED = "capability_sms_enabled"
    CAPABILITY_SMS_SENDING_ENABLED = "capability_sms_sending_enabled"
    CAPABILITY_LIVE_ENABLED = "capability_live_enabled"
    CAPABILITY_AVATAR_ENABLED = "capability_avatar_enabled"
    # B7 — thirteen features an operator could neither see nor switch off.
    CAPABILITY_WORKBOARD_ENABLED = "capability_workboard_enabled"
    CAPABILITY_JOURNALS_ENABLED = "capability_journals_enabled"
    CAPABILITY_HABITS_ENABLED = "capability_habits_enabled"
    CAPABILITY_HEARTBEAT_ENABLED = "capability_heartbeat_enabled"
    CAPABILITY_PROACTIVE_DISCUSSIONS_ENABLED = "capability_proactive_discussions_enabled"
    CAPABILITY_PEERS_ENABLED = "capability_peers_enabled"
    CAPABILITY_PSYCHE_ENABLED = "capability_psyche_enabled"
    CAPABILITY_CHANNELS_ENABLED = "capability_channels_enabled"
    CAPABILITY_NTFY_ENABLED = "capability_ntfy_enabled"
    CAPABILITY_EXTERNAL_ACCESS_ENABLED = "capability_external_access_enabled"
    CAPABILITY_OPEN_LOOPS_ENABLED = "capability_open_loops_enabled"
    CAPABILITY_MEMORY_ENABLED = "capability_memory_enabled"
    CAPABILITY_INTERESTS_ENABLED = "capability_interests_enabled"
    CAPABILITY_RELATION_DEBRIEF_ENABLED = "capability_relation_debrief_enabled"
    CAPABILITY_SUB_AGENTS_ENABLED = "capability_sub_agents_enabled"
    CAPABILITY_PYTHON_SANDBOX_ENABLED = "capability_python_sandbox_enabled"
    CAPABILITY_PYTHON_SANDBOX_EGRESS_ENABLED = "capability_python_sandbox_egress_enabled"
    # ADR-281 — LIA comes back at an instant, not at a tick.
    CAPABILITY_MOMENTS_ENABLED = "capability_moments_enabled"
    # ADR-282 — the answers a person keeps out of their conversations.
    CAPABILITY_BOOKMARKS_ENABLED = "capability_bookmarks_enabled"
    # ADR-321 — a generated file or an answer sent by e-mail.
    CAPABILITY_EMAIL_SHARE_ENABLED = "capability_email_share_enabled"
    # ADR-324 — the personal radio and its newsroom.
    CAPABILITY_RADIO_ENABLED = "capability_radio_enabled"
    CAPABILITY_WORLD_ENABLED = "capability_world_enabled"
    CAPABILITY_FOCUS_ENABLED = "capability_focus_enabled"
    CAPABILITY_WRITING_ENABLED = "capability_writing_enabled"
    CAPABILITY_FOCUS_COACHING_ENABLED = "capability_focus_coaching_enabled"
    CAPABILITY_LANGUAGE_QUARTER_ENABLED = "capability_language_quarter_enabled"
    CAPABILITY_THEATRE_ENABLED = "capability_theatre_enabled"
    # ADR-327 — skills found on a portal and installed from their repository.
    CAPABILITY_SKILL_LIBRARY_ENABLED = "capability_skill_library_enabled"
    # ADR-369 — the person's own door onto their connected services (« Tools »).
    CAPABILITY_WORKBENCH_ENABLED = "capability_workbench_enabled"
    # ADR-386 — a routine started by another system's signed call.
    CAPABILITY_ROUTINE_WEBHOOKS_ENABLED = "capability_routine_webhooks_enabled"
    # 2026-11-20 — thresholds on the places' weather and the authorities' warnings.
    CAPABILITY_WEATHER_ALERTS_ENABLED = "capability_weather_alerts_enabled"
    # 2026-11-24 — every mail of the inbox sorted, the ones worth reading briefed.
    CAPABILITY_MAIL_ANALYSIS_ENABLED = "capability_mail_analysis_enabled"
    # 2026-11-26 — the Media section: TV guides and the cinema.
    CAPABILITY_MEDIA_ENABLED = "capability_media_enabled"
    # 2026-11-27 — the Media section's AI: four clicks asking the instance's models.
    CAPABILITY_MEDIA_AI_ENABLED = "capability_media_ai_enabled"
    CAPABILITY_NEWS_ENABLED = "capability_news_enabled"
    CAPABILITY_NEWS_AI_ENABLED = "capability_news_ai_enabled"
    # 2026-12-14 (ADR-422) — the feed: one list of cards over the person's sources.
    CAPABILITY_FEED_ENABLED = "capability_feed_enabled"
    # 2026-12-23 — LIA's own mailbox: the person writes to it, LIA answers and writes from it.
    CAPABILITY_LIA_MAILBOX_ENABLED = "capability_lia_mailbox_enabled"
    # 2026-12-22 — an account lived in by a model: the sweep that wakes it, its sessions.
    CAPABILITY_RESIDENT_ENABLED = "capability_resident_enabled"

    # Whether the landing advertises the public demonstrator. Off by default:
    # a fresh instance never advertises a demonstrator it does not run. Read
    # ANONYMOUSLY (the landing has no session) and switchable at runtime —
    # "take the demo offline" cannot wait for a rebuild.
    PUBLIC_DEMO_LINK_ENABLED = "public_demo_link_enabled"

    # Native decision routing. Absent means OFF; read without a cache.
    JEV_ENABLED = "jev_enabled"
    JEV_MEETING_TEMPLATE_ENABLED = "jev_meeting_template_enabled"
    JEV_RADIO_VERIFICATION_ENABLED = "jev_radio_verification_enabled"
    JEV_CONSULTATION_PATH_ENABLED = "jev_consultation_path_enabled"
    JEV_CONSULTATION_BOUNDED_ENABLED = "jev_consultation_bounded_enabled"
    JEV_HITL_EXCLUSION_ENABLED = "jev_hitl_exclusion_enabled"
    JEV_MEMORY_REFERENCE_PRESENCE_ENABLED = "jev_memory_reference_presence_enabled"
    JEV_HITL_REJECTION_ENABLED = "jev_hitl_rejection_enabled"
    JEV_PARAMETER_KIND_ENABLED = "jev_parameter_kind_enabled"
    JEV_EMAIL_CLASSIFICATION_ENABLED = "jev_email_classification_enabled"
    JEV_EVENT_CLASSIFICATION_ENABLED = "jev_event_classification_enabled"
    JEV_EXECUTION_MODE_ENABLED = "jev_execution_mode_enabled"
    JEV_NEWS_CATEGORIES_ENABLED = "jev_news_categories_enabled"
    JEV_MEMORY_PIN_ENABLED = "jev_memory_pin_enabled"
    JEV_STORY_REPEAT_ENABLED = "jev_story_repeat_enabled"
    JEV_PSYCHE_APPRAISAL_ENABLED = "jev_psyche_appraisal_enabled"
    JEV_PASSAGE_RERANK_OBSERVATION_ENABLED = "jev_passage_rerank_observation_enabled"
    JEV_PASSAGE_RERANK_ENABLED = "jev_passage_rerank_enabled"
    JEV_MEMORY_SELECTION_ENABLED = "jev_memory_selection_enabled"
    # ADR-374: each deciding usage's thresholds, a JSON object of gate key → value;
    # absent or unusable values read as the declared defaults (jev_gates.py).
    JEV_MEETING_TEMPLATE_THRESHOLDS = "jev_meeting_template_thresholds"
    JEV_RADIO_VERIFICATION_THRESHOLDS = "jev_radio_verification_thresholds"
    JEV_CONSULTATION_PATH_THRESHOLDS = "jev_consultation_path_thresholds"
    JEV_CONSULTATION_BOUNDED_THRESHOLDS = "jev_consultation_bounded_thresholds"
    JEV_HITL_EXCLUSION_THRESHOLDS = "jev_hitl_exclusion_thresholds"
    JEV_HITL_REJECTION_THRESHOLDS = "jev_hitl_rejection_thresholds"
    JEV_MEMORY_REFERENCE_PRESENCE_THRESHOLDS = "jev_memory_reference_presence_thresholds"
    JEV_PARAMETER_KIND_THRESHOLDS = "jev_parameter_kind_thresholds"
    JEV_EMAIL_CLASSIFICATION_THRESHOLDS = "jev_email_classification_thresholds"
    JEV_EVENT_CLASSIFICATION_THRESHOLDS = "jev_event_classification_thresholds"
    JEV_EXECUTION_MODE_THRESHOLDS = "jev_execution_mode_thresholds"
    JEV_NEWS_CATEGORIES_THRESHOLDS = "jev_news_categories_thresholds"
    JEV_MEMORY_PIN_THRESHOLDS = "jev_memory_pin_thresholds"
    JEV_STORY_REPEAT_THRESHOLDS = "jev_story_repeat_thresholds"
    JEV_PSYCHE_APPRAISAL_THRESHOLDS = "jev_psyche_appraisal_thresholds"
    JEV_PASSAGE_RERANK_OBSERVATION_THRESHOLDS = "jev_passage_rerank_observation_thresholds"
    JEV_PASSAGE_RERANK_THRESHOLDS = "jev_passage_rerank_thresholds"
    JEV_MEMORY_SELECTION_THRESHOLDS = "jev_memory_selection_thresholds"

    # Future settings can be added here:
    # MAINTENANCE_MODE = "maintenance_mode"
    # DEFAULT_LANGUAGE = "default_language"
    # etc.


class SystemSetting(BaseModel):
    """
    System Setting model for application-wide configuration.

    Stores key-value pairs for global settings that can be modified
    by administrators at runtime (without server restart).

    Attributes:
        key: Unique setting identifier (from SystemSettingKey enum)
        value: Setting value (string, JSON-serializable for complex values)
        updated_by: Admin user ID who last updated the setting
        updated_at: Timestamp of last update (inherited from BaseModel)

    Example:
        setting = SystemSetting(
            key=SystemSettingKey.DEBUG_PANEL_ENABLED,
            value="true",
            updated_by=admin_user.id,
        )
    """

    __tablename__ = "system_settings"

    key: Mapped[SystemSettingKey] = mapped_column(
        Enum(SystemSettingKey, native_enum=False, length=50),
        nullable=False,
    )

    value: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Absence has revision zero; the first stored value starts at one. Only an
    # actual administrative value change advances it (including off then on).
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1, server_default="1")

    # Track who last updated this setting
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Optional description of why the change was made
    change_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Unique key (enforced by the constraint; its backing index serves lookups).
    __table_args__ = (
        UniqueConstraint("key", name="uq_system_settings_key"),
        CheckConstraint("revision > 0", name="ck_system_settings_revision_positive"),
    )

    def __repr__(self) -> str:
        return f"<SystemSetting(key={self.key.value}, value={self.value})>"
