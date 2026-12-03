"""What the Media section's AI asks a model to answer (lot H): one ``OutputSchema`` each.

Read leniently, on purpose: no field carries a length, a count or a vocabulary the model
could overrun, since a schema bound a model breaks refuses the WHOLE paid answer (24 Nov
2026, five cards). Each prompt states its bounds (a placeholder its loader fills, ADR-184);
the code holds the answer to them — a reason or a brief cut on a word, a list cut to its
count, a value outside its vocabulary set aside and counted, never echoed.
"""

from __future__ import annotations

from pydantic import Field

from src.infrastructure.llm.output_schema import OutputSchema


class PickReason(OutputSchema):
    """One pick's reason."""

    pick: int = Field(description="The pick's number, as listed.")
    reason: str = Field(description="Why it is worth the evening: one sentence.")


class TonightReasons(OutputSchema):
    """Tonight's reasons, one per pick."""

    reasons: list[PickReason] = Field(description="One reason per pick, in the picks' order.")


class SearchFilters(OutputSchema):
    """The page's own filters, read from what the person typed."""

    view: str | None = Field(default=None, description="One view as listed, or none.")
    day: str | None = Field(default=None, description="One covered day as listed, or none.")
    genres: list[str] = Field(default_factory=list, description="Genres as listed.")
    moments: list[str] = Field(default_factory=list, description="Moments of the day as listed.")
    channels: list[str] = Field(default_factory=list, description="Channel names as listed.")
    origin: str | None = Field(
        default=None, description="One origin of the films as listed, or none."
    )
    title_words: str | None = Field(
        default=None, description="Words to look for in titles and descriptions, or none."
    )
    kind: str | None = Field(default=None, description="Stream: movie or tv as listed, or none.")
    platform: str | None = Field(
        default=None, description="Stream platform code as listed, or none."
    )


class WorkBrief(OutputSchema):
    """Why a film or a programme may be worth the person's time."""

    brief: str = Field(description="Two or three sentences.")


class TranslatedText(OutputSchema):
    """A text in the reader's language."""

    text: str = Field(description="The translation alone, plain.")


__all__ = ["PickReason", "SearchFilters", "TonightReasons", "TranslatedText", "WorkBrief"]
