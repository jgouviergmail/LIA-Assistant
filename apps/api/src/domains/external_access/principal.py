"""Who a valid key speaks for, and what it may do.

The principal is built once per request by ``authentication.authenticate_key`` (an API key) or
``authentication.authenticate_audio_key`` (an Audio Direct key) and handed to every rule of its
door; nothing downstream reads the key again.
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


@dataclass(frozen=True, slots=True)
class AudioDirectPrincipal:
    """An Audio Direct key that opened the Live door: its account and its grant.

    It has no level and no option: a session it opens is a Live direct session of the account,
    with no rule of its own (spec 2026-12-15 § 5.4).

    Attributes:
        user_id: The account the key speaks for.
        grant_id: The key's grant, remembered by the sessions it opens.
        language: The account's language, backend-canonical.
        timezone: The account's IANA zone.
    """

    user_id: UUID
    grant_id: UUID
    language: str
    timezone: str
