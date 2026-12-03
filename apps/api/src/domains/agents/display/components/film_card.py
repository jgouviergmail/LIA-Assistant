"""A film in an answer: its poster, its title, when it comes out and what TMDB says.

The card draws what TMDB supplied and nothing else (ADR-332): a film no member rated
when it was read says so, a release date it does not know is no line, a teaser is
called a teaser, and its page at TMDB is the title's link. TMDB's terms ask for its
name beside its data: the card ends on it, as the Media page does.

Where it airs is a dated schedule, true for good: its first broadcasts on their guide's
clock and how many more, exactly. A guide nobody read, or one airing it nowhere, draws
no line — the answer's words say which. Whether the person keeps it is not drawn: a
later change of their list would make the stored card false.
"""

from collections.abc import Mapping

from src.core.constants import MEDIA_CARD_AIRINGS_SHOWN, MEDIA_CARD_SYNOPSIS_PREVIEW_CHARS
from src.core.i18n_media_cards import MediaCardLabel, media_card_label, overview_language_note
from src.domains.agents.display.components.base import (
    BaseComponent,
    RenderContext,
    escape_html,
    render_card_top,
    render_chip,
    safe_url,
    wrap_with_response,
)
from src.domains.agents.display.components.card_content import (
    render_folded_text,
    render_linked_title,
)
from src.domains.agents.display.components.media_facts import (
    calendar_day_text,
    count_text,
    guide_hour,
    guide_zone,
    long_day_text,
    names_text,
    rating_text,
    role_text,
    runtime_text,
    votes_text,
)
from src.domains.agents.display.components.stream_facts import (
    series_marks,
    streaming_facts,
    work_domain,
)
from src.domains.agents.display.icons import Icons
from src.domains.agents.display.urls import safe_image_url
from src.domains.agents.display.values import list_values, nonnegative_integer, scalar_text

TMDB_ATTRIBUTION = '<div class="lia-card__source"><span translate="no">TMDB</span></div>'


def _rating(item: Mapping[str, object], language: str) -> str:
    """TMDB's members' rating and how many gave one; « not rated » only when none did."""
    if nonnegative_integer(item.get("vote_count")) == 0:
        return (
            f'<p class="lia-film__rating lia-film__rating--none">'
            f"{escape_html(media_card_label('film_no_rating', language))}</p>"
        )
    rating = rating_text(item.get("vote_average"), language)
    if not rating:
        return ""
    votes = votes_text(item.get("vote_count"), language)
    votes_html = f'<span class="lia-film__votes">{escape_html(votes)}</span>' if votes else ""
    return (
        f'<p class="lia-film__rating"><span class="material-symbols-outlined" aria-hidden="true">'
        f'{Icons.STAR}</span><span class="lia-film__score">'
        f"{escape_html(media_card_label('film_rating', language, rating=rating))}</span>"
        f"{votes_html}</p>"
    )


def _release(item: Mapping[str, object], language: str) -> str:
    """The country's first theatrical date when the detail knows it, else TMDB's date."""
    regional = long_day_text(item.get("regional_release"), language)
    day = regional or long_day_text(item.get("release_date"), language)
    if not day:
        return ""
    limited = bool(regional) and item.get("regional_release_kind") == "limited"
    key: MediaCardLabel = "film_release_limited" if limited else "film_release"
    if item.get("kind") == "tv":
        key = "series_release"
    return (
        f'<p class="lia-film__release">{escape_html(media_card_label(key, language, date=day))}</p>'
    )


def _names(value: object) -> list[str]:
    """Names in either legacy flat credits or typed person records."""
    return [
        text
        for person in list_values(value)
        if (text := scalar_text(person.get("name") if isinstance(person, dict) else person))
    ]


def _people(item: Mapping[str, object], language: str) -> str:
    """Who made it and who plays in it, without duplicating person projection rules."""
    cast = [
        role_text(name, scalar_text(person.get("role")), language)
        for person in list_values(item.get("cast"))
        if isinstance(person, dict) and (name := scalar_text(person.get("name")))
    ]
    lines: tuple[tuple[MediaCardLabel, list[str]], ...] = (
        ("series_creators", _names(item.get("creators"))),
        ("film_directors", _names(item.get("directors"))),
        ("film_producers", _names(item.get("producers"))),
        ("film_cast", cast),
    )
    rows = "".join(
        f"<div><dt>{escape_html(media_card_label(key, language))}</dt>"
        f"<dd>{escape_html(names_text(names, language))}</dd></div>"
        for key, names in lines
        if names
    )
    return f'<dl class="lia-media-credits">{rows}</dl>' if rows else ""


def _trailer(item: Mapping[str, object], language: str) -> str:
    """The video TMDB offers, a link to where it plays (never embedded), named by its kind."""
    target = safe_url(scalar_text(item.get("trailer_url")))
    if not target.lower().startswith("https://"):
        return ""
    key: MediaCardLabel = "film_teaser" if item.get("trailer_kind") == "Teaser" else "film_trailer"
    return (
        f'<a class="lia-film__trailer" href="{target}" target="_blank" '
        f'rel="noopener noreferrer"><span class="material-symbols-outlined" aria-hidden="true">'
        f"{Icons.TRAILER}</span>{escape_html(media_card_label(key, language))}</a>"
    )


def _airing(airing: Mapping[str, object], language: str) -> str:
    """One broadcast of the film: its channel, its day and its hour on its guide's clock."""
    channel = scalar_text(airing.get("channel"))
    day = calendar_day_text(airing.get("day_local"), language)
    start = scalar_text(airing.get("start_at"))
    hour = guide_hour(start, airing.get("start_local"), guide_zone(airing), language)
    if not (channel and day and hour):
        return ""
    line = media_card_label("film_airing", language, channel=channel, day=day, time="\0")
    before, _, after = line.partition("\0")
    return (
        f'<li>{escape_html(before)}<time datetime="{escape_html(start)}">'
        f"{escape_html(hour)}</time>{escape_html(after)}</li>"
    )


def _on_tv(item: Mapping[str, object], language: str) -> str:
    """Its first broadcasts in the guide (a detail's list, or a kept film's next one)."""
    following = item.get("next_airing")
    airings = (
        [following]
        if isinstance(following, Mapping)
        else [airing for airing in list_values(item.get("airings")) if isinstance(airing, Mapping)]
    )
    lines = [
        line for airing in airings[:MEDIA_CARD_AIRINGS_SHOWN] if (line := _airing(airing, language))
    ]
    if not lines:
        return ""
    total = nonnegative_integer(item.get("airings_total"))
    more = total - len(lines) if total is not None and total > len(lines) else 0
    key: MediaCardLabel = "film_airings_more_one" if more == 1 else "film_airings_more_other"
    more_html = (
        f'<p class="lia-film__airings-more">'
        f"{escape_html(media_card_label(key, language, count=count_text(more, language)))}</p>"
        if more
        else ""
    )
    return (
        f'<div class="lia-film__on-tv"><p class="lia-film__on-tv-label">'
        f'<span class="material-symbols-outlined" aria-hidden="true">{Icons.TV_BROADCAST}</span>'
        f"{escape_html(media_card_label('film_on_tv', language))}</p>"
        f'<ul class="lia-film__airings">{"".join(lines)}</ul>{more_html}</div>'
    )


def _poster(item: Mapping[str, object], title: str) -> str:
    target = safe_image_url(scalar_text(item.get("poster_url")))
    if not target:
        return ""
    return (
        f'<div class="lia-film__poster"><img class="lia-film__image" src="{target}" '
        f'alt="{escape_html(title)}" loading="lazy"></div>'
    )


def _marks(item: Mapping[str, object], language: str) -> str:
    """Its genres, its runtime and the country's certification (the detail's facts)."""
    chips = [
        render_chip(text)
        for genre in list_values(item.get("genres"))
        if (text := scalar_text(genre))
    ]
    runtime = runtime_text(item.get("runtime_minutes"), language)
    if runtime:
        chips.append(render_chip(runtime, "time", Icons.SCHEDULE))
    certification = scalar_text(item.get("certification"))
    if certification:
        # « 12 » alone says nothing: the page's words name what it is.
        chips.append(
            render_chip(media_card_label("film_certification", language, value=certification))
        )
    return "".join(chips)


class FilmCard(BaseComponent):
    """A film of the cinema, a search or a detail (``film_agent``'s three tools)."""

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
        original = scalar_text(item.get("original_title"))
        # Its year is in its release line: one fact in one place (ADR-332).
        subtitle = (
            f'<span class="lia-film__aside">'
            f"{escape_html(media_card_label('film_original_title', language, title=original))}"
            f"</span>"
            if original and original != title
            else ""
        )
        top = render_card_top(
            Icons.VIDEO,
            "purple",
            render_linked_title(title, item.get("tmdb_url")),
            badges_html=_marks(item, language) + series_marks(item, language),
            subtitle_html=subtitle,
        )
        tagline = scalar_text(item.get("tagline"))
        tagline_html = f'<p class="lia-film__tagline">{escape_html(tagline)}</p>' if tagline else ""
        reading = render_folded_text(
            item.get("overview"), ctx, preview_chars=MEDIA_CARD_SYNOPSIS_PREVIEW_CHARS
        )
        # Three regions: the poster, what is read first beside it, then the reading,
        # which a phone's card lays under both, on its whole width.
        lead = (
            f"{_release(item, language)}{_rating(item, language)}"
            f"{_on_tv(item, language)}{tagline_html}"
        )
        written = scalar_text(item.get("overview_language"))
        note = overview_language_note(written, language)
        # Said before the words it is about, as the page says it; the words carry their own
        # language, so that a voice reads them in it.
        note_html = (
            f'<p class="lia-film__overview-note">{escape_html(note)}</p>'
            if note and reading
            else ""
        )
        synopsis = (
            f'<div class="lia-film__synopsis" lang="{escape_html(written)}">{reading}</div>'
            if written and reading
            else reading
        )
        rest = f"{note_html}{synopsis}{_people(item, language)}{_trailer(item, language)}{streaming_facts(item, ctx)}"
        rest_html = f'<div class="lia-film__reading">{rest}</div>' if rest else ""
        card = (
            f'<div class="lia-card lia-film {self._nested_class(ctx)}">{top}'
            f'<div class="lia-film__body">{_poster(item, title)}'
            f'<div class="lia-film__lead">{lead}</div>{rest_html}</div>'
            f"{TMDB_ATTRIBUTION}</div>"
        )
        return wrap_with_response(
            card_html=card,
            domain=work_domain(item),
            with_top_separator=is_first_item,
            with_bottom_separator=is_last_item,
        )
