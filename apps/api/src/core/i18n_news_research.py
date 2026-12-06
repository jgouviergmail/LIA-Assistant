"""The words an explanation's research adds to an article's title, per angle and language.

« Explain » researches its subject from several angles (ADR-402 amendment 2026-12-02 (c)):
what other publications report, the subject's background, what analysts make of it (2026-12-05),
where it may lead. Each angle is one search of the article's own title, in the reader's
language, with a few words that turn a search engine towards that angle. They are search
words, never prose a person reads nor an instruction a model follows; the title alone searches
the first angle.
"""

from typing import Final, Literal

from src.core.i18n import resolve_language
from src.core.i18n_types import Language

#: What a search is made for. The order is the order the searches run in.
NewsResearchAngle = Literal["coverage", "background", "analysis", "outlook"]
NEWS_RESEARCH_ANGLES: Final[tuple[NewsResearchAngle, ...]] = (
    "coverage",
    "background",
    "analysis",
    "outlook",
)

_BACKGROUND_WORDS: Final[dict[Language, str]] = {
    "fr": "contexte explications",
    "en": "background explained",
    "es": "contexto explicación",
    "de": "Hintergrund Erklärung",
    "it": "contesto spiegazione",
    "zh-CN": "背景 解读",
}

#: What analysts make of it (2026-12-05): the expert reading the owner's method asks for.
_ANALYSIS_WORDS: Final[dict[Language, str]] = {
    "fr": "décryptage enjeux analyse",
    "en": "what it means implications analysis",
    "es": "claves implicaciones análisis",
    "de": "Einordnung Bedeutung Analyse",
    "it": "retroscena implicazioni analisi",
    "zh-CN": "深度解读 影响 意义",
}

_OUTLOOK_WORDS: Final[dict[Language, str]] = {
    "fr": "analyse perspectives scénarios",
    "en": "analysis outlook scenarios",
    "es": "análisis perspectivas escenarios",
    "de": "Analyse Ausblick Szenarien",
    "it": "analisi prospettive scenari",
    "zh-CN": "分析 前景 预测",
}


def research_words(angle: NewsResearchAngle, language: str | None) -> str:
    """The words that turn a search of a title towards an angle.

    Args:
        angle: What the search is made for.
        language: The reader's language; unknown or absent resolves as everywhere else.

    Returns:
        The words to add after the title; empty for the plain coverage of the title.
    """
    if angle == "coverage":
        return ""
    words = {
        "background": _BACKGROUND_WORDS,
        "analysis": _ANALYSIS_WORDS,
        "outlook": _OUTLOOK_WORDS,
    }[angle]
    return words[resolve_language(language)]
