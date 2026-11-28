"""The authorities' official alerts at the head of a weather card.

What an alert says is the AUTHORITY's: its title is shown as issued, its level
named in the reader's language, its period on the reader's clock (« Jusqu'à
06:00 » for an alert in force, « À partir de Sam 21:00 » for one announced),
its source a link only when it is a web address (a provider value is third-party
data). An alert whose end has passed when the card is drawn is not shown. A
read that failed is said (``unavailable``, ADR-292); « no alert » and « not
covered » are silence: a card never invents a reassurance, and never states a
warning the period does not carry.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core.i18n_cards import CardLabel, card_label
from src.core.i18n_dates import get_day_name_short
from src.core.i18n_drafts import label_separator
from src.core.time_utils import convert_to_user_timezone
from src.domains.agents.display.components import base as display_base
from src.domains.agents.display.components.base import RenderContext, escape_html, format_time
from src.domains.agents.display.icons import Icons, icon
from src.domains.agents.display.urls import safe_url
from src.domains.agents.display.values import list_values, scalar_text

#: The level names, by the provider's severity; any other value is « unspecified ».
_LEVELS: dict[str, CardLabel] = {
    "EXTREME": "weather_alert_extreme",
    "SEVERE": "weather_alert_severe",
    "MODERATE": "weather_alert_moderate",
    "MINOR": "weather_alert_minor",
}
_UNKNOWN_LEVEL = "UNKNOWN"
_WEB_ADDRESS = re.compile(r"https?://", re.IGNORECASE)


def _instant(value: object, timezone: str) -> datetime | None:
    """A stated instant on the reader's clock; ``None`` when absent or unreadable."""
    return convert_to_user_timezone(value, timezone) if isinstance(value, str) and value else None


def _when(moment: datetime, today: datetime, ctx: RenderContext) -> str:
    """The time alone on the reader's today, the weekday before it otherwise."""
    clock = format_time(moment, ctx.language, ctx.timezone)
    if moment.date() == today.date():
        return clock
    return f"{get_day_name_short(moment.weekday(), ctx.language)} {clock}"


def _reader_now(ctx: RenderContext) -> datetime | None:
    """The display's one clock on the reader's zone; ``None`` for an unknown zone."""
    try:
        zone = ZoneInfo(ctx.timezone)
    except ZoneInfoNotFoundError, ValueError:
        return None
    return display_base.display_now(zone)


def _ended(alert: Mapping[str, object], ctx: RenderContext, now: datetime | None) -> bool:
    ends = _instant(alert.get("ends"), ctx.timezone)
    return now is not None and ends is not None and ends <= now


def _period(alert: Mapping[str, object], ctx: RenderContext, now: datetime | None) -> str:
    """« Until … » for an alert in force, « From … » for one announced, nothing without an end."""
    if now is None:
        return ""
    starts = _instant(alert.get("starts"), ctx.timezone)
    ends = _instant(alert.get("ends"), ctx.timezone)
    if starts is not None and starts > now:
        return f'{card_label("weather_alert_from", ctx.language)} {_when(starts, now, ctx)}'
    if ends is not None:
        return f'{card_label("weather_alert_until", ctx.language)} {_when(ends, now, ctx)}'
    return ""


def _source(alert: Mapping[str, object], ctx: RenderContext) -> str:
    name = scalar_text(alert.get("source"))
    url = scalar_text(alert.get("source_url"))
    href = safe_url(url) if _WEB_ADDRESS.match(url) else ""
    # A nameless source is shown by its address only when that address is a link.
    shown = escape_html(name or (url if href else ""))
    if not shown:
        return ""
    value = f'<a href="{href}" target="_blank" rel="noopener">{shown}</a>' if href else shown
    label = escape_html(
        card_label("weather_alert_source", ctx.language) + label_separator(ctx.language)
    )
    return f'<span class="lia-weather-alert__source">{label}{value}</span>'


def _alert_html(alert: Mapping[str, object], ctx: RenderContext, now: datetime | None) -> str:
    severity = scalar_text(alert.get("severity")).upper()
    level = severity if severity in _LEVELS else _UNKNOWN_LEVEL
    level_name = card_label(_LEVELS.get(level, "weather_alert_unknown"), ctx.language)
    period = _period(alert, ctx, now)
    meta = (
        [f'<span class="lia-weather-alert__period">{escape_html(period)}</span>'] if period else []
    )
    if source := _source(alert, ctx):
        meta.append(source)
    meta_html = f'<p class="lia-weather-alert__meta">{"".join(meta)}</p>' if meta else ""
    # The level reaches the stylesheet as a CLASS modifier: the chat's sanitizer
    # keeps `className` on a list item and strips its `data-*`.
    return (
        f'<li class="lia-weather-alert lia-weather-alert--{level.lower()}">{icon(Icons.WARNING)}'
        '<div class="lia-weather-alert__body">'
        f'<p class="lia-weather-alert__head"><span class="lia-weather-alert__level">{escape_html(level_name)}</span> '
        f'<span class="lia-weather-alert__title">{escape_html(scalar_text(alert.get("title")))}</span></p>'
        f"{meta_html}</div></li>"
    )


def official_alerts_banner(value: object, ctx: RenderContext) -> str:
    """The official alerts a weather reading carries, as the head of its card.

    Args:
        value: The reading's ``official_alerts`` (``tools/weather_official_alerts``:
            ``{"status", "alerts", "truncated"?}``); anything else shows nothing.
        ctx: The render context (language and display timezone).

    Returns:
        The banner, a line saying the alerts could not be read, or ``""``.
    """
    if not isinstance(value, Mapping):
        return ""
    now = _reader_now(ctx)
    alerts = [
        alert
        for alert in list_values(value.get("alerts"))
        if isinstance(alert, Mapping)
        and scalar_text(alert.get("title"))
        and not _ended(alert, ctx, now)
    ]
    name = escape_html(card_label("weather_alerts", ctx.language))
    if alerts:
        items = "".join(_alert_html(alert, ctx, now) for alert in alerts)
        more = (
            f'<p class="lia-weather-alerts__note">{escape_html(card_label("weather_alerts_truncated", ctx.language))}</p>'
            if value.get("truncated") is True
            else ""
        )
        return f'<div class="lia-weather-alerts" role="region" aria-label="{name}"><ul>{items}</ul>{more}</div>'
    if value.get("status") == "unavailable":
        text = escape_html(card_label("weather_alerts_unavailable", ctx.language))
        return (
            f'<div class="lia-weather-alerts" role="region" aria-label="{name}">'
            f'<p class="lia-weather-alerts__note">{icon(Icons.INFO)}<span>{text}</span></p></div>'
        )
    return ""
