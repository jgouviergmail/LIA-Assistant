"""The settings screen's contract: the view, a key, and the requests that change them.

Mirrored by ``apps/web/src/types/external-access.ts``. A key never carries its secret or its
hash; the secret travels once, in the answer of the request that made or rotated it.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from src.core.constants import EXTERNAL_ACCESS_LABEL_MAX_CHARS
from src.domains.external_access.vocabulary import AccessLevel


class KeyView(BaseModel):
    """One key, as the list shows it."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="The key's grant id.")
    label: str = Field(description="The person's own words for the device.")
    prefix: str = Field(description="The secret's first characters, to recognise it.")
    level: AccessLevel = Field(description="read, standard or full.")
    concise_answers: bool = Field(description="Answers as short as their facts allow.")
    created_at: datetime = Field(description="When the key was made.")
    last_used_at: datetime | None = Field(description="When a device last used it; null if never.")


class IssuedKeyView(BaseModel):
    """A key just made or rotated, with its secret: shown once, never again."""

    key: KeyView = Field(description="The key.")
    secret: str = Field(description="The secret a device sends; shown once.")


class ExternalAccessView(BaseModel):
    """The settings view of external access."""

    enabled: bool = Field(description="The person's switch.")
    rest_url: str = Field(description="The one address a device calls.")
    keys: list[KeyView] = Field(description="The keys that hold, newest first.")
    full_dispenses: list[str] = Field(
        description=(
            "The acts a Complete key answers in the person's place on this instance (ADR-420), "
            "in the act registry's words; empty when the operator switched permissions "
            "without asking off, and a Complete key then asks as a Standard one does."
        )
    )
    wait_default_seconds: int = Field(
        description="The seconds a request waits for its answer when it names no wait."
    )
    wait_max_seconds: int = Field(description="The most seconds a request may ask to wait.")


def clean_key_label(value: str) -> str:
    """A key's label as kept: trimmed, 1 to 128 characters, without NUL (both kinds of key).

    Args:
        value: The label as sent.

    Returns:
        The label to keep.

    Raises:
        ValueError: The label is empty, too long or holds a NUL.
    """
    label = value.strip()
    if not label or len(label) > EXTERNAL_ACCESS_LABEL_MAX_CHARS or "\x00" in label:
        raise ValueError("a label is 1 to 128 characters, without NUL")
    return label


class KeyCreateRequest(BaseModel):
    """A key the person makes."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(description="The person's own words for the device.")
    level: AccessLevel = Field(default=AccessLevel.STANDARD, description="The key's level.")
    concise_answers: StrictBool = Field(default=False, description="Concise answers.")

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return clean_key_label(value)


class KeyLevelRequest(BaseModel):
    """A new level for one key."""

    model_config = ConfigDict(extra="forbid")

    level: AccessLevel = Field(description="The key's new level.")


class KeyOptionsRequest(BaseModel):
    """The answer option of one key."""

    model_config = ConfigDict(extra="forbid")

    concise_answers: StrictBool = Field(description="Concise answers.")


class PreferencesUpdateRequest(BaseModel):
    """The person's switch."""

    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool = Field(description="Whether the person's devices may talk to LIA.")


class PreferencesView(BaseModel):
    """The person's switch, as stored."""

    enabled: bool = Field(description="Whether the person's devices may talk to LIA.")
