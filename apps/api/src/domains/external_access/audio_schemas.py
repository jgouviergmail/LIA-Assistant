"""The Audio Direct settings section's contract: its view, a key, and the request that makes one.

Mirrored by ``apps/web/src/types/external-audio-access.ts``. An Audio Direct key has no level and
no option (spec 2026-12-15 § 5.1). A key never carries its secret or its hash; the secret
travels once, in the answer of the request that made or rotated it.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.domains.external_access.schemas import clean_key_label


class AudioKeyView(BaseModel):
    """One Audio Direct key, as the list shows it."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="The key's grant id.")
    label: str = Field(description="The person's own words for the device.")
    prefix: str = Field(description="The secret's first characters, to recognise it.")
    created_at: datetime = Field(description="When the key was made.")
    last_used_at: datetime | None = Field(description="When a device last used it; null if never.")


class IssuedAudioKeyView(BaseModel):
    """An Audio Direct key just made or rotated, with its secret: shown once, never again."""

    key: AudioKeyView = Field(description="The key.")
    secret: str = Field(description="The secret the device sends; shown once.")


class AudioDirectView(BaseModel):
    """The settings view of the Audio Direct access."""

    live_url: str = Field(description="The address a device opens its voice sessions at.")
    keys: list[AudioKeyView] = Field(description="The keys that hold, newest first.")


class AudioKeyCreateRequest(BaseModel):
    """An Audio Direct key the person makes: a name for the device, nothing else."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(description="The person's own words for the device.")

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return clean_key_label(value)
