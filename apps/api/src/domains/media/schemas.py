"""The Media API's shapes: what the TV guide, the cinema and the preferences answer (lot C).

Every image is a path the web app resolves against the API origin (``media/urls.py``),
never a third-party address. A list states why it has nothing (``state``), a count is
exact and a cut is said (``complete``, ADR-185).
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.constants import (
    MEDIA_AIRING_ALERT_LEAD_HOURS_MAX,
    MEDIA_AIRING_ALERT_LEAD_HOURS_MIN,
    MEDIA_FAVORITE_CHANNELS_MAX,
    MEDIA_FAVORITE_CINEMA_GENRES_MAX,
    MEDIA_REMINDER_LEAD_MINUTES,
    MEDIA_REMINDER_LEAD_MINUTES_MAX,
    MEDIA_TV_NAME_MAX_CHARS,
    MEDIA_WATCHLIST_MAX,
)
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.countries import country
from src.domains.media.stream_preferences import StreamPreferenceChanges, StreamPreferenceValues
from src.domains.media.tv_genres import TvGenre
from src.domains.media.views import CinemaView, TvView


class GuideState(StrEnum):
    """Why a guide shows what it shows."""

    READY = "ready"
    PREPARING = "preparing"
    UNAVAILABLE = "unavailable"


class CinemaState(StrEnum):
    """Why a cinema listing shows what it shows."""

    READY = "ready"
    UNAVAILABLE = "unavailable"


#: Where tonight's broadcasts were picked from (``domains/media/tonight.py``).
type TonightPool = Literal["favorites", "main"]
#: What tonight's cinema pick says: a film, nothing showing, « could not look », or « not served
#: here » (the instance's TMDB switched off or keyless, nothing opened) (ADR-292).
type CinemaPickState = Literal["used", "empty", "unavailable", "disabled"]
#: Why tonight's kept films show what they show (ADR-292): something airs, nothing does (read
#: and exact), « could not look » (the guide not read, or not exact and nothing found), or the
#: person keeps no film.
type KeptState = Literal["used", "empty", "unavailable", "nothing_kept"]
#: The frames a picture is drawn for (``MEDIA_IMAGE_VARIANTS``, held equal by a test).
type ImageVariant = Literal["row", "hero", "logo"]


class SourceAttribution(BaseModel):
    """Who publishes the data shown (their terms ask to be named)."""

    name: str = Field(description="The publisher's name.")
    url: str = Field(description="The publisher's site.")


class TvChannelResponse(BaseModel):
    """A channel of a guide."""

    source_id: str = Field(description="The guide's channel id, stable across refreshes.")
    name: str = Field(description="Its name.")
    logo_url: str | None = Field(default=None, description="Its logo, through the image proxy.")
    rank: int | None = Field(
        default=None, description="Its place among the main channels; none for the others."
    )


class TvFilmMatchResponse(BaseModel):
    """The TMDB film a broadcast is, when the matching decided one."""

    tmdb_id: int = Field(description="TMDB's id of the film.")
    title: str | None = Field(default=None, description="Its title in the guide's language.")
    year: int | None = Field(default=None, description="Its release year.")
    vote_average: float | None = Field(default=None, description="TMDB users' mean rating /10.")
    vote_count: int = Field(default=0, description="How many TMDB users rated it.")
    poster_url: str | None = Field(default=None, description="Its poster, through the proxy.")


class TvBroadcastBriefResponse(BaseModel):
    """What airs next on a channel (the live view)."""

    title: str = Field(description="Its title.")
    start_at: datetime = Field(description="When it starts.")
    stop_at: datetime = Field(description="When it ends.")
    genre: TvGenre = Field(description="Its genre.")


class TvBroadcastResponse(BaseModel):
    """A broadcast as a list shows it."""

    channel_id: str = Field(description="Its channel's source id (with ``start_at``, its key).")
    start_at: datetime = Field(description="When it starts.")
    stop_at: datetime = Field(description="When it ends.")
    title: str = Field(description="Its title.")
    subtitle: str | None = Field(default=None, description="Its episode title or subtitle.")
    synopsis: str | None = Field(default=None, description="Its synopsis, cut for a list.")
    synopsis_cut: bool = Field(default=False, description="Whether the synopsis was cut.")
    categories: list[str] = Field(default_factory=list, description="The guide's own labels.")
    genre: TvGenre = Field(description="Its genre, read from the labels.")
    image_url: str | None = Field(default=None, description="Its image, through the proxy.")
    age_rating: int | None = Field(default=None, description="The minimum age it is rated for.")
    rating: str | None = Field(default=None, description="The rating as the guide states it.")
    star_rating: str | None = Field(default=None, description="The guide's own star rating.")
    season: int | None = Field(default=None, description="Its season number.")
    episode: int | None = Field(default=None, description="Its episode number.")
    year: int | None = Field(default=None, description="Its production year.")
    countries: list[str] = Field(default_factory=list, description="Its countries of production.")
    is_new: bool = Field(default=False, description="Whether the guide marks it new.")
    is_rerun: bool = Field(default=False, description="Whether the guide marks it a rerun.")
    has_subtitles: bool = Field(default=False, description="Whether it is subtitled.")
    audio_described: bool = Field(default=False, description="Whether it is audio described.")
    film: TvFilmMatchResponse | None = Field(default=None, description="The TMDB film it is.")


class TvBroadcastDetailResponse(BaseModel):
    """One broadcast, whole: what a list shows of it, and what a list leaves out."""

    broadcast: TvBroadcastResponse = Field(description="The broadcast as a list shows it.")
    channel: TvChannelResponse = Field(description="Its channel.")
    description: str | None = Field(default=None, description="Its whole description.")
    credits: dict[str, list[str]] = Field(
        default_factory=dict, description="Its credits by role (director, actor, …)."
    )
    language: str = Field(
        description="ISO 639-1 code of the language its guide writes descriptions in."
    )


class TvChannelScheduleResponse(BaseModel):
    """A channel and its broadcasts of the view."""

    channel: TvChannelResponse = Field(description="The channel.")
    broadcasts: list[TvBroadcastResponse] = Field(description="Its broadcasts, by start.")
    following: TvBroadcastBriefResponse | None = Field(
        default=None, description="What airs next (the live view only)."
    )


class TvGuideResponse(BaseModel):
    """A view of a country's guide, paged by channel."""

    country: str = Field(description="The country.")
    zone: str | None = Field(
        default=None, description="The guide's IANA zone: the wall clock its times read in."
    )
    view: TvView = Field(description="The view.")
    state: GuideState = Field(description="Ready, being prepared, or unavailable.")
    day: date = Field(description="The TV day the view reads (06:00 to 06:00).")
    days: list[date] = Field(
        description="The TV days the guide covers from today on, each one a read may ask for."
    )
    window_start: datetime = Field(description="The instant the view reads from.")
    window_end: datetime = Field(description="The instant the view reads until.")
    now: datetime = Field(description="The instant the answer was computed at.")
    channels: list[TvChannelScheduleResponse] = Field(description="The page's channels.")
    total_channels: int = Field(description="How many channels the view holds, exactly.")
    offset: int = Field(description="The page's first channel.")
    limit: int = Field(description="The page's size.")
    genres_available: bool = Field(description="Whether this guide gives categories at all.")
    source: SourceAttribution | None = Field(default=None, description="Who publishes it.")


class TvChannelsResponse(BaseModel):
    """The channels of a country's guide."""

    country: str = Field(description="The country.")
    zone: str | None = Field(
        default=None, description="The guide's IANA zone: the wall clock its times read in."
    )
    state: GuideState = Field(description="Ready, being prepared, or unavailable.")
    channels: list[TvChannelResponse] = Field(description="Every channel, main ones first.")
    source: SourceAttribution | None = Field(default=None, description="Who publishes it.")


class CinemaFilmResponse(BaseModel):
    """A film of a listing."""

    tmdb_id: int = Field(description="TMDB's id of the film.")
    title: str = Field(description="Its title in the person's language, else the original.")
    original_title: str | None = Field(default=None, description="Its original title.")
    original_language: str | None = Field(default=None, description="Its original language.")
    release_date: date | None = Field(default=None, description="Its release date in the region.")
    overview: str | None = Field(default=None, description="Its synopsis.")
    genre_ids: list[int] = Field(default_factory=list, description="Its TMDB genre ids.")
    vote_average: float | None = Field(default=None, description="TMDB users' mean rating /10.")
    vote_count: int = Field(default=0, description="How many TMDB users rated it.")
    poster_url: str | None = Field(default=None, description="Its poster, through the proxy.")
    backdrop_url: str | None = Field(default=None, description="Its backdrop, through the proxy.")


class CinemaSearchResponse(BaseModel):
    """The provider's first title matches, independent of theatrical selections."""

    country: str = Field(description="The country used for release-date localization.")
    items: list[CinemaFilmResponse] = Field(description="The admitted first-page matches.")
    total: int = Field(description="The provider's exact total, before local admission.")
    truncated: bool = Field(description="Whether more matches exist than are displayed.")


class CinemaPageResponse(BaseModel):
    """A view of a country's cinema."""

    country: str = Field(description="The country.")
    view: CinemaView = Field(description="The view.")
    state: CinemaState = Field(description="Ready, or unavailable (with its reason).")
    unavailable_reason: str | None = Field(
        default=None, description="Why the cinema is unavailable (the connector's reason)."
    )
    today: date | None = Field(default=None, description="The country's date.")
    week_start: date | None = Field(default=None, description="The release week's first day.")
    week_end: date | None = Field(default=None, description="The release week's last day.")
    items: list[CinemaFilmResponse] = Field(default_factory=list, description="The page.")
    total: int = Field(default=0, description="How many films the view holds, exactly.")
    offset: int = Field(default=0, description="The page's first film.")
    limit: int = Field(default=0, description="The page's size.")
    complete: bool = Field(
        default=True, description="Whether TMDB's lists were read whole (false: a cut, stated)."
    )
    origin: CinemaOrigin | None = Field(
        default=None, description="The origin the view is narrowed to, when it is."
    )
    origin_unread: int = Field(
        default=0,
        description=(
            "Films left out of the origin's cut because their origin could not be read "
            "(0 when no origin is asked): said, never read as « not from there »."
        ),
    )


class CinemaPersonResponse(BaseModel):
    """Someone in a film's credits."""

    name: str = Field(description="Their name.")
    role: str | None = Field(default=None, description="The character they play.")
    photo_url: str | None = Field(default=None, description="Their photo, through the proxy.")


class CinemaTrailerResponse(BaseModel):
    """The trailer a film's page offers (it plays on YouTube, never embedded)."""

    url: str = Field(description="Where it plays.")
    name: str | None = Field(default=None, description="The video's title.")
    kind: Literal["Trailer", "Teaser"] = Field(description="TMDB's kind of video.")
    language: str | None = Field(default=None, description="ISO 639-1 code of its language.")
    official: bool = Field(default=False, description="Whether TMDB marks it official.")


class CinemaFilmDetailResponse(BaseModel):
    """One film, whole."""

    film: CinemaFilmResponse = Field(description="The film.")
    overview_language: str | None = Field(
        default=None, description="The language of the synopsis shown, when there is one."
    )
    runtime_minutes: int | None = Field(default=None, description="Its runtime.")
    genres: list[str] = Field(default_factory=list, description="Its genres, named.")
    tagline: str | None = Field(default=None, description="Its tagline.")
    regional_release: date | None = Field(
        default=None, description="Its first theatrical date in the country."
    )
    regional_release_kind: Literal["limited", "theatrical"] | None = Field(
        default=None, description="Whether that release is limited or theatrical."
    )
    certification: str | None = Field(default=None, description="The country's certification.")
    directors: list[CinemaPersonResponse] = Field(default_factory=list, description="Directors.")
    producers: list[CinemaPersonResponse] = Field(default_factory=list, description="Producers.")
    origin_countries: list[str] = Field(
        default_factory=list,
        description="ISO 3166-1 codes of the countries the film comes from, TMDB's order.",
    )
    cast: list[CinemaPersonResponse] = Field(default_factory=list, description="Main cast.")
    trailer: CinemaTrailerResponse | None = Field(default=None, description="The trailer.")


class CinemaGenreResponse(BaseModel):
    """A TMDB film genre."""

    id: int = Field(description="TMDB's genre id.")
    name: str = Field(description="Its name in the person's language.")


class MediaCountryResponse(BaseModel):
    """A country the section serves."""

    code: str = Field(description="ISO 3166-1 code.")
    zone: str = Field(description="Its IANA time zone.")


class MediaPreferencesResponse(StreamPreferenceValues):
    """A person's Media choices, and what they resolve to."""

    model_config = ConfigDict(from_attributes=True)

    country: str = Field(description="The country the section shows (chosen, else the default).")
    country_chosen: str | None = Field(
        default=None, description="The country the person chose; none follows their language."
    )
    tv_view: TvView = Field(description="The guide's default view.")
    cinema_view: CinemaView = Field(description="The cinema's default view.")
    favorite_channels: list[str] = Field(
        default_factory=list,
        description="Favourite channels, as source ids, in the person's order.",
    )
    favorite_channels_max: int = Field(
        default=MEDIA_FAVORITE_CHANNELS_MAX,
        description="How many favourite channels a change may hold (the bound it is held to).",
    )
    countries: list[MediaCountryResponse] = Field(description="Every country the section serves.")
    reminder_lead_minutes: int = Field(
        default=MEDIA_REMINDER_LEAD_MINUTES,
        description=(
            "How long before a broadcast starts the page's « Remind me » rings (the person's "
            "own choice, else the instance's); a broadcast starting sooner offers no reminder."
        ),
    )
    reminder_lead_minutes_max: int = Field(
        default=MEDIA_REMINDER_LEAD_MINUTES_MAX,
        description="The longest lead a change may ask for (the bound it is held to).",
    )
    airing_alerts: bool = Field(
        default=False,
        description="Whether the person is told when a film of their list airs (lot I).",
    )
    airing_alert_lead_hours: int = Field(
        description="How far ahead an airing is told (the person's own choice, else the instance's)."
    )
    airing_alert_lead_hours_min: int = Field(
        description=(
            "The shortest lead a change may ask for: the sweep's step, below which an airing "
            "could start before it is told."
        )
    )
    airing_alert_lead_hours_max: int = Field(
        default=MEDIA_AIRING_ALERT_LEAD_HOURS_MAX,
        description="The longest lead a change may ask for.",
    )
    airing_alert_start_hour: int = Field(
        description="From this hour of the person's own day an airing may be told."
    )
    airing_alert_end_hour: int = Field(
        description="Until this hour of the person's own day (exclusive; it may wrap midnight)."
    )
    favorite_tv_genres: list[TvGenre] = Field(
        default_factory=list, description="The TV genres the person prefers, in their order."
    )
    favorite_cinema_genres: list[int] = Field(
        default_factory=list,
        description="The cinema genres the person prefers, as TMDB ids, in their order.",
    )
    favorite_cinema_genres_max: int = Field(
        default=MEDIA_FAVORITE_CINEMA_GENRES_MAX,
        description="How many cinema genres a change may hold (the bound it is held to).",
    )


class MediaPreferencesUpdate(StreamPreferenceChanges):
    """A change of the Media choices; an absent field is kept, ``country: null`` follows
    the person's language again."""

    country: str | None = Field(default=None, description="A served country, or null.")
    tv_view: TvView | None = Field(default=None, description="The guide's default view.")
    cinema_view: CinemaView | None = Field(default=None, description="The cinema's view.")
    favorite_channels: list[str] | None = Field(
        default=None,
        max_length=MEDIA_FAVORITE_CHANNELS_MAX,
        description="Favourite channels as source ids, in order (duplicates dropped).",
    )
    airing_alerts: bool | None = Field(
        default=None, description="Be told when a film of the list airs; null keeps it."
    )
    airing_alert_lead_hours: int | None = Field(
        default=None,
        ge=MEDIA_AIRING_ALERT_LEAD_HOURS_MIN,
        le=MEDIA_AIRING_ALERT_LEAD_HOURS_MAX,
        description="How far ahead an airing is told; null follows the instance's again.",
    )
    airing_alert_start_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="From this hour of the person's day; sent with the end hour, or both null.",
    )
    airing_alert_end_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Until this hour, exclusive; sent with the start hour, or both null.",
    )
    reminder_lead_minutes: int | None = Field(
        default=None,
        ge=0,
        le=MEDIA_REMINDER_LEAD_MINUTES_MAX,
        description="How long before a broadcast « Remind me » rings; null follows the instance's.",
    )
    favorite_tv_genres: list[TvGenre] | None = Field(
        default=None,
        max_length=len(TvGenre),
        description="The preferred TV genres, in order (duplicates dropped).",
    )
    favorite_cinema_genres: list[int] | None = Field(
        default=None,
        max_length=MEDIA_FAVORITE_CINEMA_GENRES_MAX,
        description="The preferred cinema genres as TMDB ids, in order (duplicates dropped).",
    )

    @model_validator(mode="after")
    def _a_window_is_its_two_hours(self) -> Self:
        """The alert's hours change together: a start with no end names no window."""
        carried = self.model_fields_set
        start, end = "airing_alert_start_hour" in carried, "airing_alert_end_hour" in carried
        if start != end:
            raise ValueError("the alert's hours are sent together")
        if start and (self.airing_alert_start_hour is None) != (self.airing_alert_end_hour is None):
            raise ValueError("the alert's hours are both set, or both left to the instance")
        if (
            self.airing_alert_start_hour is not None
            and self.airing_alert_start_hour == self.airing_alert_end_hour
        ):
            raise ValueError("the alert's hours leave it no hour to be told in")
        return self

    @field_validator("favorite_tv_genres")
    @classmethod
    def _tv_genres_once(cls, value: list[TvGenre] | None) -> list[TvGenre] | None:
        return None if value is None else list(dict.fromkeys(value))

    @field_validator("favorite_cinema_genres")
    @classmethod
    def _cinema_genres_once(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(genre <= 0 for genre in value):
            raise ValueError("a cinema genre is a positive TMDB id")
        return list(dict.fromkeys(value))

    @field_validator("country")
    @classmethod
    def _served_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        served = country(value)
        if served is None:
            raise ValueError("not a country the section serves")
        return served.code

    @field_validator("favorite_channels")
    @classmethod
    def _channel_ids(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [channel.strip() for channel in value]
        if any(not channel or len(channel) > MEDIA_TV_NAME_MAX_CHARS for channel in cleaned):
            raise ValueError("a channel id is empty or too long")
        return list(dict.fromkeys(cleaned))


class TvAiringResponse(BaseModel):
    """One upcoming broadcast of a film, with the channel that airs it."""

    channel: TvChannelResponse = Field(description="The channel.")
    broadcast: TvBroadcastResponse = Field(description="The broadcast.")


class FilmAiringsResponse(BaseModel):
    """Where to see a film on TV: its upcoming broadcasts in a country's guide."""

    tmdb_id: int = Field(description="TMDB's id of the film.")
    country: str = Field(description="The guide's country.")
    zone: str | None = Field(default=None, description="The guide's IANA zone.")
    airings: list[TvAiringResponse] = Field(
        default_factory=list, description="Its first upcoming broadcasts, in start order."
    )
    total: int | None = Field(
        default=None,
        description=(
            "How many upcoming broadcasts it has, exactly; null when that is not known: the "
            "guide could not be read, or some of its films are still being identified."
        ),
    )
    covered_until: datetime | None = Field(
        default=None,
        description="Where the guide's days end: none listed means none before; null if not read.",
    )


class WatchlistItemResponse(BaseModel):
    """A film a person keeps to watch, as their list shows it."""

    tmdb_id: int = Field(description="TMDB's id of the film.")
    title: str = Field(description="Its title when it was kept.")
    original_title: str | None = Field(default=None, description="Its original title.")
    release_date: date | None = Field(default=None, description="TMDB's release date.")
    poster_url: str | None = Field(default=None, description="Its poster, through the proxy.")
    added_at: datetime = Field(description="When the person kept it.")
    next_airing: TvAiringResponse | None = Field(
        default=None, description="Legacy compatibility field; saved-list responses leave it null."
    )
    airings_total: int | None = Field(
        default=None,
        description=(
            "Legacy compatibility field; saved-list responses leave it null. "
            "TV broadcasts are read from the film-detail endpoint only."
        ),
    )


class WatchlistResponse(BaseModel):
    """A page of a person's watch list, newest first, with its exact total."""

    items: list[WatchlistItemResponse] = Field(description="The page.")
    total: int = Field(description="How many films the list holds, exactly.")
    offset: int = Field(description="The page's first film.")
    limit: int = Field(description="The page's size.")
    country: str = Field(description="The requested or account's resolved media country.")
    zone: str | None = Field(
        default=None, description="Legacy compatibility field; the saved list reads no TV guide."
    )
    covered_until: datetime | None = Field(
        default=None,
        description="Legacy compatibility field; the saved list reads no TV guide.",
    )
    watchlist_max: int = Field(
        default=MEDIA_WATCHLIST_MAX, description="How many films the list may hold."
    )


class WatchlistIdsResponse(BaseModel):
    """Every film a person keeps (their TMDB ids): bounded by the list's ceiling."""

    tmdb_ids: list[int] = Field(description="The films kept, newest first.")
    watchlist_max: int = Field(
        default=MEDIA_WATCHLIST_MAX, description="How many films the list may hold."
    )
