"""A TV broadcast in an answer: when and where it airs, what it is, and what the guide says.

Its hours are on the GUIDE's clock (ADR-332's « a received fact is shown whole »): a
French evening read from Montréal still starts at 21:10, written as the reader's
language writes an hour (« 9:10 PM » in English, as every card and the page do). A card
is stored with its answer, so it states nothing that a later reading would make false:
no « on air » nor « 20 minutes left », only when it airs and what follows it.
"""

from collections.abc import Mapping

from src.core.constants import MEDIA_CARD_SYNOPSIS_PREVIEW_CHARS
from src.core.i18n_media_cards import media_card_label
from src.domains.agents.display.components.base import (
    BaseComponent,
    RenderContext,
    escape_html,
    render_card_top,
    render_chip,
    safe_url,
    wrap_with_response,
)
from src.domains.agents.display.components.card_content import render_folded_text
from src.domains.agents.display.components.media_facts import (
    calendar_day_text,
    credit_lines,
    episode_text,
    genre_text,
    guide_hour,
    guide_zone,
    rating_text,
    runtime_text,
)
from src.domains.agents.display.icons import Icons
from src.domains.agents.display.urls import safe_image_url
from src.domains.agents.display.values import nonnegative_integer, scalar_text


def _marks(item: Mapping[str, object], language: str) -> str:
    """The guide's marks, each a chip: new or rerun, subtitles, audio, the age rating."""
    chips: list[str] = []
    if item.get("is_new") is True:
        chips.append(render_chip(media_card_label("broadcast_new", language), "green"))
    if item.get("is_rerun") is True:
        chips.append(render_chip(media_card_label("broadcast_rerun", language)))
    if item.get("has_subtitles") is True:
        chips.append(
            render_chip(media_card_label("broadcast_subtitles", language), "", Icons.SUBTITLES)
        )
    if item.get("audio_described") is True:
        chips.append(
            render_chip(
                media_card_label("broadcast_audio_described", language),
                "",
                Icons.AUDIO_DESCRIPTION,
            )
        )
    age = nonnegative_integer(item.get("age_rating"))
    if age:
        chips.append(render_chip(media_card_label("broadcast_age", language, age=age), "amber"))
    film = item.get("film")
    rating = rating_text(film.get("vote_average"), language) if isinstance(film, Mapping) else ""
    if rating:
        chips.append(
            render_chip(
                media_card_label("broadcast_film_rating", language, rating=rating),
                "stars",
                Icons.STAR,
            )
        )
    return "".join(chips)


def _when(item: Mapping[str, object], language: str) -> str:
    """Its day, its hours on the guide's clock and its length, on one line."""
    zone = guide_zone(item)
    start = guide_hour(item.get("start_at"), item.get("start_local"), zone, language)
    stop = guide_hour(item.get("stop_at"), item.get("stop_local"), zone, language)
    parts: list[str] = []
    day = calendar_day_text(item.get("day_local"), language)
    if day:
        parts.append(f'<span class="lia-broadcast__day">{escape_html(day)}</span>')
    if start and stop:
        parts.append(
            f'<span class="lia-broadcast__hours">'
            f'<time datetime="{escape_html(scalar_text(item.get("start_at")))}">'
            f"{escape_html(start)}</time> – "
            f'<time datetime="{escape_html(scalar_text(item.get("stop_at")))}">'
            f"{escape_html(stop)}</time></span>"
        )
    length = runtime_text(item.get("duration_minutes"), language)
    if length:
        parts.append(f'<span class="lia-broadcast__length">{escape_html(length)}</span>')
    return f'<p class="lia-broadcast__when">{"".join(parts)}</p>' if parts else ""


def _then(item: Mapping[str, object], language: str) -> str:
    """What follows on the channel (the live view): a schedule, true for good."""
    following = item.get("then")
    if not isinstance(following, Mapping):
        return ""
    title = scalar_text(following.get("title"))
    hour = guide_hour(
        following.get("start_at"), following.get("start_local"), guide_zone(item), language
    )
    if not title or not hour:
        return ""
    line = media_card_label("broadcast_following", language, time=hour, title=title)
    return f'<p class="lia-broadcast__then">{escape_html(line)}</p>'


def _picture(item: Mapping[str, object], title: str) -> str:
    """The guide's still, else the poster of the film it was matched to; nothing else."""
    film = item.get("film")
    poster = film.get("poster_url") if isinstance(film, Mapping) else None
    for value in (item.get("image_url"), poster):
        target = safe_image_url(scalar_text(value))
        if target:
            return (
                f'<div class="lia-broadcast__picture">'
                f'<img class="lia-broadcast__image" src="{target}" '
                f'alt="{escape_html(title)}" loading="lazy"></div>'
            )
    return ""


def _credits(item: Mapping[str, object], language: str) -> str:
    rows = "".join(
        f"<div><dt>{escape_html(role)}</dt><dd>{escape_html(names)}</dd></div>"
        for role, names in credit_lines(item.get("credits"), language)
    )
    return f'<dl class="lia-media-credits">{rows}</dl>' if rows else ""


def _reading(item: Mapping[str, object], ctx: RenderContext) -> str:
    """The whole description when the read carries it, else the list's synopsis.

    The list's synopsis IS the description cut at a word (``tv_guide._synopsis``):
    a card holding both reads the whole text once, its rest in the shared fold.
    """
    text = scalar_text(item.get("description")) or scalar_text(item.get("synopsis"))
    reading = (
        render_folded_text(text, ctx, preview_chars=MEDIA_CARD_SYNOPSIS_PREVIEW_CHARS)
        if text
        else ""
    )
    return reading + _credits(item, ctx.language)


def _source(item: Mapping[str, object], language: str) -> str:
    """Who publishes the guide, in the page's words: their terms ask to be named."""
    name = scalar_text(item.get("source_name"))
    if not name:
        return ""
    target = safe_url(scalar_text(item.get("source_url")))
    named = f'<span translate="no">{escape_html(name)}</span>'
    if target.lower().startswith("https://"):
        named = f'<a href="{target}" target="_blank" rel="noopener noreferrer">{named}</a>'
    before, _, after = media_card_label("broadcast_source", language, name="\0").partition("\0")
    return f'<div class="lia-card__source">{escape_html(before)}{named}{escape_html(after)}</div>'


class BroadcastCard(BaseComponent):
    """One broadcast of the guide, from ``get_tv_guide_tool`` or ``get_tv_broadcast_tool``."""

    def render(
        self,
        data: dict[str, object],
        ctx: RenderContext,
        is_first_item: bool = True,
        is_last_item: bool = True,
    ) -> str:
        raw = data.get("payload", data)
        item: Mapping[str, object] = raw if isinstance(raw, dict) else {}
        language = ctx.language
        title = scalar_text(item.get("title"))
        overline = "".join(
            render_chip(text, variant)
            for text, variant in (
                # The illustration already says « television »: the chip says which.
                (scalar_text(item.get("channel")), "indigo"),
                (genre_text(item.get("genre"), language), ""),
            )
            if text
        )
        # Spaced spans, never a « · » that a wrapped line would leave at its end.
        subtitle = "".join(
            f'<span class="lia-broadcast__aside">{escape_html(text)}</span>'
            for text in (
                scalar_text(item.get("subtitle")),
                episode_text(item.get("season"), item.get("episode"), language),
                scalar_text(item.get("year")),
            )
            if text
        )
        top = render_card_top(
            Icons.TV_BROADCAST,
            "indigo",
            f'<span class="lia-card-top__title">{escape_html(title)}</span>',
            badges_html=_marks(item, language),
            subtitle_html=subtitle,
            overline_html=overline,
        )
        card = (
            f'<div class="lia-card lia-broadcast {self._nested_class(ctx)}">{top}'
            f'<div class="lia-broadcast__body">{_picture(item, title)}'
            f'<div class="lia-broadcast__facts">{_when(item, language)}{_then(item, language)}'
            f"{_reading(item, ctx)}</div></div>{_source(item, language)}</div>"
        )
        return wrap_with_response(
            card_html=card,
            domain="broadcasts",
            with_top_separator=is_first_item,
            with_bottom_separator=is_last_item,
        )
