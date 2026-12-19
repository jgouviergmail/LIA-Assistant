"""What the demonstrator edge lets through, route by real route.

The allowlist next door pins PREFIXES. Prefixes are how a surface grows
without anyone deciding: mount one endpoint under an already-allowed prefix
and it is public on the demonstrator the same day, reviewed by nobody. The
companion guard checks a handful of sensitive paths somebody thought to write
down — which is exactly the routes we already knew about.

So this file works the other way round: it enumerates the routes the
application ACTUALLY mounts, computes which ones the edge would forward, and
compares that to a frozen decision. Adding a route under an allowed prefix
fails here until someone writes it down. Removing one from the visitor's
journey fails too — a demonstrator quietly missing an endpoint is a bug the
visitor discovers for us.

Read the list below as the answer to "what can an anonymous stranger reach".
"""

from __future__ import annotations

import importlib
import re
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from tests._demo_template import capability_flags
from tests._repo_paths import repo_root_or_skip
from tests._routes import served_routes

pytestmark = pytest.mark.unit

CADDYFILE = repo_root_or_skip() / "infrastructure" / "demo-instance" / "Caddyfile"

#: Every route the edge forwards, as "METHOD /path". Frozen on purpose: this
#: is the demonstrator's public surface, and it changes only by decision.
#:
#: It is long because the demonstrator shows the REAL product — a visitor
#: reaches every feature their own account owns. What is NOT here is what
#: matters: no /connectors (linking a real mailbox), no /admin, no
#: /usage-limits/admin, no /metrics, no federated sign-in — and nothing of a
#: family the demonstrator template switches OFF (attachments, spaces,
#: skills, MCP, heartbeat, channels, meetings, telephony…): their routers
#: are not mounted there, so their prefixes in the Caddyfile open nothing.
#: Until 2026-09-12 this list carried 57 such routes, read from the TEST
#: process's routers rather than the demonstrator's.
EXPECTED_EXPOSED_ROUTES: frozenset[str] = frozenset(
    {
        # Owned records/settings remain readable with NEWS_ENABLED off. Authentication
        # and ownership guard each route; collection/model commands are mounted separately.
        "DELETE /api/v1/news/saved/{saved_id}",
        "DELETE /api/v1/news/sources/{source_id}",
        "DELETE /api/v1/news/topics/{topic_id}",
        "GET /api/v1/news/articles/{article_id}",
        "GET /api/v1/news/articles/{article_id}/image",
        "GET /api/v1/news/articles/{article_id}/source",
        "GET /api/v1/news/assists/feed",
        "GET /api/v1/news/assists/{job_id}",
        "GET /api/v1/news/jobs/{job_id}",
        "GET /api/v1/news/limits",
        "GET /api/v1/news/preferences",
        "GET /api/v1/news/saved/{saved_id}",
        "GET /api/v1/news/saved/{saved_id}/image",
        "GET /api/v1/news/saved/{saved_id}/source",
        "GET /api/v1/news/sources",
        "GET /api/v1/news/topics",
        # The visitor's own account, like the records above: the day's calls, tokens and
        # amount by function, figures the product already shows under every answer.
        "GET /api/v1/news/usage/today",
        "PATCH /api/v1/news/articles/{article_id}/state",
        "PATCH /api/v1/news/preferences",
        "PATCH /api/v1/news/sources/{source_id}",
        "POST /api/v1/news/assists/history",
        "POST /api/v1/news/query",
        # « Mark all read » (2026-12-05): the person's own reading states, as one article's.
        "POST /api/v1/news/read-all",
        "POST /api/v1/news/topics",
        "PUT /api/v1/news/topics/{topic_id}",
        # Authenticated, owned peer receipts. All transferable native families
        # are disabled in the demonstrator; preview/send recheck those guards.
        "GET /api/v1/peers/capability-transfers/{transfer_id}",
        "POST /api/v1/peers/capability-transfers/preview",
        "POST /api/v1/peers/capability-transfers/{transfer_id}/send",
        # Original owned-command continuations; each disabled family still refuses.
        "GET /api/v1/application-commands/{command_id}",
        "GET /api/v1/application-commands/{command_id}/asset-download",
        "GET /api/v1/application-commands/{command_id}/bookmark-download",
        "GET /api/v1/application-commands/{command_id}/document-archive",
        "GET /api/v1/application-commands/{command_id}/document-download",
        "GET /api/v1/application-commands/{command_id}/download",
        "GET /api/v1/application-commands/{command_id}/management-export",
        "GET /api/v1/application-commands/{command_id}/meeting-pdf",
        "GET /api/v1/application-commands/{command_id}/skill-download",
        "POST /api/v1/application-commands/{command_id}/device/ack",
        "POST /api/v1/application-commands/{command_id}/device/claim",
        "POST /api/v1/application-commands/{command_id}/document-upload",
        "POST /api/v1/application-commands/{command_id}/health-token",
        "POST /api/v1/application-commands/{command_id}/personal-mcp",
        "POST /api/v1/application-commands/{command_id}/personal-mcp-oauth/{stage}",
        "POST /api/v1/application-commands/{command_id}/plugin-upload",
        "POST /api/v1/application-commands/{command_id}/resume",
        "POST /api/v1/application-commands/{command_id}/skill-upload",
        "POST /api/v1/account/export",
        "GET /api/v1/account/export/latest",
        "GET /api/v1/account/export/{job_id}/download",
        "POST /api/v1/agents/chat/stream",
        # Reading and deleting one's OWN files survives the uploads ceiling
        # (ADR-279, amended 2026-09-12): every generated document is served by
        # the GET, so with the router unmounted the demonstrator wrote reports
        # nobody could open. The upload stays refused by the route's own
        # capability guard (ATTACHMENTS_ENABLED=false here): forwarded by the
        # edge, refused by the application, which is the honest shape.
        "GET /api/v1/attachments/{attachment_id}",
        # A bounded preview reads that same owned generated document, with
        # ready/expiry checks and no upload, generation or provider operation.
        "GET /api/v1/attachments/{attachment_id}/preview",
        "DELETE /api/v1/attachments/{attachment_id}",
        "POST /api/v1/attachments/upload",
        # The second door that puts a file in (ADR-295): forwarded like the
        # upload, refused by BOTH its guards here (attachments and spaces off).
        "POST /api/v1/attachments/from-knowledge-document",
        # The doors that copy a kept answer or a generated file in (2026-10-24):
        # forwarded like the upload, refused by its attachments guard here.
        "POST /api/v1/attachments/from-bookmark",
        "POST /api/v1/attachments/from-generated",
        "GET /api/v1/agents/health",
        "GET /api/v1/agents/hitl/pending",
        "GET /api/v1/agents/runs/active",
        "POST /api/v1/agents/runs/active/cancel",
        "GET /api/v1/agents/runs/{stream_id}/stream",
        # Words written while LIA works wait for their turn (ADR-384): the
        # visitor's own chat, on its own account, under the chat's guards.
        "GET /api/v1/agents/chat/waiting",
        "POST /api/v1/agents/chat/waiting",
        "PUT /api/v1/agents/chat/waiting",
        "DELETE /api/v1/agents/chat/waiting",
        # ADR-385: the same message joins the visitor's own answer in progress.
        "POST /api/v1/agents/chat/waiting/join",
        "POST /api/v1/agents/chat/waiting/send",
        "GET /api/v1/auth/features",
        "POST /api/v1/auth/login",
        "POST /api/v1/auth/logout",
        "POST /api/v1/auth/logout-all",
        "GET /api/v1/auth/me",
        "PATCH /api/v1/auth/me/debug-panel-preference",
        "PATCH /api/v1/auth/me/display-mode-preference",
        "GET /api/v1/auth/me/execution-mode-preference",
        "PATCH /api/v1/auth/me/execution-mode-preference",
        "PATCH /api/v1/auth/me/health-metrics-agents-preference",
        "GET /api/v1/auth/me/last-location",
        "PUT /api/v1/auth/me/last-location",
        "PATCH /api/v1/auth/me/location-preference",
        "PATCH /api/v1/auth/me/login-notifications-preference",
        "PATCH /api/v1/auth/me/memory-preference",
        "PATCH /api/v1/auth/me/onboarding-checklist",
        "PATCH /api/v1/auth/me/onboarding-preference",
        "PATCH /api/v1/auth/me/tokens-display-preference",
        "GET /api/v1/auth/me/voice-mode-preference",
        "PATCH /api/v1/auth/me/voice-mode-preference",
        "PATCH /api/v1/auth/me/voice-preference",
        "POST /api/v1/auth/password/disable",
        "GET /api/v1/auth/profile-image-proxy",
        "POST /api/v1/auth/refresh",
        "POST /api/v1/auth/register",
        "POST /api/v1/auth/request-password-reset",
        "POST /api/v1/auth/reset-password",
        "GET /api/v1/auth/sessions",
        "POST /api/v1/auth/sessions/revoke-others",
        "DELETE /api/v1/auth/sessions/{display_id}",
        "POST /api/v1/auth/step-up/password",
        "GET /api/v1/auth/step-up/status",
        "POST /api/v1/auth/step-up/totp",
        "POST /api/v1/auth/step-up/webauthn/options",
        "POST /api/v1/auth/step-up/webauthn/verify",
        "POST /api/v1/auth/verify-email",
        "GET /api/v1/briefing/cards",
        # Spec 2026-10-21 §5.8 (D2): the progressive dashboard the web now draws —
        # the same reads as /cards and /synthesis split into one act (session
        # required, the act signed for the account, the text under the same
        # usage limits and generated once per input).
        "GET /api/v1/briefing/cards/initial",
        "GET /api/v1/briefing/sections/{name}",
        "POST /api/v1/briefing/sections/{name}/refresh",
        "POST /api/v1/briefing/text",
        # ADR-294: passive, account-scoped cached weather and civil timezone.
        # Requires the normal session (anonymous HTTP requests receive 401),
        # reveals no location, and can never trigger a provider or LLM call.
        "GET /api/v1/briefing/companion-context",
        # Same owned cached forecast as /cards; no cache fill, provider or LLM
        # call. The world widget reads it without triggering a briefing.
        "GET /api/v1/briefing/cached-weather",
        "GET /api/v1/briefing/preferences",
        "PUT /api/v1/briefing/preferences",
        # Lot 4-A2 (ADR-237): the listen button reads the DISPLAYED synthesis
        # aloud — auth-gated, cost-bounded (BRIEFING_AUDIO_MAX_*), usage-limits
        # apply. The demo visitor gets the real product, bounded like everyone.
        "POST /api/v1/briefing/synthesis/audio",
        "POST /api/v1/briefing/refresh",
        "POST /api/v1/briefing/refresh-cards",
        "GET /api/v1/briefing/synthesis",
        # The weather page (2026-11-20): the dashboard card's own read of the
        # visitor's place, in full (session required, accounted and filed like
        # the cards; a refusal is said by its status).
        "GET /api/v1/briefing/weather",
        # The Alerts hub reads just the official warnings for the signed-in
        # visitor's own weather location, through the same accounted read.
        "GET /api/v1/briefing/weather/official-alerts",
        # The provider's days alone (2026-11-26), drawn by the Tools' agenda: the
        # same session-bound, accounted read of the visitor's own place, with no
        # call beyond the shared days cache (the Tools are off here; harmless).
        "GET /api/v1/briefing/weather/days",
        "GET /api/v1/capabilities",
        "GET /api/v1/chat/shortcuts",
        "PUT /api/v1/chat/shortcuts",
        "GET /api/v1/chat/suggestions",
        "GET /api/v1/chat/users/me/statistics",
        "GET /api/v1/config",
        # Read-only availability is needed by the dashboard even when the
        # personal avatar capability is switched off on the public demo.
        "GET /api/v1/avatars/config",
        # Secondary discussions: authenticated metadata and idempotent creation
        # for the visitor's OWN account, with no provider call. Creation still
        # obeys SECONDARY_CONVERSATIONS_ENABLED; reads survive its withdrawal.
        "GET /api/v1/conversations",
        "POST /api/v1/conversations",
        "GET /api/v1/conversations/{conversation_id}",
        # Rename requires the account's session and the reviewed annex title and revision.
        "PATCH /api/v1/conversations/{conversation_id}",
        # Owned lifecycle receipts remain readable when creation is disabled.
        # Every route requires a session; deletion refuses Main, and private
        # target/receipt ownership is enforced before any state transition.
        "DELETE /api/v1/conversations/{conversation_id}",
        "POST /api/v1/conversations/{conversation_id}/reset",
        "GET /api/v1/conversations/operations/{operation_id}",
        "POST /api/v1/conversations/operations/{operation_id}/retry",
        "GET /api/v1/conversations/me",
        # The visitor's OWN discussion as a Markdown file (2026-11-12): the
        # words `/me/messages` already serves, read-only, behind the session
        # and a per-account rate limit, with no provider call and no model.
        "GET /api/v1/conversations/me/export",
        "GET /api/v1/conversations/me/messages",
        # The visitor's OWN discussions searched (2026-11-13): what `/me/messages`
        # already serves, read-only, one statement, no provider call and no model.
        "GET /api/v1/conversations/me/search",
        "POST /api/v1/conversations/me/messages/{message_id}/feedback",
        "POST /api/v1/conversations/me/reset",
        "GET /api/v1/conversations/me/stats",
        "GET /api/v1/conversations/me/totals",
        "POST /api/v1/habits/presence",
        "POST /api/v1/habits/recompute",
        "PATCH /api/v1/habits/settings",
        "DELETE /api/v1/habits/{habit_id}",
        "GET /api/v1/habits/{habit_id}/explanation",
        "POST /api/v1/habits/{habit_id}/status",
        # The habit proposals (ADR-375, 2026-11-08): the visitor's OWN, read and
        # decided. Accepting acts on their account alone — a routine created or
        # moved, as POST /scheduled-actions already allows, or a screen opened;
        # the heartbeat kinds never open there, the family being switched off.
        "GET /api/v1/habits/proposals",
        "POST /api/v1/habits/proposals/{proposal_id}/{verdict}",
        "GET /api/v1/health-metrics/aggregate",
        "DELETE /api/v1/health-metrics/all",
        "GET /api/v1/health-metrics/tokens",
        "POST /api/v1/health-metrics/tokens",
        "DELETE /api/v1/health-metrics/tokens/{token_id}",
        "GET /api/v1/interests",
        "POST /api/v1/interests",
        "DELETE /api/v1/interests/all",
        "GET /api/v1/interests/categories",
        "GET /api/v1/interests/export",
        "GET /api/v1/interests/notifications/history",
        "GET /api/v1/interests/settings",
        "PATCH /api/v1/interests/settings",
        "DELETE /api/v1/interests/{interest_id}",
        "PATCH /api/v1/interests/{interest_id}",
        "GET /api/v1/interests/{interest_id}/explanation",
        "POST /api/v1/interests/{interest_id}/feedback",
        "GET /api/v1/interests/{interest_id}/provenance",
        "POST /api/v1/interests/{interest_id}/reactivate",
        "DELETE /api/v1/journals",
        "GET /api/v1/journals",
        "POST /api/v1/journals",
        "POST /api/v1/journals/consolidate",
        "GET /api/v1/journals/export",
        "GET /api/v1/journals/portrait",
        "POST /api/v1/journals/portrait/feedback",
        "GET /api/v1/journals/settings",
        "PATCH /api/v1/journals/settings",
        "GET /api/v1/journals/themes",
        "DELETE /api/v1/journals/{entry_id}",
        "PATCH /api/v1/journals/{entry_id}",
        "GET /api/v1/journals/{entry_id}/provenance",
        "GET /api/v1/mcp/servers",
        "POST /api/v1/mcp/servers",
        # The known catalogue (2026-11-12): public facts, the same for every account,
        # read by the visitor's own create form — reviewed, same exposure as the list.
        "GET /api/v1/mcp/servers/known",
        "GET /api/v1/mcp/servers/oauth/callback",
        # Spec 2026-10-30 D5: read-only previews of the visitor's OWN servers
        # (ownership-checked, nothing written) — reviewed, same exposure as the list.
        "POST /api/v1/mcp/servers/strategy/preview",
        "DELETE /api/v1/mcp/servers/{server_id}",
        "PATCH /api/v1/mcp/servers/{server_id}",
        "POST /api/v1/mcp/servers/{server_id}/app/call-tool",
        "POST /api/v1/mcp/servers/{server_id}/app/read-resource",
        "GET /api/v1/mcp/servers/{server_id}/behavior",
        "POST /api/v1/mcp/servers/{server_id}/behavior/preview",
        "POST /api/v1/mcp/servers/{server_id}/generate-description",
        # ADR-413 lot I2: the product icon of the visitor's OWN server (ownership-checked),
        # read through the public fetcher (validated, pinned, ADR-326) — reviewed, the
        # same outbound exposure as its connection test below.
        "POST /api/v1/mcp/servers/{server_id}/icon",
        "POST /api/v1/mcp/servers/{server_id}/oauth/authorize",
        "POST /api/v1/mcp/servers/{server_id}/oauth/disconnect",
        "POST /api/v1/mcp/servers/{server_id}/test",
        "PATCH /api/v1/mcp/servers/{server_id}/toggle",
        # Spec 2026-10-30 D6: a tool's choice on the visitor's OWN server (ownership-
        # checked) — reviewed, same exposure as the server's own PATCH above.
        "PUT /api/v1/mcp/servers/{server_id}/tool-confirmations",
        # ADR-413 lot A: a tool switched off on the visitor's OWN server (ownership-
        # checked) — reviewed, same exposure as the tool confirmations above.
        "PUT /api/v1/mcp/servers/{server_id}/tool-states",
        # 2026-12-18: every tool of the visitor's OWN server at once, in one request
        # (ownership-checked, names bounded by the server's tool cap) — reviewed, the
        # same exposure as the two single-tool routes above.
        "PUT /api/v1/mcp/servers/{server_id}/tool-confirmations/batch",
        "PUT /api/v1/mcp/servers/{server_id}/tool-states/batch",
        "DELETE /api/v1/memories",
        "GET /api/v1/memories",
        "POST /api/v1/memories",
        "GET /api/v1/memories/categories",
        "GET /api/v1/memories/export",
        # Bringing an export back (2026-11-12): the visitor's own account, the creation's
        # own spend ceilings, and a lower ceiling in the demonstrator's template
        # (MEMORY_IMPORT_MAX_MEMORIES) — reviewed, same exposure as the creation above.
        "POST /api/v1/memories/import",
        # ADR-415 (2026-12-10): the visitor's OWN lifetimes — their count of days
        # (held between its bounds), how their directives are read, the facts of their
        # account that faded, and the restore of one. Every statement is scoped to the
        # authenticated account; no model is called — reviewed, same exposure as the
        # list and the pin beside them.
        "GET /api/v1/memories/forgotten",
        "GET /api/v1/memories/settings",
        "PATCH /api/v1/memories/settings",
        "DELETE /api/v1/memories/{memory_id}",
        "GET /api/v1/memories/{memory_id}",
        "PATCH /api/v1/memories/{memory_id}",
        "PATCH /api/v1/memories/{memory_id}/pin",
        "GET /api/v1/memories/{memory_id}/provenance",
        "POST /api/v1/memories/{memory_id}/restore",
        # One search over every memory (2026-12-12): the visitor's OWN directives, facts,
        # exchanges and journal, read by the words they typed. Every statement is scoped
        # to the authenticated account, its pages bounded, no model and no vector called
        # — reviewed, same exposure as the list and the exchange history's search.
        "GET /api/v1/memories/search",
        "GET /api/v1/memories/search/exchanges",
        "GET /api/v1/memories/search/journal",
        "GET /api/v1/memories/search/{part}",
        # ADR-416 (2026-12-10): the visitor's OWN exchange history — whether what is
        # said in their discussions is kept, their count of days (held between its
        # bounds), the exact size of what is kept, and its erasure. Every statement is
        # scoped to the authenticated account; no model is called — reviewed, same
        # exposure as the memory lifetimes beside them on the same screen.
        "DELETE /api/v1/exchange-history",
        "GET /api/v1/exchange-history/settings",
        "PATCH /api/v1/exchange-history/settings",
        # ADR-416 amendment (2026-12-10): the list the memory screen shows of that
        # history, and one of its exchanges read whole. Both read the authenticated
        # account's own rows alone (another account's exchange answers as an unknown
        # one), a page is bounded in rows and in characters, no model is called —
        # reviewed.
        "GET /api/v1/exchange-history",
        "GET /api/v1/exchange-history/{exchange_id}",
        "POST /api/v1/notifications/admin/broadcast",
        # ADR-312: the history under the send form, superuser-only like its sibling.
        "GET /api/v1/notifications/admin/broadcasts",
        "GET /api/v1/notifications/broadcasts/unread",
        "POST /api/v1/notifications/broadcasts/{broadcast_id}/read",
        "GET /api/v1/notifications/hub-counts",
        # Decided 2026-12-07 (ADR-406): the visitor's own unread banner and per-event
        # grid. Each demands a session and touches only the visitor's rows (pointers to
        # their own messages, their own switches): no spend, no outside call.
        "GET /api/v1/notifications/notices",
        "POST /api/v1/notifications/notices/dismiss",
        "DELETE /api/v1/notifications/notices/{notice_id}",
        "GET /api/v1/notifications/preferences",
        "PATCH /api/v1/notifications/preferences",
        # Decided 2026-08-24 (ADR-246): a demonstrator visitor running a
        # native shell needs it, it demands a session, and it answers only
        # values every published Android build already ships in its APK.
        "GET /api/v1/notifications/push-config",
        "POST /api/v1/notifications/register-token",
        "GET /api/v1/notifications/stream",
        "POST /api/v1/notifications/test",
        "GET /api/v1/notifications/tokens",
        "DELETE /api/v1/notifications/tokens/{token_id}",
        "POST /api/v1/notifications/unregister-token",
        "GET /api/v1/open-loops",
        "PATCH /api/v1/open-loops/{loop_id}",
        "POST /api/v1/open-loops/{loop_id}/close",
        "GET /api/v1/personalities",
        "GET /api/v1/personalities/admin",
        "POST /api/v1/personalities/admin",
        "DELETE /api/v1/personalities/admin/{personality_id}",
        "GET /api/v1/personalities/admin/{personality_id}",
        "PATCH /api/v1/personalities/admin/{personality_id}",
        "POST /api/v1/personalities/admin/{personality_id}/auto-translate",
        "POST /api/v1/personalities/admin/{personality_id}/translations",
        "GET /api/v1/personalities/current",
        "PATCH /api/v1/personalities/current",
        # The visitor's permissions (ADR-418): user-scoped like the register
        # below. The demonstrator switches them off (ACT_AUTHORIZATIONS_ENABLED
        # =false), so the page says so, a typed grant is refused, and every card
        # still asks — the screen is shown as the product draws it.
        "DELETE /api/v1/act-authorizations/{grant_id}",
        "GET /api/v1/act-authorizations",
        "POST /api/v1/act-authorizations",
        # The visitor's vault (ADR-419): user-scoped like the permissions above. The
        # demonstrator switches it off (VAULT_ENABLED=false): the page says so, a typed
        # login is refused, and no visitor's password is ever kept there.
        "GET /api/v1/vault/logins",
        "POST /api/v1/vault/logins",
        "DELETE /api/v1/vault/logins/{login_id}",
        "PATCH /api/v1/vault/logins/{login_id}",
        # The action register (ADR-263): a visitor's own record of what the
        # assistant did for them, on their own demo account. Same class as
        # memories and journals — read-only, user-scoped, and the settings page
        # that reads it is part of the real product the demonstrator shows.
        "GET /api/v1/effects/export",
        # The five records about the visitor, in one file. Same scope as the
        # per-register export beside it — the route declares no account
        # parameter — and the same contract as the administrator's: no
        # content, every identifier a handle. Nothing here that the exports
        # above do not already expose.
        "GET /api/v1/effects/export/article12",
        "GET /api/v1/effects/journal",
        "GET /api/v1/effects/run/{run_id}",
        "GET /api/v1/effects/treatments/journal",
        "GET /api/v1/effects/treatments/run/{run_id}",
        # And the proof over them (ADR-263, lot 5). Read-only and user-scoped
        # like the journals themselves: a visitor can only ever verify their
        # own chain, and a verdict says whether rows were altered — never what
        # any of them says. On the demonstrator the sealing is off, so the
        # honest answer is « this instance does not seal », which is exactly
        # what the surface is built to say.
        # The reader's own records as figures. Every label is a BOUNDED value
        # — a model, a graph node, a domain, a status — and none names a person
        # or quotes anything, so there is nothing here to withhold.
        "GET /api/v1/effects/statistics",
        "GET /api/v1/effects/chain/status",
        "GET /api/v1/effects/chain/verify",
        "GET /api/v1/product/public-demo-link",
        "GET /api/v1/psyche/expression",
        "GET /api/v1/psyche/history",
        "POST /api/v1/psyche/reset",
        "GET /api/v1/psyche/settings",
        "PATCH /api/v1/psyche/settings",
        "GET /api/v1/psyche/state",
        "GET /api/v1/psyche/summary",
        "DELETE /api/v1/relations/favorites/{name}",
        "PUT /api/v1/relations/favorites/{name}",
        "POST /api/v1/relations/merges",
        "DELETE /api/v1/relations/merges/{name}",
        "GET /api/v1/relations/overview-scope",
        # The contact's face, its photo and job line (2026-12-05, 2026-12-11): read through
        # the account's own contacts connector, which the demonstrator never links, so a
        # visitor's answer is an empty face.
        "GET /api/v1/relations/face",
        "PUT /api/v1/relations/overview-scope",
        "GET /api/v1/relations/{name}",
        "GET /api/v1/relations/{name}/context",
        # The relationship timeline (2026-10-24): the visitor's OWN records,
        # read-only, the card's sources merged by date — no provider, no model.
        "GET /api/v1/relations/{name}/timeline",
        # Query aliases use the same owned handlers, session and quotas as the
        # existing person routes; SMS remains disabled by the demo template.
        "GET /api/v1/relations/lookup/person",
        "GET /api/v1/relations/lookup/person/context",
        "GET /api/v1/relations/lookup/person/timeline",
        "GET /api/v1/relations/lookup/person/debrief",
        "POST /api/v1/relations/lookup/person/debrief",
        # The contact link resolves a name from the session owner's existing relations.
        "GET /api/v1/relations/lookup/name",
        # The relationship debrief: a visitor reaches their OWN, over their own
        # data, like every other feature of their own account. The build verb is
        # capped per account per day on its own budget, and the read never
        # builds — so neither can be turned into a way to spend the
        # demonstrator's LLM allowance from outside.
        "GET /api/v1/relations/{name}/debrief",
        "POST /api/v1/relations/{name}/debrief",
        # ...and the switch that turns it off, or the visitor could not decline
        # a capability the same page offers them.
        "PATCH /api/v1/relations/settings",
        # The reminders domain gained a management screen on 2026-09-06, so a
        # visitor creates and edits their OWN reminders exactly as they create
        # and edit their own routines below. Nothing here reaches another
        # account: every handler resolves the row through the session owner and
        # answers "not found" for someone else's id.
        "GET /api/v1/reminders",
        "GET /api/v1/reminders/detail",
        "POST /api/v1/reminders",
        "PATCH /api/v1/reminders/{reminder_id}",
        "DELETE /api/v1/reminders/{reminder_id}",
        # A fired reminder's own buttons (ADR-268 amendment 2026-11-16): the
        # visitor postpones or stops THEIR occurrence; a foreign id answers 404.
        "GET /api/v1/reminders/firings/{firing_id}",
        "POST /api/v1/reminders/firings/{firing_id}/snooze",
        "POST /api/v1/reminders/firings/{firing_id}/stop",
        "GET /api/v1/scheduled-actions",
        "GET /api/v1/scheduled-actions/week",
        "POST /api/v1/scheduled-actions",
        "DELETE /api/v1/scheduled-actions/{action_id}",
        "PATCH /api/v1/scheduled-actions/{action_id}",
        "POST /api/v1/scheduled-actions/{action_id}/execute",
        "PATCH /api/v1/scheduled-actions/{action_id}/toggle",
        # ADR-386: a new secret for a routine started by calls. Reachable like
        # its siblings, and refused by its capability guard: the demonstrator
        # switches routine webhooks off (its public address is not mounted).
        "POST /api/v1/scheduled-actions/{action_id}/webhook-secret",
        "GET /api/v1/system-settings/debug-panel-status",
        "GET /api/v1/usage-limits/me",
        "GET /api/v1/usage/export/consumption-summary",
        "GET /api/v1/usage/export/google-api-usage",
        "GET /api/v1/usage/export/stt-usage",
        "GET /api/v1/usage/export/token-usage",
        "GET /api/v1/usage/export/tts-usage",
        "GET /api/v1/users/admin/autocomplete",
        "GET /api/v1/users/admin/search",
        "PATCH /api/v1/users/admin/{user_id}/activation",
        "DELETE /api/v1/users/admin/{user_id}/delete-account",
        "DELETE /api/v1/users/admin/{user_id}/gdpr",
        "DELETE /api/v1/users/me/home-location",
        "GET /api/v1/users/me/home-location",
        "PUT /api/v1/users/me/home-location",
        "GET /api/v1/users/me/settings-shortcuts",
        "PUT /api/v1/users/me/settings-shortcuts",
        "GET /api/v1/users/search/by-email",
        "GET /api/v1/users/timezones",
        "DELETE /api/v1/users/{user_id}",
        "GET /api/v1/users/{user_id}",
        "PATCH /api/v1/users/{user_id}",
        "POST /api/v1/voice/ticket",
        # LIA's voices for the visitor (ADR-345 amendment 2026-10-14): their own
        # choice among the voices of the engine that speaks, on their own row; a
        # write is checked against the catalogue the instance already offers.
        "GET /api/v1/voice/lia-voices",
        "PUT /api/v1/voice/lia-voices",
        # The sample of a voice the visitor is choosing (2026-10-17): without it
        # every selection above would end on a playback error. A fixed sentence
        # the server owns, rate-limited per account, under the visitor's own
        # usage ceiling and billed like any reading.
        "POST /api/v1/voice/lia-voices/sample",
        # Three families were listed as `/x/*`, which never matched the bare
        # `/x`: the Relations overview, the learned-habits panel (and its
        # « forget everything »), the health samples list (and its per-kind
        # delete) answered 404 while every sub-route worked (2026-09-12). All
        # four read or delete the visitor's OWN rows.
        "GET /api/v1/relations",
        "GET /api/v1/habits",
        "DELETE /api/v1/habits",
        "GET /api/v1/health-metrics",
        "DELETE /api/v1/health-metrics",
        # Same shape: the generation route was listed EXACT, so the options
        # the picker reads (qualities and sizes of the configured model) were
        # not. Read-only, no account parameter.
        "GET /api/v1/image-generation/options",
        # The visitor's own timeline of what LIA did proactively for them —
        # the same class as the effects register exposed above: read-only,
        # paged with exact totals, nothing but the visitor's account.
        "GET /api/v1/activity/timeline",
        # The feed (ADR-422): the same class of window — the visitor's own records and
        # the instance's guides in one list, read without a model; its writes are the
        # visitor's own choices (removed cards, interval, depth, last visit).
        "GET /api/v1/feed",
        "POST /api/v1/feed/refresh",
        "GET /api/v1/feed/dismissed",
        "POST /api/v1/feed/entries/dismiss",
        "POST /api/v1/feed/entries/restore",
        "POST /api/v1/feed/seen",
        "GET /api/v1/feed/preferences",
        "PUT /api/v1/feed/preferences",
        # The gallery of what LIA produced (ADR-279): the same class as the
        # attachments beside it — a visitor's own images, documents and
        # screenshots, listed, deleted, never anyone else's. Hidden by
        # omission since v1.44.1: the settings tab came up empty.
        "GET /api/v1/generated-assets",
        "POST /api/v1/generated-assets/delete",
        "DELETE /api/v1/generated-assets/{asset_id}",
        # Keeping one's own files past their deadline (ADR-319): the gallery
        # offers the pin whenever the ceiling is above zero, so a hidden route
        # would be a button that fails. Bounded by the demonstrator's own, much
        # lower ceilings (`.env.demo-instance*`), and the nightly account purge
        # removes a visitor's directory whole, kept files included.
        "POST /api/v1/generated-assets/keep",
        # The answers a visitor keeps (ADR-282): a COPY of their own bubble
        # into their own rows, bounded by BOOKMARKS_MAX_PER_USER, no model
        # spend, no external effect. The bubble shows the toggle whenever the
        # capability is on, so a hidden route would be a button that fails.
        "POST /api/v1/bookmarks",
        "GET /api/v1/bookmarks",
        "GET /api/v1/bookmarks/state",
        "DELETE /api/v1/bookmarks/by-message/{message_id}",
        "DELETE /api/v1/bookmarks/{bookmark_id}",
        # How the visitor writes (ADR-383): their own row, read, switched and forgotten by the
        # session owner. No mailbox can be connected here, so nothing is ever learned;
        # the settings section shows that honestly instead of a route that fails.
        "GET /api/v1/writing-style",
        "PATCH /api/v1/writing-style",
        "DELETE /api/v1/writing-style",
        # Learning it at the visitor's click (ADR-383 amendment 2026-11-16): the sent mail is
        # read BEFORE any model, so with no mailbox to read the answer is `no_mailbox`, no
        # model is asked and nothing is spent; rate-limited per account like every assist.
        # The section offers the button whenever the switch is on, so a hidden route would
        # be a button that fails.
        "POST /api/v1/writing-style/learn",
        # The workboard (ADR-276): a visitor's own tickets, held by them or by
        # LIA. A run spends the visitor's own allowance exactly as a routine
        # does (scheduled-actions, exposed above), under the same ceilings;
        # every handler resolves the row through the session owner. Switched
        # ON in the demonstrator template on 2026-09-12.
        "GET /api/v1/workboard/summary",
        "GET /api/v1/workboard/needs-me",
        "GET /api/v1/workboard/tickets",
        "POST /api/v1/workboard/tickets",
        "GET /api/v1/workboard/tickets/{ticket_id}",
        "PATCH /api/v1/workboard/tickets/{ticket_id}",
        "DELETE /api/v1/workboard/tickets/{ticket_id}",
        "POST /api/v1/workboard/tickets/{ticket_id}/comments",
        "POST /api/v1/workboard/tickets/{ticket_id}/move",
        "POST /api/v1/workboard/tickets/{ticket_id}/run-now",
        # Ticket categories — the lanes of that same board (reviewed
        # 2026-11-11). Rows of the session owner only: a category that is not
        # theirs answers the neutral 404 of one that does not exist. Bounded
        # by WORKBOARD_MAX_CATEGORIES_PER_USER and by the name's own cap; no
        # model spend, no external effect, and deleting one deletes no ticket.
        # The board reads the list on arrival, so a hidden route would be a
        # screen that fails to load its own lanes.
        "GET /api/v1/workboard/categories",
        "POST /api/v1/workboard/categories",
        "PATCH /api/v1/workboard/categories/{category_id}",
        "DELETE /api/v1/workboard/categories/{category_id}",
        # Peer connections: two demonstrator accounts, throwaway on both sides
        # and wiped together the same night. Discovery answers an EXACT email
        # only (the by-email search above is already exposed), a request has
        # to be accepted by the other side, and the sharing scope is the
        # accepting account's own choice. Switched ON on 2026-09-12.
        "GET /api/v1/peers/me",
        "PUT /api/v1/peers/me",
        "POST /api/v1/peers/discovery/search",
        "GET /api/v1/peers/requests",
        "POST /api/v1/peers/requests",
        "POST /api/v1/peers/requests/{connection_id}/respond",
        "GET /api/v1/peers/connections",
        "DELETE /api/v1/peers/connections/{connection_id}",
        "PUT /api/v1/peers/connections/{connection_id}/shares",
        # A generated image shared with a connection (ADR-316): the demonstrator
        # generates no image (IMAGE_GENERATION_ENABLED=false), so the route
        # refuses every id there — forwarded by the edge, refused by the
        # application, the honest shape.
        "POST /api/v1/peers/connections/{connection_id}/images",
        "GET /api/v1/peers/messages",
        "GET /api/v1/peers/blocks",
        "POST /api/v1/peers/blocks",
        "DELETE /api/v1/peers/blocks/{peer_id}",
        "GET /api/v1/peers/access-log",
    }
)

#: What the edge keeps from visitors ON PURPOSE, family by family, each with
#: the reason. A key ending in `*` is a prefix; any other key is an exact path.
#: Every mounted route the edge does not forward must fall under one of these
#: or under ``HIDDEN_PENDING_DECISION`` — a family nobody listed is not
#: "closed by decision", it is closed by omission, and that is how the gallery
#: and the kept answers shipped to the demonstrator as empty screens.
HIDDEN_BY_DECISION: dict[str, str] = {
    "/api/v1/debug/observations*": (
        "Execution diagnostics remain private to enabled accounts on ordinary instances; "
        "the public demonstrator does not expose observation leases or recorded execution facts"
    ),
    "/api/v1/media/*": (
        "Media is not offered by the demonstrator; its instance-key provider reads and paid AI "
        "stay closed at the edge, including the record routes now mounted independently of its switch"
    ),
    "GET /api/v1/writing": "the private document library is closed on the public demonstrator",
    "POST /api/v1/writing": "the public demonstrator does not create private documents",
    "/api/v1/writing/*": "private drafts, paid assistance, and external document copies are closed on the public demonstrator",
    "/api/v1/proactive-discussions*": "personal longitudinal context and discretionary paid initiative are not exposed to anonymous demonstrator visitors; owned records stay manageable on ordinary instances",
    "GET /api/v1/avatars/faces": "personal avatar catalogue stays closed on the public demonstrator",
    "PUT /api/v1/avatars/settings": "personal avatar settings stay closed on the public demonstrator",
    "/api/v1/avatars/sessions*": "personal avatar sessions stay closed on the public demonstrator",
    "GET /api/v1/debug/jev": (
        "native decision diagnostics stay internal; the public demonstrator has no enabled JEV usage"
    ),
    "/api/v1/admin/*": "the operator's surface; a visitor is never an administrator",
    "/api/v1/usage-limits/admin/*": "the operator's ceilings and blocks",
    "GET /api/v1/users": "the superuser listing of every account (the /users/me routes are exposed)",
    "/api/v1/connectors*": "nobody links a real mailbox to an instance wiped nightly",
    "GET /api/v1/": "the API root banner; the web reads /health and /ready",
    "GET /api/v1/health": "the API's own probe; the edge exposes /health and /ready instead",
}

#: Families no decision has been written for yet. Shrink-only: an entry leaves
#: when the owner decides — exposed (written above), closed (written in
#: ``HIDDEN_BY_DECISION``), or switched off in the demonstrator template, in
#: which case the router is not mounted at all and the decision lives with
#: the flag (meetings, channels, plugins left this table that way on
#: 2026-09-12). Each names the question the decision must answer.
HIDDEN_PENDING_DECISION: dict[str, str] = {
    "/api/v1/ingest/*": "the mobile health ingestion; nothing on the demonstrator produces samples",
    "/api/v1/focus*": (
        "Focus (2026-11-17): its coach bills model calls a visitor triggers at will; "
        "FOCUS_ENABLED is off in the demonstrator templates until the owner decides"
    ),
    "/api/v1/training*": (
        "Theatre rehearsals (2026-11-17): actors and feedback bill model calls, and Live is "
        "closed here; THEATRE_ENABLED is off in the demonstrator templates until the owner decides"
    ),
    "/api/v1/language/*": (
        "Language Quarter learning store (2026-11-19): its sessions bill model calls a visitor "
        "triggers at will; LANGUAGE_QUARTER_ENABLED is off in the demonstrator templates until "
        "the owner decides"
    ),
}


def _allowed_patterns() -> set[str]:
    match = re.search(r"@allowed\s+path\s+([^\n]+)", CADDYFILE.read_text(encoding="utf-8"))
    assert match, "the edge must declare a single @allowed path matcher"
    return set(match.group(1).split())


def _refused_regexps() -> list[re.Pattern[str]]:
    """Path regexps the edge refuses BEFORE the allowlist is consulted.

    Modelled in the same order as Caddy evaluates them: a refusal placed
    after the allowlist would never fire, so reading them independently
    would credit the instance with a protection it does not have.
    """
    text = CADDYFILE.read_text(encoding="utf-8")
    allowlist_at = text.index("@allowed")
    return [
        re.compile(pattern)
        for pattern in re.findall(r"path_regexp\s+(\S+)\s*$", text[:allowlist_at], re.MULTILINE)
    ]


def _matches(pattern: str, path: str) -> bool:
    """Caddy path-matching semantics: exact, or prefix when it ends with *."""
    if pattern.endswith("*"):
        return path.startswith(pattern[:-1])
    return pattern == path


def _routes_of(api_router: object) -> set[str]:
    """Every "METHOD /path" a router mounts, prefix included."""
    routes: set[str] = set()
    for route in served_routes(api_router):
        path = f"/api/v1{route.path}"
        for method in route.methods or ():
            if method in {"HEAD", "OPTIONS"}:
                continue
            routes.add(f"{method} {path}")
    return routes


def _mounted_routes() -> set[str]:
    """The routes the application mounts UNDER THE DEMONSTRATOR'S CEILINGS.

    ``routes.py`` includes a router or not at import time, reading
    ``settings``, and the test environment declares no capability flag — so
    the census used to see the TEST process's routers: the heartbeat and MCP
    routes counted as exposed while the demonstrator switches both off and
    mounts neither, and a family the demonstrator switches ON (peers) was
    invisible here and closed at the edge without anyone noticing. The
    router is therefore rebuilt with the flags of ``.env.demo-instance.example``
    patched onto ``settings`` and restored afterwards, so what this file
    freezes is what the demonstrator actually serves.
    """
    from src.api.v1 import routes as routes_module
    from src.core.config import settings

    ceilings = {
        key.lower(): value
        for key, value in capability_flags().items()
        if hasattr(settings, key.lower())
    }
    assert ceilings, "the demonstrator template declares no *_ENABLED ceiling"
    try:
        with ExitStack() as stack:
            for name, value in ceilings.items():
                stack.enter_context(patch.object(settings, name, value))
            return _routes_of(importlib.reload(routes_module).api_router)
    finally:
        importlib.reload(routes_module)


def _exposed_routes() -> set[str]:
    patterns = _allowed_patterns()
    refused = _refused_regexps()
    exposed = set()
    for route in _mounted_routes():
        path = route.split(" ", 1)[1]
        if any(regexp.match(path) for regexp in refused):
            continue
        if any(_matches(pattern, path) for pattern in patterns):
            exposed.add(route)
    return exposed


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/google/login",
        "/api/v1/auth/google/callback",
        # A provider added later inherits the refusal from its shape.
        "/api/v1/auth/apple/login",
    ],
)
def test_federated_sign_in_never_reaches_the_instance(path: str) -> None:
    """The one door is email + terms; a provider would skip both.

    Guarded here as well as in the application: this is the layer that keeps
    the request from arriving at all, and it only works because the refusal
    is declared BEFORE the allowlist opens /auth/*.
    """
    assert any(regexp.match(path) for regexp in _refused_regexps()), (
        f"{path} is not refused at the edge — check that the path_regexp block "
        "still sits above @allowed in the Caddyfile"
    )


def test_the_password_form_is_not_caught_by_the_refusal() -> None:
    """The refusal must not take the demonstrator's only way in with it."""
    for path in (
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/verify-email",
    ):
        assert not any(regexp.match(path) for regexp in _refused_regexps()), path


def test_the_public_surface_is_exactly_what_was_decided() -> None:
    """No route reaches the public demonstrator without a written decision."""
    exposed = _exposed_routes()
    added = exposed - EXPECTED_EXPOSED_ROUTES
    removed = EXPECTED_EXPOSED_ROUTES - exposed
    assert not added, (
        f"{len(added)} route(s) newly reachable by anonymous visitors — review each, "
        f"then add it to EXPECTED_EXPOSED_ROUTES:\n" + "\n".join(sorted(added))
    )
    assert (
        not removed
    ), "route(s) no longer reachable — the visitor journey may be broken:\n" + "\n".join(
        sorted(removed)
    )


def _hidden_key_matches(key: str, route: str) -> bool:
    """A table key is a prefix (``/x/*``) or an exact ``METHOD /path``."""
    path = route.split(" ", 1)[1]
    if key.endswith("*"):
        return _matches(key, path)
    return key == route


def test_every_hidden_route_is_hidden_by_a_written_decision() -> None:
    """A mounted route the edge does not forward is closed on purpose, or the build reds.

    The exposed list above only ever sees routes under an ALLOWED prefix, so
    a whole new family — the gallery, the kept answers — could ship to the
    demonstrator as a 404 without failing anything (measured 2026-09-12:
    176 hidden routes, 15 of them families the product shows on screen).
    The refusal block is a decision in its own right and is read as one.
    """
    refused = _refused_regexps()
    hidden = _mounted_routes() - _exposed_routes()
    declared = {**HIDDEN_BY_DECISION, **HIDDEN_PENDING_DECISION}
    undeclared = sorted(
        route
        for route in hidden
        if not any(regexp.match(route.split(" ", 1)[1]) for regexp in refused)
        and not any(_hidden_key_matches(key, route) for key in declared)
    )
    assert not undeclared, (
        f"{len(undeclared)} mounted route(s) the demonstrator cannot reach and nobody "
        "decided about — expose them in the Caddyfile and EXPECTED_EXPOSED_ROUTES, or "
        "declare them in HIDDEN_BY_DECISION / HIDDEN_PENDING_DECISION with a reason:\n"
        + "\n".join(undeclared)
    )
    stale = sorted(key for key in declared if not any(_hidden_key_matches(key, r) for r in hidden))
    assert not stale, "hidden-table entries that hide nothing any more (delete them): " + ", ".join(
        stale
    )


def test_a_hidden_family_is_not_also_exposed() -> None:
    """The two tables and the allowlist cannot disagree about one family."""
    exposed = _exposed_routes()
    for key in {**HIDDEN_BY_DECISION, **HIDDEN_PENDING_DECISION}:
        leaked = sorted(r for r in exposed if _hidden_key_matches(key, r))
        assert not leaked, f"{key} is declared hidden but the edge forwards: {leaked}"


def test_paths_outside_the_api_prefix_are_refused_by_decision() -> None:
    """A root path must be closed on purpose, not by luck.

    ``/metrics`` does not live under ``/api``, so the "any other API path"
    block missed it and the request reached the web fallback, which answered
    404 for want of a page. That is the right status for the wrong reason: it
    would change the day the front serves a catch-all. Measured against a real
    Caddy on 2026-08-06 — it was being forwarded.
    """
    text = CADDYFILE.read_text(encoding="utf-8")
    match = re.search(r"@other_api\s+path\s+(.+)", text)
    assert match, "the edge must declare the catch-all refusal"
    refused = set(match.group(1).split())
    assert "/metrics" in refused, "the metrics endpoint must be refused explicitly"
