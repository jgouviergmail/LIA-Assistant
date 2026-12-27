"""
SQLAlchemy model registry.

Imports all domain models to ensure SQLAlchemy mappers are configured
before any database operation. Required for standalone scripts that
don't go through FastAPI app startup (which loads models via routes).

Usage:
    from src.infrastructure.database.registry import import_all_models
    import_all_models()
"""

_models_imported = False


def import_all_models() -> None:
    """Import all SQLAlchemy domain models to register mappers.

    Idempotent: safe to call multiple times.
    """
    global _models_imported
    if _models_imported:
        return

    import src.domains.account_export.models  # noqa: F401
    import src.domains.agents.application.command_models  # noqa: F401
    import src.domains.agents.authority.models  # noqa: F401
    import src.domains.agents.browser.site_session_models  # noqa: F401
    import src.domains.agents.effects.models  # noqa: F401
    import src.domains.agents.python_sandbox.egress.models  # noqa: F401
    import src.domains.attachments.models  # noqa: F401
    import src.domains.auth.models  # noqa: F401
    import src.domains.bookmarks.models  # noqa: F401
    import src.domains.channels.models  # noqa: F401
    import src.domains.chat.batch_models  # noqa: F401
    import src.domains.chat.models  # noqa: F401
    import src.domains.connectors.models  # noqa: F401
    import src.domains.conversations.cleanup_models  # noqa: F401
    import src.domains.conversations.exchange_history_models  # noqa: F401
    import src.domains.conversations.execution_models  # noqa: F401
    import src.domains.conversations.live_models  # noqa: F401
    import src.domains.conversations.models  # noqa: F401
    import src.domains.conversations.reservation_models  # noqa: F401
    import src.domains.conversations.waiting_models  # noqa: F401
    import src.domains.devops.models  # noqa: F401
    import src.domains.diagnostics.models  # noqa: F401
    import src.domains.external_access.models  # noqa: F401
    import src.domains.feed.models  # noqa: F401
    import src.domains.focus.attempt_models  # noqa: F401
    import src.domains.focus.lifecycle  # noqa: F401 — installs the SQL-only privacy owner
    import src.domains.focus.models  # noqa: F401
    import src.domains.focus.shared_models  # noqa: F401
    import src.domains.google_api.models  # noqa: F401
    import src.domains.habits.models  # noqa: F401
    import src.domains.health_metrics.models  # noqa: F401
    import src.domains.heartbeat.models  # noqa: F401
    import src.domains.image_generation.models  # noqa: F401
    import src.domains.ingestion.models  # noqa: F401
    import src.domains.interests.models  # noqa: F401
    import src.domains.journals.evidence_models  # noqa: F401
    import src.domains.journals.models  # noqa: F401
    import src.domains.language_learning.models  # noqa: F401
    import src.domains.lia_mailbox.models  # noqa: F401
    import src.domains.llm.models  # noqa: F401
    import src.domains.llm_config.jev_statistics_models  # noqa: F401
    import src.domains.llm_config.models  # noqa: F401
    import src.domains.mail_analysis.models  # noqa: F401
    import src.domains.media.ai.request_models  # noqa: F401
    import src.domains.media.models  # noqa: F401
    import src.domains.meetings.models  # noqa: F401
    import src.domains.memories.models  # noqa: F401
    import src.domains.moments.models  # noqa: F401
    import src.domains.news.job_models  # noqa: F401
    import src.domains.news.labels.models  # noqa: F401
    import src.domains.news.models  # noqa: F401
    import src.domains.news.translation.models  # noqa: F401
    import src.domains.notifications.models  # noqa: F401
    import src.domains.open_loops.models  # noqa: F401
    import src.domains.peers.capability_models  # noqa: F401
    import src.domains.peers.models  # noqa: F401
    import src.domains.personalities.models  # noqa: F401
    import src.domains.plugins.models  # noqa: F401
    import src.domains.proactive_discussions.context_store.models  # noqa: F401
    import src.domains.proactive_discussions.finance_models  # noqa: F401
    import src.domains.proactive_discussions.models  # noqa: F401
    import src.domains.product.models  # noqa: F401
    import src.domains.psyche.efficacy_models  # noqa: F401
    import src.domains.psyche.models  # noqa: F401
    import src.domains.push_channels.models  # noqa: F401
    import src.domains.radio.models  # noqa: F401
    import src.domains.rag_spaces.file_models  # noqa: F401
    import src.domains.rag_spaces.models  # noqa: F401
    import src.domains.relations.debrief.models  # noqa: F401
    import src.domains.relations.models  # noqa: F401
    import src.domains.reminders.models  # noqa: F401
    import src.domains.resident.models  # noqa: F401
    import src.domains.scheduled_actions.models  # noqa: F401
    import src.domains.shared.provenance  # noqa: F401
    import src.domains.skill_library.models  # noqa: F401
    import src.domains.skills.models  # noqa: F401
    import src.domains.sms.identity_models  # noqa: F401
    import src.domains.sms.models  # noqa: F401
    import src.domains.sms.sending_models  # noqa: F401

    # ADR-083 Phase 2 cleanup: sub_agents.models removed (table dropped).
    import src.domains.system_settings.models  # noqa: F401
    import src.domains.telephony.models  # noqa: F401
    import src.domains.training.execution_models  # noqa: F401
    import src.domains.training.lifecycle  # noqa: F401 — installs the SQL privacy owner
    import src.domains.training.live_ownership  # noqa: F401 — installs the native destination authority
    import src.domains.training.live_usage_models  # noqa: F401
    import src.domains.training.mail_adoption  # noqa: F401 — installs native draft adoption
    import src.domains.training.mail_models  # noqa: F401
    import src.domains.training.models  # noqa: F401
    import src.domains.usage_limits.models  # noqa: F401
    import src.domains.user_mcp.models  # noqa: F401
    import src.domains.user_mcp.server_icons  # noqa: F401
    import src.domains.user_mcp.tool_choices  # noqa: F401
    import src.domains.user_mcp.tool_disables  # noqa: F401
    import src.domains.users.file_writer_models  # noqa: F401
    import src.domains.users.models  # noqa: F401
    import src.domains.vault.models  # noqa: F401
    import src.domains.voice.fishaudio.models  # noqa: F401
    import src.domains.weather_alerts.models  # noqa: F401
    import src.domains.workbench.source_models  # noqa: F401
    import src.domains.workboard.models  # noqa: F401
    import src.domains.world.message_models  # noqa: F401
    import src.domains.writing.models  # noqa: F401
    import src.domains.writing_style.models  # noqa: F401

    _models_imported = True
