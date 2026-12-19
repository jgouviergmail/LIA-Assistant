"""The boot's check that every agent domain is decided on every surface.

``domains/shared/domain_surfaces`` holds the table and imports nothing; this step hands it
what it cannot reach from there: the agents' registry, and each telling surface's own
vocabulary, read from the surface itself so a renamed source makes its row stale.
"""

from __future__ import annotations


def surface_vocabularies() -> dict[str, frozenset[str]]:
    """Each telling surface's own keys, by the surface's key in the table.

    Returns:
        The briefing's sections, the feed's kinds, the radio's sources, the heartbeat's
        sources, the discussions' sources and the routines' condition types.
    """
    from src.domains.briefing.constants import SECTION_NAMES
    from src.domains.feed.constants import FeedKind
    from src.domains.heartbeat.source_policy import HEARTBEAT_SOURCE_KEYS
    from src.domains.radio.personal import PersonalSource
    from src.domains.scheduled_actions.models import CONDITION_TYPES
    from src.domains.shared.discussion_sources import SourceKey
    from src.domains.shared.domain_surfaces import (
        BRIEFING,
        DISCUSSIONS,
        FEED,
        HEARTBEAT,
        RADIO,
        ROUTINES,
    )

    return {
        BRIEFING: frozenset(SECTION_NAMES),
        FEED: frozenset(kind.value for kind in FeedKind),
        RADIO: frozenset(source.value for source in PersonalSource),
        HEARTBEAT: frozenset(HEARTBEAT_SOURCE_KEYS),
        DISCUSSIONS: frozenset(key.value for key in SourceKey),
        ROUTINES: frozenset(CONDITION_TYPES),
    }


def assert_domain_surfaces() -> None:
    """Refuse to boot on a domain no row decides, or a row its surface cannot honour.

    Raises:
        AssertionError: From the table's guard, naming what disagrees.
    """
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.shared.domain_surfaces import assert_domain_surfaces_complete

    assert_domain_surfaces_complete(DOMAIN_REGISTRY, surface_vocabularies())


__all__ = ["assert_domain_surfaces", "surface_vocabularies"]
