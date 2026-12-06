"""The words « Why watch it » adds to a work's searches, per angle and language.

« Why watch it » researches a work on the public web before writing (owner, 2026-12-05): what
the critics and the audience say of it, the anecdotes of its making, its director's career. Each
angle is one search, in the reader's language: the work's title and year with a few words that
turn a search engine towards that angle, or the director's name for the career. They are search
words, never prose a person reads nor an instruction a model follows.
"""

from typing import Final, Literal

from src.core.i18n import resolve_language
from src.core.i18n_types import Language

#: What a search is made for. The order is the order the searches run in.
MediaResearchAngle = Literal["reception", "anecdotes", "director"]
MEDIA_RESEARCH_ANGLES: Final[tuple[MediaResearchAngle, ...]] = (
    "reception",
    "anecdotes",
    "director",
)

_RECEPTION_WORDS: Final[dict[Language, str]] = {
    "fr": "critique avis presse",
    "en": "review critics",
    "es": "crítica reseña",
    "de": "Kritik Rezension",
    "it": "recensione critica",
    "zh-CN": "影评 评价",
}

_ANECDOTE_WORDS: Final[dict[Language, str]] = {
    "fr": "anecdotes tournage secrets",
    "en": "trivia behind the scenes",
    "es": "curiosidades rodaje",
    "de": "Hintergründe Dreharbeiten",
    "it": "curiosità dietro le quinte",
    "zh-CN": "幕后 花絮",
}

_DIRECTOR_WORDS: Final[dict[Language, str]] = {
    "fr": "réalisateur carrière filmographie",
    "en": "director career filmography",
    "es": "director trayectoria filmografía",
    "de": "Regisseur Karriere Filmografie",
    "it": "regista carriera filmografia",
    "zh-CN": "导演 生涯 作品",
}

_WORDS: Final[dict[MediaResearchAngle, dict[Language, str]]] = {
    "reception": _RECEPTION_WORDS,
    "anecdotes": _ANECDOTE_WORDS,
    "director": _DIRECTOR_WORDS,
}


def media_research_words(angle: MediaResearchAngle, language: str | None) -> str:
    """The words that turn a work's search towards an angle.

    Args:
        angle: What the search is made for.
        language: The reader's language; unknown or absent resolves as everywhere else.

    Returns:
        The words to add after the work's title, or after its director's name.
    """
    return _WORDS[angle][resolve_language(language)]
