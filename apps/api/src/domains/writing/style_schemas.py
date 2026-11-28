"""Bounded native Word formatting, with browser offsets in UTF-16 code units."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import WRITING_WORD_MAX_PARAGRAPH_CHARS


class WordFormatting(BaseModel):
    """Explicit direct properties; absent values keep the Office package's property."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    bold: bool | None = Field(default=None, strict=True, description="Direct bold override")
    italic: bool | None = Field(default=None, strict=True, description="Direct italic override")
    underline: bool | None = Field(
        default=None, strict=True, description="Direct underline override"
    )
    strike: bool | None = Field(default=None, strict=True, description="Strikethrough override")
    vertical: Literal["baseline", "subscript", "superscript"] | None = Field(
        default=None, description="Baseline position"
    )
    font_size: float | None = Field(
        default=None,
        ge=4,
        le=144,
        multiple_of=0.5,
        strict=True,
        description="Font size in points, in half-point steps",
    )
    color: Annotated[str | None, Field(pattern=r"^[0-9A-Fa-f]{6}$")] = Field(
        default=None, description="Six-digit RGB text color"
    )
    highlight: Literal["none", "yellow", "green", "cyan", "magenta"] | None = Field(
        default=None, description="Native Word highlight"
    )

    @property
    def has_overrides(self) -> bool:
        """Whether the span carries a direct property."""
        return any(value is not None for value in self.model_dump().values())


class _WordRange(BaseModel):
    """A nonempty, nonoverlapping span in a paragraph's visible text."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    start: int = Field(
        strict=True, ge=0, le=WRITING_WORD_MAX_PARAGRAPH_CHARS * 2, description="UTF-16 start"
    )
    end: int = Field(
        strict=True,
        ge=1,
        le=WRITING_WORD_MAX_PARAGRAPH_CHARS * 2,
        description="Exclusive UTF-16 end",
    )

    @model_validator(mode="after")
    def ordered(self) -> Self:
        """Refuse reversed or empty intervals."""
        if self.end <= self.start:
            raise ValueError("Style range must not be empty or reversed")
        return self


class WordStyleSpan(_WordRange):
    """Direct character properties over a selection."""

    formatting: WordFormatting = Field(description="Properties for this span")


class WordParagraphFormatting(BaseModel):
    """Paragraph properties remain separate from character selections."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    alignment: Literal["left", "center", "right", "both"] | None = Field(
        default=None, description="Paragraph alignment"
    )
    heading: int | None = Field(
        default=None, strict=True, ge=0, le=6, description="Heading level; zero restores body text"
    )
    list_kind: Literal["none", "bullet", "decimal"] | None = Field(
        default=None, description="Native list type"
    )
    line_spacing: float | None = Field(
        default=None, strict=True, ge=1, le=3, description="Line spacing multiplier"
    )


class WordParagraphSpan(_WordRange):
    """Selected words that form a native paragraph when exported."""

    formatting: WordParagraphFormatting = Field(description="Selected paragraph properties")

    @model_validator(mode="after")
    def has_properties(self) -> Self:
        """An empty local override must not create a paragraph or a revision."""
        if not self.formatting.model_dump(exclude_none=True):
            raise ValueError("A paragraph selection needs a formatting property")
        return self


def validate_style_spans(text: str, spans: tuple[_WordRange, ...]) -> None:
    """Validate against the exact words, including surrogate pair boundaries."""
    wire = text.encode("utf-16-le")
    previous_end = 0
    for span in spans:
        if span.start < previous_end or span.end * 2 > len(wire):
            raise ValueError("Style ranges overlap or exceed paragraph bounds")
        if span.start and 0xDC <= wire[span.start * 2 + 1] <= 0xDF:
            raise ValueError("Style starts inside a surrogate pair")
        wire[span.start * 2 : span.end * 2].decode("utf-16-le")
        previous_end = span.end
