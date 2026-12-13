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
    """What opens a grant; Part 2 adds OAuth applications."""

    PERSONAL_KEY = "personal_key"


class TokenKind(StrEnum):
    """What a stored secret is."""

    PERSONAL = "personal"
