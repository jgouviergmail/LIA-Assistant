"""Startup steps: registries and fail-fast boot validations.

Groups the lifespan steps that guarantee every registry is complete and
populated before the first request: eager SQLAlchemy model imports and
boot-time completeness gates (ADR-085 family).

Extracted verbatim from ``src.main.lifespan`` (ADR-123): same structlog
events, same exception handling. The lifespan remains the single
orchestration point — these functions are only called from there.
"""

from typing import get_args

import structlog

from src.core.bootstrap import (
    validate_embedding_configuration,
    validate_llm_configuration,
    validate_provider_usage_capabilities,
    validate_tool_error_codes,
)
from src.core.config import settings
from src.domains.ingestion.registry import validate_registry as validate_ingestion_registry
from src.infrastructure.startup.errors import StartupCompletenessError

logger = structlog.get_logger(__name__)


def import_domain_models() -> None:
    """Eagerly import all domain models so SQLAlchemy mappers are fully configured.

    Must run before any query. Required for models referenced via string in
    relationships (e.g., ``User.skill_states`` → ``UserSkillState``,
    ``User.usage_limit`` → ``UserUsageLimit``).
    """
    import src.domains.skills.models  # noqa: F401
    from src.infrastructure.database.registry import import_all_models

    import_all_models()


def init_notification_devices() -> None:
    """Withdraw prior bindings before installing the saved-notification-device owner."""
    from src.infrastructure.notification_devices import configure_notification_devices

    configure_notification_devices(None)
    from src.domains.notifications.device_gateway import SavedNotificationDevices

    configure_notification_devices(SavedNotificationDevices())


def init_news_invalidation() -> None:
    """Bind retained-record invalidation even when new News collection is disabled."""
    from src.domains.briefing.news_invalidation import invalidate_news_card
    from src.domains.news.events import configure_news_invalidator, news_invalidator

    configure_news_invalidator(None)
    configure_news_invalidator(invalidate_news_card)
    try:
        news_invalidator()
    except RuntimeError as exc:
        raise StartupCompletenessError("news_invalidator_not_installed") from exc


def init_conversation_cleanup() -> None:
    """Install the native cleanup adapter before any reset or scheduler can run."""
    from src.domains.conversations.cleanup_port import configure_runtime_cleanup
    from src.domains.users.account_cleanup_port import configure_account_cleanup
    from src.infrastructure.account_cleanup_runtime import NativeAccountCleanup
    from src.infrastructure.conversation_cleanup_runtime import NativeRuntimeCleanup

    configure_runtime_cleanup(None)
    configure_runtime_cleanup(NativeRuntimeCleanup())
    configure_account_cleanup(None)
    configure_account_cleanup(NativeAccountCleanup())


def init_focus_lifecycle() -> None:
    """Refuse startup if a mounted focus surface has no atomic privacy owner."""
    from src.domains.shared.focus_lifecycle import focus_lifecycle

    try:
        focus_lifecycle()
    except RuntimeError as exc:
        raise StartupCompletenessError("focus_lifecycle_not_installed") from exc


def init_feed_sources() -> None:
    """Refuse startup if a kind of the feed has no source (ADR-422)."""
    from src.domains.feed.sources.registry import assert_feed_registry_completeness

    try:
        assert_feed_registry_completeness()
    except RuntimeError as exc:
        raise StartupCompletenessError("feed_registry_incomplete") from exc


def init_training_lifecycle() -> None:
    """Refuse startup if rehearsal copies have no atomic source-erasure owner."""
    from src.core.training_live import assert_training_live_installed
    from src.domains.agents.prompts.prompt_loader import PromptIntegrityError, PromptLoadError
    from src.domains.shared.training_lifecycle import training_lifecycle
    from src.domains.shared.training_mail import training_mail
    from src.domains.training.features import assert_training_policies

    try:
        training_lifecycle()
        training_mail()
        assert_training_live_installed()
        assert_training_policies()
    except (RuntimeError, ValueError, PromptLoadError, PromptIntegrityError) as exc:
        raise StartupCompletenessError("training_registry_incomplete") from exc


def init_live_connector_preferences() -> None:
    """Withdraw prior Live connector bindings before installing the current owner."""
    from src.infrastructure.live_connector_preferences import (
        configure_live_connector_preferences,
    )

    configure_live_connector_preferences(None)
    from src.domains.live.connector_preference_gateway import (
        SavedLiveConnectorPreferences,
    )

    configure_live_connector_preferences(SavedLiveConnectorPreferences())


def init_account_exports() -> None:
    from src.infrastructure.account_exports import configure_account_exports

    configure_account_exports(None)
    from src.domains.account_export.gateway import SavedAccountExports

    configure_account_exports(SavedAccountExports())


def init_content_qualification() -> None:
    """Bind read-only consumers without introducing a CRM/agents import cycle."""
    from src.domains.shared.content_qualification import configure_content_qualifier

    configure_content_qualifier(None)
    from src.domains.agents.services.qualification.publication import classify_selected

    configure_content_qualifier(classify_selected)


def init_phone_identity() -> None:
    """Withdraw old phone bindings before installing the current read owner."""
    from src.infrastructure.phone_identity import configure_phone_identity

    configure_phone_identity(None)
    from src.domains.telephony.identity_gateway import SavedPhoneIdentity

    configure_phone_identity(SavedPhoneIdentity())


def init_phone_history() -> None:
    """Withdraw old history bindings before installing the current owner."""
    from src.infrastructure.phone_history import configure_phone_history

    configure_phone_history(None)
    from src.domains.telephony.history_gateway import SavedPhoneHistory

    configure_phone_history(SavedPhoneHistory())


def init_phone_number() -> None:
    """Withdraw prior number owners before installing the current saved-state owner."""
    from src.infrastructure.phone_number_preferences import (
        configure_phone_number_preferences,
    )

    configure_phone_number_preferences(None)
    from src.domains.telephony.number_gateway import SavedPhoneNumber

    configure_phone_number_preferences(SavedPhoneNumber())


def init_phone_preferences() -> None:
    """Withdraw prior consent owners before installing the current saved-state owner."""
    from src.infrastructure.phone_preferences import configure_phone_preferences

    configure_phone_preferences(None)
    from src.domains.telephony.preference_gateway import SavedPhonePreferences

    configure_phone_preferences(SavedPhonePreferences())


def init_meeting_deletions() -> None:
    """Withdraw any earlier deletion owner before disabled or failed boot."""
    from src.infrastructure.meeting_deletions import configure_meeting_deletions

    configure_meeting_deletions(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.deletion_gateway import SavedMeetingDeletions

    configure_meeting_deletions(SavedMeetingDeletions())


def init_meeting_reformat() -> None:
    """Withdraw an earlier reformat owner before disabled or failed boot."""
    from src.infrastructure.meeting_reformat import configure_meeting_reformat

    configure_meeting_reformat(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.reformat_gateway import SavedMeetingReformat

    configure_meeting_reformat(SavedMeetingReformat())


def init_meeting_regeneration() -> None:
    """Withdraw an earlier rebuild owner before disabled or failed boot."""
    from src.infrastructure.meeting_regeneration import configure_meeting_regeneration

    configure_meeting_regeneration(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.regeneration_gateway import SavedMeetingRegeneration

    configure_meeting_regeneration(SavedMeetingRegeneration())


def init_meeting_retry() -> None:
    """Withdraw an earlier retry owner before disabled or failed boot."""
    from src.infrastructure.meeting_retry import configure_meeting_retry

    configure_meeting_retry(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.retry_gateway import SavedMeetingRetry

    configure_meeting_retry(SavedMeetingRetry())


def init_meeting_email() -> None:
    """Withdraw a stale delivery owner before disabled/failed boot."""
    from src.infrastructure.meeting_email import configure_meeting_email

    configure_meeting_email(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.email_gateway import SavedMeetingEmail

    configure_meeting_email(SavedMeetingEmail())


def init_meeting_pdf() -> None:
    """Withdraw the previous renderer before a disabled or failed restart."""
    from src.infrastructure.meeting_pdf import configure_meeting_pdf

    configure_meeting_pdf(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.pdf_gateway import SavedMeetingPDF

    configure_meeting_pdf(SavedMeetingPDF())


def init_meeting_report_updates() -> None:
    """Withdraw the previous sparse writer before a disabled or failed restart."""
    from src.infrastructure.meeting_report_updates import (
        configure_meeting_report_updates,
    )

    configure_meeting_report_updates(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.report_update_gateway import SavedMeetingReportUpdates

    configure_meeting_report_updates(SavedMeetingReportUpdates())


def init_meeting_reports() -> None:
    """Withdraw the previous report owner before a disabled or failed restart."""
    from src.infrastructure.meeting_reports import configure_meeting_reports

    configure_meeting_reports(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.report_gateway import SavedMeetingReports

    configure_meeting_reports(SavedMeetingReports())


def init_meeting_transcripts() -> None:
    """Withdraw the previous purge owner before a disabled or failed restart."""
    from src.infrastructure.meeting_transcripts import configure_meeting_transcripts

    configure_meeting_transcripts(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.transcript_gateway import SavedMeetingTranscripts

    configure_meeting_transcripts(SavedMeetingTranscripts())


def init_meeting_reads() -> None:
    """Read ports never retain stale owners after a failed or disabled restart."""
    from src.infrastructure.meeting_reads import configure_meeting_reads

    configure_meeting_reads(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.read_gateway import SavedMeetingReads

    configure_meeting_reads(SavedMeetingReads())


def init_meeting_templates() -> None:
    """Bind the original template owner; withdraw stale bindings first."""
    from src.infrastructure.meeting_templates import configure_meeting_templates

    configure_meeting_templates(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.template_gateway import SavedMeetingTemplates

    configure_meeting_templates(SavedMeetingTemplates())


def init_meeting_preferences() -> None:
    """Withdraw stale bindings before loading the original meeting settings owner."""
    from src.infrastructure.meeting_preferences import configure_meeting_preferences

    configure_meeting_preferences(None)
    if not settings.meetings_enabled:
        return
    from src.domains.meetings.preference_gateway import SavedMeetingPreferences

    configure_meeting_preferences(SavedMeetingPreferences())


def init_live_preferences() -> None:
    """Withdraw prior bindings before installing the live-reflex owner."""
    from src.infrastructure.live_preferences import configure_live_preferences

    configure_live_preferences(None)
    from src.domains.live.preference_gateway import SavedLivePreferences

    configure_live_preferences(SavedLivePreferences())


def _validate_memory_category_vocabulary() -> None:
    """Boot gate of the memory-category vocabulary (ADR-085 pattern).

    ``MemoryCategory`` is what the column stores; three surfaces restate it —
    two typing faces, because MyPy needs literal values, and the catalogue the
    settings screen reads. A drift is silent in every direction: it dropped
    every ``procedural`` memory the extraction prompt asked for, kept the
    category out of the published catalogue, and one stored row would have
    failed the list endpoint's response model (measured 2026-08-28).

    Raises:
        RuntimeError: If any surface disagrees with the enum.
    """
    try:
        from src.domains.agents.tools.memory_tools import (
            MemoryCategoryType as _ToolCategoryType,
        )
        from src.domains.agents.tools.memory_tools import get_memory_categories
        from src.domains.memories.schemas import (
            assert_category_vocabulary_completeness,
        )

        assert_category_vocabulary_completeness(surface="the schemas Literal")
        assert_category_vocabulary_completeness(
            get_args(_ToolCategoryType), surface="the tools Literal"
        )
        assert_category_vocabulary_completeness(
            tuple(entry["name"] for entry in get_memory_categories()),
            surface="the published catalogue",
        )
    except AssertionError as exc:
        logger.error("memory_category_vocabulary_drift", error=str(exc), exc_info=True)
        raise RuntimeError(f"Memory category vocabulary drift: {exc}") from exc


def _validate_redis_key_families() -> None:
    """Boot gate of the Redis key-family registry (ADR-260).

    A key family without a declared scope is one the conversation reset can
    neither purge nor protect knowingly. The registry refuses to boot when a
    ``core.constants`` prefix names a family it does not know.

    Raises:
        RuntimeError: If any prefix constant is undeclared.
    """
    from src.infrastructure.cache.key_families import assert_key_families_complete

    try:
        assert_key_families_complete()
    except RuntimeError as exc:
        logger.error("redis_key_family_registry_drift", error=str(exc), exc_info=True)
        raise


def _install_proactive_notifier() -> None:
    """Wire the notification dispatcher into its seam, and prove it (ADR-276).

    Same inversion and same lesson as the consultation register: a feature
    domain must not import the dispatcher (``agents`` imports ``workboard``,
    the dispatcher imports ``agents``), so the adapter installs itself as an
    IMPORT SIDE EFFECT — and an import nobody declares is an import that can
    stop happening when somebody reorders a module.

    ADR-270 measured what that costs on the consultation seam: it answered a
    no-op, in silence, along the exact path a sweep used. Here the cost would
    be a person never told that a ticket was handed to them, with nothing
    anywhere saying so.

    Raises:
        RuntimeError: If the dispatcher did not claim the seam.
    """
    # The adapter also installs itself at import, for every path that does not
    # go through the boot. Here the step INSTALLS: an import runs its side effect
    # once per process, so a module already imported wires nothing and the check
    # below would refuse a seam that was never claimed rather than claiming it
    # (measured 2026-09-10 — a boot guard raising in a worker where the adapter
    # was merely already loaded).
    from src.domains.shared.proactive_sink import (
        install_proactive_notifier,
        notifier_is_installed,
    )
    from src.infrastructure.proactive.notification_sink import (
        dispatch_proactive_notification,
    )

    install_proactive_notifier(dispatch_proactive_notification)

    if not notifier_is_installed():
        raise RuntimeError(
            "the notification dispatcher did not claim its seam: every "
            "domain-initiated notification would be dropped silently"
        )


def _install_release_listener() -> None:
    """Wire the waiting-message departure into the release seam, and prove it (ADR-384).

    ``run_admission`` writes every release of an account; the departure that
    follows needs the agent service, which imports ``run_admission``. The adapter
    installs itself at import — and an import nobody declares can stop happening
    when somebody reorders a module: every message written while LIA worked would
    then wait forever, with nothing anywhere saying so.

    Raises:
        RuntimeError: If the departure did not claim the seam.
    """
    from src.domains.agents.api.waiting_departure import depart_after_release
    from src.infrastructure.streaming.release_listener import (
        install_release_listener,
        release_listener_installed,
    )

    install_release_listener(depart_after_release)

    if not release_listener_installed():
        raise RuntimeError(
            "the waiting-message departure did not claim the release seam: a message "
            "written while LIA worked would never leave"
        )


def _install_ticket_releaser() -> None:
    """Wire the board into the peer-release seam, and prove it (ADR-276 lot 5).

    Same inversion and same lesson as the two seams beside it: ``workboard``
    imports ``peers`` (the service re-checks the connection at every write), so
    ``peers`` cannot import the board back. The adapter installs itself as an
    IMPORT SIDE EFFECT — and an import nobody declares is one that can stop
    happening when somebody reorders a module.

    ADR-270 measured what that costs: a no-op answering in silence along the
    exact path a sweep used. Here the cost would be a ticket left assigned to
    somebody who no longer has any access to the board it lives on.

    Raises:
        RuntimeError: If the board did not claim the seam.
    """
    # The adapter also installs itself at import, for every path that does not
    # go through the boot. Here the step INSTALLS: an import runs its side effect
    # once per process, so a module already imported wires nothing and the check
    # below would refuse a seam that was never claimed rather than claiming it
    # (measured 2026-09-10 — a boot guard raising in a worker where the adapter
    # was merely already loaded).
    from src.domains.shared.peer_release_sink import (
        install_ticket_releaser,
        releaser_is_installed,
    )
    from src.domains.workboard.release_adapter import release_tickets_between

    install_ticket_releaser(release_tickets_between)

    if not releaser_is_installed():
        raise RuntimeError(
            "the workboard did not claim the peer-release seam: a removed "
            "connection would leave its tickets assigned to somebody who can "
            "no longer reach them"
        )


def _install_action_recorder() -> None:
    """Wire the action register into its seam, and prove it (ADR-263, ADR-270).

    A person's clicked acts — a generated image shared with a connection, a
    file or an answer sent by e-mail — go through no tool, so the gate never
    records them; the domains that perform them cannot import the register
    (``agents`` imports ``peers``), so the register installs itself into
    ``domains/shared/action_sink``. Undeclared, that import is one somebody can
    reorder away, and the acts would leave « Actions » in silence again.

    Raises:
        RuntimeError: If the register did not claim the seam.
    """
    from src.domains.agents.effects.out_of_turn_effects import USER_ACTION_RECORDER
    from src.domains.shared.action_sink import (
        action_recorder_is_installed,
        install_action_recorder,
    )

    install_action_recorder(USER_ACTION_RECORDER)

    if not action_recorder_is_installed():
        raise RuntimeError(
            "the action register did not claim its seam: every shared image and "
            "every send by e-mail would leave no action row"
        )


def _install_consultation_sink() -> None:
    """Wire the consultation register into its seam, and prove it (ADR-270).

    The seam (``domains/shared/consultation_sink``) inverts the dependency so a
    feature domain never imports the register — but the register installs
    itself as an IMPORT SIDE EFFECT, and nothing guaranteed that import ever
    happened. Measured on dev 2026-09-07: along the exact import path the
    heartbeat sweep uses — the proactive runner, then
    ``heartbeat.consultations`` — ``sink_is_installed()`` answered **False**.
    The register worked in production only because the API happens to import
    the treatments router at boot; reorder that and every out-of-turn
    consultation is dropped by a no-op, in silence and with no signal at all.

    So the wiring is a DECLARED step, and the boot refuses a mute register.
    That is ADR-085's rule applied to a seam rather than a table: an
    observability subsystem that fails open is the one failure nobody notices.

    Raises:
        RuntimeError: If the register did not claim the seam.
    """
    # The adapter also installs itself at import, for every path that does not
    # go through the boot. Here the step INSTALLS: an import runs its side effect
    # once per process, so a module already imported wires nothing and the check
    # below would refuse a seam that was never claimed rather than claiming it
    # (measured 2026-09-10 — a boot guard raising in a worker where the adapter
    # was merely already loaded).
    from src.domains.agents.effects.treatment_recorder import treatment_recorder
    from src.domains.agents.effects.treatments import (
        record_out_of_turn_consultation,
    )
    from src.domains.shared.consultation_sink import (
        install_collector_factory,
        install_consultation_sink,
        sink_is_installed,
    )

    install_consultation_sink(record_out_of_turn_consultation)
    install_collector_factory(treatment_recorder)

    if not sink_is_installed():
        raise RuntimeError(
            "the consultation register did not claim its seam: every "
            "out-of-turn consultation would be dropped silently"
        )


def _install_portrait_sources() -> None:
    """Wire the nine portrait sources into their seam, and prove it (part B).

    Each source installs itself at import (``<domain>/portrait_source.py``);
    the boot IMPORTS the nine explicitly so the installation is a declaration,
    never a side effect somebody reorders away (ADR-270), then refuses a
    registry that does not offer every declared source — a portrait blind to a
    record the person keeps is the class of defect ADR-280 measured.

    Raises:
        StartupCompletenessError: When a declared source has no reader.
    """
    from src.domains.bookmarks import portrait_source as bookmarks_source
    from src.domains.habits import portrait_source as habits_source
    from src.domains.interests import portrait_source as interests_source
    from src.domains.memories import portrait_source as memories_source
    from src.domains.open_loops import portrait_source as open_loops_source
    from src.domains.relations.debrief import portrait_source as debriefs_source
    from src.domains.reminders import portrait_source as reminders_source
    from src.domains.scheduled_actions import portrait_source as routines_source
    from src.domains.shared.portrait_sources import (
        assert_portrait_sources_complete,
        install_portrait_source,
    )
    from src.domains.workboard import portrait_source as workboard_source

    # The step INSTALLS: an import runs its side effect once per process, so a
    # module already imported wires nothing and the check below would refuse a
    # seam that was never claimed rather than claiming it.
    install_portrait_source(
        memories_source.KEY, memories_source.read_memories, memories_source.FRESHNESS
    )
    install_portrait_source(
        interests_source.KEY,
        interests_source.read_interests,
        interests_source.FRESHNESS,
    )
    install_portrait_source(habits_source.KEY, habits_source.read_habits, habits_source.FRESHNESS)
    install_portrait_source(
        debriefs_source.KEY,
        debriefs_source.read_relation_debriefs,
        debriefs_source.FRESHNESS,
    )
    install_portrait_source(
        open_loops_source.KEY,
        open_loops_source.read_open_loops,
        open_loops_source.FRESHNESS,
    )
    install_portrait_source(
        workboard_source.KEY,
        workboard_source.read_workboard,
        workboard_source.FRESHNESS,
    )
    install_portrait_source(
        routines_source.KEY, routines_source.read_routines, routines_source.FRESHNESS
    )
    install_portrait_source(
        reminders_source.KEY,
        reminders_source.read_reminders,
        reminders_source.FRESHNESS,
    )
    install_portrait_source(
        bookmarks_source.KEY,
        bookmarks_source.read_bookmarks,
        bookmarks_source.FRESHNESS,
    )

    try:
        assert_portrait_sources_complete()
    except RuntimeError as exc:
        logger.error("portrait_sources_incomplete", error=str(exc), exc_info=True)
        raise StartupCompletenessError(str(exc)) from exc


def _install_private_session_readers() -> None:
    """Wire the two private workspaces into LIA's context seam, and prove it.

    What a person did in Focus and Theatre reaches LIA's own context only as a
    count, a duration and a title (``domains/shared/private_sessions``); each
    workspace offers its reader, the boot installs both explicitly (ADR-270) and
    refuses a registry missing one: a surface would otherwise read « nothing
    lately » for a workspace nobody reads.

    Raises:
        StartupCompletenessError: When a declared workspace has no reader.
    """
    from src.domains.focus.session_reader import read_focus_sessions
    from src.domains.shared.private_sessions import (
        assert_session_readers_complete,
        install_session_reader,
    )
    from src.domains.training.session_reader import read_theatre_sessions

    install_session_reader("focus", read_focus_sessions)
    install_session_reader("theatre", read_theatre_sessions)
    try:
        assert_session_readers_complete()
    except RuntimeError as exc:
        logger.error("private_session_readers_incomplete", error=str(exc), exc_info=True)
        raise StartupCompletenessError(str(exc)) from exc


def _install_original_reprojectors() -> None:
    """Wire the two renderings rag_spaces cannot rebuild itself, and prove it (ADR-395).

    Minutes and kept answers are projected into knowledge spaces by the domains
    owning their record; both import ``rag_spaces``, so they offer their way
    back instead of being imported. The boot installs both explicitly
    (ADR-270), then refuses a source type with no way back: a lost original the
    operator's restoration would silently skip.

    Raises:
        StartupCompletenessError: When a source type has no way back.
    """
    from src.domains.bookmarks.original_restorer import restore_kept_answer_original
    from src.domains.meetings.index_publication import capture_minutes_publication
    from src.domains.meetings.original_restorer import restore_minutes_original
    from src.domains.rag_spaces.models import RAGDocumentSourceType
    from src.domains.rag_spaces.original_restoration import (
        assert_restorations_complete,
        install_reprojector,
    )
    from src.domains.rag_spaces.publication import (
        assert_publications_complete,
        install_publication,
    )

    install_publication(RAGDocumentSourceType.MEETING, capture_minutes_publication)
    install_reprojector(RAGDocumentSourceType.MEETING, restore_minutes_original)
    install_reprojector(RAGDocumentSourceType.BOOKMARK, restore_kept_answer_original)
    try:
        assert_restorations_complete()
        assert_publications_complete()
    except StartupCompletenessError as exc:
        logger.error("original_reprojectors_incomplete", error=str(exc), exc_info=True)
        raise


def _install_habit_usage_ports() -> None:
    """Wire what habits reads from, and does through, other domains — and prove it (ADR-375).

    Two registries other domains fill, because they import habits and habits
    importing them back would close a cycle:

    - the USAGE PORTS — what routine runs read (``agents``) and what proactive
      notifications met (``heartbeat``);
    - the PROPOSAL HANDLERS — habits owns four, ``heartbeat`` the two that change
      its own preferences.

    The step IMPORTS and INSTALLS every owner explicitly (an already-imported
    module wires nothing, ADR-270), then refuses to boot when a port or a
    handler is missing, or when a registered domain has no proposal decision
    in ``habits.need_domains``.

    Raises:
        StartupCompletenessError: On a missing port, a kind nobody carries out
            or an undecided domain.
    """
    from src.domains.agents.effects import routine_reads
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.habits import proposal_handlers
    from src.domains.habits.need_domains import assert_need_domains_complete
    from src.domains.habits.proposal_actions import assert_proposal_actions_complete
    from src.domains.habits.usage_ports import (
        assert_usage_ports_installed,
        install_proactive_feedback_reader,
        install_routine_reads_reader,
    )
    from src.domains.heartbeat import feedback_summary
    from src.domains.heartbeat import proposal_handlers as heartbeat_proposal_handlers

    install_routine_reads_reader(routine_reads.read_routine_run_domains)
    install_proactive_feedback_reader(feedback_summary.read_proactive_feedback)
    proposal_handlers.install()
    heartbeat_proposal_handlers.install()
    try:
        assert_usage_ports_installed()
        assert_proposal_actions_complete()
        assert_need_domains_complete(DOMAIN_REGISTRY)
    except AssertionError as exc:
        logger.error("habit_usage_ports_incomplete", error=str(exc), exc_info=True)
        raise StartupCompletenessError(str(exc)) from exc


def _validate_weather_alert_vocabulary() -> None:
    """Refuse to boot on a weather alert measure without bounds (ADR-085 pattern).

    The bounds are published to the settings and the assistant and enforced on
    every rule: a measure without them would accept any threshold in silence.

    Raises:
        StartupCompletenessError: A measure lacks bounds, or a preset leaves them.
    """
    from src.domains.weather_alerts.vocabulary import assert_metric_specs_complete

    assert_metric_specs_complete()


def _validate_notification_events() -> None:
    """Refuse to boot on a notification registry that leaves an event ungoverned (ADR-406).

    The settings grid draws every event and the dispatcher maps every task type: an
    event without a place, or a task type declared twice, is a notification whose
    channels nobody decides.

    Raises:
        StartupCompletenessError: The registry is incomplete.
    """
    from src.domains.shared.notification_events import assert_notification_registry_completeness

    assert_notification_registry_completeness()


def _validate_managed_platforms() -> None:
    """Refuse to boot on a managed platform of MCP servers with no declaration (ADR-413).

    A platform's servers read its connector, its capability and its header from the
    registry: an undeclared one would be a server nobody can authenticate.

    Raises:
        StartupCompletenessError: The registry is incomplete.
    """
    from src.domains.user_mcp.platforms import assert_platform_registry_completeness

    assert_platform_registry_completeness()


def _validate_heartbeat_delivery() -> None:
    """Refuse to boot on a heartbeat source with no nature, or a nature with no title.

    Here rather than left to the module's import alone: the first importer of the
    heartbeat task is the scheduler step, whose handler logs a ``RuntimeError`` and
    carries on — an incomplete registry would have stopped nothing (ADR-263).

    Raises:
        StartupCompletenessError: The registry is incomplete.
    """
    from src.domains.heartbeat.delivery import assert_delivery_registry_complete

    assert_delivery_registry_complete()


def _install_notification_grid() -> None:
    """Offer the grid's door to the assistant's tools, and prove it (ADR-406).

    ``notifications`` imports ``agents``, so the tools that read and switch the grid reach
    it through ``domains/shared/notification_grid`` (F009). The step IMPORTS and INSTALLS
    the owner's door explicitly (an already-imported module wires nothing, ADR-270), then
    refuses to boot without it: a tool reporting a switch nobody wrote is the silence
    ADR-303 forbids.

    Raises:
        StartupCompletenessError: The door is not installed.
    """
    from src.domains.notifications.assistant_grid import AssistantGridDoor
    from src.domains.shared.notification_grid import (
        assert_notification_grid_installed,
        install_notification_grid,
    )

    install_notification_grid(AssistantGridDoor())
    assert_notification_grid_installed()


def _install_lia_mailbox_ports() -> None:
    """Install what LIA's own mailbox offers the kernels, and prove it (spec 2026-12-23).

    What LIA sends from its own mailbox lands in the person's mailbox, which LIA also
    reads for them: every lister sets it aside through ``domains/shared/lia_own_mail``,
    which imports no domain; with a mute seam LIA would notify a person of its own
    notification, with nothing anywhere saying so. And the unlink of a connector asks
    ``domains/shared/connector_unlink`` what leaves with it: with a mute seam a
    disconnected mailbox would keep what it exchanged, and the label naming this instance.
    The mailbox's own domain installs both and proves each (``lia_mailbox.ports``).

    Raises:
        StartupCompletenessError: A port is not installed.
    """
    from src.domains.lia_mailbox.ports import install_ports

    install_ports()


def _validate_media_registries() -> None:
    """Refuse to boot on an incomplete Media source or selection registry (ADR-085).

    Raises:
        StartupCompletenessError: A language opens on an undeclared country, a
            guide is incomplete, ``MEDIA_TV_SOURCE_URLS`` names an undeclared country,
            a cinema origin is not exactly a country or a part of the world,
            or a Stream brand has no admission rule.
    """
    from src.domains.media.registry import assert_media_registries_complete

    assert_media_registries_complete()


def _validate_diagnostics_registries() -> None:
    """Boot gates of the diagnostics subsystem (ADR-085 pattern).

    The named-query catalogue is the ONLY producer of PromQL, so an undeclared
    placeholder or metric must refuse to boot rather than fail at query time;
    a check whose threshold field does not exist on Settings would silently
    compare against nothing.

    Raises:
        RuntimeError: If either registry is structurally broken.
    """
    try:
        from src.domains.diagnostics.query_catalogue import (
            assert_query_catalogue_completeness,
        )

        assert_query_catalogue_completeness()
    except AssertionError as exc:
        logger.error("diagnostics_query_catalogue_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"Diagnostics query catalogue incomplete: {exc}") from exc

    try:
        from src.domains.diagnostics.checks import assert_check_registry_completeness
        from src.domains.diagnostics.engine import assert_probe_coverage
        from src.domains.diagnostics.evidence_recipes import (
            assert_evidence_recipes_completeness,
        )

        assert_check_registry_completeness()
        assert_probe_coverage()
        # ADR-266: every incident a check can open has a declared evidence
        # recipe, and a recipe names only queries the catalogue serves.
        assert_evidence_recipes_completeness()
    except AssertionError as exc:
        logger.error("diagnostics_check_registry_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"Diagnostics check registry incomplete: {exc}") from exc

    # A WARNING, never a refusal: a diagnosis without its runbook is weaker, not
    # wrong, and a self-hoster must not be locked out for a missing mount.
    # Production ran for weeks with the mount point present and EMPTY (the
    # bundle never staged docs/runbooks) and nothing said so — every stored
    # diagnosis carried had_runbook=false (measured 2026-09-05).
    if getattr(settings, "diagnostics_enabled", False):
        from src.domains.diagnostics.diagnosis import count_runbooks

        if count_runbooks() == 0:
            logger.warning(
                "diagnostics_runbooks_missing",
                path=settings.diagnostics_runbooks_dir,
            )


def _validate_image_clients() -> None:
    """Refuse image families and provider clients that disagree (ADR-305, ADR-085).

    A family whose provider has no client is a model offered nowhere, in silence.
    The check also runs when the registry module is imported; this is where the
    boot names it.

    Raises:
        RuntimeError: Naming the providers on one side only.
    """
    try:
        from src.domains.image_generation.client import assert_image_clients_complete

        assert_image_clients_complete()
    except RuntimeError as exc:
        logger.error("image_client_registry_invalid", error=str(exc), exc_info=True)
        raise


def _validate_telegram_keyboard() -> None:
    """Refuse an HITL interaction type Telegram does not know how to answer (ADR-085).

    Every interaction type is answered by a pair of buttons or by free text,
    never by a silent fallback (review 13 of the ADR-323 lot).

    Raises:
        RuntimeError: If a type is undeclared, or a declared one unknown.
    """
    try:
        from src.domains.agents.services.hitl.protocols import HitlInteractionType
        from src.infrastructure.channels.telegram.hitl_keyboard import (
            assert_keyboard_completeness,
        )

        assert_keyboard_completeness(member.value for member in HitlInteractionType)
    except AssertionError as exc:
        logger.error("telegram_hitl_keyboard_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"Telegram HITL keyboard incomplete: {exc}") from exc


def _validate_drive_drain() -> None:
    """Refuse a Drive changes drain that can outlive its wake (Drive push lot 1).

    Raises:
        RuntimeError: Naming the worst drain and the wake's ceiling.
    """
    try:
        from src.domains.rag_spaces.drive_changes import assert_drain_fits_a_wake

        assert_drain_fits_a_wake()
    except AssertionError as exc:
        logger.error("drive_drain_outlives_its_wake", error=str(exc), exc_info=True)
        raise RuntimeError(f"Drive changes drain exceeds its wake: {exc}") from exc


def run_failfast_validations() -> None:
    """Run the fail-fast boot validations (die at boot, not at first request).

    Validates, in order: LLM configuration completeness, the provider
    usage-accounting registry (ADR-220), the paid-tool call ceilings, the
    embedding configuration (ADR-242), the image families against their
    provider clients (ADR-305), the Drive changes drain against its wake,
    ToolErrorCode enum completeness, then the
    ADR-085 completeness registries — draft display, draft preview, draft
    summary, the Telegram HITL keyboard, the evidence-driven expansion
    entity types, the HITL classifier few-shot coverage, the semantic-issue
    clarification questions, the ReAct context placement of every provider
    (ADR-308), the failed-read verdict of every tool error code (ADR-336), the
    registry content-trust classification, the registry
    result keys, the system-settings registry, the memory-category
    vocabulary, the diagnostics registries and the Redis key families
    (ADR-260). It then installs the seams other domains offer (the
    consultation sink, the action recorder, the proactive notifier, the
    ticket releaser, the portrait sources) and enforces the PostgreSQL
    connection budget (F004).

    Raises:
        RuntimeError: If any validation fails (the app must not boot).
    """
    validate_ingestion_registry()

    # Validate LLM configuration (fail-fast if config is incomplete)
    try:
        validate_llm_configuration()
    except ValueError as exc:
        logger.error("llm_configuration_invalid", error=str(exc), exc_info=True)
        raise RuntimeError(f"Invalid LLM configuration: {exc}") from exc

    # Validate the provider usage-accounting registry (ADR-220 / ADR-085: a
    # chat provider without a declared accounting mode is a silent hole in the
    # token ledger and the spend ceiling — refuse to boot).
    try:
        validate_provider_usage_capabilities()
    except RuntimeError as exc:
        logger.error("provider_usage_capabilities_invalid", error=str(exc), exc_info=True)
        raise

    # Validate the embedding configuration (ADR-242 / ADR-085): a dimensionality
    # the pgvector column cannot hold makes every write fail at runtime, and an
    # undeclared model means nobody checked whether it honours task_type — the
    # property every retrieval threshold is calibrated on.
    try:
        validate_embedding_configuration()
    except RuntimeError as exc:
        logger.error("embedding_configuration_invalid", error=str(exc), exc_info=True)
        raise

    _validate_image_clients()
    _validate_drive_drain()

    # Validate ToolErrorCode enum completeness (fail-fast if codes are missing)
    try:
        validate_tool_error_codes()
    except RuntimeError as exc:
        logger.error("tool_error_codes_invalid", error=str(exc), exc_info=True)
        raise

    # Validate the four registries keyed by DraftType — display, preview, summary
    # and where an execution's result is read (ADR-085 pattern: fail-fast if a
    # DraftType was added without one of them).
    from src.infrastructure.startup.registry_drafts import validate_draft_registries

    validate_draft_registries()

    _validate_telegram_keyboard()

    # Validate evidence-driven expansion entity types (ADR-085 pattern:
    # fail-fast if an evidence domain maps to an ontology type without the
    # properties/source_domains that expansion relies on).
    try:
        from src.domains.agents.semantic.expansion_service import (
            assert_evidence_entity_types_complete,
        )

        assert_evidence_entity_types_complete()
    except RuntimeError as exc:
        logger.error("evidence_entity_registry_incomplete", error=str(exc), exc_info=True)
        raise

    # Validate HITL classifier few-shot coverage (ADR-085 pattern: fail-fast if
    # an action type can be announced to the classifier without an example block
    # behind it — it would silently degrade to the generic one).
    try:
        from src.domains.agents.services.hitl_classifier import (
            assert_classifier_examples_coverage,
        )

        assert_classifier_examples_coverage()
    except AssertionError as exc:
        logger.error("hitl_classifier_examples_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"HITL classifier examples incomplete: {exc}") from exc

    # Validate semantic-issue clarification questions (ADR-085 pattern: fail-fast
    # if a SemanticIssueType can be raised without a localized question behind
    # it — the safety-net clarification would degrade to a generic prompt, or
    # worse, to the issue's English technical description as it did in prod
    # 2026-08-02).
    try:
        from src.core.i18n_hitl import HitlMessages

        HitlMessages.assert_semantic_issue_questions_coverage()
    except AssertionError as exc:
        logger.error("semantic_issue_questions_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"Semantic issue clarification questions incomplete: {exc}") from exc

    from src.infrastructure.startup.registry_react import validate_react_registries

    validate_react_registries()

    # Validate registry content-trust classification (ADR-085 pattern: fail-fast
    # if a RegistryItemType has been added without declaring whether its payload
    # can carry third-party free text — it would reach the LLM unmarked), and whose
    # records it comes from — a link from the person's mail would be acted on unasked.
    try:
        from src.domains.agents.data_registry.record_reach import assert_record_reach_completeness
        from src.domains.agents.data_registry.trust import (
            assert_trust_registry_completeness,
        )

        assert_trust_registry_completeness()
        assert_record_reach_completeness()
    except AssertionError as exc:
        logger.error("registry_trust_classification_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"Registry trust classification incomplete: {exc}") from exc

    # Validate the plural key every registry type is filed under (ADR-085
    # pattern: the readers fall back to `value.lower() + "s"`, which produced a
    # key contradicting the domain taxonomy and made a step output invisible).
    try:
        from src.domains.agents.data_registry.card_keys import assert_registry_key_completeness

        assert_registry_key_completeness()
    except AssertionError as exc:
        logger.error("registry_result_key_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"Registry result key mapping incomplete: {exc}") from exc

    # Validate the system-settings registry (ADR-085 pattern: fail-fast if a
    # SystemSettingKey has been added without declaring its codec, default and
    # cache — reading it would silently return a hardcoded fallback nobody
    # can administer).
    try:
        # Importing the capability registry declares its settings specs (one
        # per switchable capability). It must happen BEFORE the assert below,
        # which is exactly what makes a missing declaration a boot failure
        # instead of a silent fallback.
        import src.domains.feature_switches.registry  # noqa: F401
        from src.domains.system_settings.registry import assert_registry_completeness

        assert_registry_completeness()
    except RuntimeError as exc:
        logger.error("system_settings_registry_incomplete", error=str(exc), exc_info=True)
        raise

    # Validate the memory-category vocabulary and the diagnostics registries
    # (ADR-085 pattern, both structural and I/O-free, so they run regardless of
    # any feature flag).
    _validate_memory_category_vocabulary()
    _validate_diagnostics_registries()
    _validate_weather_alert_vocabulary()
    _validate_notification_events()
    _validate_managed_platforms()
    _validate_heartbeat_delivery()
    _install_notification_grid()
    _install_lia_mailbox_ports()
    _validate_media_registries()
    _validate_redis_key_families()
    _install_consultation_sink()
    _install_action_recorder()
    _install_proactive_notifier()
    _install_ticket_releaser()
    _install_release_listener()
    _install_portrait_sources()
    _install_private_session_readers()
    # One voice session at a time: the phone sees a Live session (owner rule 2026-12-16).
    from src.infrastructure.startup.voice_exclusivity import install_voice_exclusivity

    install_voice_exclusivity()
    from src.infrastructure.startup.proactive_work import install_proactive_work

    install_proactive_work()
    _install_habit_usage_ports()
    _install_original_reprojectors()

    # Enforce the PostgreSQL connection budget (F004): fail-fast in production,
    # warn in development. The shipped prod profile fits (176 ≤ 195 usable), so an
    # overcommit in production is a genuinely mis-sized deployment — booting it
    # would intermittently exhaust the server, so we refuse to start instead.
    from src.core.config import settings
    from src.infrastructure.database.connection_budget import enforce_connection_budget

    for warning in enforce_connection_budget(settings):
        logger.warning("db_connection_budget_overcommit", detail=warning)


def init_response_feedback_hooks() -> None:
    """Wire the journals implementation into the response-feedback port (QW-5).

    Conversations must not import journals (domain-cycle ratchet, F009) — this
    startup step is the composition point allowed to see both domains. Runs
    unconditionally: the ``journals_enabled`` flag is checked at call time.
    """
    from src.domains.conversations.response_feedback import (
        register_journal_feedback_hooks,
    )
    from src.domains.journals.feedback_hooks import JournalResponseFeedbackHooks

    register_journal_feedback_hooks(JournalResponseFeedbackHooks())
    from src.domains.agents.services.efficacy_feedback import (
        EfficacyResponseFeedbackHooks,
    )
    from src.domains.conversations.efficacy_feedback import (
        register_efficacy_feedback_hooks,
    )

    register_efficacy_feedback_hooks(EfficacyResponseFeedbackHooks())
