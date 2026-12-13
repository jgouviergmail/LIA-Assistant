"""What the Claude CLI authenticates with: the administrator's choice, else the environment's.

The credential is sent to a host with each run and is never at rest there. On
LIA's side it lives in one encrypted row an administrator sets from the
application; a deployment that never set it falls back to its environment
(``CLAUDE_CODE_OAUTH_TOKEN``). The database overrides the environment.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.constants import (
    DEVOPS_CREDENTIAL_MAX_CHARS,
    DEVOPS_CREDENTIAL_MIN_CHARS,
    DEVOPS_CREDENTIAL_PATTERN,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.devops.models import CREDENTIAL_ROW_ID, DevOpsCredential

CredentialKind = Literal["oauth_token", "api_key"]
CredentialSource = Literal["database", "environment"]

_CARRIED = re.compile(DEVOPS_CREDENTIAL_PATTERN)


def is_carried_by_the_kit(value: str) -> bool:
    """Whether a host's kit accepts this value as a credential.

    The kit replaces the literal credential in everything it stores: a value too
    short to be replaced, or made of characters JSON escapes, is refused there.

    Args:
        value: The candidate secret.

    Returns:
        True when a run could be started with it.
    """
    long_enough = DEVOPS_CREDENTIAL_MIN_CHARS <= len(value) <= DEVOPS_CREDENTIAL_MAX_CHARS
    return long_enough and _CARRIED.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class CliCredential:
    """A credential of the CLI. Its value never shows in a representation.

    Attributes:
        kind: A subscription token or an API key.
        value: The secret.
        source: Where it was read: the administrator's row, or the environment.
    """

    kind: CredentialKind
    value: str = field(repr=False)
    source: CredentialSource

    def for_gate(self) -> dict[str, str]:
        """The credential as a run request carries it."""
        return {"kind": self.kind, "value": self.value}


@dataclass(frozen=True, slots=True)
class CredentialState:
    """What the administration is told of the credential: never its value.

    Attributes:
        configured: Whether runs have a credential to start with.
        kind: A subscription token or an API key; None when none is set.
        source: The administrator's row, or the environment; None when none is set.
        usable: Whether a host's kit can carry it (``is_carried_by_the_kit``).
        updated_at: When an administrator set it; None for the environment's.
    """

    configured: bool
    kind: CredentialKind | None
    source: CredentialSource | None
    usable: bool
    updated_at: datetime | None


async def credential_state(db: AsyncSession) -> CredentialState:
    """What the administration is told of the credential runs are started with.

    Args:
        db: The caller's session.

    Returns:
        Its state; the value never leaves this module's readers.
    """
    credential = await read_credential(db)
    if credential is None:
        return CredentialState(
            configured=False, kind=None, source=None, usable=False, updated_at=None
        )
    row = await db.get(DevOpsCredential, CREDENTIAL_ROW_ID)
    return CredentialState(
        configured=True,
        kind=credential.kind,
        source=credential.source,
        usable=is_carried_by_the_kit(credential.value),
        updated_at=row.updated_at if row is not None else None,
    )


async def read_credential(db: AsyncSession) -> CliCredential | None:
    """The credential runs are started with.

    Args:
        db: The caller's session.

    Returns:
        The administrator's credential, else the environment's, else None.
    """
    row = await db.get(DevOpsCredential, CREDENTIAL_ROW_ID)
    if row is not None:
        kind: CredentialKind = "api_key" if row.kind == "api_key" else "oauth_token"
        return CliCredential(kind, decrypt_data(row.value_encrypted), "database")
    token = get_settings().claude_code_oauth_token
    if token is not None and token.get_secret_value().strip():
        return CliCredential("oauth_token", token.get_secret_value().strip(), "environment")
    return None


async def store_credential(
    db: AsyncSession, *, kind: CredentialKind, value: str, updated_by: UUID
) -> None:
    """Set the administrator's credential, replacing the one before.

    Args:
        db: The caller's session.
        kind: A subscription token or an API key.
        value: The secret, stored encrypted.
        updated_by: The administrator who set it.
    """
    values = {"kind": kind, "value_encrypted": encrypt_data(value), "updated_by": updated_by}
    await db.execute(
        pg_insert(DevOpsCredential)
        .values(id=CREDENTIAL_ROW_ID, **values)
        .on_conflict_do_update(
            index_elements=[DevOpsCredential.id], set_={**values, "updated_at": func.now()}
        )
    )


async def clear_credential(db: AsyncSession) -> None:
    """Remove the administrator's credential: the environment's, if any, is used again."""
    await db.execute(delete(DevOpsCredential).where(DevOpsCredential.id == CREDENTIAL_ROW_ID))


__all__ = [
    "CliCredential",
    "CredentialKind",
    "CredentialSource",
    "CredentialState",
    "clear_credential",
    "credential_state",
    "is_carried_by_the_kit",
    "read_credential",
    "store_credential",
]
