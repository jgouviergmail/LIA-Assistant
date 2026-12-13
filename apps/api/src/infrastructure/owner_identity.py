"""Who the account owner is — one value, told ONE way (ADR-412).

Until 2026-12-09 no model call about the person was told who the person was. A proactive
discussion then told the owner about a mail THEY had sent as if a friend had sent it to
them: the decision read « From: <their own name> » and nothing said that name was theirs.
A memory had held their full name for months; retrieval is not a declaration.

:class:`OwnerIdentity` holds what the account states — the name the person gave, their
own addresses, the phone number the settings declare and whether LIA verified it — and
:func:`owner_identity_block` is the one way a model is told it. The one reader is
``owner_identity_reader``; ``infrastructure/llm/identity_roads.py`` says which model
calls are told. This module imports no model, so a turn's runtime context can carry the
value — and only that context: it never enters a graph state, so never a checkpoint.
Nothing here is logged (ADR-317).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.user_display import resolve_user_display_name
from src.domains.telephony.phone_numbers import same_line
from src.infrastructure.email.recipients import read_recipients

#: The prompt file holding the words of :func:`owner_identity_block`.
OWNER_IDENTITY_LINES: Final = "owner_identity_lines"


def _addresses(values: Iterable[str | None]) -> tuple[str, ...]:
    """Addresses as the identity keeps them: trimmed, casefolded, unique, in order."""
    cleaned = ((value or "").strip().casefold() for value in values)
    return tuple(dict.fromkeys(address for address in cleaned if "@" in address))


@dataclass(frozen=True, slots=True)
class OwnerIdentity:
    """What identifies the person LIA serves, and only what the account states.

    Attributes:
        full_name: The name the person gave, or None.
        display_name: The name every surface already greets and signs with
            (``resolve_user_display_name``: first word of the name, else the login
            address's local part), or None.
        addresses: Their own addresses, casefolded, unique, the login address first.
        phone_number: The phone number the settings declare, in E.164, or None.
        phone_verified: Whether LIA heard the person answer that number.
    """

    full_name: str | None
    display_name: str | None
    addresses: tuple[str, ...]
    phone_number: str | None
    phone_verified: bool

    @classmethod
    def build(
        cls,
        *,
        full_name: str | None,
        login_email: str | None,
        account_addresses: Iterable[str | None],
        phone_number: str | None,
        phone_verified: bool,
    ) -> OwnerIdentity:
        """Normalise what the account holds into an identity.

        Args:
            full_name: The profile's name.
            login_email: The address the person signs in with.
            account_addresses: The addresses of the accounts they connected.
            phone_number: The declared number, E.164.
            phone_verified: Whether the declared number was verified.

        Returns:
            The identity; a fact nobody stated stays None or empty.
        """
        name = (full_name or "").strip() or None
        login = (login_email or "").strip() or None
        number = phone_number or None
        return cls(
            full_name=name,
            display_name=resolve_user_display_name(name, login) or None,
            addresses=_addresses((login, *account_addresses)),
            phone_number=number,
            phone_verified=number is not None and phone_verified,
        )

    @classmethod
    def empty(cls) -> OwnerIdentity:
        """The identity of an account that states nothing."""
        return cls(None, None, (), None, False)

    @property
    def is_empty(self) -> bool:
        """Whether nothing identifies the person."""
        return not (self.full_name or self.addresses or self.phone_number)

    def owns_address(self, header: str | None) -> bool:
        """Whether a header names one of the person's own addresses.

        The header is read as a provider hands it (``read_recipients``): display
        names, several recipients, case differences.

        Args:
            header: A ``From``, ``To`` or ``Cc`` header, or a bare address.

        Returns:
            True when at least one address it names is theirs.
        """
        if not header or not self.addresses:
            return False
        owned = frozenset(self.addresses)
        return any(address.casefold() in owned for _name, address in read_recipients(header))

    def owns_number(self, number: str | None) -> bool:
        """Whether a raw number designates the person's declared line (``same_line``)."""
        if not number or self.phone_number is None:
            return False
        return same_line(number, self.phone_number)

    def fingerprint(self) -> str:
        """A digest of who the person is: name, addresses and number.

        Verifying the number changes nothing of who the person is, so it is left out.

        Returns:
            The SHA-256 hex digest of the identity's canonical form.
        """
        canonical = json.dumps(
            [self.full_name, sorted(self.addresses), self.phone_number],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The block's words (``key|template``), read once."""
    return dict(parse_prompt_sections(read_prompt_file(OWNER_IDENTITY_LINES), 2))


def owner_identity_block(identity: OwnerIdentity) -> str:
    """Tell a model who the person is: one line per known fact, then the rule.

    Args:
        identity: The person's identity.

    Returns:
        The block; an empty string when nothing identifies the person.
    """
    if identity.is_empty:
        return ""
    lines = _lines()
    told = [lines["header"]]
    if identity.full_name:
        told.append(lines["name"].format(name=identity.full_name))
    if identity.addresses:
        told.append(lines["addresses"].format(addresses=", ".join(identity.addresses)))
    if identity.phone_number:
        key = "phone_verified" if identity.phone_verified else "phone_declared"
        told.append(lines[key].format(phone=identity.phone_number))
    told.append(lines["rule"])
    return "\n".join(told)


__all__ = ["OWNER_IDENTITY_LINES", "OwnerIdentity", "owner_identity_block"]
