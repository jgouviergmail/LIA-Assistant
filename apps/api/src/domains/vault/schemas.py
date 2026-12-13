"""What the vault's screen reads and sends (ADR-419).

No response carries a password or an authenticator key, and no response field could: a login
is read back as its site, its identifier and whether a key is kept. A request types both as a
``SecretStr``, so an accidental representation of the request never shows them; the password
reaches the seal exactly as typed — never stripped (only the identifier is) — and the key as
its site's alphabet reads it (``vault/authenticator``).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from src.core.constants import (
    VAULT_AUTHENTICATOR_KEY_MAX_LENGTH,
    VAULT_PASSWORD_MAX_LENGTH,
    VAULT_SITE_TYPED_MAX_LENGTH,
    VAULT_USERNAME_MAX_LENGTH,
)


def _identifier(value: str) -> str:
    """An identifier as typed, its surrounding spaces taken off; blank is refused.

    Args:
        value: What the person typed.

    Returns:
        The trimmed identifier.

    Raises:
        ValueError: The identifier is only spaces.
    """
    trimmed = value.strip()
    if not trimmed:
        raise ValueError("blank identifier")
    return trimmed


class VaultLoginResponse(BaseModel):
    """One kept login, as the screen lists it — never its password."""

    id: UUID = Field(..., description="The login's identity")
    site: str = Field(..., description="The https host it belongs to, without www")
    username: str | None = Field(
        default=None, description="The identifier it signs in with; None when unreadable"
    )
    readable: bool = Field(
        ..., description="False when its seals no longer open: the person replaces it"
    )
    authenticator: bool = Field(
        default=False,
        description="Whether the site's authenticator key is kept (never the key itself)",
    )
    created_at: datetime = Field(..., description="When it was kept")
    updated_at: datetime = Field(..., description="When it was last replaced")


class VaultPageResponse(BaseModel):
    """The vault's screen: the logins, how many, how many may be kept, the switch."""

    enabled: bool = Field(..., description="Whether the operator lets a person keep logins")
    logins: list[VaultLoginResponse] = Field(
        default_factory=list, description="Every kept login, by site"
    )
    total: int = Field(..., description="The exact number of logins kept")
    max_logins: int = Field(..., description="How many logins one account may keep")


class VaultLoginCreateRequest(BaseModel):
    """A login the person types: a site, an identifier, a password."""

    model_config = ConfigDict(extra="forbid")

    site: str = Field(
        ...,
        min_length=1,
        max_length=VAULT_SITE_TYPED_MAX_LENGTH,
        description="The site, as a host or any address on it",
    )
    username: str = Field(
        ...,
        min_length=1,
        max_length=VAULT_USERNAME_MAX_LENGTH,
        description="The identifier the site knows the person by",
    )
    password: SecretStr = Field(
        ...,
        min_length=1,
        max_length=VAULT_PASSWORD_MAX_LENGTH,
        description="The password, kept sealed exactly as typed and never returned",
    )
    authenticator_key: SecretStr | None = Field(
        default=None,
        min_length=1,
        max_length=VAULT_AUTHENTICATOR_KEY_MAX_LENGTH,
        description="The site's authenticator key, as it shows it (optional; never returned)",
    )

    @field_validator("username")
    @classmethod
    def _trim_username(cls, value: str) -> str:
        """Take the identifier's surrounding spaces off; refuse one made of spaces."""
        return _identifier(value)


class VaultLoginUpdateRequest(BaseModel):
    """What the person replaces in a login; its site never changes."""

    model_config = ConfigDict(extra="forbid")

    username: str | None = Field(
        default=None,
        min_length=1,
        max_length=VAULT_USERNAME_MAX_LENGTH,
        description="A new identifier",
    )
    password: SecretStr | None = Field(
        default=None,
        min_length=1,
        max_length=VAULT_PASSWORD_MAX_LENGTH,
        description="A new password, kept sealed exactly as typed",
    )
    authenticator_key: SecretStr | None = Field(
        default=None,
        min_length=1,
        max_length=VAULT_AUTHENTICATOR_KEY_MAX_LENGTH,
        description="A new authenticator key for the site",
    )
    forget_authenticator: bool = Field(
        default=False, description="Forget the kept authenticator key: LIA types no code"
    )

    @field_validator("username")
    @classmethod
    def _trim_username(cls, value: str | None) -> str | None:
        """Take the identifier's surrounding spaces off; refuse one made of spaces."""
        return None if value is None else _identifier(value)

    @model_validator(mode="after")
    def _one_way_for_the_key(self) -> VaultLoginUpdateRequest:
        """A key is replaced or forgotten, never both in one request."""
        if self.forget_authenticator and self.authenticator_key is not None:
            raise ValueError("a key is replaced or forgotten, not both")
        return self
