"""The reference sources of a fact-check, declared: what each is, and what it may establish.

The owner's referential lives in two versioned lines files (`news_factcheck_sources`,
`news_factcheck_reflexes`). This module reads them once and refuses to import on a source of
an unknown domain or nature, a domain with too few sources to choose from, or a domain
without its reflex: a check never meets a source nobody qualified (ADR-085).

What a source may ESTABLISH is its declared nature, never the model's opinion of it: one
primary source settles a fact, an agency or a secondary publication is one independent
source, and a comparison tool, a lead or an index establishes nothing by itself.
"""

from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

from src.core.constants import NEWS_FACT_SOURCES_PER_CLAIM_MIN
from src.core.prompt_store import parse_prompt_sections, read_prompt_file


class FactDomain(StrEnum):
    """What a claim is about: it routes the check to the sources that know."""

    NEWS = "news"
    STATISTICS = "statistics"
    LAW = "law"
    SCIENCE = "science"
    TRANSPARENCY = "transparency"
    CLIMATE = "climate"


class SourceNature(StrEnum):
    """What a passage of a source may establish."""

    PRIMARY = "primary"
    AGENCY = "agency"
    SECONDARY = "secondary"
    COMPARISON = "comparison"
    LEAD = "lead"
    INDEX = "index"


#: The natures whose passages count as evidence of a fact; the others only inform its reading.
EVIDENTIAL = frozenset({SourceNature.PRIMARY, SourceNature.AGENCY, SourceNature.SECONDARY})


@dataclass(frozen=True, slots=True)
class FactSource:
    """One reference source.

    Attributes:
        key: Its stable identifier, what a claim names to choose it.
        domain: The domain it serves.
        nature: What its passages may establish.
        site: What a search is restricted to: a host, or a host and a path prefix.
        name: Its name, as a reader knows it.
        usage: What the model is told of it.
    """

    key: str
    domain: FactDomain
    nature: SourceNature
    site: str
    name: str
    usage: str

    @property
    def host(self) -> str:
        """The site's host, without its path prefix."""
        return self.site.split("/", 1)[0]

    def holds(self, address: str) -> bool:
        """Whether a page's address belongs to this source: its host, under its path prefix."""
        try:
            parts = urlsplit(address)
        except ValueError:
            return False
        host = (parts.hostname or "").removeprefix("www.")
        if host != self.host and not host.endswith(f".{self.host}"):
            return False
        _, _, prefix = self.site.partition("/")
        return not prefix or parts.path.lstrip("/").startswith(prefix)


def _read_sources() -> dict[str, FactSource]:
    """The registry, by key, in the referential's order.

    Raises:
        RuntimeError: A line names an unknown domain or nature, a key twice, or a domain is
            left with fewer sources than a check must choose.
    """
    sources: dict[str, FactSource] = {}
    for key, domain, nature, site, name, usage in parse_prompt_sections(
        read_prompt_file("news_factcheck_sources"), 6
    ):
        if key in sources or domain not in FactDomain or nature not in SourceNature:
            raise RuntimeError(f"news_factcheck_source_invalid:{key}")
        sources[key] = FactSource(
            key, FactDomain(domain), SourceNature(nature), site.lower(), name, usage
        )
    for domain in FactDomain:
        offered = [source for source in sources.values() if source.domain == domain]
        if len(offered) < NEWS_FACT_SOURCES_PER_CLAIM_MIN:
            raise RuntimeError(f"news_factcheck_domain_short:{domain.value}")
    return sources


def _read_reflexes() -> dict[FactDomain, str]:
    """What to keep in mind for each domain; every domain has its line and no line is stray."""
    reflexes = dict(parse_prompt_sections(read_prompt_file("news_factcheck_reflexes"), 2))
    if set(reflexes) != {domain.value for domain in FactDomain}:
        raise RuntimeError("news_factcheck_reflexes_incomplete")
    return {FactDomain(domain): text for domain, text in reflexes.items()}


FACT_SOURCES: dict[str, FactSource] = _read_sources()
FACT_REFLEXES: dict[FactDomain, str] = _read_reflexes()


def sources_of(domain: FactDomain) -> tuple[FactSource, ...]:
    """A domain's sources, in the referential's order (the most usual first)."""
    return tuple(source for source in FACT_SOURCES.values() if source.domain == domain)
