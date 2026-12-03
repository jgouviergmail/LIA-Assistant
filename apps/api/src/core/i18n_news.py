"""Labels for passive News cards in all application languages."""

from typing import Literal

from src.core.i18n import resolve_language
from src.core.i18n_types import Language

_LABELS: dict[Language, dict[str, str]] = {
    "fr": {
        "article": "Article",
        "pending": "Préparation en cours",
        "unavailable": "Texte indisponible dans ta langue",
    },
    "en": {
        "article": "Article",
        "pending": "Preparation in progress",
        "unavailable": "Text unavailable in your language",
    },
    "de": {
        "article": "Artikel",
        "pending": "Aufbereitung läuft",
        "unavailable": "Text in deiner Sprache nicht verfügbar",
    },
    "es": {
        "article": "Artículo",
        "pending": "Preparación en curso",
        "unavailable": "Texto no disponible en tu idioma",
    },
    "it": {
        "article": "Articolo",
        "pending": "Preparazione in corso",
        "unavailable": "Testo non disponibile nella tua lingua",
    },
    "zh-CN": {"article": "文章", "pending": "正在准备", "unavailable": "暂无你所用语言的文本"},
}


def news_label(key: Literal["article", "pending", "unavailable"], language: str) -> str:
    """Use the canonical language door for card wording."""
    return _LABELS[resolve_language(language)][key]
