"""The labels of the four psyche settings a sparse patch can name."""

from src.core.i18n_types import Language

PSYCHE_SETTINGS_COPY: dict[Language, tuple[str, str, str, str]] = {
    "fr": (
        "Activer la psyché",
        "Afficher l’avatar émotionnel",
        "Sensibilité émotionnelle (0–100)",
        "Stabilité de l’humeur (0–100)",
    ),
    "en": (
        "Enable psyche",
        "Show emotional avatar",
        "Emotional sensitivity (0–100)",
        "Mood stability (0–100)",
    ),
    "de": (
        "Psyche aktivieren",
        "Emotionalen Avatar anzeigen",
        "Emotionale Sensibilität (0–100)",
        "Stimmungsstabilität (0–100)",
    ),
    "es": (
        "Activar la psique",
        "Mostrar avatar emocional",
        "Sensibilidad emocional (0–100)",
        "Estabilidad del ánimo (0–100)",
    ),
    "it": (
        "Attiva la psiche",
        "Mostra avatar emotivo",
        "Sensibilità emotiva (0–100)",
        "Stabilità dell’umore (0–100)",
    ),
    "zh-CN": (
        "启用心理引擎",
        "显示情感头像",
        "情感敏感度（0–100）",
        "情绪稳定性（0–100）",
    ),
}
