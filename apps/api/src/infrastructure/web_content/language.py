"""Offline source-language evidence, unrestricted by the application's output languages."""

import asyncio
from dataclasses import dataclass
from functools import cache
from threading import Lock
from typing import TYPE_CHECKING, Literal

from src.core.constants import (
    NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT,
    NEWS_LANGUAGE_MIN_CONFIDENCE_DEFAULT,
    NEWS_LANGUAGE_MIN_LETTERS_DEFAULT,
)

if TYPE_CHECKING:
    from py3langid.langid import LanguageIdentifier

_load_lock = Lock()


@dataclass(frozen=True, slots=True)
class LanguageEvidence:
    """Unknown is evidence too; this is never an application language fallback."""

    language: str | None
    confidence: float
    reason: Literal["identified", "insufficient_text", "uncertain", "too_large"]
    candidate_language: str | None = None


@cache
def _classifier() -> LanguageIdentifier:
    """Load lazily under the caller's lock, once per worker; never mutate language selection."""
    from py3langid.langid import MODEL_FILE, LanguageIdentifier

    return LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)


def _identify(text: str, min_confidence: float) -> LanguageEvidence:
    with _load_lock:
        model = _classifier()
    label, probability = model.classify(text)
    confidence = float(probability)
    if not 0.0 <= confidence <= 1.0:
        return LanguageEvidence(None, 0.0, "uncertain")
    if confidence < min_confidence:
        return LanguageEvidence(None, confidence, "uncertain", str(label))
    return LanguageEvidence(str(label), confidence, "identified")


async def identify_language(
    text: str,
    *,
    min_letters: int = NEWS_LANGUAGE_MIN_LETTERS_DEFAULT,
    max_characters: int = NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT,
    min_confidence: float = NEWS_LANGUAGE_MIN_CONFIDENCE_DEFAULT,
) -> LanguageEvidence:
    """Classify one whole bounded evidence block off the event loop.

    Args:
        text: Source words. Callers must inspect each block, not only an article's lead.
        min_letters: Minimum alphabetic evidence for a positive verdict.
        max_characters: Work ceiling; a longer block is unknown, never silently sampled.
        min_confidence: Minimum probability to publish the classifier's source code.

    Returns:
        A source code or an explicit unknown reason. Unknown requires translation.
    """
    if len(text) > max_characters:
        return LanguageEvidence(None, 0.0, "too_large")
    if sum(char.isalpha() for char in text) < min_letters:
        return LanguageEvidence(None, 0.0, "insufficient_text")
    return await asyncio.to_thread(_identify, text, min_confidence)
