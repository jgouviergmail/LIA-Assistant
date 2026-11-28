"""The words of a weather alert notification, in the six languages.

A rule's notification is titled by the rule's own name (the person's words) and
says the measure, the value met, when, where, and the threshold; an authority's
alert is titled by its level and quotes its title and source. Instants are on the
person's clock, in each language's short date-and-time form. No text here is
read by a model.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from src.core.i18n import resolve_language
from src.core.i18n_cards import CardLabel, card_label
from src.core.i18n_types import Language

#: Each measure's name, as a notification states it (keys: ``AlertMetric`` values).
METRIC_NAMES: dict[str, dict[Language, str]] = {
    "temperature": {
        "fr": "Température",
        "en": "Temperature",
        "de": "Temperatur",
        "es": "Temperatura",
        "it": "Temperatura",
        "zh-CN": "气温",
    },
    "precipitation_probability": {
        "fr": "Risque de pluie",
        "en": "Chance of rain",
        "de": "Regenwahrscheinlichkeit",
        "es": "Probabilidad de lluvia",
        "it": "Probabilità di pioggia",
        "zh-CN": "降雨概率",
    },
    "wind_speed": {
        "fr": "Vent",
        "en": "Wind",
        "de": "Wind",
        "es": "Viento",
        "it": "Vento",
        "zh-CN": "风速",
    },
    "wind_gust": {
        "fr": "Rafales",
        "en": "Gusts",
        "de": "Böen",
        "es": "Ráfagas",
        "it": "Raffiche",
        "zh-CN": "阵风",
    },
    "uv_index": {
        "fr": "Indice UV",
        "en": "UV index",
        "de": "UV-Index",
        "es": "Índice UV",
        "it": "Indice UV",
        "zh-CN": "紫外线指数",
    },
    "humidity": {
        "fr": "Humidité",
        "en": "Humidity",
        "de": "Luftfeuchtigkeit",
        "es": "Humedad",
        "it": "Umidità",
        "zh-CN": "湿度",
    },
    "thunderstorm_probability": {
        "fr": "Risque d'orage",
        "en": "Thunderstorm risk",
        "de": "Gewitterrisiko",
        "es": "Riesgo de tormenta",
        "it": "Rischio di temporale",
        "zh-CN": "雷暴风险",
    },
    "cloud_cover": {
        "fr": "Couverture nuageuse",
        "en": "Cloud cover",
        "de": "Bewölkung",
        "es": "Nubosidad",
        "it": "Copertura nuvolosa",
        "zh-CN": "云量",
    },
}

#: Where the weather was read (keys: ``AlertPlace`` values a sweep reads).
PLACE_PHRASES: dict[str, dict[Language, str]] = {
    "home": {
        "fr": "à ton domicile",
        "en": "at home",
        "de": "zu Hause",
        "es": "en casa",
        "it": "a casa",
        "zh-CN": "在家",
    },
    "position": {
        "fr": "là où tu te trouves",
        "en": "where you are",
        "de": "an deinem Standort",
        "es": "donde estás",
        "it": "dove ti trovi",
        "zh-CN": "在你所在的位置",
    },
}

#: The short date-and-time form of each language (strftime), on the person's clock.
_STAMP_FORMATS: dict[Language, str] = {
    "fr": "%d/%m %H:%M",
    "en": "%m/%d %I:%M %p",
    "de": "%d.%m. %H:%M",
    "es": "%d/%m %H:%M",
    "it": "%d/%m %H:%M",
    "zh-CN": "%m月%d日 %H:%M",
}

_NOW: dict[Language, str] = {
    "fr": "en ce moment",
    "en": "right now",
    "de": "gerade jetzt",
    "es": "en este momento",
    "it": "in questo momento",
    "zh-CN": "当前",
}

_EXPECTED: dict[Language, str] = {
    "fr": "prévu le {stamp}",
    "en": "expected {stamp}",
    "de": "erwartet am {stamp}",
    "es": "previsto el {stamp}",
    "it": "previsto il {stamp}",
    "zh-CN": "预计 {stamp}",
}

_RULE_BODY: dict[Language, str] = {
    "fr": "{metric} : {observed} {when}, {place} (seuil {comparison} {threshold}).",
    "en": "{metric}: {observed} {when}, {place} (threshold {comparison} {threshold}).",
    "de": "{metric}: {observed} {when}, {place} (Schwelle {comparison} {threshold}).",
    "es": "{metric}: {observed} {when}, {place} (umbral {comparison} {threshold}).",
    "it": "{metric}: {observed} {when}, {place} (soglia {comparison} {threshold}).",
    "zh-CN": "{metric}：{observed}，{when}，{place}（阈值 {comparison} {threshold}）。",
}

_OFFICIAL_TITLE: dict[Language, str] = {
    "fr": "Alerte officielle — {level}",
    "en": "Official alert — {level}",
    "de": "Amtliche Warnung — {level}",
    "es": "Aviso oficial — {level}",
    "it": "Allerta ufficiale — {level}",
    "zh-CN": "官方预警 — {level}",
}

_OFFICIAL_UNTIL: dict[Language, str] = {
    "fr": "jusqu'au {stamp}",
    "en": "until {stamp}",
    "de": "bis {stamp}",
    "es": "hasta el {stamp}",
    "it": "fino al {stamp}",
    "zh-CN": "至 {stamp}",
}

_OFFICIAL_FROM: dict[Language, str] = {
    "fr": "à partir du {stamp}",
    "en": "from {stamp}",
    "de": "ab {stamp}",
    "es": "desde el {stamp}",
    "it": "dal {stamp}",
    "zh-CN": "自 {stamp} 起",
}

_OFFICIAL_BODY: dict[Language, str] = {
    "fr": "{title} ({source}), {place}{period}.",
    "en": "{title} ({source}), {place}{period}.",
    "de": "{title} ({source}), {place}{period}.",
    "es": "{title} ({source}), {place}{period}.",
    "it": "{title} ({source}), {place}{period}.",
    "zh-CN": "{title}（{source}），{place}{period}。",
}

#: The authority's level names: the cards' own labels, one vocabulary.
_LEVEL_LABELS: dict[str, CardLabel] = {
    "EXTREME": "weather_alert_extreme",
    "SEVERE": "weather_alert_severe",
    "MODERATE": "weather_alert_moderate",
    "MINOR": "weather_alert_minor",
}

#: The unit written after a value: a space before a word, none before a symbol.
_UNIT_SEPARATOR = {"km/h": " "}


def _stamp(moment: datetime, zone: ZoneInfo, language: Language) -> str:
    return moment.astimezone(zone).strftime(_STAMP_FORMATS[language])


def format_value(value: float, unit: str) -> str:
    """A value and its unit, as a notification writes them (« 1.5°C », « 45 km/h »)."""
    number = f"{value:g}"
    return f"{number}{_UNIT_SEPARATOR.get(unit, '')}{unit}" if unit else number


def rule_notification(
    *,
    name: str,
    metric: str,
    comparison: str,
    threshold: str,
    observed: str,
    at: datetime,
    now: datetime,
    place: str,
    zone: ZoneInfo,
    language: str | None,
) -> tuple[str, str]:
    """A rule's notification: its title (the rule's name) and its body.

    Args:
        name: The rule's name, the person's words.
        metric: The measure (``AlertMetric`` value).
        comparison: ``≥`` or ``≤``.
        threshold: The threshold with its unit (:func:`format_value`).
        observed: The value met with its unit.
        at: When it is met.
        now: The evaluation instant (« right now » when ``at`` is not ahead of it).
        place: ``home`` or ``position``.
        zone: The person's zone.
        language: The person's language.

    Returns:
        ``(title, body)``.
    """
    lang = resolve_language(language)
    when = _NOW[lang] if at <= now else _EXPECTED[lang].format(stamp=_stamp(at, zone, lang))
    body = _RULE_BODY[lang].format(
        metric=METRIC_NAMES[metric][lang],
        observed=observed,
        when=when,
        place=PLACE_PHRASES[place][lang],
        comparison=comparison,
        threshold=threshold,
    )
    return name, body


def official_notification(
    *,
    title: str,
    severity: str,
    source: str,
    start: datetime | None,
    end: datetime | None,
    now: datetime,
    place: str,
    zone: ZoneInfo,
    language: str | None,
) -> tuple[str, str]:
    """An authority's alert notification: titled by its level, quoting its title and source.

    Args:
        title: The authority's title, as issued.
        severity: The provider's level (``EXTREME``…``MINOR``).
        source: The authority's name.
        start: When it starts, when stated.
        end: When it ends, when stated.
        now: The evaluation instant (« from » for an alert not started yet).
        place: ``home`` or ``position``.
        zone: The person's zone.
        language: The person's language.

    Returns:
        ``(title, body)``.
    """
    lang = resolve_language(language)
    label = _LEVEL_LABELS.get(severity.upper(), "weather_alert_unknown")
    period = ""
    if start is not None and start > now:
        period = " " + _OFFICIAL_FROM[lang].format(stamp=_stamp(start, zone, lang))
    elif end is not None:
        period = " " + _OFFICIAL_UNTIL[lang].format(stamp=_stamp(end, zone, lang))
    body = _OFFICIAL_BODY[lang].format(
        title=title, source=source, place=PLACE_PHRASES[place][lang], period=period
    )
    return _OFFICIAL_TITLE[lang].format(level=card_label(label, lang)), body
