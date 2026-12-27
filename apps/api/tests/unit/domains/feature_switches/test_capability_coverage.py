"""Every feature a person experiences is switchable, and every switch governs (B7).

The admin panel offered twelve capabilities while the product shipped a
workboard, journals, habits, proactive notifications, peer connections, a
psychological profile, external channels, open loops, long-term memory,
interest tracking, relationship debriefs, delegated sub-agents and an ephemeral
Python sandbox — thirteen features an operator could neither see nor switch off.
That is the drift ADR-085's completeness asserts exist to close, pointed at the
switch registry itself.

Three properties this pins, and each has a matching boot assert or a wiring
test beside it:

- **the partition is COMPLETE**: every capability an operator switches names a
  deployment ceiling that exists, a settings key that exists, and a decided fate
  on the capability map;
- **a switch governs something**: agents it removes, a route that refuses, or a
  service chokepoint — a switch that governs nothing is a lie an operator acts
  on;
- **a switch removes the ABILITY, never the RECORD.** Uploads are the worked
  example (ADR-279): switching them off must not close reading and deleting the
  files LIA already produced.
"""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.domains.feature_switches.registry import (
    CAPABILITY_SPECS,
    PlatformCapability,
)
from src.domains.system_settings.models import SystemSettingKey

pytestmark = pytest.mark.unit

#: What the product ships and an operator must be able to switch. Named here
#: rather than derived: the point is to compare the registry against a list a
#: PERSON maintains, so a feature that ships without a switch fails loudly.
EXPECTED_CAPABILITIES: frozenset[str] = frozenset(
    {
        # The original twelve.
        "stt",
        "tts",
        "image_generation",
        "document_generation",
        # ADR-370 — a page the model writes, run in a sandboxed frame.
        "interactive_pages",
        "attachments",
        "rag_spaces",
        "web_search",
        "browser",
        "skills",
        "mcp",
        # ADR-413 — Composio, a managed platform of personal MCP servers on the
        # person's own key: a new vendor reached on their behalf, so an operator must be
        # able to close it while the connector and the servers stay recorded.
        "composio",
        "telephony",
        "meetings",
        # Personal phone ingestion and its private SMS archive have an explicit operator ceiling.
        "sms",
        # Spec 2026-11-18 — an SMS handed to the person's iPhone through their own
        # mailbox: a new way out of the instance, so an operator must be able to close it
        # while the sent SMS and each person's activation stay.
        "sms_sending",
        # B7 — thirteen features that shipped without a switch.
        "workboard",
        # Focus timing and private paid coaching are independently switchable.
        "focus",
        "focus_coaching",
        # ADR-398 — authoring can close while the person's versions stay readable.
        "writing",
        "theatre",
        "language_quarter",
        "journals",
        "habits",
        "heartbeat",
        "proactive_discussions",
        "peers",
        "psyche",
        "channels",
        # ADR-391 — notifications through a server the person subscribes to.
        "ntfy",
        # Spec 2026-11-29 — the person's own devices talk to LIA in plain text.
        "external_access",
        "open_loops",
        "memory",
        "interests",
        "relation_debrief",
        "sub_agents",
        "python_sandbox",
        # ADR-281 — LIA comes back at an INSTANT (a meeting that just ended)
        # rather than at a tick. It adds a scheduler job and a new way to be
        # interrupted, so an operator must be able to switch it off.
        "moments",
        # ADR-282 — the answers a person keeps out of their conversations. A
        # new act on every bubble and a new record: an operator must be able
        # to switch the act off while the record stays readable.
        "bookmarks",
        # ADR-298 — a sandbox script reaching the Internet through the egress
        # proxy. A new way for model-written code to act on the world, so an
        # operator must be able to keep the calculator and refuse the exit.
        "python_sandbox_egress",
        # ADR-299 — the live voice mode: a new way to reach every capability by
        # voice, so an operator must be able to close it without a deployment.
        "live",
        # ADR-321 — a file or an answer sent by e-mail: a new way out of the
        # instance, through the operator's relay when the person has no
        # mailbox, so an operator must be able to close it.
        "email_share",
        # Spec 2026-12-23 — a mailbox of LIA's own: a sweep reading it for every
        # person who connected one, turns run from their e-mails and e-mails LIA
        # sends them, so an operator must be able to stop all three while the
        # connector and what was exchanged stay.
        "lia_mailbox",
        # Spec 2026-12-22 — an account lived in by a model: a sweep starts sessions
        # that spend as the account, so an operator must be able to stop every one of
        # them while the declarations, the journal and the notebooks stay.
        "resident",
        # ADR-324 — the personal radio: model calls and voices billed per
        # listener, and a newsroom reading public sites for the instance, so
        # an operator must be able to close both without a deployment.
        "radio",
        # ADR-327 — the skill library: code written by strangers, fetched from
        # their repositories, so an operator must be able to close the door
        # while the skills already installed stay.
        "skill_library",
        # A personal avatar owns provider sessions independently of Live/TTS.
        "avatar",
        "application_tools",
        # Shared presence has its own server-enforced admission/operator ceiling.
        "world",
        # ADR-369 — the person's own door onto their connected services (the
        # « Tools » section): a new way to write to every mailbox, calendar,
        # address book and bridge, so an operator must be able to close it.
        "workbench",
        "tool_assists",
        # ADR-386 — a signed call from another system starts a routine: a new
        # public door into the person's assistant, so an operator must be able
        # to close it while the routines and their records stay.
        "routine_webhooks",
        # 2026-11-20 — weather alerts: a sweep reading every opted-in person's
        # places on the instance's paid weather key and notifying them, so an
        # operator must be able to stop it while the rules and history stay.
        "weather_alerts",
        # 2026-11-24 — the inbox analysis: a sweep reading every opted-in person's
        # mailbox and sending each new mail to the instance's models, billed to the
        # person, so an operator must be able to stop it while the rows stay.
        "mail_analysis",
        # 2026-11-26 — the Media section: a sweep downloading third-party TV guides
        # and a page reading TMDB, under their providers' terms, so an operator must
        # be able to stop them while the stored guides stay.
        "media",
        # 2026-11-27 — the Media section's AI: clicks asking the instance's models, billed
        # to the person, so an operator must be able to stop them while what was written stays.
        "media_ai",
        # News collection/translation and optional editorial aids have separate ceilings;
        # both switches preserve the person's source choices, retained copies and archives.
        "news",
        "news_ai",
        # 2026-12-14 (ADR-422) — the feed: an operator may withdraw the page and its header
        # door while each source keeps its records and the feed its entries.
        "feed",
    }
)


class TestThePartitionIsComplete:
    def test_every_shipped_feature_has_a_switch(self) -> None:
        declared = {capability.value for capability in PlatformCapability}
        missing = EXPECTED_CAPABILITIES - declared
        assert not missing, f"features with no admin switch: {sorted(missing)}"

    def test_no_switch_exists_for_a_feature_nobody_declared(self) -> None:
        # The other direction: a capability added here without being added to
        # the expectation above is a switch nobody decided to ship.
        declared = {capability.value for capability in PlatformCapability}
        extra = declared - EXPECTED_CAPABILITIES
        assert not extra, f"switches nobody declared: {sorted(extra)}"

    def test_every_capability_has_a_spec(self) -> None:
        assert set(CAPABILITY_SPECS) == set(PlatformCapability)


class TestEverySpecPointsAtSomethingReal:
    @pytest.mark.parametrize("capability", sorted(PlatformCapability, key=lambda c: c.value))
    def test_the_deployment_ceiling_exists(self, capability: PlatformCapability) -> None:
        # The env flag is the ceiling the switch acts inside. A misspelled
        # attribute would read as False and switch the feature off for good.
        spec = CAPABILITY_SPECS[capability]
        assert hasattr(settings, spec.env_flag), f"{capability.value}: no settings.{spec.env_flag}"

    @pytest.mark.parametrize("capability", sorted(PlatformCapability, key=lambda c: c.value))
    def test_the_settings_key_exists(self, capability: PlatformCapability) -> None:
        spec = CAPABILITY_SPECS[capability]
        assert spec.setting_key in SystemSettingKey

    @pytest.mark.parametrize("capability", sorted(PlatformCapability, key=lambda c: c.value))
    def test_the_settings_key_is_named_after_its_capability(
        self, capability: PlatformCapability
    ) -> None:
        # A key naming another capability would let an operator switch one
        # feature and turn another off.
        spec = CAPABILITY_SPECS[capability]
        assert spec.setting_key.value == f"capability_{capability.value}_enabled"


class TestASwitchThatGovernsNothingIsALie:
    @pytest.mark.parametrize("capability", sorted(PlatformCapability, key=lambda c: c.value))
    def test_every_switch_governs_agents_a_route_or_a_service(
        self, capability: PlatformCapability
    ) -> None:
        spec = CAPABILITY_SPECS[capability]
        governs = bool(spec.agents) or spec.route_enforced or spec.service_enforced
        assert governs, (
            f"{capability.value} declares no agents, no route and no service "
            "chokepoint — an operator would switch it and change nothing."
        )


class TestTheLabelsAreResolvable:
    @pytest.mark.parametrize("capability", sorted(PlatformCapability, key=lambda c: c.value))
    def test_each_label_key_follows_the_convention(self, capability: PlatformCapability) -> None:
        # The frontend resolves this key; a bespoke one would surface as a raw
        # identifier in six languages.
        spec = CAPABILITY_SPECS[capability]
        assert spec.label_key == f"capabilities.items.{capability.value}"
