"""TV guide persistence: sources, generations, channels and broadcasts (design 2026-11-26).

A guide is stored by GENERATION. A refresh writes a new ``building`` generation
batch by batch, validates it, then switches it ``active`` in ONE transaction
conditioned on its claim, deleting the previous one (its channels and
broadcasts go with it, ``ON DELETE CASCADE``). Readers only ever read the
active generation, so a refresh that fails or is interrupted never empties the
guide: the last good generation keeps serving (CLAUDE.md, Persistence).

- ``media_tv_sources``: one row per declared country, the refresh's conditional
  headers, its last outcome, when someone last read the guide, and the claim
  (owner token + lease) a refresh holds.
- ``media_tv_generations``: a guide as one refresh read it; at most one
  ``active`` per source (partial unique index).
- ``media_tv_channels`` / ``media_tv_broadcasts``: the generation's content.
- ``media_preferences``: a person's country, default views and favourite channels.
- ``media_title_matches``: which TMDB film a TV title is, per language, decided
  by the matching pass and kept across generations.

The guide tables and the matches hold public data only; ``media_preferences`` is the
person's own, purged and exported with the account.
Enums are stored by VALUE (``values_callable``).
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import (
    MEDIA_CINEMA_TEXT_MAX_CHARS,
    MEDIA_TMDB_IMAGE_PATH_MAX_CHARS,
    MEDIA_TV_ETAG_MAX_CHARS,
    MEDIA_TV_LAST_MODIFIED_MAX_CHARS,
    MEDIA_TV_MATCH_KEY_MAX_CHARS,
    MEDIA_TV_NAME_MAX_CHARS,
    MEDIA_TV_RATING_MAX_CHARS,
    MEDIA_TV_TITLE_MAX_CHARS,
    MEDIA_TV_URL_MAX_CHARS,
)
from src.domains.media.stream_models import StreamView
from src.domains.media.tv_genres import TvGenre
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WatchlistScope, WorkKind
from src.infrastructure.database.models import Base, TimestampMixin, UUIDMixin


class GenerationState(StrEnum):
    """Where a generation stands."""

    BUILDING = "building"
    ACTIVE = "active"


def _by_value(enum: type[StrEnum], name: str, length: int = 16) -> SAEnum:
    return SAEnum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class MediaTvSource(TimestampMixin, Base):
    """A declared guide's refresh state."""

    __tablename__ = "media_tv_sources"

    key: Mapped[str] = mapped_column(String(2), primary_key=True)
    etag: Mapped[str | None] = mapped_column(String(MEDIA_TV_ETAG_MAX_CHARS))
    last_modified: Mapped[str | None] = mapped_column(String(MEDIA_TV_LAST_MODIFIED_MAX_CHARS))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outcome: Mapped[str | None] = mapped_column(String(32))
    last_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_token: Mapped[UUID | None] = mapped_column()
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MediaTvGeneration(UUIDMixin, TimestampMixin, Base):
    """One guide as one refresh read it."""

    __tablename__ = "media_tv_generations"
    __table_args__ = (
        Index(
            "uq_media_tv_generations_one_active",
            "source_key",
            unique=True,
            postgresql_where=text("state = 'active'"),
        ),
    )

    source_key: Mapped[str] = mapped_column(
        ForeignKey("media_tv_sources.key", ondelete="CASCADE"), index=True
    )
    state: Mapped[GenerationState] = mapped_column(
        _by_value(GenerationState, "media_tv_generation_state"), nullable=False
    )
    claim_token: Mapped[UUID] = mapped_column(nullable=False)
    channel_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    broadcast_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # How many carry a genre: none means the guide gives no categories (its genre
    # filter is hidden).
    categorized_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    coverage_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    coverage_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MediaTvChannel(UUIDMixin, Base):
    """A channel of one generation; its source id is stable across generations."""

    __tablename__ = "media_tv_channels"
    __table_args__ = (
        UniqueConstraint("generation_id", "source_id", name="uq_media_tv_channels_source_id"),
    )

    generation_id: Mapped[UUID] = mapped_column(
        ForeignKey("media_tv_generations.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[str] = mapped_column(String(MEDIA_TV_NAME_MAX_CHARS), nullable=False)
    name: Mapped[str] = mapped_column(String(MEDIA_TV_NAME_MAX_CHARS), nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(MEDIA_TV_URL_MAX_CHARS))
    rank: Mapped[int | None] = mapped_column(Integer)


class MediaTvBroadcast(UUIDMixin, Base):
    """A broadcast of one generation."""

    __tablename__ = "media_tv_broadcasts"
    __table_args__ = (
        Index("ix_media_tv_broadcasts_generation_start", "generation_id", "start_at"),
        Index("ix_media_tv_broadcasts_channel_start", "channel_id", "start_at"),
        # The matching pass reads a generation's films by key, nothing else.
        Index(
            "ix_media_tv_broadcasts_generation_match",
            "generation_id",
            "match_key",
            postgresql_where=text("match_key IS NOT NULL"),
        ),
    )

    generation_id: Mapped[UUID] = mapped_column(
        ForeignKey("media_tv_generations.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[UUID] = mapped_column(
        ForeignKey("media_tv_channels.id", ondelete="CASCADE"), nullable=False
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stop_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    title: Mapped[str] = mapped_column(String(MEDIA_TV_TITLE_MAX_CHARS), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(MEDIA_TV_TITLE_MAX_CHARS))
    description: Mapped[str | None] = mapped_column(Text)
    categories: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    genre: Mapped[TvGenre] = mapped_column(_by_value(TvGenre, "media_tv_genre"), nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(MEDIA_TV_URL_MAX_CHARS))
    rating_system: Mapped[str | None] = mapped_column(String(MEDIA_TV_RATING_MAX_CHARS))
    rating_value: Mapped[str | None] = mapped_column(String(MEDIA_TV_RATING_MAX_CHARS))
    age_rating: Mapped[int | None] = mapped_column(SmallInteger)
    star_rating: Mapped[str | None] = mapped_column(String(MEDIA_TV_RATING_MAX_CHARS))
    season: Mapped[int | None] = mapped_column(Integer)
    episode: Mapped[int | None] = mapped_column(Integer)
    year: Mapped[int | None] = mapped_column(SmallInteger)
    countries: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    credits: Mapped[dict[str, list[str]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    is_new: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    is_rerun: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    has_subtitles: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    audio_described: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    title_folded: Mapped[str] = mapped_column(String(MEDIA_TV_TITLE_MAX_CHARS), nullable=False)
    search_folded: Mapped[str] = mapped_column(Text, nullable=False)
    # Set on films and TV films only: the key their TMDB match is filed under
    # (``title_matching.title_match_key``, the one implementation).
    match_key: Mapped[str | None] = mapped_column(String(MEDIA_TV_MATCH_KEY_MAX_CHARS))


class MediaTitleMatch(TimestampMixin, Base):
    """What TMDB film a TV title is, decided once for every guide in its language.

    Shared by every account and every country speaking the language: public data,
    nobody's. ``tmdb_id`` NULL is a decision too (« no film matches »), searched again
    once ``checked_at`` is older than ``MEDIA_TV_MATCH_FRESH_SECONDS``.
    """

    __tablename__ = "media_title_matches"

    language: Mapped[str] = mapped_column(String(8), primary_key=True)
    match_key: Mapped[str] = mapped_column(String(MEDIA_TV_MATCH_KEY_MAX_CHARS), primary_key=True)
    tmdb_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(MEDIA_CINEMA_TEXT_MAX_CHARS))
    release_year: Mapped[int | None] = mapped_column(SmallInteger)
    vote_average: Mapped[float | None] = mapped_column(Float)
    vote_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    poster_path: Mapped[str | None] = mapped_column(String(MEDIA_TMDB_IMAGE_PATH_MAX_CHARS))
    backdrop_path: Mapped[str | None] = mapped_column(String(MEDIA_TMDB_IMAGE_PATH_MAX_CHARS))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MediaPreferences(TimestampMixin, Base):
    """What a person chose for the Media section: their own, purged and exported with them.

    ``country`` NULL follows the person's language (``countries.default_country_for``);
    the favourite channels are SOURCE ids (``TF1.fr``), stable across generations where
    a channel row is not. ``airing_alerts`` is the person's opt-in to be told when a film of
    their list airs (lot I), read by the scheduler leader's sweep at every tick.

    The alert's lead and hours and the reminder's lead are the person's OWN when set, the
    instance's while NULL (``preferences.effective_*``). Their preferred genres are lists:
    the guide's vocabulary for TV, TMDB ids for the cinema. Stream retains separate
    movie/TV genre namespaces and preferred brands, never inferred subscriptions.
    """

    __tablename__ = "media_preferences"
    __table_args__ = (
        CheckConstraint(
            "stream_view IN ('all', 'recent', 'best_rated', 'gems')",
            name="ck_media_preferences_stream_view",
        ),
        CheckConstraint(
            "stream_kind IS NULL OR stream_kind IN ('movie', 'tv')",
            name="ck_media_preferences_stream_kind",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    country: Mapped[str | None] = mapped_column(String(2))
    tv_view: Mapped[TvView] = mapped_column(
        _by_value(TvView, "media_tv_view"),
        default=TvView.PRIME,
        server_default=TvView.PRIME.value,
        nullable=False,
    )
    cinema_view: Mapped[CinemaView] = mapped_column(
        _by_value(CinemaView, "media_cinema_view"),
        default=CinemaView.ALL,
        server_default=CinemaView.ALL.value,
        nullable=False,
    )
    favorite_channels: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    airing_alerts: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    airing_alert_lead_hours: Mapped[int | None] = mapped_column(SmallInteger)
    airing_alert_start_hour: Mapped[int | None] = mapped_column(SmallInteger)
    airing_alert_end_hour: Mapped[int | None] = mapped_column(SmallInteger)
    reminder_lead_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    favorite_tv_genres: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    favorite_cinema_genres: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    stream_view: Mapped[StreamView] = mapped_column(
        String(16), default="all", server_default="all", nullable=False
    )
    stream_kind: Mapped[WorkKind | None] = mapped_column(String(5))
    favorite_stream_platforms: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    favorite_stream_movie_genres: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    favorite_stream_tv_genres: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )


class MediaWatchlistItem(UUIDMixin, TimestampMixin, Base):
    """A film or series a person keeps: their own, purged and exported with the account.

    The work's snapshot (title, original title, release date, poster path) is read from
    TMDB when it is kept, so the list shows without TMDB; ``created_at`` is when it was
    kept. ``alerted_airing_at`` is the start of the last airing the airing alert announced
    (lot I): only films are eligible, at most once a TV day, claimed by moving it forward,
    never back.
    """

    __tablename__ = "media_watchlist"
    __table_args__ = (
        UniqueConstraint("user_id", "scope", "kind", "tmdb_id", name="uq_media_watchlist_work"),
        CheckConstraint("kind IN ('movie', 'tv')", name="ck_media_watchlist_kind"),
        CheckConstraint(
            "scope = 'stream' OR (scope = 'cinema' AND kind = 'movie')",
            name="ck_media_watchlist_scope",
        ),
        Index(
            "ix_media_watchlist_owner_kind_order", "user_id", "scope", "kind", "created_at", "id"
        ),
        Index("ix_media_watchlist_owner_order", "user_id", "scope", "created_at", "id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[WorkKind] = mapped_column(
        String(5), default="movie", server_default="movie", nullable=False
    )
    scope: Mapped[WatchlistScope] = mapped_column(
        String(6), default="cinema", server_default="cinema", nullable=False
    )
    title: Mapped[str] = mapped_column(String(MEDIA_CINEMA_TEXT_MAX_CHARS), nullable=False)
    original_title: Mapped[str | None] = mapped_column(String(MEDIA_CINEMA_TEXT_MAX_CHARS))
    release_date: Mapped[date | None] = mapped_column(Date)
    poster_path: Mapped[str | None] = mapped_column(String(MEDIA_TMDB_IMAGE_PATH_MAX_CHARS))
    alerted_airing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
