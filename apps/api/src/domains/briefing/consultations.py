"""The briefing's half of the consultation vocabulary.

The register displays a consultation as its DOMAIN, resolved from the
capability name. Tool names resolve through their manifest; the briefing has no
tools, so its nine sections need an explicit, BOUNDED name — free text here
would put user-shaped strings into a label set that must stay closed.

The names themselves are declared with every other direct-read surface, in
:mod:`src.domains.shared.consultation_surfaces`, because keeping them here and
transcribing them into the register produced two dead tables, thirty-one
duplicated entries and a boot guard blind to all of them. What this module
owns is the CORRESPONDENCE to the briefing's own section keys, which
``test_briefing_consultations`` asserts in both directions against
``SECTION_NAMES``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Protocol

from src.domains.briefing.schemas import CardsBundle, CardStatus
from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES

#: This surface's key, shared with ``CONSULTATION_RECORDERS``.
SURFACE: Final[str] = "briefing"

_SURFACE = CONSULTATION_SURFACES[SURFACE]

#: What every briefing capability name starts with, so the register can tell
#: them apart from tool names without matching each one.
CONSULTATION_PREFIX: Final[str] = _SURFACE.prefix

#: Each section, and the taxonomy noun it reads as.
SECTION_DOMAINS: Final[dict[str, str]] = dict(_SURFACE.domains)

#: What the dashboard's TEXT reads beyond its cards: the week in the private
#: workspaces, which no card shows (``practice_context``, owner rule 2026-11-18).
TEXT_READS: Final[frozenset[str]] = frozenset({"focus", "theatre"})


type SectionReadObserver = Callable[[str, CardStatus], None]


def read_outcome(status: CardStatus) -> bool | None:
    """What a live read's status says to the consultation register (ADR-263).

    ONE reading for the briefing's own recorder and for every surface that observes its
    reads (the radio): ``NOT_CONFIGURED`` opened nothing — no connector, a capability the
    operator switched off — so it is neither a read nor a failure (``SourceNotOpened``);
    ``OK`` and ``EMPTY`` both mean the source answered; anything else that it could not be
    read. « Nothing to report » is not « I could not look », and the register never merges
    them.

    Args:
        status: The status the read ended on.

    Returns:
        None when nothing was opened, True when the source answered, False when it could
        not be read.
    """
    if status is CardStatus.NOT_CONFIGURED:
        return None
    return status in (CardStatus.OK, CardStatus.EMPTY)


class SelectedCardsReader(Protocol):
    """Read selected sources, reporting each live read before the bundle completes."""

    async def __call__(
        self, sections: frozenset[str], *, on_read: SectionReadObserver | None = None
    ) -> CardsBundle:
        """Cache hits and unselected sources never call the observer."""
        ...


def consultation_capability(section: str) -> str:
    """The register name of one briefing section.

    Args:
        section: Section key, from ``briefing.constants``.

    Returns:
        The bounded capability name, e.g. ``briefing:mails``.
    """
    return _SURFACE.capability(section)


__all__ = [
    "CONSULTATION_PREFIX",
    "SECTION_DOMAINS",
    "SURFACE",
    "TEXT_READS",
    "SectionReadObserver",
    "SelectedCardsReader",
    "consultation_capability",
    "read_outcome",
]
