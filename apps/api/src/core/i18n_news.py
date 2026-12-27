"""Labels for passive News cards in all application languages."""

from typing import Literal

from src.core.i18n import resolve_language
from src.core.i18n_types import Language

_LABELS: dict[Language, dict[str, str]] = {
    "fr": {
        "article": "Article",
        "pending": "Préparation en cours",
        "unavailable": "Texte indisponible dans ta langue",
        "figures_to_check": "Chiffre à vérifier",
    },
    "en": {
        "article": "Article",
        "pending": "Preparation in progress",
        "unavailable": "Text unavailable in your language",
        "figures_to_check": "Figure to check",
    },
    "de": {
        "article": "Artikel",
        "pending": "Aufbereitung läuft",
        "unavailable": "Text in deiner Sprache nicht verfügbar",
        "figures_to_check": "Zahl zu prüfen",
    },
    "es": {
        "article": "Artículo",
        "pending": "Preparación en curso",
        "unavailable": "Texto no disponible en tu idioma",
        "figures_to_check": "Cifra por verificar",
    },
    "it": {
        "article": "Articolo",
        "pending": "Preparazione in corso",
        "unavailable": "Testo non disponibile nella tua lingua",
        "figures_to_check": "Cifra da verificare",
    },
    "zh-CN": {
        "article": "文章",
        "pending": "正在准备",
        "unavailable": "暂无你所用语言的文本",
        "figures_to_check": "数字待核实",
    },
}


def news_label(
    key: Literal["article", "pending", "unavailable", "figures_to_check"], language: str
) -> str:
    """Use the canonical language door for card wording."""
    return _LABELS[resolve_language(language)][key]
