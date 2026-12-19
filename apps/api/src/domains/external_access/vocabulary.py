"""What an external-access key is, and which levels a request may give it today.

The levels themselves and their two predicates live in ``core/access_levels.py``, read by this
domain and by the agents alike; they are re-exported here under the names this domain's
callers import. ``full`` is accepted once its dispensation exists (plan, Lot 8): until then no
request may make a key ``full``.
"""

from __future__ import annotations

from enum import StrEnum

from src.core.access_levels import AccessLevel as AccessLevel
from src.core.access_levels import level_allows_acts as level_allows_acts
from src.core.access_levels import level_dispenses as level_dispenses


class CredentialKind(StrEnum):
    """What opens a grant, and which door: an API key the plain-text door, an Audio Direct key
    the Live door (ADR-420; spec 2026-12-15 § 5.1). Each door refuses the other kind as it
    refuses an unknown key. Part 2 adds OAuth applications."""

    PERSONAL_KEY = "personal_key"
    AUDIO_DIRECT_KEY = "audio_direct_key"


class TokenKind(StrEnum):
    """What a stored secret is: the same personal secret for both kinds of key."""

    PERSONAL = "personal"


def api_key_level(stored: str | None) -> AccessLevel:
    """An API key's level, as stored.

    An API key always carries one (``ck_external_access_grants_level``); an Audio Direct key
    carries none and is never read through this.

    Args:
        stored: The grant's ``access_level``.

    Returns:
        The level.

    Raises:
        ValueError: The key carries no level: the table's check was bypassed.
    """
    if stored is None:
        raise ValueError("an API key without a level")
    return AccessLevel(stored)
