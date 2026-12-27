"""Administrable platform capabilities.

An operator must be able to switch speech, images, documents or the browser
off without a deployment — on a public demonstrator, but equally on a private
instance whose owner does not want to pay for image generation this month.

Design:

- **Two bounds, the smallest wins.** The environment flag is the DEPLOYMENT
  ceiling; the admin switch acts inside it. An operator can always turn a
  capability OFF, never on what the deployment forbids. Same doctrine as the
  instance spend ceiling (ADR-216); here the composition is a plain AND.
- **One declaration feeds everything.** ``CAPABILITY_SPECS`` generates the
  settings-store entries (see ``system_settings/registry.py``), so a new
  capability cannot ship with an undeclared key — the store's own boot assert
  covers it for free.
- **A switch that governs nothing is a lie.** Each capability names the agents
  it removes and/or declares that routes enforce it; the boot checks the named
  agents actually exist.
- **Reading never raises.** These checks sit on the request path: any failure
  resolves to the environment value — today's behaviour — never to a surprise
  "on" or a 500.

Vocabulary: ``PlatformCapability`` is what an OPERATOR switches.
``DirectiveCapability`` (``agents/capability_directives.py``, ADR-191) is what
a CLIENT invokes by name. Different registries, different lifetimes,
deliberately different names.

Created: 2026-08-06 (live-demonstrator programme, lot 3)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import structlog

from src.core.application_tools import APPLICATION_TOOL_ALIASES, APPLICATION_TOOL_NAMES
from src.core.config import settings
from src.core.constants import REDIS_KEY_CAPABILITY_PREFIX
from src.domains.system_settings.models import SystemSettingKey
from src.domains.system_settings.registry import (
    SETTING_SPECS,
    SettingSpec,
    decode_bool,
    encode_bool,
    read_setting,
    read_settings,
)

logger = structlog.get_logger(__name__)


class PlatformCapability(str, Enum):
    """A capability an administrator can switch on or off at runtime."""

    STT = "stt"
    APPLICATION_TOOLS = "application_tools"
    TTS = "tts"
    IMAGE_GENERATION = "image_generation"
    DOCUMENT_GENERATION = "document_generation"
    # ADR-370 — a page the model writes, run in a sandboxed frame.
    INTERACTIVE_PAGES = "interactive_pages"
    ATTACHMENTS = "attachments"
    RAG_SPACES = "rag_spaces"
    WEB_SEARCH = "web_search"
    BROWSER = "browser"
    SKILLS = "skills"
    MCP = "mcp"
    COMPOSIO = "composio"
    TELEPHONY = "telephony"
    MEETINGS = "meetings"
    SMS = "sms"
    # Spec 2026-11-18 — an SMS handed to the person's iPhone through their own mailbox.
    SMS_SENDING = "sms_sending"
    # ADR-299 — a duplex voice session on the person's provider key.
    LIVE = "live"
    AVATAR = "avatar"
    # B7 (2026-09-10) — thirteen features that shipped without a switch. The
    # panel offered twelve capabilities while the product had a workboard,
    # journals, habits, proactive notifications, peer connections, a
    # psychological profile, external channels, open loops, long-term memory,
    # interest tracking, relationship debriefs, delegated sub-agents and an
    # ephemeral Python sandbox.
    WORKBOARD = "workboard"
    JOURNALS = "journals"
    HABITS = "habits"
    HEARTBEAT = "heartbeat"
    PROACTIVE_DISCUSSIONS = "proactive_discussions"
    PEERS = "peers"
    PSYCHE = "psyche"
    CHANNELS = "channels"
    #: ntfy (ADR-391): notifications through a server the person subscribes to.
    NTFY = "ntfy"
    #: External access (spec 2026-11-29): a personal key, plain text in and out.
    EXTERNAL_ACCESS = "external_access"
    OPEN_LOOPS = "open_loops"
    MEMORY = "memory"
    INTERESTS = "interests"
    RELATION_DEBRIEF = "relation_debrief"
    SUB_AGENTS = "sub_agents"
    PYTHON_SANDBOX = "python_sandbox"
    PYTHON_SANDBOX_EGRESS = "python_sandbox_egress"
    MOMENTS = "moments"
    # ADR-282 — an answer a person keeps out of their conversations.
    BOOKMARKS = "bookmarks"
    # ADR-321 — a generated file or an answer sent by e-mail, through the
    # person's mailbox or the instance's own relay.
    EMAIL_SHARE = "email_share"
    # ADR-324 — a personal radio produced on demand, and the newsroom behind it.
    RADIO = "radio"
    WORLD = "world"
    FOCUS = "focus"
    FOCUS_COACHING = "focus_coaching"
    WRITING = "writing"
    THEATRE = "theatre"
    LANGUAGE_QUARTER = "language_quarter"
    # ADR-327 — skills found on a portal, installed and updated from their origin.
    SKILL_LIBRARY = "skill_library"
    # ADR-369 — the person reads and acts on their connected services by hand.
    WORKBENCH = "workbench"
    # ADR-372 — what LIA does from those same screens, one click at a time.
    TOOL_ASSISTS = "tool_assists"
    # ADR-386 — another system starts a routine with a signed call.
    ROUTINE_WEBHOOKS = "routine_webhooks"
    # 2026-11-20 — thresholds on the places' weather and the authorities' warnings,
    # notified by a sweep on the instance's weather key.
    WEATHER_ALERTS = "weather_alerts"
    # 2026-11-24 — the inbox analysis of the Tools: a sweep sorting every opted-in
    # person's mails, and briefing the ones worth reading, on the instance's models.
    MAIL_ANALYSIS = "mail_analysis"
    # 2026-11-26 — the Media section: TV guides read from third-party sources and
    # the cinema read from TMDB, on the page and through the assistant's tools.
    MEDIA = "media"
    # 2026-11-27 — the Media section's AI: tonight for me, a search in plain words, why
    # watch it, a translation — each a click asking the instance's models.
    MEDIA_AI = "media_ai"
    # News collection/translation is separate from optional editorial enrichment.
    NEWS = "news"
    # ADR-422 — the feed: one list of cards over the person's sources, dated by when each
    # was added; a window over other capabilities, reading through their own doors.
    FEED = "feed"
    NEWS_AI = "news_ai"
    # 2026-12-23 — LIA's own mailbox: a Gmail account the person connects for LIA, swept
    # for their e-mails, answered as in the discussion, and written from to them alone.
    LIA_MAILBOX = "lia_mailbox"
    # 2026-12-22 — an ordinary account an administrator declares lived in by a model: a
    # sweep wakes it and its sessions spend as the account.
    RESIDENT = "resident"


@dataclass(frozen=True)
class CapabilitySpec:
    """How one capability is bounded, stored and enforced.

    Attributes:
        capability: The member this spec describes.
        env_flag: Settings attribute carrying the deployment ceiling.
        setting_key: Settings-store key carrying the operator switch.
        agents: Agent names removed from the planner catalogue when off.
            Empty when the capability has no agent of its own.
        tools: Tool names removed from the planner catalogue when off, for a
            capability that owns NO agent — delegation lives in the graph
            (ADR-083 removed its REST surface) and the sandbox is one tool
            (ADR-249). A planner that SEES a tool it cannot run plans an
            invented dead end, and the person reads a failure where they should
            have read « I cannot do that ». Never declared beside ``agents``:
            an agent's manifests already carry every tool it owns, and two
            sources for one hiding is two authorities.
        binding_units: Whole tool groups removed when off, for capabilities
            sharing an agent with unrelated tools. The manifest declares each
            member; the capability never repeats that membership list.
        route_enforced: Whether an HTTP/WebSocket router refuses it when off.
        service_enforced: Whether an internal service chokepoint refuses it
            when off. Speech synthesis has no route of its own — it is
            produced inside the chat stream — so a router dependency would
            enforce nothing.
        label_key: i18n key the frontend resolves for the switch label.
        family: Which group the admin panel draws it in. Twenty-five switches
            in one column is a wall an operator scrolls past; grouped, the
            panel answers « what can this instance do » by section. Declared
            here rather than in the frontend so the two cannot disagree about
            where a capability belongs.
    """

    capability: PlatformCapability
    env_flag: str
    setting_key: SystemSettingKey
    agents: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    binding_units: tuple[str, ...] = ()
    route_enforced: bool = False
    service_enforced: bool = False
    label_key: str = field(default="")
    family: str = "assistant"

    def __post_init__(self) -> None:
        if not self.label_key:
            object.__setattr__(self, "label_key", f"capabilities.items.{self.capability.value}")


CAPABILITY_SPECS: dict[PlatformCapability, CapabilitySpec] = {
    PlatformCapability.NEWS: CapabilitySpec(
        capability=PlatformCapability.NEWS,
        family="media",
        env_flag="news_enabled",
        setting_key=SystemSettingKey.CAPABILITY_NEWS_ENABLED,
        agents=("news_article_agent",),
        route_enforced=True,
        service_enforced=True,
    ),
    PlatformCapability.NEWS_AI: CapabilitySpec(
        capability=PlatformCapability.NEWS_AI,
        family="media",
        env_flag="news_ai_enabled",
        setting_key=SystemSettingKey.CAPABILITY_NEWS_AI_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # ADR-422: the routes ARE the ability. Off, the page and its header door disappear and
    # no source is read for it; what each source records stays where it is, and the
    # feed's own entries (when each card was added, which were removed) are kept (ADR-280).
    PlatformCapability.FEED: CapabilitySpec(
        capability=PlatformCapability.FEED,
        family="media",
        env_flag="feed_enabled",
        setting_key=SystemSettingKey.CAPABILITY_FEED_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.LANGUAGE_QUARTER: CapabilitySpec(
        capability=PlatformCapability.LANGUAGE_QUARTER,
        env_flag="language_quarter_enabled",
        setting_key=SystemSettingKey.CAPABILITY_LANGUAGE_QUARTER_ENABLED,
        service_enforced=True,
    ),
    PlatformCapability.THEATRE: CapabilitySpec(
        capability=PlatformCapability.THEATRE,
        env_flag="theatre_enabled",
        setting_key=SystemSettingKey.CAPABILITY_THEATRE_ENABLED,
        service_enforced=True,
    ),
    PlatformCapability.FOCUS: CapabilitySpec(
        capability=PlatformCapability.FOCUS,
        env_flag="focus_enabled",
        setting_key=SystemSettingKey.CAPABILITY_FOCUS_ENABLED,
        service_enforced=True,
    ),
    PlatformCapability.FOCUS_COACHING: CapabilitySpec(
        capability=PlatformCapability.FOCUS_COACHING,
        env_flag="focus_coaching_enabled",
        setting_key=SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED,
        service_enforced=True,
    ),
    PlatformCapability.WRITING: CapabilitySpec(
        capability=PlatformCapability.WRITING,
        env_flag="writing_enabled",
        setting_key=SystemSettingKey.CAPABILITY_WRITING_ENABLED,
        family="work",
        service_enforced=True,
    ),
    PlatformCapability.WORLD: CapabilitySpec(
        capability=PlatformCapability.WORLD,
        family="people",
        env_flag="world_enabled",
        setting_key=SystemSettingKey.CAPABILITY_WORLD_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    PlatformCapability.APPLICATION_TOOLS: CapabilitySpec(
        capability=PlatformCapability.APPLICATION_TOOLS,
        env_flag="application_tools_enabled",
        setting_key=SystemSettingKey.CAPABILITY_APPLICATION_TOOLS_ENABLED,
        tools=APPLICATION_TOOL_NAMES + APPLICATION_TOOL_ALIASES,
        service_enforced=True,
    ),
    PlatformCapability.AVATAR: CapabilitySpec(
        capability=PlatformCapability.AVATAR,
        family="media",
        env_flag="avatar_enabled",
        setting_key=SystemSettingKey.CAPABILITY_AVATAR_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.STT: CapabilitySpec(
        capability=PlatformCapability.STT,
        family="media",
        env_flag="voice_stt_enabled",
        setting_key=SystemSettingKey.CAPABILITY_STT_ENABLED,
        # Speech has no agent: it is a transport (WebSocket) plus routes.
        route_enforced=True,
    ),
    PlatformCapability.TTS: CapabilitySpec(
        capability=PlatformCapability.TTS,
        family="media",
        env_flag="voice_tts_enabled",
        setting_key=SystemSettingKey.CAPABILITY_TTS_ENABLED,
        # A spoken answer is synthesized inside the chat stream, so the gate
        # lives at the single voice-synthesis chokepoint; the two routes that
        # speak by themselves (a voice sample, a text read aloud) carry it too.
        route_enforced=True,
        service_enforced=True,
    ),
    PlatformCapability.IMAGE_GENERATION: CapabilitySpec(
        capability=PlatformCapability.IMAGE_GENERATION,
        family="media",
        env_flag="image_generation_enabled",
        setting_key=SystemSettingKey.CAPABILITY_IMAGE_GENERATION_ENABLED,
        agents=("image_generation_agent",),
        route_enforced=True,
    ),
    PlatformCapability.DOCUMENT_GENERATION: CapabilitySpec(
        capability=PlatformCapability.DOCUMENT_GENERATION,
        family="media",
        env_flag="document_generation_enabled",
        setting_key=SystemSettingKey.CAPABILITY_DOCUMENT_GENERATION_ENABLED,
        agents=("document_generation_agent",),
        # No route of its own: the gate lives at the generate_document tool
        # entry (this capability's effective state), like TTS's synthesis
        # chokepoint, and its tool leaves every turn's catalogue when it is off.
        service_enforced=True,
    ),
    PlatformCapability.INTERACTIVE_PAGES: CapabilitySpec(
        capability=PlatformCapability.INTERACTIVE_PAGES,
        family="media",
        env_flag="interactive_page_enabled",
        setting_key=SystemSettingKey.CAPABILITY_INTERACTIVE_PAGES_ENABLED,
        agents=("interactive_page_agent",),
        # No route of its own: the gate lives at the tool entry, and its tool
        # leaves every turn's catalogue when it is off.
        service_enforced=True,
    ),
    PlatformCapability.ATTACHMENTS: CapabilitySpec(
        capability=PlatformCapability.ATTACHMENTS,
        family="media",
        env_flag="attachments_enabled",
        setting_key=SystemSettingKey.CAPABILITY_ATTACHMENTS_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.RAG_SPACES: CapabilitySpec(
        capability=PlatformCapability.RAG_SPACES,
        family="knowledge",
        env_flag="rag_spaces_enabled",
        setting_key=SystemSettingKey.CAPABILITY_RAG_SPACES_ENABLED,
        agents=("document_agent",),
        route_enforced=True,
    ),
    PlatformCapability.WEB_SEARCH: CapabilitySpec(
        capability=PlatformCapability.WEB_SEARCH,
        family="reach",
        env_flag="web_search_enabled",
        setting_key=SystemSettingKey.CAPABILITY_WEB_SEARCH_ENABLED,
        agents=(
            "brave_agent",
            "perplexity_agent",
            "web_search_agent",
            "web_fetch_agent",
        ),
    ),
    PlatformCapability.BROWSER: CapabilitySpec(
        capability=PlatformCapability.BROWSER,
        family="reach",
        env_flag="browser_enabled",
        setting_key=SystemSettingKey.CAPABILITY_BROWSER_ENABLED,
        agents=("browser_agent",),
    ),
    PlatformCapability.SKILLS: CapabilitySpec(
        capability=PlatformCapability.SKILLS,
        family="reach",
        env_flag="skills_enabled",
        setting_key=SystemSettingKey.CAPABILITY_SKILLS_ENABLED,
        binding_units=("skills",),
        route_enforced=True,
    ),
    PlatformCapability.MCP: CapabilitySpec(
        capability=PlatformCapability.MCP,
        family="reach",
        env_flag="mcp_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MCP_ENABLED,
        route_enforced=True,
    ),
    # ADR-413: off, the catalogue, every connection and every tools route refuse (the
    # router is the ability), the connector cannot be set up nor its key sent to the
    # vendor (``connectors/capability_gates``), and every Composio server leaves runs and
    # the MCP Apps proxy (``user_mcp/platforms``) — while the connector, the servers and
    # their settings stay recorded (ADR-280).
    PlatformCapability.COMPOSIO: CapabilitySpec(
        capability=PlatformCapability.COMPOSIO,
        family="reach",
        env_flag="composio_enabled",
        setting_key=SystemSettingKey.CAPABILITY_COMPOSIO_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    PlatformCapability.TELEPHONY: CapabilitySpec(
        capability=PlatformCapability.TELEPHONY,
        family="media",
        env_flag="telephony_enabled",
        setting_key=SystemSettingKey.CAPABILITY_TELEPHONY_ENABLED,
        agents=("telephony_agent",),
        route_enforced=True,
    ),
    # Meeting recording & minutes (ADR-258). No agent of its own: the feature is
    # a recording lifecycle plus a processing job, reached through its router.
    PlatformCapability.SMS: CapabilitySpec(
        capability=PlatformCapability.SMS,
        agents=("sms_agent",),
        family="knowledge",
        env_flag="sms_enabled",
        setting_key=SystemSettingKey.CAPABILITY_SMS_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # Spec 2026-11-18 — sending an SMS: a new way out of the instance, through the person's
    # mailbox and iPhone. The routes ARE the ability (send, retry, the settings fold) and the
    # sending door asks the switch again inside its claim; the sent SMS and the activation are
    # records, kept while the switch is off.
    PlatformCapability.SMS_SENDING: CapabilitySpec(
        capability=PlatformCapability.SMS_SENDING,
        family="knowledge",
        env_flag="sms_sending_enabled",
        setting_key=SystemSettingKey.CAPABILITY_SMS_SENDING_ENABLED,
        route_enforced=True,
        service_enforced=True,
        # The assistant's two sending tools leave the catalogue with the switch (§ 5.8).
        tools=("send_sms_tool", "reply_sms_tool"),
    ),
    PlatformCapability.MEETINGS: CapabilitySpec(
        capability=PlatformCapability.MEETINGS,
        family="media",
        env_flag="meetings_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MEETINGS_ENABLED,
        route_enforced=True,
    ),
    # Live voice mode (ADR-299). No agent of its own: the voice delegates to the
    # chat engine, so the switch removes the routes (credential minting, the
    # session record) — and with them the chat button and the settings section.
    PlatformCapability.LIVE: CapabilitySpec(
        capability=PlatformCapability.LIVE,
        family="media",
        env_flag="live_enabled",
        setting_key=SystemSettingKey.CAPABILITY_LIVE_ENABLED,
        route_enforced=True,
    ),
    # ------------------------------------------------------------------ B7 --
    # A switch removes the ABILITY, never the RECORD. Where the router IS the
    # ability — a board, a set of connections, a live channel — the guard sits
    # on the router. Where the ability is a BACKGROUND act that fills a record
    # the person keeps reading — extracting a memory, learning an interest,
    # writing a debrief — the guard sits at the act, and the record's own
    # router stays open (the ADR-279 lesson, generalised).
    PlatformCapability.WORKBOARD: CapabilitySpec(
        capability=PlatformCapability.WORKBOARD,
        family="work",
        env_flag="workboard_enabled",
        setting_key=SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.JOURNALS: CapabilitySpec(
        capability=PlatformCapability.JOURNALS,
        family="knowledge",
        env_flag="journals_enabled",
        setting_key=SystemSettingKey.CAPABILITY_JOURNALS_ENABLED,
        # The journal lookup tool (ADR-318): hidden from the planner when off,
        # and refused at call time by the tool itself.
        agents=("journal_agent",),
        route_enforced=True,
    ),
    # ADR-280 amendment (2026-09-11): habits and the heartbeat are ACTS —
    # learning at night, consuming at every tick, speaking on LIA's own
    # initiative — that fill a record the person keeps reading. Measured with
    # the operator switch OFF: the acts went on and only the panel had
    # closed. The guard now sits at the acts (``habits/capability.py``, the
    # heartbeat scheduler, the wake and moment sweeps) and on the habits
    # routes that ARE acts (``/recompute``, ``/presence``, a proposal's
    # verdict); GET / PATCH / DELETE stay open, like the memories and the
    # gallery. Both are declared: the panel prints where a switch bites.
    PlatformCapability.HABITS: CapabilitySpec(
        capability=PlatformCapability.HABITS,
        family="knowledge",
        env_flag="habits_enabled",
        setting_key=SystemSettingKey.CAPABILITY_HABITS_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    PlatformCapability.PROACTIVE_DISCUSSIONS: CapabilitySpec(
        capability=PlatformCapability.PROACTIVE_DISCUSSIONS,
        family="work",
        env_flag="proactive_discussions_enabled",
        setting_key=SystemSettingKey.CAPABILITY_PROACTIVE_DISCUSSIONS_ENABLED,
        service_enforced=True,
    ),
    PlatformCapability.HEARTBEAT: CapabilitySpec(
        capability=PlatformCapability.HEARTBEAT,
        family="work",
        env_flag="heartbeat_enabled",
        setting_key=SystemSettingKey.CAPABILITY_HEARTBEAT_ENABLED,
        service_enforced=True,
    ),
    # The moment sweep is the whole ability: there is no route of its own to
    # guard, and no record to protect — a settled moment row is bookkeeping,
    # while what LIA actually said lives in heartbeat_notifications and
    # agent_effects, which stay readable whatever this switch says (ADR-280's
    # rule: a switch removes the CAPABILITY, never the RECORD).
    PlatformCapability.MOMENTS: CapabilitySpec(
        capability=PlatformCapability.MOMENTS,
        family="work",
        env_flag="moments_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MOMENTS_ENABLED,
        service_enforced=True,
    ),
    # The guard sits on the act of KEEPING alone: listing, exporting and
    # deleting what was already kept stay open whatever this switch says
    # (ADR-279's rule — a switch removes the capability, never the record).
    PlatformCapability.BOOKMARKS: CapabilitySpec(
        capability=PlatformCapability.BOOKMARKS,
        family="knowledge",
        env_flag="bookmarks_enabled",
        setting_key=SystemSettingKey.CAPABILITY_BOOKMARKS_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.PEERS: CapabilitySpec(
        capability=PlatformCapability.PEERS,
        family="people",
        env_flag="peers_enabled",
        setting_key=SystemSettingKey.CAPABILITY_PEERS_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.PSYCHE: CapabilitySpec(
        capability=PlatformCapability.PSYCHE,
        family="knowledge",
        env_flag="psyche_enabled",
        setting_key=SystemSettingKey.CAPABILITY_PSYCHE_ENABLED,
        route_enforced=True,
    ),
    PlatformCapability.CHANNELS: CapabilitySpec(
        capability=PlatformCapability.CHANNELS,
        family="reach",
        env_flag="channels_enabled",
        setting_key=SystemSettingKey.CAPABILITY_CHANNELS_ENABLED,
        route_enforced=True,
    ),
    # The person's own devices talk to LIA with a personal key (spec 2026-11-29). Off, the
    # device routes refuse and no key is made; the keys stay listed and revocable (ADR-280).
    PlatformCapability.EXTERNAL_ACCESS: CapabilitySpec(
        capability=PlatformCapability.EXTERNAL_ACCESS,
        family="reach",
        env_flag="external_access_enabled",
        setting_key=SystemSettingKey.CAPABILITY_EXTERNAL_ACCESS_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # Spec 2026-12-23 — the routes are the connection and the mailbox's state; the sweep
    # that answers, every e-mail LIA sends and the e-mail notification channel are
    # background acts that ask the switch each time. Off, nothing is read, answered or
    # sent; the connector, its grant and the record of what was exchanged are kept.
    PlatformCapability.LIA_MAILBOX: CapabilitySpec(
        capability=PlatformCapability.LIA_MAILBOX,
        family="reach",
        env_flag="lia_mailbox_enabled",
        setting_key=SystemSettingKey.CAPABILITY_LIA_MAILBOX_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # Spec 2026-12-22 — a lived-in account's sessions are background acts: the sweep asks
    # the switch at every tick and a running session before each of its steps; on the
    # routes it closes the one act that starts a session (« wake now »). Off, no session
    # starts; the declarations, the journal of the sessions and the notebooks stay.
    PlatformCapability.RESIDENT: CapabilitySpec(
        capability=PlatformCapability.RESIDENT,
        family="work",
        env_flag="resident_enabled",
        setting_key=SystemSettingKey.CAPABILITY_RESIDENT_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    PlatformCapability.NTFY: CapabilitySpec(
        capability=PlatformCapability.NTFY,
        family="reach",
        env_flag="ntfy_enabled",
        setting_key=SystemSettingKey.CAPABILITY_NTFY_ENABLED,
        route_enforced=True,
        # Every road a push takes publishes through one door that asks first (ADR-391).
        service_enforced=True,
    ),
    PlatformCapability.OPEN_LOOPS: CapabilitySpec(
        capability=PlatformCapability.OPEN_LOOPS,
        family="work",
        env_flag="open_loops_enabled",
        setting_key=SystemSettingKey.CAPABILITY_OPEN_LOOPS_ENABLED,
        route_enforced=True,
    ),
    # Extraction, not reading: switching memory off stops LIA learning new
    # things, and leaves every memory the person already has readable and
    # deletable.
    PlatformCapability.MEMORY: CapabilitySpec(
        capability=PlatformCapability.MEMORY,
        family="knowledge",
        env_flag="memory_extraction_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MEMORY_ENABLED,
        service_enforced=True,
    ),
    PlatformCapability.INTERESTS: CapabilitySpec(
        capability=PlatformCapability.INTERESTS,
        family="knowledge",
        env_flag="interest_extraction_enabled",
        setting_key=SystemSettingKey.CAPABILITY_INTERESTS_ENABLED,
        service_enforced=True,
    ),
    # ADR-269. The Relations page itself is always mounted — it is a LENS over
    # contacts and messages, with no state of its own; what an operator
    # switches is the dated synthesis LIA writes, which costs model calls.
    PlatformCapability.RELATION_DEBRIEF: CapabilitySpec(
        capability=PlatformCapability.RELATION_DEBRIEF,
        family="people",
        env_flag="relation_debrief_enabled",
        setting_key=SystemSettingKey.CAPABILITY_RELATION_DEBRIEF_ENABLED,
        service_enforced=True,
    ),
    # ADR-083: no REST router at all — the delegation runs inside the graph, so
    # the switch lives at the tool's own entry.
    PlatformCapability.SUB_AGENTS: CapabilitySpec(
        capability=PlatformCapability.SUB_AGENTS,
        tools=("delegate_to_sub_agent_tool",),
        family="reach",
        env_flag="sub_agents_enabled",
        setting_key=SystemSettingKey.CAPABILITY_SUB_AGENTS_ENABLED,
        service_enforced=True,
    ),
    # ADR-249 — code a model wrote, run in the SKILLS sandbox. An operator who
    # wants that off should not have to redeploy.
    PlatformCapability.PYTHON_SANDBOX: CapabilitySpec(
        capability=PlatformCapability.PYTHON_SANDBOX,
        tools=("run_python_tool",),
        family="reach",
        env_flag="python_sandbox_tool_enabled",
        setting_key=SystemSettingKey.CAPABILITY_PYTHON_SANDBOX_ENABLED,
        service_enforced=True,
    ),
    # ADR-298 — a sandbox run reaching the Internet through the egress proxy.
    # Distinct from the sandbox itself: an operator may want the calculator
    # without the exit. Owns no tool of its own (the tool is the sandbox's);
    # the tool refuses a run that declares hosts when this is off.
    PlatformCapability.PYTHON_SANDBOX_EGRESS: CapabilitySpec(
        capability=PlatformCapability.PYTHON_SANDBOX_EGRESS,
        family="reach",
        env_flag="python_sandbox_egress_enabled",
        setting_key=SystemSettingKey.CAPABILITY_PYTHON_SANDBOX_EGRESS_ENABLED,
        service_enforced=True,
    ),
    # ADR-321 — the router IS the ability: sending is the only thing it does,
    # and nothing it touches is a record (the file stays in the gallery, the
    # answer in the chat). An operator whose relay also activates accounts may
    # need it off — the demonstrator does.
    PlatformCapability.EMAIL_SHARE: CapabilitySpec(
        capability=PlatformCapability.EMAIL_SHARE,
        family="reach",
        env_flag="email_share_enabled",
        setting_key=SystemSettingKey.CAPABILITY_EMAIL_SHARE_ENABLED,
        route_enforced=True,
    ),
    # ADR-324 — the routes ARE the listening (start, report, audio) and the
    # listener's settings; the newsroom collector is a background act that asks
    # the switch at every pass. A session already airing ends by itself once its
    # player can no longer report (the idle rule). The settings and the sites a
    # listener added are records, kept while the switch is off.
    PlatformCapability.RADIO: CapabilitySpec(
        capability=PlatformCapability.RADIO,
        family="media",
        env_flag="radio_enabled",
        setting_key=SystemSettingKey.CAPABILITY_RADIO_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # ADR-327 — the router IS the ability: searching a portal, installing and
    # updating a skill from its repository. What it installed is a record the
    # skills section keeps showing, and removing it stays open while it is off;
    # the skills it installed keep running under the skills switch.
    PlatformCapability.SKILL_LIBRARY: CapabilitySpec(
        capability=PlatformCapability.SKILL_LIBRARY,
        family="reach",
        env_flag="skill_library_enabled",
        setting_key=SystemSettingKey.CAPABILITY_SKILL_LIBRARY_ENABLED,
        route_enforced=True,
    ),
    # ADR-369 — the routes ARE the ability: reading and acting on the person's
    # own services by hand. The connectors and everything the providers hold
    # stay untouched while it is off, and the assistant keeps its own tools.
    PlatformCapability.WORKBENCH: CapabilitySpec(
        capability=PlatformCapability.WORKBENCH,
        family="work",
        env_flag="workbench_enabled",
        setting_key=SystemSettingKey.CAPABILITY_WORKBENCH_ENABLED,
        route_enforced=True,
    ),
    # ADR-372 — the routes ARE the ability: a click that asks a model from the
    # Tools. Off, the Tools stay whole, by hand, and spend nothing.
    PlatformCapability.TOOL_ASSISTS: CapabilitySpec(
        capability=PlatformCapability.TOOL_ASSISTS,
        family="work",
        env_flag="tool_assists_enabled",
        setting_key=SystemSettingKey.CAPABILITY_TOOL_ASSISTS_ENABLED,
        route_enforced=True,
    ),
    # ADR-386: the ability is two doors and one act. The public address refuses
    # a call, the routine's form drawing a new secret refuses, and a run stops
    # serving what already arrived (the act) — while every routine, its address
    # and the deliveries already accepted stay recorded (ADR-280).
    PlatformCapability.ROUTINE_WEBHOOKS: CapabilitySpec(
        capability=PlatformCapability.ROUTINE_WEBHOOKS,
        family="work",
        env_flag="routine_webhooks_enabled",
        setting_key=SystemSettingKey.CAPABILITY_ROUTINE_WEBHOOKS_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # Off, the settings answer « switched off » and the sweep reads and notifies
    # nothing (the act) — while every rule, preference and notified fact stays
    # recorded (ADR-280).
    PlatformCapability.WEATHER_ALERTS: CapabilitySpec(
        capability=PlatformCapability.WEATHER_ALERTS,
        family="work",
        env_flag="weather_alerts_enabled",
        setting_key=SystemSettingKey.CAPABILITY_WEATHER_ALERTS_ENABLED,
        route_enforced=True,
        service_enforced=True,
    ),
    # Off, the sweep reads no mailbox and asks no model (the act), read at every
    # tick and before every person, and the routes that act refuse — while the
    # panel, every row, analysis, rule and the person's switch stay readable and
    # manageable (ADR-280).
    PlatformCapability.MAIL_ANALYSIS: CapabilitySpec(
        capability=PlatformCapability.MAIL_ANALYSIS,
        family="work",
        env_flag="mail_analysis_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MAIL_ANALYSIS_ENABLED,
        # The assistant's reading of the analysis leaves every turn with the switch.
        tools=("get_inbox_analysis_tool",),
        route_enforced=True,
        service_enforced=True,
    ),
    # Off, no guide is downloaded (the sweep reads the switch at every tick) —
    # while every stored guide generation stays as it is (ADR-280).
    PlatformCapability.MEDIA: CapabilitySpec(
        capability=PlatformCapability.MEDIA,
        family="media",
        env_flag="media_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MEDIA_ENABLED,
        # Off, the turn is offered neither the guide's nor the cinema's tools (lot F).
        agents=("broadcast_agent", "film_agent", "series_agent"),
        # The refresh sweep reads the switch at every tick; the API's reads ARE the
        # ability (one's own choices stay readable, ADR-280).
        route_enforced=True,
        service_enforced=True,
    ),
    # Off, no model is asked for the section: its AI routes refuse, the page hides their
    # controls, and what the AI wrote before stays kept (ADR-280). The routes ARE the ability,
    # as for the Tools' assists: nothing else reaches the AI's door.
    PlatformCapability.MEDIA_AI: CapabilitySpec(
        capability=PlatformCapability.MEDIA_AI,
        family="media",
        env_flag="media_ai_enabled",
        setting_key=SystemSettingKey.CAPABILITY_MEDIA_AI_ENABLED,
        route_enforced=True,
    ),
}


def _register_in_settings_store() -> None:
    """Declare one boolean setting per capability, in the generic store.

    Generated rather than hand-written: ten near-identical blocks would drift.
    The dependency points ONE way — this domain knows the store, the store
    knows nothing about its clients (putting the generation on the store side
    closed a domain import cycle, the same lesson as ADR-216).

    Runs at import; ``startup/registries.py`` imports this module before the
    store asserts its own completeness, so a missing capability spec is a
    boot failure rather than a silent fallback.
    """
    for spec in CAPABILITY_SPECS.values():
        SETTING_SPECS[spec.setting_key] = SettingSpec(
            key=spec.setting_key,
            # Absent means enabled: a fresh instance behaves exactly as it did
            # before any switch existed. The deployment flag still applies.
            default=True,
            decode=decode_bool,
            serialize=encode_bool,
            redis_key=f"{REDIS_KEY_CAPABILITY_PREFIX}{spec.capability.value}",
        )


_register_in_settings_store()


def deployment_allows(capability: PlatformCapability) -> bool:
    """Whether the DEPLOYMENT permits this capability at all.

    Args:
        capability: The capability to test.

    Returns:
        The environment ceiling, independent of any operator switch.
    """
    return bool(getattr(settings, CAPABILITY_SPECS[capability].env_flag, False))


async def is_capability_enabled(capability: PlatformCapability) -> bool:
    """Whether the capability is effectively available right now.

    Deployment ceiling AND operator switch. A deployment that forbids the
    capability short-circuits: there is nothing an operator could change.

    Never raises — a failing store resolves to the deployment value, which is
    the behaviour that existed before any switch was introduced.

    Args:
        capability: The capability to test.

    Returns:
        True when both bounds allow it.
    """
    if not deployment_allows(capability):
        return False
    spec = CAPABILITY_SPECS[capability]
    try:
        enabled: bool = await read_setting(spec.setting_key)
        return enabled
    except Exception as exc:  # noqa: BLE001 — a switch never breaks a request
        logger.error(
            "capability_switch_read_failed",
            capability=capability.value,
            error_type=type(exc).__name__,
        )
        return True


async def disabled_capabilities() -> frozenset[PlatformCapability]:
    """Every capability currently switched off, read in one pass.

    Every turn builds its catalogue through this, so the switches are read
    TOGETHER — one cache ``MGET``, one query for what the cache does not hold
    (:func:`read_settings`) — where one read per capability, each opening its
    own database session for a switch nobody ever wrote, held the pool at its
    ceiling. Same verdict per capability as :func:`is_capability_enabled`:
    the deployment ceiling first, then the operator's switch.

    Returns:
        The disabled set. A failed settings read preserves the deployment
        ceiling, like the single-capability reader; operator switches fall
        back to their default enabled state.
    """
    forbidden = frozenset(
        capability for capability in CAPABILITY_SPECS if not deployment_allows(capability)
    )
    try:
        switchable = [capability for capability in CAPABILITY_SPECS if capability not in forbidden]
        switches = await read_settings(
            [CAPABILITY_SPECS[capability].setting_key for capability in switchable]
        )
        return frozenset(
            capability
            for capability in CAPABILITY_SPECS
            if capability not in switchable
            or not switches[CAPABILITY_SPECS[capability].setting_key]
        )
    except Exception as exc:  # noqa: BLE001 — never break planning
        logger.error("capability_states_read_failed", error_type=type(exc).__name__)
        return forbidden


def disabled_agent_names(disabled: frozenset[PlatformCapability]) -> frozenset[str]:
    """Agent names to hide, given the set of disabled capabilities.

    Args:
        disabled: Capabilities currently off.

    Returns:
        The union of their declared agents.
    """
    return frozenset(
        agent for capability in disabled for agent in CAPABILITY_SPECS[capability].agents
    )


def capabilities_for_tool(
    name: str, agent: str, binding_unit: str | None
) -> frozenset[PlatformCapability]:
    """Derive native ownership for both catalogue filtering and fresh admission.

    Args:
        name: Canonical registered tool name.
        agent: Its declared owner.
        binding_unit: Its declared group, if any.

    Returns:
        Every capability whose declaration governs this tool.
    """
    return frozenset(
        capability
        for capability, spec in CAPABILITY_SPECS.items()
        if name in spec.tools or agent in spec.agents or binding_unit in spec.binding_units
    )


def disabled_tool_names(
    disabled: frozenset[PlatformCapability] | set[PlatformCapability],
) -> set[str]:
    """Tool names to hide for capabilities that own NO agent (B7).

    The agent walk covers every capability with an agent of its own; these two
    have none, so their tools would stay in the planner catalogue while the
    switch refused them at call time.

    Args:
        disabled: Capabilities currently off.

    Returns:
        The union of their directly declared tools.
    """
    return {tool for capability in disabled for tool in CAPABILITY_SPECS[capability].tools}
