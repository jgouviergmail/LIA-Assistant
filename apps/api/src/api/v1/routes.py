"""
API v1 routes aggregator.
Combines all domain routers into a single router for the FastAPI app.
"""

from fastapi import APIRouter

from src.api.v1.admin_scheduler import router as admin_scheduler_router
from src.core import constants
from src.core.config import settings
from src.core.field_names import FIELD_STATUS
from src.domains.agents.api.debug_router import router as debug_observation_router
from src.domains.agents.api.router import router as agents_router
from src.domains.agents.api.waiting_router import router as waiting_router
from src.domains.agents.application.command_router import (
    router as application_commands_router,
)
from src.domains.agents.authority.router import router as act_authorizations_router
from src.domains.agents.effects.admin_router import router as effects_admin_router
from src.domains.agents.effects.chain_router import admin_router as chain_admin_router
from src.domains.agents.effects.chain_router import router as chain_router
from src.domains.agents.effects.export_router import router as effects_export_router
from src.domains.agents.effects.router import router as effects_router
from src.domains.agents.effects.statistics_router import (
    admin_router as statistics_admin_router,
)
from src.domains.agents.effects.statistics_router import router as statistics_router
from src.domains.agents.effects.treatments_router import router as treatments_router
from src.domains.auth.checklist_router import router as checklist_router
from src.domains.auth.execution_mode_router import router as execution_mode_router
from src.domains.auth.oauth_router import router as oauth_router
from src.domains.auth.profile_image_router import router as profile_image_router
from src.domains.auth.router import router as auth_router
from src.domains.auth.sessions_router import router as sessions_router
from src.domains.auth.step_up_router import router as step_up_router
from src.domains.avatars.relay import router as avatar_relay_router
from src.domains.avatars.router import router as avatars_router
from src.domains.briefing.progressive_router import router as briefing_progressive_router
from src.domains.briefing.router import router as briefing_router
from src.domains.capabilities.router import router as capabilities_router
from src.domains.chat.router import router as chat_router
from src.domains.connectors.router import router as connectors_router
from src.domains.conversations.catalogue_router import router as conversations_catalogue_router
from src.domains.conversations.exchange_history_router import router as exchange_history_router
from src.domains.conversations.lifecycle_router import router as conversations_lifecycle_router
from src.domains.conversations.router import router as conversations_router
from src.domains.external_access.audio_availability import audio_direct_deployed
from src.domains.feature_switches.public_state import public_capability_states
from src.domains.feature_switches.router import router as capability_switches_router
from src.domains.focus.coach_router import router as focus_coach_router
from src.domains.focus.router import router as focus_router
from src.domains.focus.shared_router import router as focus_shared_router
from src.domains.google_api.router import router as google_api_admin_router
from src.domains.google_api.user_export_router import router as user_export_router
from src.domains.image_generation.options_router import router as image_options_router
from src.domains.image_generation.router import router as image_pricing_admin_router
from src.domains.interests.explainability_router import (
    router as interests_explainability_router,
)
from src.domains.interests.notifications_router import (
    router as interests_notifications_router,
)
from src.domains.interests.router import router as interests_router
from src.domains.language_learning.router import router as language_learning_router
from src.domains.llm.pricing_sheet_router import router as llm_pricing_sheet_router
from src.domains.llm.router import router as llm_admin_router
from src.domains.llm_config.jev_debug_router import router as jev_debug_router
from src.domains.llm_config.router import router as llm_config_router
from src.domains.llm_config.speech_guard import install_speech_guard
from src.domains.media.ai.router import router as media_ai_router
from src.domains.media.router import router as media_router
from src.domains.memories.router import router as memories_router
from src.domains.news.image_router import router as news_image_router
from src.domains.news.read_router import router as news_read_router
from src.domains.notifications.preferences_router import (
    router as notification_preferences_router,
)
from src.domains.notifications.router import router as notifications_router
from src.domains.personalities.router import router as personalities_router
from src.domains.proactive_discussions.router import router as proactive_discussions_router
from src.domains.product.public_demo_link import router as public_demo_link_router
from src.domains.product.public_demo_link_admin import (
    router as public_demo_link_admin_router,
)
from src.domains.relations.router import router as relations_router
from src.domains.reminders.router import router as reminders_router
from src.domains.scheduled_actions.router import router as scheduled_actions_router
from src.domains.system_settings.public_router import (
    router as system_settings_public_router,
)
from src.domains.system_settings.router import router as system_settings_router
from src.domains.tool_assists.style_learning import router as writing_style_learning_router
from src.domains.training.router import router as training_router
from src.domains.users.router import router as users_router
from src.domains.vault.router import router as vault_router
from src.domains.voice.admin_router import router as voice_admin_router
from src.domains.voice.lia_voices_router import router as lia_voices_router
from src.domains.voice.library_router import router as voice_library_router
from src.domains.voice.router import router as voice_router
from src.domains.voice.slot_selection import LibrarySpeechGuard
from src.domains.world.configuration import (
    configured_arcade_enabled,
    configured_remarks_enabled,
)
from src.domains.world.router import router as world_router
from src.domains.writing.router import router as writing_router
from src.domains.writing_style.router import router as writing_style_router

# The device door's alerted series exist at zero on every worker, the door mounted or not
# (ExternalAccessAuthRefusalsHigh, test_alerted_series_exported_at_zero_guard).
from src.infrastructure.observability import metrics_external_access  # noqa: F401

# The composition root wires the typed port without a llm_config -> voice import.
install_speech_guard(LibrarySpeechGuard())

# Create main API router
api_router = APIRouter()
api_router.include_router(focus_router)  # Retained records outlive the creation switches.
api_router.include_router(writing_router)  # Retained records outlive authoring.
api_router.include_router(training_router)  # Private reads/erasure survive new-act withdrawal.
api_router.include_router(language_learning_router)  # Records outlive the capability.
api_router.include_router(focus_shared_router)
api_router.include_router(focus_coach_router)

# Include domain routers
api_router.include_router(auth_router)
api_router.include_router(profile_image_router)  # Google avatar COEP proxy
api_router.include_router(oauth_router)  # Provider sign-in + native shell handoff
api_router.include_router(application_commands_router)
api_router.include_router(step_up_router)  # Step-up re-auth (works without MFA flag)
api_router.include_router(sessions_router)  # Device sessions "My devices" (D2)
api_router.include_router(users_router)
api_router.include_router(connectors_router)
api_router.include_router(avatars_router)
api_router.include_router(avatar_relay_router)
api_router.include_router(agents_router)
api_router.include_router(debug_observation_router)
# ADR-384: words written while LIA works wait for their turn, kept by the server.
api_router.include_router(waiting_router)
# The effect register (ADR-263): read-only, user-scoped, always mounted. It is
# how a user checks what was done for them without taking the executor's word.
api_router.include_router(effects_router)
# ADR-418: the person's grants (« stop asking »). Always mounted: with the operator's
# switch off they stay listed and revocable, and the route refuses a new one.
api_router.include_router(act_authorizations_router)
# ADR-419: the person's vault. Always mounted: with the operator's switch off the kept
# logins stay listed and deletable, and the route refuses to keep or replace one.
api_router.include_router(vault_router)
# ADR-263 lot 4: the consultation register is a SECOND list, never a filter
# on the first — the two count different things and must not be added up.
api_router.include_router(treatments_router)
api_router.include_router(effects_export_router)
# ADR-263 lot 5: proving the two registers were not altered. Always mounted,
# even when the notary is off — an account with no chain answers « nothing
# sealed yet » rather than 404, which is the truthful answer either way.
api_router.include_router(chain_router)
# The same records as figures: every axis a BOUNDED value, every count an
# aggregate — a chart never moves the content the registers keep in place.
api_router.include_router(statistics_router)
# Superuser-only, read-only: the pseudonymised technical export and the
# masked cross-account view (every unmasking audited).
api_router.include_router(effects_admin_router)
api_router.include_router(chain_admin_router)
api_router.include_router(statistics_admin_router)
api_router.include_router(conversations_router)
api_router.include_router(conversations_lifecycle_router)
api_router.include_router(conversations_catalogue_router)
# What was said, kept beyond its discussion (ADR-416): on for every account, each
# person switches theirs; no instance flag guards it.
api_router.include_router(exchange_history_router)
api_router.include_router(chat_router)
# The person's takeover of a browser page and the sign-ins they kept (ADR-403): the
# record is mounted with the browser; the takeover itself checks its own switch.
if getattr(settings, "browser_enabled", False):
    from src.domains.agents.browser.takeover_router import router as browser_takeover_router

    api_router.include_router(browser_takeover_router)
if getattr(settings, "world_enabled", False):
    api_router.include_router(world_router)
# Reminders expose exactly ONE action (cancel by id) — the domain has no
# management surface by design (discrete, ephemeral, chat-created).
api_router.include_router(reminders_router)
# The capability map: read-only, always mounted. Its own gate-keeping is
# per-node — a subsystem the instance disabled is absent from the payload.
api_router.include_router(capabilities_router)
api_router.include_router(memories_router)
api_router.include_router(interests_router)

# Personal records and controls remain available with background production switched off.
api_router.include_router(proactive_discussions_router)
# Same prefix, separate module: the history is an audit surface, and
# `interests/router.py` sits at its frozen size ceiling (ADR doctrine: extract,
# never bump the cap).
api_router.include_router(interests_notifications_router)
# Same reason, same prefix: "why does this weigh what it weighs" is a distinct
# concern from "which interests exist", and the main router is at its ceiling.
api_router.include_router(interests_explainability_router)
api_router.include_router(notifications_router)
# ADR-406: every account chooses its channels per event, whatever the instance offers.
api_router.include_router(notification_preferences_router)
# ADR-406: the banner's notices, where the instance offers the banner.
if settings.notification_banner_enabled:
    from src.domains.notifications.notice_router import router as notice_router

    api_router.include_router(notice_router)
# ntfy (ADR-391): the deployment ceiling mounts the settings; the operator's switch guards them.
if getattr(settings, "ntfy_enabled", False):
    from src.domains.notifications.ntfy_router import router as ntfy_router

    api_router.include_router(ntfy_router)
api_router.include_router(scheduled_actions_router)
api_router.include_router(briefing_router)  # Today dashboard
api_router.include_router(briefing_progressive_router)  # Today, progressive (D2)
api_router.include_router(relations_router)  # Personal CRM (N-09, read-only)
api_router.include_router(writing_style_router)  # The person's voice (ADR-383)
# Learning it at their click, through the assists' door, whatever the Tools' switch.
api_router.include_router(writing_style_learning_router)
api_router.include_router(checklist_router)  # Starter checklist state (UXR A10)
api_router.include_router(execution_mode_router)  # Pipeline / ReAct / auto preference (ADR-390)
if getattr(settings, "account_export_enabled", False):
    from src.domains.account_export.router import router as account_export_router

    api_router.include_router(account_export_router)  # GDPR portability (D3)
if getattr(settings, "mfa_enabled", False):
    from src.domains.auth.totp_router import router as totp_router
    from src.domains.auth.webauthn_router import router as webauthn_router

    api_router.include_router(webauthn_router)  # Passkeys (security program D1)
    api_router.include_router(totp_router)  # TOTP second factor (security program D1)
# ADR-083 Phase 2 cleanup: /sub-agents REST router removed (no frontend
# consumer; the planner's ephemeral delegation path runs on ReactSubAgentRunner
# and never touched the REST surface). SUB_AGENTS_ENABLED still gates the
# delegate_to_sub_agent_tool tool itself, but no router is mounted.
if getattr(settings, "weather_alerts_enabled", False):
    from src.domains.weather_alerts.router import router as weather_alerts_router

    # Weather alerts (2026-11-20): the operator's switch guards the acts, the
    # record stays readable (ADR-280).
    api_router.include_router(weather_alerts_router)

if getattr(settings, "mail_analysis_enabled", False):
    from src.domains.mail_analysis.router import router as mail_analysis_router

    # The inbox analysis of the Tools (2026-11-24): the operator's switch guards the
    # acts, the record stays readable and manageable (ADR-280).
    api_router.include_router(mail_analysis_router)

# Personal records and durable AI receipts remain readable even when disabled at boot.
# Every provider read and paid act still checks its declared capabilities at call time.
api_router.include_router(media_router)
api_router.include_router(media_ai_router)

# News records outlive the ability: rollback by flag must not hide owned archives.
api_router.include_router(news_read_router)
api_router.include_router(news_image_router)
if getattr(settings, "news_enabled", False):
    from src.domains.news.router import router as news_router

    api_router.include_router(news_router)

if getattr(settings, "open_loops_enabled", False):
    from src.domains.open_loops.router import router as open_loops_router

    api_router.include_router(open_loops_router)

if getattr(settings, "habits_enabled", False):
    from src.domains.habits.proposals_router import router as habit_proposals_router
    from src.domains.habits.router import router as habits_router

    api_router.include_router(habits_router)  # Learned habits control surface (ADR-214)
    api_router.include_router(habit_proposals_router)  # What LIA proposes from them (ADR-375)

if getattr(settings, "activity_timeline_enabled", False):
    from src.domains.activity.router import router as activity_router

    api_router.include_router(activity_router)  # Proactive activity timeline (Lot 1-A1)

if getattr(settings, "feed_enabled", False):
    from src.domains.feed.router import router as feed_router

    # The feed (ADR-422): the deployment ceiling mounts it; its routes need the FEED
    # capability, read at call time (the operator's switch).
    api_router.include_router(feed_router)

if getattr(settings, "product_analytics_enabled", False):
    from src.domains.product.router import router as product_router
    from src.domains.product.showroom_telemetry import router as showroom_router

    api_router.include_router(product_router)  # Client telemetry ingestion (ADR-178 Phase 4)
    api_router.include_router(showroom_router)  # Credential-less showroom collector (P0)

if getattr(settings, "peers_enabled", False):
    from src.domains.peers.capability_router import router as peer_capability_router
    from src.domains.peers.router import router as peers_router

    api_router.include_router(peers_router)  # User-to-user connections (peers program)
    api_router.include_router(peer_capability_router)

if getattr(settings, "workboard_enabled", False):
    from src.domains.workboard.router import router as workboard_router

    api_router.include_router(workboard_router)  # Ticket board (ADR-276)

if getattr(settings, "diagnostics_enabled", False):
    from src.domains.diagnostics.router import router as diagnostics_admin_router
    from src.domains.diagnostics.webhook_router import (
        router as diagnostics_webhook_router,
    )

    # Alertmanager → incident webhook (internal, shared-secret gated; the
    # handler itself 404s while the secret is unset).
    api_router.include_router(diagnostics_webhook_router)
    # Admin health/incident surface (superuser-only, read-only).
    api_router.include_router(diagnostics_admin_router)

if getattr(settings, "devops_enabled", False):
    from src.domains.devops.router import router as devops_admin_router

    # Operations: the CLI's credential, the hosts, the runs' journal (superuser-only, ADR-408).
    api_router.include_router(devops_admin_router)

if getattr(settings, "mcp_enabled", False):
    from src.domains.user_mcp.admin_router import router as admin_mcp_router

    api_router.include_router(admin_mcp_router)
if getattr(settings, "mcp_user_enabled", False):
    from src.domains.user_mcp.router import router as user_mcp_router

    api_router.include_router(user_mcp_router)

# Composio, a managed platform of personal MCP servers (ADR-413): its catalogue,
# connections and tools, on the person's own key.
if getattr(settings, "mcp_user_enabled", False) and getattr(settings, "composio_enabled", False):
    from src.domains.user_mcp.composio.router import router as composio_router

    api_router.include_router(composio_router)
if getattr(settings, "heartbeat_enabled", False):
    from src.domains.heartbeat.router import router as heartbeat_router

    api_router.include_router(heartbeat_router)
if getattr(settings, "channels_enabled", False):
    from src.domains.channels.router import router as channels_router

    api_router.include_router(channels_router)
if getattr(settings, "external_access_enabled", False):
    # External access (spec 2026-11-29): the settings routes; the device routes are below.
    from src.domains.external_access.audio_settings_router import (
        router as external_access_audio_settings_router,
    )
    from src.domains.external_access.router import router as external_access_device_router
    from src.domains.external_access.settings_router import (
        router as external_access_settings_router,
    )

    api_router.include_router(external_access_settings_router)
    # Audio Direct's keys (spec 2026-12-15): listed and revoked wherever external access is
    # deployed; making or rotating one waits for ``audio_direct_deployed()``.
    api_router.include_router(external_access_audio_settings_router)
    # The plain-text door a person's own device calls, by personal key alone.
    api_router.include_router(external_access_device_router)
if (
    getattr(settings, "external_access_audio_direct_enabled", False)
    and getattr(settings, "live_enabled", False)
    and getattr(settings, "external_access_enabled", False)
):
    # The Live door a person's own device opens by Audio Direct key alone: the three flags of
    # ``audio_direct_deployed()``, written as the capability route table guard reads a mount
    # (``test_audio_availability.py`` holds the two equal).
    from src.domains.external_access.live_router import router as external_access_live_router

    api_router.include_router(external_access_live_router)


def _include_generated_assets() -> None:
    """Wire the generated-assets gallery (ADR-279).

    A function so the import stays inside it: this module wires every router
    conditionally and a module-level import here would be the only one at the
    bottom of the file.
    """
    from src.domains.attachments.gallery_router import router as generated_assets_router

    api_router.include_router(generated_assets_router)


def _include_attachments() -> None:
    """Wire the attachments router WHATEVER the uploads ceiling says (ADR-279).

    Uploading and consulting are two capabilities sharing one router. The
    ceiling refuses the upload through the guard on ``POST /upload`` itself,
    read at call time; reading and deleting one's own files — every generated
    document is served by ``GET /attachments/{id}`` — must survive it. Until
    2026-09-12 this inclusion sat under ``attachments_enabled``, so the public
    demonstrator (uploads off) wrote documents nobody could open.
    """
    from src.domains.attachments.router import router as attachments_router

    api_router.include_router(attachments_router)


_include_attachments()
# The gallery of what LIA PRODUCED (ADR-279) is not gated on uploads either: an
# instance that offers image or document generation offers the files it
# produced, and one that offers neither simply lists nothing.
_include_generated_assets()
# The answers a person keeps (ADR-282): a record of its own, in the same tab.
if getattr(settings, "bookmarks_enabled", False):
    from src.domains.bookmarks.router import router as bookmarks_router

    api_router.include_router(bookmarks_router)
# A generated file or an answer sent by e-mail (ADR-321): an act, no record.
if getattr(settings, "email_share_enabled", False):
    from src.domains.email_share.router import router as email_share_router

    api_router.include_router(email_share_router)
# LIA's own mailbox (spec 2026-12-23): what the settings read of it. Connecting it is a
# route of the connectors router, closed by the operator's switch.
if getattr(settings, "lia_mailbox_enabled", False):
    from src.domains.lia_mailbox.router import router as lia_mailbox_router

    api_router.include_router(lia_mailbox_router)
# Accounts lived in by a model (spec 2026-12-22): the administration's routes, and what
# such an account reads of itself. The sweep that wakes them is registered under the same
# ceiling (startup/scheduler_resident.py).
if getattr(settings, "resident_enabled", False):
    from src.domains.resident.admin_router import router as resident_admin_router
    from src.domains.resident.notebook_router import router as resident_notebook_router

    api_router.include_router(resident_admin_router)
    api_router.include_router(resident_notebook_router)
# Another system starts a routine with a signed call (ADR-386): the public
# address, mounted by its ceiling; the operator's switch closes it at the door.
if getattr(settings, "routine_webhooks_enabled", False):
    from src.domains.scheduled_actions.webhook_router import router as routine_webhook_router

    api_router.include_router(routine_webhook_router)
# The « Tools » section (ADR-369): the person's own door to their services.
if getattr(settings, "workbench_enabled", False):
    from src.domains.workbench.router import router as workbench_router

    api_router.include_router(workbench_router)
# What LIA does from the Tools (ADR-372), apart from them: the Tools hold no model.
if getattr(settings, "tool_assists_enabled", False):
    from src.domains.tool_assists.router import router as tool_assists_router

    api_router.include_router(tool_assists_router)
# The personal radio (ADR-324): a station per listener, on demand.
if getattr(settings, "radio_enabled", False):
    from src.domains.radio.router import router as radio_router

    api_router.include_router(radio_router)
if getattr(settings, "skills_enabled", False):
    from src.domains.skills.lifecycle_router import router as skill_lifecycle_router
    from src.domains.skills.proposal_router import router as skill_proposals_router
    from src.domains.skills.router import router as skills_router

    api_router.include_router(skills_router)
    # Switching off the dormant skills, restoring a previous version (lot 14).
    api_router.include_router(skill_lifecycle_router)
    # A skill written in the chat, installed from its card (ADR-327).
    api_router.include_router(skill_proposals_router)
    # The keys a person types for a skill, or once for all a plugin's skills
    # (ADR-327 amendment 2026-12-04). Both are the SKILLS' record and act, so
    # both are mounted with the skills, whatever the plugins' own flag says: a
    # key typed for a plugin stays readable and revocable (ADR-280).
    from src.domains.plugins.keys_router import router as plugin_keys_router
    from src.domains.skills.keys_router import router as skill_keys_router

    api_router.include_router(skill_keys_router)
    api_router.include_router(plugin_keys_router)
# The hosts a person allowed a sandbox script or a skill's command to reach
# (ADR-298, ADR-327 lot 3): the RECORD of the network act. Mounted with either
# act, not with the egress switch — a grant stays visible and revocable while
# the act is off (ADR-280).
if getattr(settings, "python_sandbox_tool_enabled", False) or getattr(
    settings, "skills_enabled", False
):
    from src.domains.agents.python_sandbox.egress.router import (
        router as egress_grants_router,
    )

    api_router.include_router(egress_grants_router)
if getattr(settings, "plugins_enabled", False) and getattr(settings, "skills_enabled", False):
    # ADR-225: the plugins pipeline materializes skills through the skills
    # domain (import_directory), so the feature requires skills to be on.
    from src.domains.plugins.router import router as plugins_router

    api_router.include_router(plugins_router)
# The skill library (ADR-327): skills found on a portal, installed from their
# repository through the skills domain's own import — skills must be on too.
if getattr(settings, "skill_library_enabled", False) and getattr(settings, "skills_enabled", False):
    from src.domains.skill_library.router import router as skill_library_router

    api_router.include_router(skill_library_router)
if getattr(settings, "rag_spaces_enabled", False):
    from src.domains.rag_spaces.router import router as rag_spaces_router

    api_router.include_router(rag_spaces_router)
if getattr(settings, "journals_enabled", False):
    from src.domains.journals.router import router as journals_router

    api_router.include_router(journals_router)
if settings.sms_enabled:
    from src.api.v1.sms_routes import router as sms_router

    api_router.include_router(sms_router)

if getattr(settings, "health_metrics_enabled", False):
    from src.domains.health_metrics.ingest_router import (
        ingest_router as health_ingest_router,
    )
    from src.domains.health_metrics.router import router as health_metrics_router

    api_router.include_router(health_metrics_router)
    api_router.include_router(health_ingest_router)
if getattr(settings, "psyche_enabled", False):
    from src.domains.psyche.router import router as psyche_router

    api_router.include_router(psyche_router)
if getattr(settings, "usage_limits_enabled", False):
    from src.domains.usage_limits.router import router as usage_limits_router
    from src.domains.usage_limits.websocket import router as usage_limits_ws_router

    api_router.include_router(usage_limits_router)
    api_router.include_router(usage_limits_ws_router)
if getattr(settings, "telephony_enabled", False):
    from src.domains.agents.telephony.live_tools_router import (
        router as telephony_tools_router,
    )
    from src.domains.telephony.router import record_router as telephony_record_router
    from src.domains.telephony.router import router as telephony_router

    api_router.include_router(telephony_router)
    # The stored key's removal: under the deployment flag like the rest, outside
    # the operator's switch (a switch removes the capability, never the record).
    api_router.include_router(telephony_record_router)
    # The vendor's call-back during an owner call (lot 7) — agents-side, because
    # it runs a registered tool; hides itself while TELEPHONY_LIVE_TOOLS_ENABLED is off.
    api_router.include_router(telephony_tools_router)
if getattr(settings, "meetings_enabled", False):
    from src.domains.meetings.router import router as meetings_router

    api_router.include_router(meetings_router)  # Meeting recording & minutes (ADR-258)
if getattr(settings, "live_enabled", False):
    from src.domains.live.router import router as live_router

    api_router.include_router(live_router)  # Live voice mode (ADR-299)
# Google push webhooks (lot H): mounted when either phase is on — the Pub/Sub
# endpoint (phase 2) must exist even if phase 1 channels stay disabled.
if getattr(settings, "push_channels_enabled", False) or getattr(
    settings, "gmail_push_enabled", False
):
    from src.domains.push_channels.router import router as push_channels_router

    api_router.include_router(push_channels_router)

# The wake relay is served by exactly one deployment — the one that publishes
# the iOS app. Every other deployment CALLS a relay (push_relay_url) without
# operating one, which is why this guard reads the operator flag alone.
if getattr(settings, "push_relay_enabled", False):
    from src.domains.push_relay.router import router as push_relay_router

    api_router.include_router(push_relay_router)
api_router.include_router(voice_router)
api_router.include_router(voice_admin_router)
# The instance's Fish Audio voice library, administrators only (ADR-345).
api_router.include_router(voice_library_router)
# LIA's voices for one person, in the voice mode settings (ADR-345 amendment).
api_router.include_router(lia_voices_router)
api_router.include_router(user_export_router)
api_router.include_router(system_settings_public_router)
# Anonymous: the landing page has no session. Deliberately NOT under the
# telemetry flag — switching analytics off would take the link down too.
api_router.include_router(public_demo_link_router)
api_router.include_router(public_demo_link_admin_router)

# Include admin routers
api_router.include_router(google_api_admin_router)
api_router.include_router(image_pricing_admin_router)
api_router.include_router(image_options_router)
api_router.include_router(llm_admin_router)
api_router.include_router(llm_pricing_sheet_router)
# The jobs' agenda the scheduler's leader publishes (ADR-046 amendment 2026-12-04).
api_router.include_router(admin_scheduler_router)
api_router.include_router(personalities_router)
api_router.include_router(system_settings_router)
api_router.include_router(capability_switches_router)
api_router.include_router(llm_config_router)
api_router.include_router(jev_debug_router)


# Health check endpoint
@api_router.get(
    "/health",
    tags=["Health"],
    summary="Health check",
    description="Check API health status",
)
async def health_check() -> dict:
    """Health check endpoint."""
    return {
        FIELD_STATUS: "healthy",
        "service": "lia-api",
        "version": constants.API_VERSION,  # API contract version (stable for /v1)
        # Build provenance (F030): identifies the exact running artifact.
        "app_version": settings.app_version,
        "commit": settings.git_commit_sha,
        "build_date": settings.build_date,
    }


# Root endpoint
@api_router.get(
    "/",
    tags=["Root"],
    summary="API root",
    description="API root endpoint with basic information",
)
async def root() -> dict:
    """API root endpoint."""
    return {
        "message": "Welcome to LIA API",
        "version": constants.API_VERSION,  # PHASE 2.1: Use constant instead of hardcoded value
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


# Client configuration endpoint
@api_router.get(
    "/config",
    tags=["Configuration"],
    summary="Get client configuration",
    description="Returns configuration settings that clients (web/mobile) need to know",
)
async def get_client_config() -> dict:
    """
    Get client-side configuration.

    Returns configuration values that frontend clients need for proper operation:
    - SSE (Server-Sent Events) retry configuration
    - Rate limiting information
    - i18n (internationalization) settings
    - Other client-relevant settings

    This endpoint is public and does not require authentication.
    """
    from src.domains.attachments.document_formats import composer_accepts
    from src.domains.connectors.keyless import keyless_ceiling_reason
    from src.domains.connectors.map_load_metering import (
        map_load_config,
        position_map_config,
    )
    from src.domains.connectors.models import ConnectorType

    maps_config = map_load_config()
    return {
        "route_maps": maps_config,
        "place_maps": position_map_config(),
        "sse": {
            "heartbeat_interval_seconds": settings.sse_heartbeat_interval,
        },
        "rate_limits": {
            "enabled": settings.rate_limit_enabled,
            "per_minute": settings.rate_limit_per_minute,
            "burst": settings.rate_limit_burst,
        },
        "conversations": {
            "creation_enabled": settings.secondary_conversations_enabled,
            "background_runs_enabled": settings.background_runs_enabled,
            "title_max_length": constants.CONVERSATION_TITLE_MAX_LENGTH,
            "title_pattern": constants.CONVERSATION_TITLE_PATTERN,
            "offset_max": constants.CONVERSATION_LIST_SQL_MAX,
            "page_default_limit": settings.conversation_list_default_limit,
            "page_max_limit": settings.conversation_list_max_limit,
        },
        # What the composer may offer for an upload (ADR-184, ADR-295 amendment).
        "attachments": composer_accepts(),
        "i18n": {
            "supported_languages": settings.supported_languages,
            "default_language": settings.default_language,
        },
        "features": {
            "language_quarter_enabled": settings.language_quarter_enabled,
            "theatre_enabled": settings.theatre_enabled,
            "world_enabled": settings.world_enabled,
            "world_arcade_enabled": configured_arcade_enabled(),
            "world_remarks_enabled": configured_remarks_enabled(),
            "world_remarks_lot_size": settings.world_remarks_lot_size,
            "interactive_route_maps_enabled": maps_config["enabled"],
            "tool_approval_enabled": True,  # NOTE: Tool approval is always enabled
            "attachments_enabled": getattr(settings, "attachments_enabled", False),
            "rag_spaces_enabled": getattr(settings, "rag_spaces_enabled", False),
            "rag_spaces_embedding_model": getattr(
                settings, "rag_spaces_embedding_model", "models/gemini-embedding-001"
            ),
            # Mail source (ADR-262): the space page offers the label section
            # only when the instance runs it.
            "rag_spaces_mail_sync_enabled": getattr(
                settings, "rag_spaces_mail_sync_enabled", False
            ),
            "journals_enabled": getattr(settings, "journals_enabled", False),
            # UXR Lot 6 (A10) — additive instance flags so the starter
            # checklist (and B5's open-loops nav) never offers a disabled
            # subsystem (gate-keeper rule, ADR-061).
            "channels_enabled": getattr(settings, "channels_enabled", False),
            # ntfy (ADR-391): gates the ntfy card of the notification settings.
            "ntfy_enabled": getattr(settings, "ntfy_enabled", False),
            # External access (spec 2026-11-29): gates the keys section of the settings.
            "external_access_enabled": getattr(settings, "external_access_enabled", False),
            # Audio Direct (spec 2026-12-15 § 5.1): gates the Live door keys' section, on the
            # one predicate that also mounts its routes.
            "external_access_audio_direct_enabled": audio_direct_deployed(),
            # The device door's contract (design 2026-12-17): from 2, a device declares the
            # wires it speaks and is opened on the account's Live choice; below, it names its
            # provider. Read by a device at boot, so firmware and server may differ in version.
            "external_access_audio_direct_contract": constants.EXTERNAL_ACCESS_AUDIO_DIRECT_CONTRACT,
            # ADR-406: the banner under the header, and its column in the grid.
            "notification_banner_enabled": settings.notification_banner_enabled,
            "heartbeat_enabled": getattr(settings, "heartbeat_enabled", False),
            # The deployment ceiling of the home address: saving one geocodes it
            # through Google Places (ADR-307), which the administrator's switch
            # can still withhold — the save route enforces that half.
            "home_address_enabled": keyless_ceiling_reason(ConnectorType.GOOGLE_PLACES) is None,
            "skills_enabled": getattr(settings, "skills_enabled", False),
            "open_loops_enabled": getattr(settings, "open_loops_enabled", False),
            # Habits program (ADR-214): gates the « Habitudes » settings section.
            "habits_enabled": getattr(settings, "habits_enabled", False),
            # Peers program: gates the « Connexions » settings section.
            "peers_enabled": getattr(settings, "peers_enabled", False),
            # Activity timeline (Lot 1-A1): gates its entry links (gate-keeper
            # rule, ADR-061 — never offer a disabled subsystem).
            "activity_timeline_enabled": getattr(settings, "activity_timeline_enabled", False),
            # The feed (ADR-422): the deployment ceiling of its page and header door; the
            # operator's switch is in `capabilities` (the effective state).
            "feed_enabled": getattr(settings, "feed_enabled", False),
            # Meeting recording (ADR-258): gates the composer action, the
            # meetings pages and the settings section.
            "meetings_enabled": getattr(settings, "meetings_enabled", False),
            # Importing a meeting from a file (2026-10-24): gates the « Import »
            # actions of the meetings page and of the composer's « + ».
            "meetings_import_enabled": bool(
                getattr(settings, "meetings_enabled", False)
                and getattr(settings, "meetings_import_enabled", False)
            ),
            "sms_enabled": settings.sms_enabled,
            # Workboard (ADR-276): the deployment ceiling of the board page, its
            # header destination and the ticket actions under a chat
            # notification (the effective state is in `capabilities`).
            "workboard_enabled": getattr(settings, "workboard_enabled", False),
            "writing_enabled": settings.writing_enabled,
            "writing_docx_enabled": settings.writing_docx_enabled,
            # Message bookmarks (ADR-282): gates the bubble action and the
            # « Bookmarks » tab of the generated files.
            "bookmarks_enabled": getattr(settings, "bookmarks_enabled", False),
            # Sending by e-mail (ADR-321): the deployment ceiling of every
            # « Send by e-mail » action (the effective state is in `capabilities`).
            "email_share_enabled": getattr(settings, "email_share_enabled", False),
            # LIA's own mailbox (spec 2026-12-23): the deployment ceiling of its card in
            # the connectors (the effective state is in `capabilities`).
            "lia_mailbox_enabled": getattr(settings, "lia_mailbox_enabled", False),
            # Accounts lived in by a model (spec 2026-12-22): the deployment ceiling of
            # their administration and of an account's own notebook, both records (the
            # effective state is in `capabilities`).
            "resident_enabled": getattr(settings, "resident_enabled", False),
            # Sandbox egress (ADR-298): gates the « Bac à sable » settings
            # section that lists what a script may reach and the grants.
            "python_sandbox_egress_enabled": getattr(
                settings, "python_sandbox_egress_enabled", False
            ),
            # The browser (ADR-059) and the person's takeover of its pages (ADR-403): gate
            # the settings list of the sign-ins kept per site, a RECORD shown with the browser.
            "browser_enabled": getattr(settings, "browser_enabled", False),
            # Live voice mode (ADR-299): gates the chat button and the settings section.
            "live_enabled": getattr(settings, "live_enabled", False),
            "avatar_enabled": settings.avatar_enabled,
            # Personal radio (ADR-324): the deployment ceiling of the player, the
            # radio page and its settings (the effective state is in `capabilities`).
            "radio_enabled": getattr(settings, "radio_enabled", False),
            # Skill library (ADR-327): the deployment ceiling of « Find skills »
            # in the skills section (the effective state is in `capabilities`).
            "skill_library_enabled": getattr(settings, "skill_library_enabled", False),
            # The « Tools » section (ADR-369): the deployment ceiling of the header
            # destination and its pages (the effective state is in `capabilities`).
            "workbench_enabled": getattr(settings, "workbench_enabled", False),
            # What LIA does from the Tools (ADR-372): its deployment ceiling (the
            # effective state is in `capabilities`).
            "tool_assists_enabled": getattr(settings, "tool_assists_enabled", False),
            # A routine started by a signed call (ADR-386): the deployment ceiling of
            # the form's third clock (the effective state is in `capabilities`).
            "routine_webhooks_enabled": getattr(settings, "routine_webhooks_enabled", False),
            # Composio (ADR-413): the deployment ceiling of its connector and its
            # catalogue (the effective state is in `capabilities`).
            "composio_enabled": getattr(settings, "composio_enabled", False),
            # Weather alerts (2026-11-20): the deployment ceiling of their settings
            # section (the effective state is in `capabilities`).
            "weather_alerts_enabled": getattr(settings, "weather_alerts_enabled", False),
            # The inbox analysis (2026-11-24): the deployment ceiling of the panel above
            # the Tools' mailbox (the effective state is in `capabilities`).
            "mail_analysis_enabled": getattr(settings, "mail_analysis_enabled", False),
            # The Media section (2026-11-26): the deployment ceiling of the header
            # destination and its settings (the effective state is in `capabilities`).
            "media_enabled": getattr(settings, "media_enabled", False),
            # The deployment ceiling of the Media section's AI: the page hides every AI
            # control without it (the effective state is in `capabilities`).
            "media_ai_enabled": getattr(settings, "media_ai_enabled", False),
            "news_enabled": getattr(settings, "news_enabled", False),
            "news_ai_enabled": getattr(settings, "news_ai_enabled", False),
            # Telephony: what MOUNTS its routes. A stored key stays removable
            # under the operator's switch (ADR-280); the connectors screen tells
            # « switched off » from « not mounted » by this flag.
            "telephony_enabled": getattr(settings, "telephony_enabled", False),
            # Personal MCP servers: their router is mounted by this flag, not by
            # the MCP capability's ceiling (`mcp_enabled`, the instance's own
            # servers) — the capability map alone cannot say the router is absent.
            "mcp_user_enabled": getattr(settings, "mcp_user_enabled", False),
        },
        # Every capability of the registry with its EFFECTIVE state (ceiling
        # AND operator switch): what a visitor will find on this instance.
        # Read cross-origin by the demonstrator invitation of another LIA, so
        # the lists it shows never drift from this instance's own .env.
        "capabilities": await public_capability_states(),
        "api_version": constants.API_VERSION,  # PHASE 2.1: Use constant instead of hardcoded value
    }
