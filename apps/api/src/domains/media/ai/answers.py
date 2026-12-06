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


class CitedLine(OutputSchema):
    """One thing a page says of the work, with the words it says it in."""

    text: str = Field(description="What the page says, in the reader's language.")
    page: int = Field(description="The number of the page it comes from, as listed.")
    quote: str = Field(description="The page's own words it rests on, copied exactly.")


class WorkWhy(OutputSchema):
    """Why a film or a programme may be worth the person's time, from what is said of it."""

    pitch: str = Field(description="Why it is worth watching: what it is, never its plot again.")
    reception: list[CitedLine] = Field(
        default_factory=list, description="What critics and viewers say of it, page by page."
    )
    anecdotes: list[CitedLine] = Field(
        default_factory=list, description="Anecdotes of its making, page by page."
    )
    career: str = Field(default="", description="Its director's career, from the facts given.")
    tips: list[str] = Field(default_factory=list, description="How to make the most of it.")


class TranslatedText(OutputSchema):
    """A text in the reader's language."""

    text: str = Field(description="The translation alone, plain.")


__all__ = [
    "CitedLine",
    "PickReason",
    "SearchFilters",
    "TonightReasons",
    "TranslatedText",
    "WorkWhy",
]
