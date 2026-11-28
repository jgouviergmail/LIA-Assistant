"""The words of the airing alert of a kept film (Media, lot I), in the six languages.

The body names the film as the person kept it, the channel, the airing's day and hour on the
person's own clock (``format_short_stamp``, the shared door: a notification is read where the
person is), and links the Media page's day view. Its title is the surface's own, the localised
default the dispatcher gives the ``media_airing`` task type (``core/i18n_proactive``). The
film's title and the channel's name are a third party's words (TMDB, the guide): the caller
hands them already quoted literally (``domains/shared/markdown_literal``), since the body is
Markdown. No text here is read by a model.
"""

from __future__ import annotations

from datetime import datetime

from src.core.i18n import resolve_language
from src.core.i18n_dates import format_short_stamp
from src.core.i18n_types import Language

#: The body: the film, the channel, the day and hour, the page's link.
_AIRING_ALERT_BODIES: dict[Language, str] = {
    "fr": "« {title} », de ta liste, passe sur {channel} {stamp}. [Voir le programme]({url})",
    "en": "“{title}”, from your list, airs on {channel} {stamp}. [See the guide]({url})",
    "de": "„{title}“ aus deiner Liste läuft {stamp} auf {channel}. [Zum Programm]({url})",
    "es": "«{title}», de tu lista, se emite en {channel} {stamp}. [Ver la guía]({url})",
    "it": "«{title}», dalla tua lista, va in onda su {channel} {stamp}. [Vedi la guida]({url})",
    "zh-CN": "你片单中的《{title}》将于{stamp}在{channel}播出。[查看节目表]({url})",
}


def airing_body(
    *,
    title: str,
    channel: str,
    start: datetime,
    zone: str,
    url: str,
    language: str | None,
) -> str:
    """An airing's notification body, in Markdown.

    Args:
        title: The film as the person kept it, already quoted literally.
        channel: The channel's name, already quoted literally.
        start: When the airing starts (aware).
        zone: The person's IANA zone: the hour is said on their clock.
        url: The Media page's day view of the airing.
        language: The person's language, any spelling.

    Returns:
        The body.
    """
    lang = resolve_language(language)
    stamp = format_short_stamp(start, zone, lang)
    return _AIRING_ALERT_BODIES[lang].format(title=title, channel=channel, stamp=stamp, url=url)


__all__ = ["airing_body"]
