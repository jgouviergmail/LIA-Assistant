"""What LIA can actually do for this account, in one read.

The starter checklist detects seven capabilities CLIENT-side, through seven
hooks. That is fine for seven items on a card the reader dismisses once. It is
not fine for a living map of everything the assistant can do: a dozen requests
fired at mount, a dozen loading states, and a dozen chances for one of them to
disagree with another about whether voice is on.

So this reads them server-side, in one pass: independent probes run ONE AT A
TIME, each on its own session, and every probe fails SOFT — a capability whose
probe raised is reported as not-ready rather than taking the page down. A map
that refuses to draw because one node could not be counted is worse than a map
with one dim node.

They used to be gathered. Measured 2026-09-10, that held EIGHTEEN session
contexts at the same instant against a pool of 20 plus 10 overflow, so one page
load took most of it; sequentially the same eighteen indexed counts cost 21 ms
instead of 10 and hold one session. « For a handful of indexed queries, a plain
sequential loop is fine and simpler » — the rule this module was breaking.

Three states, and the difference between the last two is the whole point:

- **unavailable** — the instance disabled the subsystem. It is not offered at
  all (gate-keeper, ADR-061): a control the product cannot honour is worse
  than an absent one;
- **dormant** — available, nothing set up. It carries the ONE next step;
- **live** — genuinely usable, with what makes it so (a count, a name).

No level, no experience points, no comparison with anyone. "Three connectors
linked" is a fact about this account; "you are 62 % complete" is a score, and
a score invites a competition nobody asked to enter.

## Availability is the effective one, not the deployment's

Since the capability switches (ADR-216 family), an administrator can turn image
generation, documents, MCP, telephony… off at runtime, inside the deployment's
ceiling. Reading the raw ``settings.*_enabled`` flag would let the map announce
as available something the operator switched off an hour ago. The set of
disabled capabilities is therefore read ONCE per request and composed in.

## The map may not fall behind the product

Nodes are declared in tables, and ``PLATFORM_CAPABILITY_NODES`` +
``CAPABILITIES_OFF_THE_MAP`` **partition** the ``PlatformCapability`` enum —
asserted at import, so a capability added without deciding its fate on the map
is a boot failure, not a silent omission (ADR-085 doctrine). Between v1.30.5
and v1.30.9 the product gained document generation, plugins and habits while
the map kept describing an older assistant; that class of drift is what the
assert closes.
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import func, select

from src.core.config import settings
from src.domains.feature_switches.registry import PlatformCapability, disabled_capabilities
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:  # pragma: no cover - typing only, breaks an import cycle
    from src.domains.users.models import User

logger = get_logger(__name__)


@dataclass(frozen=True)
class CapabilityProbe:
    """One node of the map, as the service resolved it.

    Attributes:
        key: Stable identifier — the client resolves its label from it, so a
            new capability never surfaces as a raw i18n key.
        available: Whether this instance offers the subsystem at all.
        active: Whether the account can actually use it right now.
        detail: A COUNT the reader can verify, when there is one. Never a
            score: "3 connectors" is a fact, "62 %" is a competition.
    """

    key: str
    available: bool
    active: bool
    detail: int | None = None


@dataclass(frozen=True)
class _CountedNode:
    """A capability whose liveness is "this account owns at least one".

    Attributes:
        key: The map node it draws.
        load_model: Imports and returns the mapped class. A callable rather
            than the class itself: these imports are deferred on purpose, so
            the domain graph keeps no edge from capabilities to every domain.
        capability: The platform switch bounding it, when it has one — the
            deployment ceiling AND the operator's switch, composed.
        env_flag: A plain settings flag, for subsystems with no switch.
        load_filters: Extra equality filters narrowing what counts, resolved
            at call time for the same reason ``load_model`` is — a filter
            value often comes from an enum living in that domain.
        count_with: Counts through a REPOSITORY instead of a plain table
            count, for a capability whose "what counts" rule lives there
            (peers: accepted, either direction). Re-expressing such a rule as
            a filter here would make this module a second authority on it
            (ADR-185). Mutually exclusive with ``load_model``.
    """

    key: str
    load_model: Callable[[], Any] | None = None
    capability: PlatformCapability | None = None
    env_flag: str | None = None
    load_filters: Callable[[], Mapping[str, Any]] | None = None
    count_with: Callable[[UUID], Awaitable[int]] | None = None


# Deliberately NOT nodes (audited 2026-08-20, evolution program): the
# activity timeline and the proposals inbox are WINDOWS over other nodes'
# state (proactivity, habits, journals, relations) — a node for them would
# re-count what those nodes already count, making the map a second
# authority on the same figures (ADR-185). The briefing readout rides the
# "voice" switch; procedural memories ride the "memory" tally.
COUNTED_NODES: tuple[_CountedNode, ...] = (
    _CountedNode(
        "news",
        lambda: _import("news.models", "NewsSubscription"),
        capability=PlatformCapability.NEWS,
    ),
    _CountedNode(
        "sms", lambda: _import("sms.models", "SmsMessage"), capability=PlatformCapability.SMS
    ),
    # A connector its provider refused stays in the table until the person connects it
    # again: only what LIA can use counts, as for the « live » and « avatar » nodes.
    _CountedNode(
        "connectors",
        lambda: _import("connectors.models", "Connector"),
        load_filters=lambda: {"status": _import("connectors.models", "ConnectorStatus").ACTIVE},
    ),
    _CountedNode(
        "memory",
        lambda: _import("memories.models", "Memory"),
        capability=PlatformCapability.MEMORY,
        # ADR-235: invalidated memories stay in the table (supersession
        # trail) — the node counts the ACTIVE set, the figure the panel shows.
        load_filters=lambda: {"invalidated_at": None},
    ),
    _CountedNode(
        "interests",
        lambda: _import("interests.models", "UserInterest"),
        capability=PlatformCapability.INTERESTS,
        load_filters=lambda: {"status": _import("interests.models", "InterestStatus").ACTIVE.value},
    ),
    _CountedNode("routines", lambda: _import("scheduled_actions.models", "ScheduledAction")),
    # Measured 2026-09-10: this node was keyed « relations » and labelled
    # « Relationships » while it counted OPEN LOOPS — a reader was told they had
    # N relationships when the figure was N unfinished threads. The key now says
    # what it counts; « relations » becomes a switch node below, because the
    # Relations page is a LENS over contacts and messages with no rows of its
    # own, and inventing a count there is exactly what ADR-185 forbids.
    _CountedNode(
        "open_loops",
        lambda: _import("open_loops.models", "OpenLoop"),
        capability=PlatformCapability.OPEN_LOOPS,
    ),
    # The board (ADR-276). Counted through the predicate that OWNS « on this
    # person's board » — owner OR holder — rather than by re-expressing it
    # here: the ticket table carries `owner_user_id`, not `user_id`, and a
    # second reading of that rule would eventually disagree with the board it
    # describes (ADR-185).
    _CountedNode(
        "workboard",
        capability=PlatformCapability.WORKBOARD,
        count_with=lambda uid: _count_workboard(uid),
    ),
    # Reminders: discrete and chat-created, but a person who set twelve of them
    # has a number worth seeing.
    _CountedNode("reminders", lambda: _import("reminders.models", "Reminder")),
    # What LIA produced and the person kept (ADR-279). The gallery is not gated
    # on uploads, and neither is this tally.
    _CountedNode("generated_files", count_with=lambda uid: _count_generated_files(uid)),
    # The answers the person kept out of their conversations (ADR-282): a
    # record of its own, counted exactly, next to the files in the same tab.
    _CountedNode(
        "bookmarks",
        lambda: _import("bookmarks.models", "MessageBookmark"),
        capability=PlatformCapability.BOOKMARKS,
    ),
    _CountedNode(
        "journals",
        lambda: _import("journals.models", "JournalEntry"),
        capability=PlatformCapability.JOURNALS,
    ),
    _CountedNode(
        "spaces",
        lambda: _import("rag_spaces.models", "RAGSpace"),
        capability=PlatformCapability.RAG_SPACES,
    ),
    _CountedNode(
        "channels",
        lambda: _import("channels.models", "UserChannelBinding"),
        capability=PlatformCapability.CHANNELS,
    ),
    # The ntfy topics LIA publishes to (ADR-391): a way to be reached, set up per account
    # beside the devices — counted while active, the figure the settings show.
    _CountedNode(
        "ntfy",
        lambda: _import("notifications.models", "NtfySubscription"),
        capability=PlatformCapability.NTFY,
        load_filters=lambda: {"is_active": True},
    ),
    # The personal keys of the person's own devices (spec 2026-11-29), counted while they hold.
    # The API keys alone: the node is the « External access (API) » section's card, and an
    # Audio Direct key (ADR-424) is listed in a section of its own.
    _CountedNode(
        "external_access",
        lambda: _import("external_access.models", "ExternalAccessGrant"),
        capability=PlatformCapability.EXTERNAL_ACCESS,
        load_filters=lambda: {
            "revoked_at": None,
            "kind": _import("external_access.vocabulary", "CredentialKind").PERSONAL_KEY.value,
        },
    ),
    _CountedNode(
        "skills",
        lambda: _import("skills.models", "UserSkillState"),
        capability=PlatformCapability.SKILLS,
    ),
    # Agent Plugins (ADR-225) — shipped v1.30.7, absent from the map until
    # 2026-08-18. No platform switch of its own: plugins carry skills and MCP
    # servers, each already switchable.
    _CountedNode(
        "plugins", lambda: _import("plugins.models", "UserPlugin"), env_flag="plugins_enabled"
    ),
    # Learned habits (ADR-214) — shipped v1.28.0, same omission.
    _CountedNode(
        "habits",
        lambda: _import("habits.models", "UserHabit"),
        capability=PlatformCapability.HABITS,
    ),
    _CountedNode(
        "mcp_servers",
        lambda: _import("user_mcp.models", "UserMCPServer"),
        capability=PlatformCapability.MCP,
    ),
    _CountedNode(
        "telephony",
        lambda: _import("telephony.models", "PhoneCall"),
        capability=PlatformCapability.TELEPHONY,
    ),
    # Meeting recordings & minutes (ADR-258): every recording the account made,
    # whatever its outcome — the tally is what the reader has to look back on.
    _CountedNode(
        "meetings",
        lambda: _import("meetings.models", "Meeting"),
        capability=PlatformCapability.MEETINGS,
    ),
    # Counted through the repository that owns the "accepted, either
    # direction" rule rather than by re-expressing it here.
    _CountedNode(
        "peers", capability=PlatformCapability.PEERS, count_with=lambda uid: _count_peers(uid)
    ),
    # The thresholds a person set on their places' weather (2026-11-20): what the
    # alerts' settings list, counted exactly.
    _CountedNode(
        "weather_alerts",
        lambda: _import("weather_alerts.models", "WeatherAlertRule"),
        capability=PlatformCapability.WEATHER_ALERTS,
    ),
    # The Media section (lot G): the films a person keeps to watch, counted exactly.
    _CountedNode(
        "media",
        lambda: _import("media.models", "MediaWatchlistItem"),
        capability=PlatformCapability.MEDIA,
    ),
)

#: Capabilities the account switches on rather than fills: they carry no tally,
#: so they publish ``detail=None`` and the client says "Active" rather than
#: inventing "Active — 0 items" (ADR-185).
SWITCH_NODE_KEYS: tuple[str, ...] = (
    "voice",
    "proactivity",
    "proactive_discussions",
    "personality",
    "images",
    "documents",
    # The Relations page is a LENS over contacts and messages: it owns no rows,
    # so it has nothing exact to count and says « Active » instead of inventing
    # a number (ADR-185). What an operator switches here is the dated synthesis
    # LIA writes about each relationship (ADR-269).
    "relations",
    # The live voice mode (ADR-299): a session is a moment, not a record — the
    # node says whether the person can open one (a live connector is active).
    "live",
    "avatar",
    # The personal radio (ADR-324): a session is a moment too, and nothing is
    # set up before the first one — the node is live as soon as the instance
    # offers it, and its destination is the radio's settings.
    "radio",
    # The inbox analysis (2026-11-24): turned on by the person above the Tools'
    # mailbox, where the analysed mails are shown — its rows follow the inbox and
    # leave with it, so a tally would count the mailbox, not a thing set up.
    "mail_analysis",
)

#: Every node key the payload can carry. The client must be able to name each.
MAP_NODE_KEYS: frozenset[str] = frozenset(
    [node.key for node in COUNTED_NODES] + list(SWITCH_NODE_KEYS)
)

#: Which map node a platform capability draws. Several capabilities may share
#: one node (speech-to-text and text-to-speech are both "voice" to a reader).
PLATFORM_CAPABILITY_NODES: dict[PlatformCapability, str] = {
    PlatformCapability.STT: "voice",
    PlatformCapability.TTS: "voice",
    PlatformCapability.IMAGE_GENERATION: "images",
    PlatformCapability.DOCUMENT_GENERATION: "documents",
    PlatformCapability.RAG_SPACES: "spaces",
    PlatformCapability.SKILLS: "skills",
    PlatformCapability.MCP: "mcp_servers",
    PlatformCapability.TELEPHONY: "telephony",
    PlatformCapability.MEETINGS: "meetings",
    PlatformCapability.SMS: "sms",
    # B7 — the thirteen. Most ride a node the map already drew; the board and
    # the open loops get their own, and two are ambient.
    PlatformCapability.WORKBOARD: "workboard",
    PlatformCapability.JOURNALS: "journals",
    PlatformCapability.HABITS: "habits",
    PlatformCapability.HEARTBEAT: "proactivity",
    PlatformCapability.PROACTIVE_DISCUSSIONS: "proactive_discussions",
    PlatformCapability.PEERS: "peers",
    PlatformCapability.PSYCHE: "personality",
    PlatformCapability.CHANNELS: "channels",
    PlatformCapability.NTFY: "ntfy",
    PlatformCapability.EXTERNAL_ACCESS: "external_access",
    PlatformCapability.OPEN_LOOPS: "open_loops",
    PlatformCapability.MEMORY: "memory",
    PlatformCapability.INTERESTS: "interests",
    PlatformCapability.RELATION_DEBRIEF: "relations",
    PlatformCapability.BOOKMARKS: "bookmarks",
    PlatformCapability.LIVE: "live",
    PlatformCapability.AVATAR: "avatar",
    PlatformCapability.RADIO: "radio",
    PlatformCapability.WEATHER_ALERTS: "weather_alerts",
    PlatformCapability.MAIL_ANALYSIS: "mail_analysis",
    PlatformCapability.MEDIA: "media",
    PlatformCapability.NEWS: "news",
}

#: Capabilities deliberately absent from the map, and why. The map's third
#: column is "the ONE next step"; a capability with no per-account state and
#: no destination would draw a star that never changes and links nowhere.
CAPABILITIES_OFF_THE_MAP: dict[PlatformCapability, str] = {
    PlatformCapability.NEWS_AI: (
        "An editorial option within News, whose node counts subscriptions; it owns no separate setup destination."
    ),
    PlatformCapability.MEDIA_AI: (
        "An option of the Media section, whose node counts the watch list: it keeps no "
        "per-account state of its own to count or set up."
    ),
    PlatformCapability.FEED: (
        "A window over other nodes' records, like the activity timeline (ADR-422): it owns "
        "no tally of its own — its entries only say when a card was added or removed — and "
        "a node would re-count what those nodes already count (ADR-185)."
    ),
    PlatformCapability.FOCUS: "A person's explicit timer workspace, not an assistant tool.",
    PlatformCapability.WRITING: "Private document authoring and review in the writing workspace.",
    PlatformCapability.FOCUS_COACHING: "Private opt-in workspace suggestions, not offered to chat.",
    PlatformCapability.LANGUAGE_QUARTER: "Private language immersion, outside the assistant catalogue and personal learning.",
    PlatformCapability.THEATRE: "Private fictional rehearsal workspace, never an assistant tool or personal learning source.",
    PlatformCapability.WORLD: (
        "An alternative presentation of the existing capability nodes, entered "
        "through dashboard navigation. Home layout is cosmetic; it does not "
        "add an assistant capability or a second configuration of those functions."
    ),
    PlatformCapability.APPLICATION_TOOLS: (
        "Ambient: conversation can inspect and manage existing application "
        "surfaces, with no separate per-account setup or count."
    ),
    PlatformCapability.ATTACHMENTS: (
        "Ambient: the paperclip is either in the composer or not. Nothing to "
        "set up, nothing to count, and no settings section to send anyone to."
    ),
    PlatformCapability.WEB_SEARCH: (
        "Ambient: the assistant reaches the web when a question needs it. No "
        "per-account state, so the star could only ever be lit."
    ),
    PlatformCapability.BROWSER: (
        "Ambient, same as web search: an ability the planner uses on its own, "
        "with nothing for the reader to configure or verify."
    ),
    PlatformCapability.SUB_AGENTS: (
        "Ambient: delegation happens inside the graph, has no REST surface and "
        "no per-account state (ADR-083). A star for it could only ever be lit."
    ),
    PlatformCapability.PYTHON_SANDBOX: (
        "Ambient, and deliberately admin-only: the code a model wrote is shown "
        "in the debug panel and nowhere else (ADR-249). Nothing to set up."
    ),
    PlatformCapability.PYTHON_SANDBOX_EGRESS: (
        "Ambient like the sandbox it extends (ADR-298): the person's grants "
        "have a settings section of their own, but a star counting them would "
        "count decisions taken on cards, not a thing the person set up."
    ),
    PlatformCapability.MOMENTS: (
        "A facet of proactivity, not a thing of its own: a moment is served by "
        "the heartbeat, under its window, its quota and its cooldowns, and it "
        "is configured in the very section the 'proactivity' node already "
        "points at (ADR-281). A second node onto the same settings would tell "
        "the reader there are two things to set up where there is one."
    ),
    PlatformCapability.SMS_SENDING: (
        "A facet of the SMS archive, not a thing of its own: sending is activated in the very "
        "settings section the 'sms' node points at, and what it sends joins the archive that "
        "node already counts. A second node onto the same section would tell the reader there "
        "are two things to set up where there is one."
    ),
    PlatformCapability.EMAIL_SHARE: (
        "An act on a card, not a thing to set up: sending a file or an answer "
        "by e-mail keeps no state of its own, and the mailbox it goes through "
        "is a connector the map already counts (ADR-321). A star for it could "
        "only ever be lit."
    ),
    PlatformCapability.LIA_MAILBOX: (
        "A connector, not a thing of its own: the mailbox the person connects for LIA "
        "is one row of the connectors the map already counts, set up in the very "
        "section that node points at (spec 2026-12-23). A second node would count "
        "the same connector twice."
    ),
    PlatformCapability.RESIDENT: (
        "An administrator's instrument, not something a person sets up for their "
        "assistant: it lets an administrator declare an account lived in by a model "
        "(spec 2026-12-22). No reader of this map could ever light a star for it."
    ),
    PlatformCapability.INTERACTIVE_PAGES: (
        "An answer, not a thing to set up: a page lives in its message and its "
        "file among the documents the map already counts (ADR-370). A star for "
        "it could only ever be lit."
    ),
    PlatformCapability.SKILL_LIBRARY: (
        "A way to fill a record the map already counts: what the library "
        "installs are the person's skills, under the skills node (ADR-327). A "
        "second node would count the same skills twice."
    ),
    PlatformCapability.WORKBENCH: (
        "A door onto the connectors, whose per-account state the connector "
        "nodes already draw: the « Tools » section keeps no state of its own "
        "(ADR-369), so a star for it could only ever be lit."
    ),
    PlatformCapability.TOOL_ASSISTS: (
        "An act on the screens of the Tools, not a thing to set up: a click asks, "
        "the answer is a proposal, and nothing is kept (ADR-372). A star for it "
        "could only ever be lit."
    ),
    PlatformCapability.COMPOSIO: (
        "A platform of personal MCP servers, not a thing of its own: the toolkits it "
        "connects are personal MCP servers the MCP node already counts, and its key a "
        "connector the connector nodes already draw (ADR-413). A second node would count "
        "the same servers twice."
    ),
    PlatformCapability.ROUTINE_WEBHOOKS: (
        "A routine's third clock, not a thing of its own: a routine started by a "
        "signed call is set up in the routine's form and counted under the "
        "routines node the map already draws (ADR-386). A second node would count "
        "the same routines twice."
    ),
}


def _assert_capability_map_coverage() -> None:
    """Refuse to boot when a platform capability has no decided map fate.

    ADR-085 doctrine. The alternative is the failure this whole module now
    guards against: a feature ships and the map quietly keeps describing the
    product as it was.

    Raises:
        AssertionError: Listing the undecided or double-declared members.
    """
    mapped, excluded = set(PLATFORM_CAPABILITY_NODES), set(CAPABILITIES_OFF_THE_MAP)
    undecided = set(PlatformCapability) - mapped - excluded
    assert not undecided, (
        "PlatformCapability members with no capability-map decision: "
        + ", ".join(sorted(c.value for c in undecided))
        + " — add a node in PLATFORM_CAPABILITY_NODES or a reason in "
        "CAPABILITIES_OFF_THE_MAP."
    )
    assert not mapped & excluded, "A capability cannot be both mapped and excluded."
    unknown = {key for key in PLATFORM_CAPABILITY_NODES.values() if key not in MAP_NODE_KEYS}
    assert not unknown, f"PLATFORM_CAPABILITY_NODES points at unknown nodes: {sorted(unknown)}"


_assert_capability_map_coverage()


def _import(module: str, name: str) -> Any:
    """Import one domain model by name, at call time.

    Args:
        module: Path under ``src.domains``, e.g. ``memories.models``.
        name: Mapped class to return.

    Returns:
        The mapped class.
    """
    return getattr(importlib.import_module(f"src.domains.{module}"), name)


async def _count(model: Any, user_id: UUID, **filters: Any) -> int:
    """Count rows of one user-scoped table, on its OWN session.

    ``model`` is deliberately untyped: the helper accepts any mapped class
    carrying ``user_id``, and SQLAlchemy exposes those columns as ``Mapped[…]``
    descriptors that a ``Protocol`` cannot describe without making
    ``model.user_id == user_id`` un-typeable. The alternative — one counting
    function per table — would be ten copies of this query.

    Args:
        model: The mapped class. Must carry a ``user_id`` column.
        user_id: Owner.
        **filters: Extra equality filters.

    Returns:
        The count, or 0 when the read failed — a probe never raises, so one
        unreachable table cannot blank the whole map.
    """
    try:
        async with get_db_context() as db:
            stmt = select(func.count()).select_from(model).where(model.user_id == user_id)
            for column, value in filters.items():
                stmt = stmt.where(getattr(model, column) == value)
            return int((await db.execute(stmt)).scalar() or 0)
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.debug(
            "capability_probe_failed", model=getattr(model, "__name__", "?"), error=str(exc)
        )
        return 0


def _offers(
    capability: PlatformCapability | None,
    env_flag: str | None,
    disabled: frozenset[PlatformCapability],
) -> bool:
    """Whether this instance offers a subsystem right now.

    Args:
        capability: Its platform switch, when it has one. ``disabled`` already
            composes the deployment ceiling with the operator's switch, so
            membership answers the whole question.
        env_flag: A plain settings flag, for subsystems with no switch.
        disabled: Capabilities currently off.

    Returns:
        True when the subsystem is offered; a subsystem with neither bound is
        always offered.
    """
    if capability is not None:
        return capability not in disabled
    if env_flag is not None:
        return bool(getattr(settings, env_flag, False))
    return True


async def _counted(
    node: _CountedNode, user_id: UUID, disabled: frozenset[PlatformCapability]
) -> CapabilityProbe:
    """Resolve one counted capability.

    Args:
        node: Its declaration.
        user_id: Owner.
        disabled: Capabilities currently off.

    Returns:
        Its probe. An unavailable subsystem is never queried — the router
        drops it from the payload anyway (gate-keeper, ADR-061).
    """
    if not _offers(node.capability, node.env_flag, disabled):
        return CapabilityProbe(node.key, available=False, active=False)
    if node.count_with is not None:
        total = await node.count_with(user_id)
        return CapabilityProbe(node.key, available=True, active=total > 0, detail=total)
    try:
        assert node.load_model is not None, f"{node.key} declares no way to count"
        model = node.load_model()
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.debug("capability_model_import_failed", node=node.key, error=str(exc))
        return CapabilityProbe(node.key, available=True, active=False, detail=0)
    filters = node.load_filters() if node.load_filters else {}
    total = await _count(model, user_id, **filters)
    return CapabilityProbe(node.key, available=True, active=total > 0, detail=total)


async def _count_workboard(user_id: UUID) -> int:
    """Tickets on this person's board — owner OR holder (ADR-276).

    Args:
        user_id: Whose board.

    Returns:
        The count, or 0 when the read failed — like every other probe.
    """
    try:
        from sqlalchemy import func, select

        from src.domains.workboard.board_queries import personal_predicate
        from src.domains.workboard.models import WorkboardTicket

        async with get_db_context() as db:
            # The person's own tickets: what an administrator reads of other
            # accounts is on their board, not something they « have ».
            statement = (
                select(func.count()).select_from(WorkboardTicket).where(personal_predicate(user_id))
            )
            return int((await db.execute(statement)).scalar() or 0)
    except Exception as exc:  # noqa: BLE001 - a probe degrades, it never fails
        logger.debug("capability_probe_failed", model="workboard", error=str(exc))
        return 0


async def _count_generated_files(user_id: UUID) -> int:
    """Files LIA produced and the account still holds (ADR-279).

    Counted through the origin vocabulary that owns « what LIA produced »
    rather than by re-listing the three origins here — a second list would
    eventually disagree with the gallery it describes (ADR-185).

    Args:
        user_id: Owner.

    Returns:
        The count, or 0 when the read failed — like every other probe.
    """
    try:
        from sqlalchemy import func, select

        from src.domains.attachments.models import Attachment
        from src.domains.attachments.origin import GENERATED_ORIGINS

        async with get_db_context() as db:
            statement = select(func.count()).where(
                Attachment.user_id == user_id,
                Attachment.origin.in_([origin.value for origin in GENERATED_ORIGINS]),
            )
            return int((await db.execute(statement)).scalar() or 0)
    except Exception as exc:  # noqa: BLE001 - a probe degrades, it never fails
        logger.debug("capability_probe_failed", model="generated_files", error=str(exc))
        return 0


async def _count_peers(user_id: UUID) -> int:
    """Accepted peer connections, counted by the repository that owns the rule.

    "Accepted, either direction" lives in ``PeersRepository``; re-expressing
    it as a filter here would make this module a second authority on who is
    connected to whom (ADR-185).

    Args:
        user_id: Owner.

    Returns:
        The count, or 0 when the read failed — like every other probe.
    """
    try:
        async with get_db_context() as db:
            from src.domains.peers.repository import PeersRepository

            return len(await PeersRepository(db).list_accepted_for_user(user_id))
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.debug("capability_probe_failed", model="peers", error=str(exc))
        return 0


async def _has_live_connector(user_id: UUID) -> bool:
    """Whether the account holds an ACTIVE connector of the ``live`` category.

    Read through the connectors repository, not re-expressed as a filter
    here: which types form the category is that module's rule (ADR-185).

    Args:
        user_id: Owner.

    Returns:
        True when a session could open; False on a failed read, like every
        other probe.
    """
    try:
        async with get_db_context() as db:
            from src.domains.connectors.models import (
                CONNECTOR_FUNCTIONAL_CATEGORIES,
                ConnectorStatus,
            )
            from src.domains.connectors.repository import ConnectorRepository

            repository = ConnectorRepository(db)
            for connector_type in CONNECTOR_FUNCTIONAL_CATEGORIES["live"]:
                row = await repository.get_by_user_and_type(user_id, connector_type)
                if row is not None and row.status == ConnectorStatus.ACTIVE:
                    return True
            return False
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.debug("capability_probe_failed", model="live", error=str(exc))
        return False


async def _live_probe(user_id: UUID, disabled: frozenset[PlatformCapability]) -> CapabilityProbe:
    """The live switch node: available when the instance offers it, active when
    the person activated a live connector (ADR-299)."""
    available = _offers(PlatformCapability.LIVE, None, disabled)
    active = available and await _has_live_connector(user_id)
    return CapabilityProbe("live", available=available, active=active)


async def _avatar_probe(user_id: UUID, disabled: frozenset[PlatformCapability]) -> CapabilityProbe:
    """The personal avatar is available under its deployment/operator ceiling."""
    from src.domains.connectors.models import ConnectorStatus, ConnectorType
    from src.domains.connectors.repository import ConnectorRepository

    available = _offers(PlatformCapability.AVATAR, None, disabled)
    active = False
    if available:
        try:
            async with get_db_context() as db:
                row = await ConnectorRepository(db).get_by_user_and_type(
                    user_id, ConnectorType.SIMLI
                )
                active = row is not None and row.status == ConnectorStatus.ACTIVE
        except Exception as exc:  # noqa: BLE001 — capability probes degrade on unavailable storage
            logger.debug("capability_probe_failed", model="avatar", error_type=type(exc).__name__)
    return CapabilityProbe("avatar", available=available, active=active)


def _from_user(user: User, disabled: frozenset[PlatformCapability]) -> list[CapabilityProbe]:
    """Capabilities the USER row already answers — no query needed.

    Reading them from the authenticated row rather than re-querying keeps the
    map's answer identical to the one every other surface gives.

    Args:
        user: The authenticated user row.
        disabled: Capabilities currently off.

    Returns:
        One probe per switch-shaped capability, each with ``detail=None``:
        they are switches, not collections, and "Active — 0 items" would read
        as an empty capability rather than as one with nothing to count.
    """
    speech = _offers(PlatformCapability.STT, None, disabled) or _offers(
        PlatformCapability.TTS, None, disabled
    )
    images = _offers(PlatformCapability.IMAGE_GENERATION, None, disabled)
    documents = _offers(PlatformCapability.DOCUMENT_GENERATION, None, disabled)
    heartbeat = _offers(PlatformCapability.HEARTBEAT, None, disabled)
    psyche = _offers(PlatformCapability.PSYCHE, None, disabled)
    debrief = _offers(PlatformCapability.RELATION_DEBRIEF, None, disabled)
    radio = _offers(PlatformCapability.RADIO, None, disabled)
    return [
        CapabilityProbe(
            "voice",
            available=speech,
            active=speech and (user.voice_enabled or user.voice_mode_enabled),
        ),
        # Read through the capability rather than the raw flag since B7: an
        # operator who switched proactivity off an hour ago must not see the
        # map announce it as available.
        CapabilityProbe(
            "proactivity",
            available=heartbeat,
            active=heartbeat and user.heartbeat_enabled,
        ),
        CapabilityProbe(
            "personality",
            available=psyche,
            active=psyche and user.personality_id is not None,
        ),
        # The Relations page is a LENS over contacts and messages: it owns no
        # rows, so it has nothing exact to count (ADR-185). What an operator
        # switches is the dated synthesis LIA writes (ADR-269), and what a
        # person switches is on the page itself — hence a switch node whose
        # « active » is its availability.
        CapabilityProbe("relations", available=debrief, active=debrief),
        # Image generation is an explicit per-account opt-in; document
        # generation has none — an instance that offers it offers it to
        # everyone, so the node is live as soon as it is available. Claiming a
        # dormant state would send the reader looking for a switch that does
        # not exist.
        CapabilityProbe(
            "images",
            available=images,
            active=images and bool(getattr(user, "image_generation_enabled", False)),
        ),
        CapabilityProbe("documents", available=documents, active=documents),
        # Nothing to set up before a first session: available is usable.
        CapabilityProbe("radio", available=radio, active=radio),
    ]


async def _probe(
    node: _CountedNode, user_id: UUID, disabled: frozenset[PlatformCapability]
) -> CapabilityProbe:
    """One counted probe, which never raises.

    The module promises every probe fails SOFT. That held only because each
    counting helper happened to carry its own ``try``: a helper written without
    one would have taken the whole page down, since the gather this replaced
    ran with ``return_exceptions=False``. The guarantee now lives where the
    promise is written.

    A failed read is reported as AVAILABLE and not active — never as
    unavailable, which is the word for « the instance disabled it » and would
    tell a reader the feature is off.

    Args:
        node: Its declaration.
        user_id: Owner.
        disabled: Capabilities currently off.

    Returns:
        Its probe.
    """
    try:
        return await _counted(node, user_id, disabled)
    except Exception as exc:  # noqa: BLE001 - a probe degrades, it never fails
        logger.debug("capability_probe_failed", node=node.key, error=str(exc))
        return CapabilityProbe(node.key, available=True, active=False, detail=0)


async def resolve_capabilities(user: User) -> list[CapabilityProbe]:
    """Every capability of the map, resolved in one pass.

    Args:
        user: The authenticated user row.

    Returns:
        One probe per capability, in a STABLE order — the map's layout is
        deterministic, so the same account draws the same picture twice.
    """
    user_id: UUID = user.id
    # One read for every switch, before any probe: the alternative is a Redis
    # round-trip per capability on a page-load path.
    disabled = await disabled_capabilities()
    # A LOOP, not a gather. Measured on 2026-09-10 with an instrumented session
    # context: gathering the counted probes held EIGHTEEN sessions open at the
    # same instant, against a pool of `database_pool_size` 20 plus
    # `database_max_overflow` 10 — one page load took most of it and a second
    # reader queued on the pool timeout. Sequentially the same eighteen indexed
    # counts cost 21 ms instead of 10 and hold ONE session: eleven milliseconds
    # buys back seventeen, on a page that already costs hundreds. This is the
    # codebase's own rule — « for a handful of indexed queries, a plain
    # sequential loop is fine and simpler ».
    probes = [await _probe(node, user_id, disabled) for node in COUNTED_NODES]
    return [
        *probes,
        *_from_user(user, disabled),
        await _discussion_probe(user_id, disabled),
        await _live_probe(user_id, disabled),
        await _avatar_probe(user_id, disabled),
        await _mail_analysis_probe(user_id, disabled),
    ]


async def _mail_analysis_probe(
    owner: UUID, disabled: frozenset[PlatformCapability]
) -> CapabilityProbe:
    """The inbox analysis' switch node: offered by the instance, turned on by the person."""
    available = _offers(PlatformCapability.MAIL_ANALYSIS, None, disabled)
    if not available:
        return CapabilityProbe("mail_analysis", available=False, active=False)
    try:
        model = _import("mail_analysis.models", "MailAnalysisPreferences")
        async with get_db_context() as db:
            enabled = bool(await db.scalar(select(model.enabled).where(model.user_id == owner)))
    except Exception as exc:  # noqa: BLE001 — a probe degrades, it never fails
        logger.debug("capability_probe_failed", node="mail_analysis", error_type=type(exc).__name__)
        enabled = False
    return CapabilityProbe("mail_analysis", available=True, active=enabled)


async def _discussion_probe(
    owner: UUID, disabled: frozenset[PlatformCapability]
) -> CapabilityProbe:
    available = _offers(PlatformCapability.PROACTIVE_DISCUSSIONS, None, disabled)
    if not available:
        return CapabilityProbe("proactive_discussions", available=False, active=False)
    try:
        model = _import("proactive_discussions.models", "DiscussionPreference")
        async with get_db_context() as db:
            enabled = bool(await db.scalar(select(model.enabled).where(model.user_id == owner)))
    except Exception as exc:
        logger.debug(
            "capability_probe_failed", node="proactive_discussions", error_type=type(exc).__name__
        )
        enabled = False
    funded = all(
        value is not None
        for value in (
            settings.discussion_owner_daily_budget_usd,
            settings.discussion_instance_daily_budget_usd,
            settings.discussion_run_budget_usd,
        )
    )
    return CapabilityProbe("proactive_discussions", available=True, active=enabled and funded)
