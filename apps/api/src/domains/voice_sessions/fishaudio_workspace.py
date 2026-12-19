"""LIA's tools and published configuration on a Fish Audio agent (ADR-393).

ONE door for every voice surface that runs on a Fish Audio agent — the live
session's CLIENT tools today, the phone's WEBHOOK tools beside them. It is the
Fish Audio binding of the vendor-neutral algorithm (``tool_sets``), plus what
that vendor alone asks of LIA: an agent runs its last PUBLISHED version, so
what a conversation needs must be published before it opens.

Three rules, each paid for by a measurement (2026-11-18, the real API):

- **The workspace is read by id.** A listing row is a summary without the
  tool's parameters, and two tools may share a name: a recorded set is held
  against one ``GET`` per tool, a 404 being a tool the workspace lost.
- **A publication is one atomic call, made only when needed.** The version
  sessions run today is read first; when it already holds what LIA needs,
  nothing is written and the draft is not even read. Otherwise the draft is
  patched AND published in one vendor call (``publish`` with a ``config``),
  pinned to the draft that was read (``expected_config_hash``).
- **LIA never publishes what the person did not decide to publish.** A
  publication ships the WHOLE draft: when the draft differs from the live
  version before LIA touched it, the person has edits of their own pending, and
  the start is refused in words they can act on
  (:class:`FishAudioAgentNotReady`) rather than shipped for them. An agent
  never published is theirs to publish, too.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

import structlog

from src.core.constants import (
    FISHAUDIO_AGENT_TOOL_READ_CONCURRENCY,
    FISHAUDIO_AGENT_VERSION_TITLE,
)
from src.domains.voice_sessions import tool_sets
from src.domains.voice_sessions.tool_sets import (
    RepairSurface,
    SetRepair,
    ToolRelease,
    ToolSetVendor,
)
from src.infrastructure.llm.providers.fishaudio_agents import (
    FISHAUDIO_AGENTS_FAILURES,
    FishAudioAgentsClient,
    FishAudioAgentsError,
)
from src.infrastructure.observability.metrics_live import live_agent_tools_repaired_total

logger = structlog.get_logger(__name__)


def _served_back(body: dict[str, Any]) -> dict[str, Any]:
    """The part of a body the workspace serves back, to hold a tool against.

    A body travels flat, and the workspace serves every field of it back as
    sent — but for a header's VALUE: measured 2026-11-18, the value of a header
    LIA writes (the phone tools' call-back token) is write-only and comes back
    ``null`` beside ``has_secret: true``. So a header is held by its name, its
    kind and the fact that a secret is stored; a rotated token is a new
    fingerprint of the set, never a difference read here.
    """
    headers = body.get("headers")
    if not isinstance(headers, list):
        return body
    return {
        **body,
        "headers": [
            {"name": header.get("name"), "kind": header.get("kind"), "has_secret": True}
            for header in headers
            if isinstance(header, dict)
        ],
    }


#: How Fish Audio's tool sets read (:func:`_served_back`).
FISHAUDIO_TOOL_SETS: Final = ToolSetVendor(
    failures=FISHAUDIO_AGENTS_FAILURES, sent_config=_served_back
)
#: Why the person's agent cannot be prepared: never published, or carrying
#: edits of their own that a publication would ship.
AgentNotReadyReason = Literal["unpublished", "draft_pending"]
#: The vendor's own code for a draft that moved since it was read.
_DRAFT_CHANGED: Final = "draft_changed"
#: What a tool of the browser's kind is filed as in the workspace.
_CLIENT_TOOL: Final = "client"

#: What a conversation needs of the version it will run: the partial
#: configuration to publish, or None when that version already holds it.
Requirements = Callable[[dict[str, Any]], dict[str, Any] | None]


class FishAudioAgentNotReady(Exception):
    """The agent cannot be prepared, for a reason the PERSON settles on the vendor's portal."""

    def __init__(self, reason: AgentNotReadyReason) -> None:
        super().__init__(f"fish audio agent not ready: {reason}")
        self.reason: AgentNotReadyReason = reason


@dataclass(frozen=True, slots=True)
class HeldSet:
    """A set as the workspace now holds it.

    Attributes:
        ids: The set's tool ids, in the bodies' order.
        created: The ids this call created — the caller removes them if what
            follows is refused, their metadata being stored only afterwards.
    """

    ids: list[str]
    created: list[str]
    #: The recorded ids rewritten in place: their stamp is no longer the one read.
    rewritten: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RecordedTools:
    """A recorded set as the workspace serves it, and the stamps that vouch for it.

    Attributes:
        served: What the workspace serves for each tool, by id — a tool its
            stamp vouches for is the body LIA verified, as the workspace serves it.
        stamps: Each tool's ``updated_at``: read in full, or vouched for.
    """

    served: dict[str, dict[str, Any]]
    stamps: dict[str, str]


async def read_recorded(
    client: FishAudioAgentsClient,
    recorded: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    known: Mapping[str, str],
) -> RecordedTools:
    """A recorded set as the workspace serves it, read in full only where it may have changed.

    Measured 2026-12-17 on the owner's workspace (a throwaway tool): the listing
    carries each tool's ``updated_at``, the very stamp its entity serves, and ANY
    rewrite moves it — an identical one, as the portal's save, included. A tool
    whose listed stamp is the one recorded when it was last read in full and held
    LIA's body has not been touched since: it is not read again (one listing, not
    74 reads, at every Live direct opening). Every other tool is read by id — a
    tool the listing does not show included, so a listing never declares a tool
    lost. With nothing recorded, every tool is read, as before.

    Args:
        client: The vendor client on the person's key.
        recorded: The set's recorded ids, aligned with ``bodies``.
        bodies: What LIA sends for each tool today.
        known: The stamps recorded when each tool was last read in full.

    Raises:
        FishAudioAgentsError: On a vendor refusal.
        httpx.RequestError: When a read got no answer.
    """
    trusted: set[str] = set()
    if known:
        listed = {row.get("tool_id"): row.get("updated_at") for row in await client.list_tools()}
        trusted = {
            tool_id
            for tool_id in recorded
            if known.get(tool_id) is not None and listed.get(tool_id) == known.get(tool_id)
        }
    served = await read_tools(client, [tool_id for tool_id in recorded if tool_id not in trusted])
    stamps = {
        tool_id: stamp
        for tool_id, tool in served.items()
        if isinstance(stamp := tool.get("updated_at"), str)
    }
    for tool_id, body in zip(recorded, bodies, strict=True):
        if tool_id in trusted:
            served[tool_id] = _served_back(body)
            stamps[tool_id] = known[tool_id]
    logger.info(
        "fishaudio_recorded_tools_read", tool_count=len(recorded), vouched_by_stamp=len(trusted)
    )
    return RecordedTools(served=served, stamps=stamps)


def kept_stamps(
    previous: Mapping[str, object],
    seen: Mapping[str, str],
    recorded: Iterable[str],
    rewritten: Iterable[str],
) -> dict[str, str]:
    """The stamps a connector keeps after an opening — a NEW dict (the JSONB rule).

    This opening's over the earlier ones, for the tools still recorded; none for a
    tool LIA just rewrote, whose stamp moved with the rewrite (it is read in full
    at the next opening, and stamped then).
    """
    keep = set(recorded) - set(rewritten)
    earlier = {tool_id: stamp for tool_id, stamp in previous.items() if isinstance(stamp, str)}
    return {tool_id: stamp for tool_id, stamp in {**earlier, **seen}.items() if tool_id in keep}


def _mapping(value: object) -> dict[str, Any]:
    """The value as a mapping, or an empty one."""
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True, slots=True)
class PublishedAgent:
    """The version of an agent conversations run today.

    Attributes:
        config_hash: The vendor's hash of that version's configuration.
        config: The configuration itself.
    """

    config_hash: str
    config: dict[str, Any]

    @property
    def tool_ids(self) -> list[str]:
        """The tools that version carries, in its order."""
        return tool_ids_of(self.config)


def tool_ids_of(config: dict[str, Any]) -> list[str]:
    """The tool ids a configuration names (``tools.tool_ids``), in its order."""
    ids = _mapping(config.get("tools")).get("tool_ids")
    return [tool_id for tool_id in ids or [] if isinstance(tool_id, str)]


async def read_tools(
    client: FishAudioAgentsClient, tool_ids: Sequence[str]
) -> dict[str, dict[str, Any]]:
    """What the workspace serves for each tool, by id; a tool it lost is absent.

    Raises:
        FishAudioAgentsError: On a vendor refusal other than « not found ».
        httpx.RequestError: When a read got no answer.
    """
    served: dict[str, dict[str, Any]] = {}

    def _read(tool_id: str) -> Callable[[], Any]:
        async def _call() -> None:
            tool = await client.get_tool(tool_id)
            if tool is not None:
                served[tool_id] = tool

        return _call

    await tool_sets.bounded_all(
        [_read(tool_id) for tool_id in dict.fromkeys(tool_ids)],
        failures=FISHAUDIO_TOOL_SETS.failures,
        limit=FISHAUDIO_AGENT_TOOL_READ_CONCURRENCY,
    )
    return served


async def adopted_set(
    client: FishAudioAgentsClient,
    attached: Sequence[str],
    recorded: Sequence[str] | None,
    bodies: Sequence[dict[str, Any]],
    *,
    surface: RepairSurface,
) -> HeldSet | None:
    """The set the agent's running version already carries, when it is the one LIA would send.

    A sibling connector on the same workspace publishes the very bodies this one
    would create (:func:`tool_sets.carries`): its tools are recorded here too,
    and nothing is created, published or released for them. The connector's own
    recorded set is not this function's: the ordinary holding verifies it.

    Args:
        client: The vendor client on the person's key.
        attached: The tool ids the version sessions run today names.
        recorded: The ids the connector remembers for this set, or None.
        bodies: What LIA sends for each tool today, in the set's order.
        surface: The voice surface the set serves.

    Returns:
        The carried set, or None when the agent carries another one — or when
        its tools could not be read.
    """
    if not attached or len(attached) != len(bodies) or list(attached) == list(recorded or ()):
        return None
    try:
        served = await read_tools(client, attached)
    except FISHAUDIO_TOOL_SETS.failures as error:
        # An economy is best effort: tools that cannot be read adopt nothing, and
        # the start goes on as it did before adoption existed.
        logger.warning("fishaudio_tool_adoption_skipped", error_type=type(error).__name__)
        return None
    if not tool_sets.carries(attached, bodies, served, vendor=FISHAUDIO_TOOL_SETS):
        return None
    logger.info("fishaudio_tool_set_adopted", surface=surface, tool_count=len(attached))
    return HeldSet(ids=list(attached), created=[])


async def hold_set(
    client: FishAudioAgentsClient,
    recorded: Sequence[str] | None,
    bodies: Sequence[dict[str, Any]],
    *,
    surface: RepairSurface,
    served: dict[str, dict[str, Any]] | None = None,
) -> HeldSet:
    """The set a conversation needs, exactly as LIA sends it, in the workspace.

    A set never recorded (or recorded under another shape) is created whole —
    exact by construction. A recorded one is held against what the workspace
    serves today: a tool edited on the portal is rewritten in place, a lost one
    re-created in its position (owner decision 2026-11-11: never an agent with
    tools out of date or incomplete); a workspace that cannot be read refuses.

    Args:
        client: The vendor client on the person's key.
        recorded: The ids the connector remembers for this set, or None.
        bodies: What LIA sends for each tool today, in the set's order.
        surface: The voice surface the set serves, for the repair count.
        served: The recorded tools as the workspace served them moments ago
            (:func:`read_opening`), or None to read them here.

    Returns:
        The set, and what this call created.

    Raises:
        FishAudioAgentsError: The first refusal, nothing created left behind.
        httpx.RequestError: The first request that got no answer, likewise.
    """
    verified = repaired_set(recorded, bodies)
    if verified is None:
        created = await tool_sets.create_tools(client, bodies, vendor=FISHAUDIO_TOOL_SETS)
        logger.info("fishaudio_tools_created", surface=surface, tool_count=len(created))
        return HeldSet(ids=created, created=created)
    repair = await repair_recorded_set(client, verified, bodies, surface=surface, served=served)
    return HeldSet(
        ids=list(repair.ids), created=list(repair.recreated), rewritten=list(repair.rewritten)
    )


def repaired_set(
    recorded: Sequence[str] | None, bodies: Sequence[dict[str, Any]]
) -> Sequence[str] | None:
    """The recorded set :func:`hold_set` verifies tool by tool, or None when it creates a set.

    A set never recorded, or recorded under another shape, is created whole;
    only one of the shape LIA sends is read and repaired. The opening reads that
    very set ahead (:func:`read_opening`) by this one rule.
    """
    return recorded if recorded is not None and len(recorded) == len(bodies) else None


async def repair_recorded_set(
    client: FishAudioAgentsClient,
    recorded: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    *,
    surface: RepairSurface,
    served: dict[str, dict[str, Any]] | None = None,
) -> SetRepair:
    """Hold a recorded set against what the workspace serves today, tool by tool.

    A tool edited on the portal is rewritten in place, a lost one re-created in
    its position; what the repair did is counted and logged.

    Args:
        client: The vendor client on the person's key.
        recorded: The set's recorded ids, aligned with ``bodies``.
        bodies: What LIA sends for each tool today.
        surface: The voice surface the set serves, for the repair count.
        served: The recorded tools as the workspace served them moments ago,
            or None to read them here.

    Returns:
        The repaired set.

    Raises:
        ValueError: When ``recorded`` and ``bodies`` are not aligned.
        FishAudioAgentsError: The first refusal, nothing created left behind.
        httpx.RequestError: The first request that got no answer, likewise.
    """
    if served is None:
        served = await read_tools(client, recorded)
    repair = await tool_sets.repair_set(
        client, recorded, bodies, served, vendor=FISHAUDIO_TOOL_SETS
    )
    lost, drifted = len(repair.recreated), len(repair.rewritten)
    if lost or drifted:
        live_agent_tools_repaired_total.labels(surface=surface, reason="lost").inc(lost)
        live_agent_tools_repaired_total.labels(surface=surface, reason="drifted").inc(drifted)
        logger.info(
            "fishaudio_tool_set_repaired",
            surface=surface,
            recreated=lost,
            rewritten=drifted,
            tool_count=len(repair.ids),
        )
    return repair


async def grant_overrides(
    client: FishAudioAgentsClient,
    agent_id: str,
    agent: dict[str, Any],
    needed: Sequence[str],
) -> None:
    """Allow what a conversation overrides; the person's own permissions are kept.

    The vendor REPLACES the list it is sent, so what the agent already allows
    is sent back with what LIA adds. Nothing is written when nothing is missing.

    Args:
        client: The vendor client on the person's key.
        agent_id: The agent.
        agent: The agent entity as read (``overrides_allowed``).
        needed: The fields a conversation overrides.

    Raises:
        FishAudioAgentsError: On a vendor refusal — the conversation would be
            refused the same way.
    """
    allowed = [field for field in agent.get("overrides_allowed") or [] if isinstance(field, str)]
    missing = [field for field in needed if field not in allowed]
    if missing:
        await client.set_overrides_allowed(agent_id, [*allowed, *missing])


def session_requirements(
    tool_ids: Sequence[str], *, first_message_mode: str | None
) -> Requirements:
    """What a conversation needs of the version it runs: exactly these tools, this opening.

    Args:
        tool_ids: The tools the agent must carry — these and no other (ADR-373:
            the agent's tools are LIA's referential for the conversation).
        first_message_mode: How the agent opens (``off``: the person speaks
            first), or None for the opening the person set on the portal — its
            mode, its first-message prompt, whether it may be interrupted
            (owner decision 2026-12-17, ADR-373 amendment).

    Returns:
        The reading of a live configuration: the partial configuration to
        publish, or None when it already holds everything.
    """
    wanted = list(tool_ids)

    def _patch(live: dict[str, Any]) -> dict[str, Any] | None:
        patch: dict[str, Any] = {}
        if _mapping(live.get("tools")).get("enabled") is not True or tool_ids_of(live) != wanted:
            patch["tools"] = {"enabled": True, "tool_ids": wanted}
        opening = _mapping(live.get("prompt")).get("first_message_mode")
        if first_message_mode is not None and opening != first_message_mode:
            patch["prompt"] = {"first_message_mode": first_message_mode}
        return patch or None

    return _patch


async def read_published(client: FishAudioAgentsClient, agent_id: str) -> PublishedAgent:
    """The version conversations run today.

    Read BEFORE anything is created for a conversation: an agent that was never
    published refuses here, with nothing to undo.

    Raises:
        FishAudioAgentNotReady: The agent was never published (``unpublished``).
        FishAudioAgentsError: On a vendor refusal.
        httpx.RequestError: When a request got no answer.
    """
    live = await client.live_version(agent_id)
    if live is None:
        raise FishAudioAgentNotReady("unpublished")
    return PublishedAgent(
        config_hash=str(live.get("config_hash") or ""), config=_mapping(live.get("config"))
    )


@dataclass(frozen=True)
class OpeningReads:
    """What an opening reads of the agent before it writes anything.

    Attributes:
        published: The version conversations run today.
        agent: The agent as the vendor serves it (its overrides).
        tools: The recorded set as the workspace serves it, and its stamps; None
            when no recorded set was read ahead.
    """

    published: PublishedAgent
    agent: dict[str, Any]
    tools: RecordedTools | None

    @property
    def served(self) -> dict[str, dict[str, Any]] | None:
        """What the workspace serves for the recorded tools, or None when none were read."""
        return None if self.tools is None else self.tools.served

    @property
    def stamps(self) -> dict[str, str]:
        """The recorded tools' stamps this opening read or vouched for."""
        return {} if self.tools is None else self.tools.stamps


async def read_opening(
    client: FishAudioAgentsClient,
    agent_id: str,
    recorded: Sequence[str] | None,
    *,
    bodies: Sequence[dict[str, Any]] = (),
    stamps: Mapping[str, str] | None = None,
) -> OpeningReads:
    """The version, the agent and the recorded tools, read side by side.

    Three reads that depend on nothing written: run at once, the opening waits
    for the longest instead of their sum (measured 2026-12-16 on dev, the two
    agent reads took 0.45 to 0.6 s ahead of the tool reads). They are AWAITED
    in the order an opening read them one after the other, so the refusal said
    is the one it said then — an agent never published refuses ``unpublished``
    whatever its tools answer. A read not awaited is cancelled and joined: none
    outlives the call.

    Args:
        client: The vendor client on the person's key.
        agent_id: The person's agent.
        recorded: The recorded set the opening will hold, or None for none.
        bodies: What LIA sends for each recorded tool, aligned with ``recorded``.
        stamps: The stamps recorded when its tools were last read in full
            (:func:`read_recorded`), or None.

    Raises:
        FishAudioAgentNotReady: The agent was never published.
        FishAudioAgentsError: On a vendor refusal.
        httpx.RequestError: When a read got no answer.
    """
    version = asyncio.ensure_future(read_published(client, agent_id))
    agent = asyncio.ensure_future(client.get_agent(agent_id))
    tools = (
        None
        if recorded is None
        else asyncio.ensure_future(read_recorded(client, recorded, bodies, stamps or {}))
    )
    pending = [task for task in (version, agent, tools) if task is not None]
    try:
        return OpeningReads(
            published=await version,
            agent=await agent,
            tools=None if tools is None else await tools,
        )
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


async def _settled_draft_hash(
    client: FishAudioAgentsClient, agent_id: str, published: PublishedAgent
) -> str:
    """The draft's hash when the draft IS the live version; refuses a draft that moved on."""
    draft_hash = (await client.get_draft_config(agent_id)).get("config_hash")
    if not isinstance(draft_hash, str) or not draft_hash or draft_hash != published.config_hash:
        raise FishAudioAgentNotReady("draft_pending")
    return draft_hash


async def require_settled_draft(
    client: FishAudioAgentsClient, agent_id: str, published: PublishedAgent
) -> None:
    """Refuse, before anything is created, a publication that would ship the person's own edits.

    Called when a publication is CERTAIN (a set about to be created names ids
    no version carries yet): the tools are then never created for a start the
    draft would refuse anyway.

    Raises:
        FishAudioAgentNotReady: The draft differs from the live version
            (``draft_pending``).
    """
    await _settled_draft_hash(client, agent_id, published)


async def publish_requirements(
    client: FishAudioAgentsClient,
    agent_id: str,
    published: PublishedAgent,
    requirements: Requirements,
) -> None:
    """Make the version conversations run hold what LIA needs, publishing only when it must.

    Args:
        client: The vendor client on the person's key.
        agent_id: The agent.
        published: The version conversations run today (:func:`read_published`).
        requirements: What the conversation needs (:func:`session_requirements`).

    Raises:
        FishAudioAgentNotReady: The draft carries the person's own unpublished
            edits (read before the publication, or saved while it was being made).
        FishAudioAgentsError: On any other vendor refusal.
        httpx.RequestError: When a request got no answer.
    """
    patch = requirements(published.config)
    if patch is None:
        return
    draft_hash = await _settled_draft_hash(client, agent_id, published)
    try:
        await client.publish(
            agent_id,
            config=patch,
            expected_config_hash=draft_hash,
            title=FISHAUDIO_AGENT_VERSION_TITLE,
        )
    except FishAudioAgentsError as error:
        if error.reason == _DRAFT_CHANGED:
            raise FishAudioAgentNotReady("draft_pending") from error
        raise


async def release_left(
    client: FishAudioAgentsClient,
    candidates: Sequence[str],
    *,
    recorded: set[str],
    lia_names: frozenset[str],
) -> list[ToolRelease]:
    """Release from the workspace what LIA left on an agent, never what the person owns.

    ``candidates`` are detached by now. One is LIA's when LIA recorded it, or
    when the workspace serves it as a CLIENT tool named as one of LIA's — an
    orphan of an earlier release, or of a sibling instance on the same key; the
    person's own tools stay. A tool another agent's draft still names is kept
    by the vendor itself (409). Best effort: a workspace that cannot be read
    releases nothing, and never costs the conversation.

    Args:
        client: The vendor client on the person's key.
        candidates: The ids no longer attached to the agent.
        recorded: The ids LIA recorded among them.
        lia_names: The names LIA gives the tools it creates.

    Returns:
        What became of each tool that was LIA's, in no particular order.
    """
    if not candidates:
        return []
    try:
        served = await read_tools(client, candidates)
    except FISHAUDIO_TOOL_SETS.failures as error:
        logger.warning("fishaudio_tool_sweep_skipped", error_type=type(error).__name__)
        return []
    doomed = [
        tool_id
        for tool_id, tool in served.items()
        if tool_id in recorded
        or (tool.get("tool_type") == _CLIENT_TOOL and tool.get("name") in lia_names)
    ]
    outcomes: dict[str, ToolRelease] = {}

    def _release(tool_id: str) -> Callable[[], Any]:
        async def _call() -> None:
            outcomes[tool_id] = await client.release_tool(tool_id)

        return _call

    # A release never raises (the client answers what became of the tool).
    await tool_sets.bounded_all(
        [_release(tool_id) for tool_id in doomed], failures=FISHAUDIO_TOOL_SETS.failures
    )
    return [outcomes[tool_id] for tool_id in doomed]


__all__ = [
    "FISHAUDIO_TOOL_SETS",
    "AgentNotReadyReason",
    "FishAudioAgentNotReady",
    "HeldSet",
    "OpeningReads",
    "PublishedAgent",
    "Requirements",
    "adopted_set",
    "grant_overrides",
    "hold_set",
    "publish_requirements",
    "read_opening",
    "read_published",
    "read_recorded",
    "kept_stamps",
    "RecordedTools",
    "read_tools",
    "release_left",
    "repair_recorded_set",
    "repaired_set",
    "require_settled_draft",
    "session_requirements",
    "tool_ids_of",
]
