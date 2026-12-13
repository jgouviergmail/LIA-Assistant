"""The vault's sealing: authenticated encryption bound to what it seals (ADR-419).

ONE module seals and opens every secret of the vault. AES-256-GCM with a fresh 12-byte nonce
per seal; the associated data names the key version, the account, the login and the field, so
a sealed value moved to another row, another account or another field does not open — the tag
refuses it. The key is derived from the deployment's existing key by HKDF-SHA256 under the
vault's own label: nothing new to deploy, and the vault never seals with the key every other
column uses. Each seal names its key version, so a rotation can read the old ones while it
rewrites them.
"""

from __future__ import annotations

import base64
import re
import secrets
from functools import cache
from typing import Final
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src.core.config import settings

#: The key version every new seal carries.
VAULT_KEY_VERSION: Final = 1
#: The versions a seal may name and still open; a rotation adds the new one here.
_OPENABLE_VERSIONS: Final = {f"v{VAULT_KEY_VERSION}": VAULT_KEY_VERSION}
#: GCM's nonce, fresh for every seal.
_NONCE_BYTES: Final = 12
#: AES-256.
_KEY_BYTES: Final = 32
#: A seal's body, read as written: the url-safe alphabet and its padding, nothing skipped.
_BODY: Final = re.compile(r"[A-Za-z0-9_-]+={0,2}")


class VaultSealError(Exception):
    """A sealed value that does not open: altered, moved, or sealed under another key."""


@cache
def _cipher(version: int) -> AESGCM:
    """The vault's cipher for one key version, derived from the deployment's key."""
    material = base64.urlsafe_b64decode(settings.fernet_key.encode())
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=_KEY_BYTES,
        salt=None,
        info=f"lia-vault/v{version}".encode(),
    ).derive(material)
    return AESGCM(key)


def _bound_to(version: int, user_id: UUID, login_id: UUID, field: str) -> bytes:
    """What a seal is bound to: it opens for this version, account, login and field alone."""
    return f"lia-vault|v{version}|{user_id}|{login_id}|{field}".encode()


def seal(value: str, *, user_id: UUID, login_id: UUID, field: str) -> str:
    """Seal a secret for one field of one login of one account.

    Args:
        value: The secret.
        user_id: The account it belongs to.
        login_id: The login it belongs to.
        field: The login's field it fills.

    Returns:
        ``v<version>:<base64url(nonce + ciphertext + tag)>``.
    """
    nonce = secrets.token_bytes(_NONCE_BYTES)
    sealed = _cipher(VAULT_KEY_VERSION).encrypt(
        nonce, value.encode(), _bound_to(VAULT_KEY_VERSION, user_id, login_id, field)
    )
    return f"v{VAULT_KEY_VERSION}:{base64.urlsafe_b64encode(nonce + sealed).decode()}"


def open_sealed(sealed: str, *, user_id: UUID, login_id: UUID, field: str) -> str:
    """Open a sealed secret where it was sealed: the same account, login and field.

    Args:
        sealed: The stored value.
        user_id: The account reading it.
        login_id: The login it is read from.
        field: The field it is read from.

    Returns:
        The secret.

    Raises:
        VaultSealError: The value is malformed, altered, moved, or of a key no version opens.
    """
    head, _, body = sealed.partition(":")
    version = _OPENABLE_VERSIONS.get(head)
    if version is None or not _BODY.fullmatch(body):
        raise VaultSealError
    try:
        raw = base64.urlsafe_b64decode(body.encode())
        opened = _cipher(version).decrypt(
            raw[:_NONCE_BYTES], raw[_NONCE_BYTES:], _bound_to(version, user_id, login_id, field)
        )
    except (InvalidTag, ValueError) as exc:
        raise VaultSealError from exc
    return opened.decode()
