"""Who a valid key speaks for, and what it may do.

The principal is built once per request by ``authentication.authenticate_key`` and handed to
every rule of the core; nothing downstream reads the key again.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from src.domains.external_access.vocabulary import AccessLevel, CredentialKind


@dataclass(frozen=True, slots=True)
class ExternalPrincipal:
    """A key that opened the door: its account, its grant and what it may do.

    Attributes:
        user_id: The account the key speaks for.
        grant_id: The key's grant.
        kind: What opened it.
        level: How far it may go.
        concise_answers: Whether its answers are as short as their facts allow.
        language: The account's language, backend-canonical.
        timezone: The account's IANA zone.
    """

    user_id: UUID
    grant_id: UUID
    kind: CredentialKind
    level: AccessLevel
    concise_answers: bool
    language: str
    timezone: str
