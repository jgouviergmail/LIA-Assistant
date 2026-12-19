"""The voices of a live provider: their listing and a sample of one (ADR-299, wave 2 spec A4).

Extracted from ``live/schemas`` (2026-12-17) when the Fish Audio Realtime voices'
``label`` would have grown it past the logical-size ceiling; ``live/schemas``
re-exports them, the one door the live domain imports its shapes through.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LiveVoice(BaseModel):
    """One prebuilt voice."""

    name: str
    characteristic: str = Field("", description="The provider's own one-word description.")
    label: str | None = Field(
        None,
        description=(
            "The name the voice is shown under, when its id is not one (a library voice "
            "of Fish Audio's Realtime API is a 32-hex id); None shows the id."
        ),
    )


class LiveVoiceSampleRequest(BaseModel):
    """Hear a voice before choosing it (wave 2 spec A4), on the person's key."""

    provider: str = Field("gemini", max_length=32, description="The live provider id.")
    voice: str = Field(..., min_length=1, max_length=64, description="A published voice name.")
    api_key: str | None = Field(
        None,
        min_length=8,
        max_length=512,
        description="The key the form holds (before the connector exists); the stored one otherwise.",
    )


class LiveVoiceSampleResponse(BaseModel):
    """A short WAV the browser plays as is."""

    audio_base64: str = Field(..., description="The WAV file, base64.")
    sample_rate: int = Field(..., description="Samples per second of the PCM inside.")
    format: Literal["wav"] = Field("wav", description="The container: WAV, 16-bit mono.")


class LiveVoicesResponse(BaseModel):
    """The voices a provider offers, with where the list comes from."""

    provider: str = Field(
        ...,
        description=(
            "The live provider the voices belong to — the settings list ONE provider's "
            "voices at a time and must not hand a stale answer to another (wave 2 A10)."
        ),
    )
    voices: list[LiveVoice]
    provenance: Literal["discovered", "published", "portal"] = Field(
        ...,
        description=(
            "discovered = a listing endpoint answered; published = the vendored list "
            "(measured 2026-09-18: Gemini offers no listing and silently accepts an "
            "unknown name, so the form offers the list and refuses a name off it); "
            "portal = the voice is the agent's own, administered on the provider portal "
            "(ADR-300 wave 4), so the list is empty by design."
        ),
    )
    published_at: str | None = Field(
        None, description="Date of the vendored list (published only)."
    )
    source: str | None = Field(None, description="Where the vendored list was read from.")


__all__ = ["LiveVoice", "LiveVoiceSampleRequest", "LiveVoiceSampleResponse", "LiveVoicesResponse"]
