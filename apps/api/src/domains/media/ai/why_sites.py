"""The specialised sites « Why watch it » reads, declared (owner request 2026-12-05).

The list lives in a versioned lines file (`media_why_sites`): a site added is a line, never
code. This module reads it once and refuses to import on an unknown kind or on a key or a site
declared twice (ADR-085). A search result is kept only when its address belongs to a declared
site: what « Why watch it » quotes comes from critics, aggregators of ratings and reviews, or a
reference work — never from an arbitrary page.
"""

from dataclasses import dataclass
from enum import StrEnum

from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.infrastructure.web_content.urls import declared_site_holds

#: The prompt-store file the sites are read from.
WHY_SITES_FILE = "media_why_sites"


class WhySiteKind(StrEnum):
    """What a site's pages are, as the model is told."""

    CRITIC = "critic"
    AGGREGATOR = "aggregator"
    REFERENCE = "reference"


@dataclass(frozen=True, slots=True)
class WhySite:
    """One specialised site.

    Attributes:
        key: Its stable identifier.
        kind: What its pages are.
        site: A host, or a host and a path prefix.
        name: Its name, as a reader knows it.
    """

    key: str
    kind: WhySiteKind
    site: str
    name: str

    def holds(self, address: str) -> bool:
        """Whether a page's address belongs to this site (``declared_site_holds``)."""
        return declared_site_holds(self.site, address)


def _read_sites() -> tuple[WhySite, ...]:
    """The sites, in the file's order.

    Raises:
        RuntimeError: A line names an unknown kind, or a key or a site twice.
    """
    sites: list[WhySite] = []
    for key, kind, site, name in parse_prompt_sections(read_prompt_file(WHY_SITES_FILE), 4):
        lowered = site.lower()
        if (
            kind not in WhySiteKind
            or any(known.key == key for known in sites)
            or any(known.site == lowered for known in sites)
        ):
            raise RuntimeError(f"media_why_site_invalid:{key}")
        sites.append(WhySite(key, WhySiteKind(kind), lowered, name))
    if not sites:
        raise RuntimeError("media_why_sites_empty")
    return tuple(sites)


WHY_SITES: tuple[WhySite, ...] = _read_sites()


def site_of(address: str) -> WhySite | None:
    """The declared site a page belongs to, or None when it is none of them.

    Args:
        address: The page's address, as a search returned it.

    Returns:
        The first declared site holding it.
    """
    return next((site for site in WHY_SITES if site.holds(address)), None)


__all__ = ["WHY_SITES", "WhySite", "WhySiteKind", "site_of"]
