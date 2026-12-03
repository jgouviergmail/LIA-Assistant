"""Preserve already-local words; classify whole bounded windows without a model call."""

from collections.abc import Sequence
from dataclasses import dataclass

from src.core.constants import (
    NEWS_LANGUAGE_CONTEXT_MIN_LETTERS,
    NEWS_LANGUAGE_CORROBORATED_MIN_CONFIDENCE,
    NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT,
)
from src.core.i18n_types import canonical_language
from src.infrastructure.web_content.html import NewsBlock
from src.infrastructure.web_content.language import LanguageEvidence, identify_language


@dataclass(frozen=True, slots=True)
class LanguagePartition:
    """Every original block belongs to exactly one path, in its original order."""

    preserved: tuple[NewsBlock, ...]
    translate: tuple[NewsBlock, ...]


async def _block_evidence(text: str) -> tuple[LanguageEvidence, ...]:
    """Inspect every character, including a foreign tail; never classify only the lead."""
    ceiling = NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT
    return tuple(
        [
            await identify_language(text[offset : offset + ceiling])
            for offset in range(0, len(text), ceiling)
        ]
    )


@dataclass(frozen=True, slots=True)
class _Context:
    """What the article says of its own language, and on what ground.

    Attributes:
        language: The article's language, or none when its blocks do not settle one.
        identified: Whether words of the article were positively identified in it. A
            publisher's tag corroborating an uncertain reading is a weaker ground.
        declared: The publisher's own tag, canonical; never a ground by itself.
    """

    language: str | None
    identified: bool
    declared: str | None


def _can_preserve(
    block: NewsBlock,
    evidence: tuple[LanguageEvidence, ...],
    *,
    language: str,
    context: _Context,
) -> bool:
    """A block with no verdict of its own follows its article; a contradictory verdict wins."""
    if not any(character.isalpha() for character in block.text):
        return True
    for verdict in evidence:
        if verdict.language is not None:
            if canonical_language(verdict.language) != language:
                return False
        elif not _corroborated(verdict, language=language, context=context):
            return False
    return True


def _corroborated(verdict: LanguageEvidence, *, language: str, context: _Context) -> bool:
    """Whether an unsettled block is read in the article's language.

    A headline is short and made of names and figures: the identifier often proposes its
    language without reaching the verdict's confidence. Where the article's own words were
    identified in the reader's language, such a headline follows them. Measured on a French
    feed (2026-12-02): 105 leads identified, 19 of their headlines uncertain, all French.

    A foreign candidate at the corroboration floor is a contradiction and is translated. A
    weaker foreign guess yields only where the publisher's tag agrees with the article too.
    With no identified word, the floor and the agreeing tag are both required, as before.
    """
    if context.language != language:
        return False
    if verdict.reason == "insufficient_text":
        return True
    if verdict.reason != "uncertain":
        return False
    strong = verdict.confidence >= NEWS_LANGUAGE_CORROBORATED_MIN_CONFIDENCE
    if canonical_language(verdict.candidate_language) == language:
        return strong or context.identified
    return context.identified and context.declared == language and not strong


async def partition_language(
    blocks: Sequence[NewsBlock], *, language: str, declared_language: str | None
) -> LanguagePartition:
    """Use positive local evidence before a publisher hint, never a UI-language fallback.

    Long blocks are examined in complete windows. A title with no verdict of its own
    follows a homogeneous identified article language. A publisher hint can corroborate an
    uncertain detection, never stand alone. Unresolved words require translation. Numeric-only
    blocks are language-neutral and are always retained literally.
    """
    evidence = [await _block_evidence(block.text) for block in blocks]
    context = await _context_language(blocks, evidence, declared_language)
    preserved: list[NewsBlock] = []
    translate: list[NewsBlock] = []
    for block, proof in zip(blocks, evidence, strict=True):
        destination = (
            preserved
            if _can_preserve(block, proof, language=language, context=context)
            else translate
        )
        destination.append(block)
    return LanguagePartition(tuple(preserved), tuple(translate))


async def _context_language(
    blocks: Sequence[NewsBlock],
    evidence: Sequence[tuple[LanguageEvidence, ...]],
    declared: str | None,
) -> _Context:
    """Corroborate a short title against its article; no declaration-only bypass."""
    hint = canonical_language(declared)
    identified = {item.language for group in evidence for item in group if item.language}
    if len(identified) == 1:
        return _Context(canonical_language(next(iter(identified))), True, hint)
    if (
        identified
        or sum(len(block.text) + 1 for block in blocks) > NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT
    ):
        return _Context(None, False, hint)
    combined = await identify_language(
        " ".join(block.text for block in blocks), min_letters=NEWS_LANGUAGE_CONTEXT_MIN_LETTERS
    )
    if combined.language is not None:
        # Read as one text, the blocks are identified; none of them is by itself.
        return _Context(canonical_language(combined.language), False, hint)
    if (
        hint is not None
        and combined.reason == "uncertain"
        and _corroborated(combined, language=hint, context=_Context(hint, False, hint))
    ):
        return _Context(hint, False, hint)
    return _Context(None, False, hint)
