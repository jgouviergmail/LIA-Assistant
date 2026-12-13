"""What the account export reads of a login (ADR-419): its identifier opened, never its password.

The archive is the person's portable copy, so the identifier they typed leaves readable,
opened by the vault's own seal; the password never leaves the server (the export builder
redacts its column).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.domains.vault.crypto import open_sealed
from src.domains.vault.models import USERNAME_FIELD


def exported_username(sealed: str, row: Mapping[str, Any]) -> str:
    """Open a login's identifier for the person's archive.

    Args:
        sealed: The stored ``username_sealed``.
        row: The login's row, as the export reads it (``id``, ``user_id``).

    Returns:
        The identifier.

    Raises:
        VaultSealError: The seal no longer opens (the builder writes its marker instead).
    """
    return open_sealed(sealed, user_id=row["user_id"], login_id=row["id"], field=USERNAME_FIELD)
