"""What each surface does with each agent domain — one row per domain, held complete at boot.

Several surfaces read the person's sources by a list of their own: the voice (an owner
call and a direct live session) offers the read tools of the domains it lists, and the
briefing, the feed, the radio, the heartbeat, the proactive discussions and the routine
conditions each tell what their own sources read. Creating a domain asked nobody to look
at those lists. Measured 2026-12-15: the TV guide, films, series and News reached the chat,
the briefing and the feed, and neither the voice, nor the radio, nor the heartbeat, nor
the discussions.

So the decision is declared HERE, once per domain, and a domain without a row refuses
the boot (ADR-085, the ``habits/need_domains`` shape):

- ``voice``: offered, or withheld with its reason. The voice's allowlist
  (``phone_domains.PHONE_DOMAINS``) is DERIVED from this column — one door, never a
  second list;
- ``told``: which telling surfaces tell the domain unasked, each by the keys of ITS OWN
  vocabulary (a briefing section, a feed kind, a radio source, a heartbeat source, a
  discussion source, a routine condition). The guard holds every key to that vocabulary:
  a source renamed or removed makes its row stale. It is deliberately not derived from
  the consultation register, whose sections are filed under a readable noun rather than
  an exact coverage (the feed's ``stream`` kind shows series and files as ``film``);
- ``untold``: why the other telling surfaces do not tell it.

The domains that existed when the table was written keep their telling undecided
(:data:`PREDATES_THE_TABLE`): nobody ever decided it as a whole, and a reason written
after the fact would be an invention. That set only shrinks — a guard test freezes it —
so every domain created from now on carries a full row.

This module imports nothing outside its package: the registry (``agents``) and the
surfaces' vocabularies are handed to the guard by the boot step
(``infrastructure/startup/domain_surfaces``).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

BRIEFING: Final = "briefing"
FEED: Final = "feed"
RADIO: Final = "radio"
HEARTBEAT: Final = "heartbeat"
DISCUSSIONS: Final = "proactive_discussions"
ROUTINES: Final = "routine_condition"

#: The surfaces that tell a domain unasked, by the key of their consultation surface.
TELLING_SURFACES: Final[tuple[str, ...]] = (
    BRIEFING,
    FEED,
    RADIO,
    HEARTBEAT,
    DISCUSSIONS,
    ROUTINES,
)


@dataclass(frozen=True, slots=True)
class Voice:
    """Whether the voice offers a domain's read tools, and why not when it does not.

    Attributes:
        offered: True when an owner call and a direct live session may look the domain up.
        reason: Why it is withheld; empty when offered.
    """

    offered: bool
    reason: str = ""


#: The voice offers the domain's read tools.
OFFERED: Final = Voice(offered=True)


def withheld(reason: str) -> Voice:
    """A domain the voice does not offer.

    Args:
        reason: Why, in one sentence.

    Returns:
        The decision.

    Raises:
        ValueError: The reason is blank.
    """
    if not reason.strip():
        raise ValueError("withholding a domain from the voice takes a reason")
    return Voice(offered=False, reason=reason)


@dataclass(frozen=True, slots=True)
class DomainSurfaces:
    """One domain's row.

    Attributes:
        voice: The voice's decision.
        told: Each telling surface that tells the domain unasked, and the keys of its own
            vocabulary that do; None for a domain of :data:`PREDATES_THE_TABLE`.
        untold: Why the other telling surfaces do not tell it; empty when all of them do.
    """

    voice: Voice
    told: Mapping[str, tuple[str, ...]] | None = None
    untold: str = ""

    def __post_init__(self) -> None:
        """Freeze the mapping: a row is read by the boot and by the voice's allowlist."""
        if self.told is not None:
            object.__setattr__(self, "told", MappingProxyType(dict(self.told)))


_ACTS: Final = "It acts for the person: a voice session looks things up and never acts."

#: Every registered domain, in the registry's vocabulary.
DOMAIN_SURFACES: Final[Mapping[str, DomainSurfaces]] = MappingProxyType(
    {
        "activity": DomainSurfaces(OFFERED),
        "automation": DomainSurfaces(OFFERED),
        "brave": DomainSurfaces(OFFERED),
        "broadcast": DomainSurfaces(
            OFFERED,
            told={
                BRIEFING: ("media",),
                FEED: ("tv",),
                RADIO: ("media",),
                HEARTBEAT: ("media",),
            },
            untold=(
                "No routine waits on a programme: a kept film's airing is the airing "
                "alert's to tell (ADR-401). No discussion starts from one: a programme "
                "is aired, never kept — a discussion starts from what the person keeps."
            ),
        ),
        "browser": DomainSurfaces(withheld(_ACTS)),
        "calculation": DomainSurfaces(OFFERED),
        "contact": DomainSurfaces(OFFERED),
        # Offered for the native ``recall_memories`` lookup: the catalogue's own context
        # tools answer inside a turn (``system`` category) and are never derived.
        "context": DomainSurfaces(OFFERED),
        "devops": DomainSurfaces(withheld("It administers the platform.")),
        "document": DomainSurfaces(OFFERED),
        "document_generation": DomainSurfaces(withheld(_ACTS)),
        "email": DomainSurfaces(OFFERED),
        "event": DomainSurfaces(OFFERED),
        "file": DomainSurfaces(OFFERED),
        "film": DomainSurfaces(
            OFFERED,
            told={
                BRIEFING: ("media",),
                FEED: ("cinema", "stream"),
                RADIO: ("media",),
                HEARTBEAT: ("media",),
                DISCUSSIONS: ("watchlist",),
            },
            untold=(
                "No routine waits on a film: a kept film's airing is the airing alert's "
                "to tell (ADR-401)."
            ),
        ),
        "generated_file": DomainSurfaces(
            withheld("What it finds is shown as chat cards, which no voice surface draws.")
        ),
        "health": DomainSurfaces(OFFERED),
        "hue": DomainSurfaces(OFFERED),
        "image_generation": DomainSurfaces(withheld(_ACTS)),
        "interactive_page": DomainSurfaces(withheld(_ACTS)),
        "journal": DomainSurfaces(OFFERED),
        "mcp": DomainSurfaces(
            withheld("It speaks a third party's vocabulary, confirmed call by call.")
        ),
        # Offered for what was SAID in past exchanges, searched word for word. What LIA
        # REMEMBERS keeps its spoken door: the native ``recall_memories`` lookup stands for
        # the catalogue's memory search (``live_specs.NATIVE_LOOKUPS``), never beside it.
        "memory": DomainSurfaces(OFFERED),
        "news_article": DomainSurfaces(
            OFFERED,
            told={
                BRIEFING: ("news",),
                FEED: ("news",),
                ROUTINES: ("news_match",),
                RADIO: ("news_feed",),
                HEARTBEAT: ("news",),
                DISCUSSIONS: ("news",),
            },
        ),
        "peer": DomainSurfaces(OFFERED),
        "perplexity": DomainSurfaces(OFFERED),
        "place": DomainSurfaces(OFFERED),
        "query": DomainSurfaces(
            withheld("The pipeline's executor injects its data: it runs in no voice lookup.")
        ),
        "reminder": DomainSurfaces(OFFERED),
        "route": DomainSurfaces(OFFERED),
        "series": DomainSurfaces(
            OFFERED,
            told={
                BRIEFING: ("media",),
                FEED: ("stream",),
                RADIO: ("media",),
                HEARTBEAT: ("media",),
                DISCUSSIONS: ("watchlist",),
            },
            untold="No routine waits on a series.",
        ),
        "setting": DomainSurfaces(
            withheld("It configures the application: the settings screens' own matter.")
        ),
        "sms": DomainSurfaces(OFFERED),
        "sub_agent": DomainSurfaces(withheld("It runs a whole agent.")),
        "task": DomainSurfaces(OFFERED),
        "telephony": DomainSurfaces(OFFERED),
        "ticket": DomainSurfaces(OFFERED),
        "weather": DomainSurfaces(OFFERED),
        "web_fetch": DomainSurfaces(OFFERED),
        "web_search": DomainSurfaces(OFFERED),
        "wikipedia": DomainSurfaces(OFFERED),
    }
)

#: The domains older than the table, whose telling was never decided as a whole. NAMED, never
#: derived from the rows: a domain created tomorrow with no ``told`` is in no list, so the boot
#: refuses it. Shrink-only: writing a domain's ``told`` takes it out, and nothing may be added
#: (``test_domain_surfaces.py`` freezes the set).
PREDATES_THE_TABLE: Final[frozenset[str]] = frozenset(
    {
        "activity",
        "automation",
        "brave",
        "browser",
        "calculation",
        "contact",
        "context",
        "devops",
        "document",
        "document_generation",
        "email",
        "event",
        "file",
        "generated_file",
        "health",
        "hue",
        "image_generation",
        "interactive_page",
        "journal",
        "mcp",
        "memory",
        "peer",
        "perplexity",
        "place",
        "query",
        "reminder",
        "route",
        "setting",
        "sms",
        "sub_agent",
        "task",
        "telephony",
        "ticket",
        "weather",
        "web_fetch",
        "web_search",
        "wikipedia",
    }
)


def voice_domains() -> tuple[str, ...]:
    """The domains the voice offers, in alphabetical order.

    Returns:
        The domain keys an owner call and a direct live session may look up.
    """
    return tuple(sorted(name for name, row in DOMAIN_SURFACES.items() if row.voice.offered))


def _telling_problems(
    name: str, row: DomainSurfaces, vocabularies: Mapping[str, Collection[str]]
) -> list[str]:
    """What is wrong with one decided row's telling."""
    told = row.told or {}
    problems = [
        f"{name}: {surface!r} is no telling surface"
        for surface in told
        if surface not in TELLING_SURFACES
    ]
    problems += [
        f"{name}: {surface} holds no {key!r}"
        for surface, keys in told.items()
        if surface in TELLING_SURFACES
        for key in keys or ("",)
        if key not in vocabularies.get(surface, ())
    ]
    everywhere = set(TELLING_SURFACES) <= set(told)
    if not everywhere and not row.untold.strip():
        problems.append(f"{name}: no reason for the surfaces that do not tell it")
    if everywhere and row.untold.strip():
        problems.append(f"{name}: a reason is given, and every surface tells it")
    return problems


def assert_domain_surfaces_complete(
    registered: Iterable[str],
    vocabularies: Mapping[str, Collection[str]],
    *,
    table: Mapping[str, DomainSurfaces] = DOMAIN_SURFACES,
    predates: frozenset[str] = PREDATES_THE_TABLE,
) -> None:
    """Refuse a registry and a table that disagree, or a row its surface cannot honour.

    Args:
        registered: Every domain name of the agents' registry.
        vocabularies: Each telling surface's own keys, read from the surface itself.
        table: The table checked (the module's own by default).
        predates: The domains allowed to leave their telling undecided.

    Raises:
        AssertionError: Naming every undecided domain, stale row and unknown key.
    """
    names = set(registered)
    problems = [f"{name}: no row" for name in sorted(names - set(table))]
    problems += [f"{name}: a row, and no such domain" for name in sorted(set(table) - names)]
    for name in sorted(names & set(table)):
        row = table[name]
        if not row.voice.offered and not row.voice.reason.strip():
            problems.append(f"{name}: withheld from the voice without a reason")
        if row.told is None:
            if name not in predates:
                problems.append(f"{name}: its telling is not decided")
            continue
        if name in predates:
            problems.append(f"{name}: decided, and still listed as predating the table")
        problems += _telling_problems(name, row, vocabularies)
    # Raised, never ``assert``-ed: an optimised interpreter strips assertions.
    if problems:
        raise AssertionError("domain surfaces disagree with the registry — " + "; ".join(problems))


__all__ = [
    "BRIEFING",
    "DISCUSSIONS",
    "DOMAIN_SURFACES",
    "FEED",
    "HEARTBEAT",
    "OFFERED",
    "PREDATES_THE_TABLE",
    "RADIO",
    "ROUTINES",
    "TELLING_SURFACES",
    "DomainSurfaces",
    "Voice",
    "assert_domain_surfaces_complete",
    "voice_domains",
    "withheld",
]
