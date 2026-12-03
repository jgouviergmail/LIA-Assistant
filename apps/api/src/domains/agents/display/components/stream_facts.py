"""Dated streaming evidence and typed native links within the shared Media card."""

from collections.abc import Mapping

from src.core.i18n import resolve_language
from src.core.i18n_media_cards import MediaCardLabel, media_card_label
from src.core.i18n_types import frontend_language_code
from src.domains.agents.display.components.base import (
    RenderContext,
    escape_html,
    format_date,
    render_chip,
)
from src.domains.agents.display.components.media_facts import count_text, runtime_text
from src.domains.agents.display.values import list_values, nonnegative_integer, scalar_text
from src.domains.agents.media.work_identity import WORK_VOCABULARY
from src.domains.media.countries import MEDIA_COUNTRIES


def work_domain(item: Mapping[str, object]) -> str:
    """Legacy film payloads predate the typed field; series always carry it."""
    return WORK_VOCABULARY["tv" if item.get("kind") == "tv" else "movie"].result_key


def series_marks(item: Mapping[str, object], language: str) -> str:
    """An episode duration is labelled as such; missing counts render nothing."""
    if item.get("kind") != "tv":
        return ""
    chips: list[str] = []
    duration = runtime_text(item.get("episode_runtime_minutes"), language)
    if duration:
        chips.append(
            render_chip(media_card_label("series_episode_runtime", language, duration=duration))
        )
    fields: tuple[tuple[str, MediaCardLabel, MediaCardLabel], ...] = (
        ("seasons", "series_seasons_one", "series_seasons_other"),
        ("episodes", "series_episodes_one", "series_episodes_other"),
    )
    for field, singular, plural in fields:
        count = nonnegative_integer(item.get(field))
        if count is not None:
            chips.append(
                render_chip(
                    media_card_label(
                        singular if count == 1 else plural,
                        language,
                        count=count_text(count, language),
                    )
                )
            )
    return "".join(chips)


def _native_link(item: Mapping[str, object], language: str) -> str:
    """Rebuild the link from validated identity; never navigate to a payload-authored URL."""
    identifier = nonnegative_integer(item.get("tmdb_id"))
    country = scalar_text(item.get("country"))
    kind = item.get("kind")
    if not identifier or kind not in ("movie", "tv") or country not in MEDIA_COUNTRIES:
        return ""
    canonical = resolve_language(language)
    locale = frontend_language_code(canonical)
    target = f"/{locale}/dashboard/media?tab=stream&kind={kind}&work={identifier}&country={country}"
    return f'<a href="{escape_html(target)}">{escape_html(media_card_label("stream_open", language))}</a>'


def _offer_rows(availability: Mapping[str, object], language: str) -> str:
    groups: tuple[tuple[frozenset[str], MediaCardLabel], ...] = (
        (frozenset({"flatrate"}), "stream_subscription"),
        (frozenset({"free", "ads"}), "stream_free"),
        (frozenset({"rent"}), "stream_rental"),
        (frozenset({"buy"}), "stream_purchase"),
    )
    rows = []
    for modes, label in groups:
        names = dict.fromkeys(
            scalar_text(offer.get("provider_name"))
            for offer in list_values(availability.get("offers"))
            if isinstance(offer, Mapping) and offer.get("monetization") in modes
        )
        names.pop("", None)
        if names:
            rows.append(
                f'<div><dt>{escape_html(media_card_label(label, language))}</dt><dd>{escape_html(", ".join(names))}</dd></div>'
            )
    return f'<dl class="lia-media-credits">{"".join(rows)}</dl>' if rows else ""


def streaming_facts(item: Mapping[str, object], ctx: RenderContext) -> str:
    """Archived cards never assert that an observed offer is still available."""
    availability = item.get("availability")
    note = ""
    rows = ""
    if isinstance(availability, Mapping):
        date = format_date(
            scalar_text(availability.get("observed_at")),
            ctx.language,
            ctx.timezone,
            include_time=True,
        )
        country = scalar_text(availability.get("country"))
        if date and country in MEDIA_COUNTRIES:
            note = media_card_label("stream_observed", ctx.language, date=date, country=country)
            rows = _offer_rows(availability, ctx.language)
    elif item.get("availability_unavailable") is True:
        note = media_card_label("stream_unknown", ctx.language)
    note_html = f'<p class="lia-film__overview-note">{escape_html(note)}</p>' if note else ""
    return note_html + rows + _native_link(item, ctx.language)
