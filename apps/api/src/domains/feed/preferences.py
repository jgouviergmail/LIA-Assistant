"""How the person wants their feed (ADR-422): interval, depth, hidden kinds, each kind's ground,
the last card seen.

Persisted in ``users.feed_preferences`` (one nullable JSONB column per feature, the
``briefing_preferences`` arbitration), in two layers:

- ``FeedPreferencesUpdate`` — the STRICT request: a value outside the owner's choices, an
  unknown kind or an unknown key is a 422;
- ``read_feed_preferences`` — the TOLERANT reader of what is stored: a value a future or past
  release would not accept falls back to its default, an unknown kind is dropped, so a stored
  preference never breaks the feed.

Every write builds a NEW dict (the JSONB new-dict rule) on the row it locked, so two writes
never lose each other's change. The « last card seen » only moves forward. A kind's ground is
stored only when the person chose one other than its default (``FEED_GROUNDS_DEFAULT``), so a
default may change without overriding anyone's choice; the feed reads every kind's ground.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    FEED_DEPTH_DAYS_CHOICES,
    FEED_DEPTH_DAYS_DEFAULT,
    FEED_REFRESH_MINUTES_CHOICES,
    FEED_REFRESH_MINUTES_DEFAULT,
)
from src.core.exceptions import raise_user_not_found
from src.domains.feed.constants import FeedGround, FeedKind, default_ground
from src.domains.users.models import User

_REFRESH: Final = "refresh_minutes"
_DEPTH: Final = "depth_days"
_HIDDEN: Final = "hidden_kinds"
_SEEN: Final = "seen_at"
_GROUNDS: Final = "grounds"


def _one_of(value: int, choices: tuple[int, ...], name: str) -> int:
    if value not in choices:
        raise ValueError(f"{name} must be one of {choices}")
    return value


def _canonical(kinds: list[FeedKind] | tuple[FeedKind, ...]) -> tuple[FeedKind, ...]:
    """The kinds in declaration order, each once."""
    chosen = set(kinds)
    return tuple(kind for kind in FeedKind if kind in chosen)


def _every_ground(chosen: Mapping[FeedKind, FeedGround]) -> dict[FeedKind, FeedGround]:
    """Every kind's ground, in declaration order: the person's choice, else its default."""
    return {kind: chosen.get(kind, default_ground(kind)) for kind in FeedKind}


class FeedPreferences(BaseModel):
    """The person's feed preferences, as the feed applies them."""

    model_config = ConfigDict(frozen=True)

    refresh_minutes: int = Field(
        default=FEED_REFRESH_MINUTES_DEFAULT,
        description="How often the feed updates while it is shown, in minutes (one of the owner's choices).",
    )
    depth_days: int = Field(
        default=FEED_DEPTH_DAYS_DEFAULT,
        description="How far back the feed's history goes, in days (one of the owner's choices).",
    )
    hidden_kinds: tuple[FeedKind, ...] = Field(
        default=(),
        description="Kinds the person hid: never read, never shown.",
    )
    seen_at: AwareDatetime | None = Field(
        default=None,
        description="When the newest card the person saw was added: what « new » is newer than.",
    )
    grounds: dict[FeedKind, FeedGround] = Field(
        default_factory=lambda: _every_ground({}),
        description="The ground each kind's cards wear, for every kind (the defaults completed).",
    )

    @field_validator(_REFRESH)
    @classmethod
    def _refresh_choice(cls, value: int) -> int:
        return _one_of(value, FEED_REFRESH_MINUTES_CHOICES, _REFRESH)

    @field_validator(_GROUNDS)
    @classmethod
    def _grounds_complete(cls, value: dict[FeedKind, FeedGround]) -> dict[FeedKind, FeedGround]:
        return _every_ground(value)

    @field_validator(_DEPTH)
    @classmethod
    def _depth_choice(cls, value: int) -> int:
        return _one_of(value, FEED_DEPTH_DAYS_CHOICES, _DEPTH)

    @field_validator(_HIDDEN)
    @classmethod
    def _hidden_canonical(cls, value: tuple[FeedKind, ...]) -> tuple[FeedKind, ...]:
        return _canonical(value)


class FeedPreferencesUpdate(BaseModel):
    """A change the person asks for: every field optional, every value one of the choices."""

    model_config = ConfigDict(extra="forbid")

    refresh_minutes: int | None = Field(
        default=None,
        description="New interval in minutes, one of the owner's choices; absent keeps it.",
    )
    depth_days: int | None = Field(
        default=None,
        description="New history depth in days, one of the owner's choices; absent keeps it.",
    )
    hidden_kinds: list[FeedKind] | None = Field(
        default=None, description="The complete new list of hidden kinds; absent keeps it."
    )
    grounds: dict[FeedKind, FeedGround] | None = Field(
        default=None,
        description="The kinds whose ground changes, each with its new ground; the others keep theirs.",
    )

    @field_validator(_REFRESH)
    @classmethod
    def _refresh_choice(cls, value: int | None) -> int | None:
        return None if value is None else _one_of(value, FEED_REFRESH_MINUTES_CHOICES, _REFRESH)

    @field_validator(_DEPTH)
    @classmethod
    def _depth_choice(cls, value: int | None) -> int | None:
        return None if value is None else _one_of(value, FEED_DEPTH_DAYS_CHOICES, _DEPTH)

    @field_validator(_HIDDEN)
    @classmethod
    def _no_duplicate(cls, value: list[FeedKind] | None) -> list[FeedKind] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("hidden_kinds must not repeat a kind")
        return value


def _field_or_default(raw: Mapping[str, Any], name: str) -> dict[str, Any]:
    """One stored field when the strict model accepts it alone, else nothing (its default)."""
    if name not in raw:
        return {}
    try:
        FeedPreferences.model_validate({name: raw[name]})
    except ValidationError:
        return {}
    return {name: raw[name]}


def read_feed_preferences(raw: object) -> FeedPreferences:
    """The stored preferences, tolerantly: what is unreadable falls back to its default.

    Args:
        raw: The ``users.feed_preferences`` value — None when never chosen, and any JSON shape
            an older or newer release may have written.

    Returns:
        The preferences the feed applies.
    """
    if not isinstance(raw, Mapping):
        return FeedPreferences()
    fields: dict[str, Any] = {}
    for name in (_REFRESH, _DEPTH, _SEEN):
        fields |= _field_or_default(raw, name)
    known = {kind.value for kind in FeedKind}
    hidden = raw.get(_HIDDEN)
    if isinstance(hidden, list):
        fields[_HIDDEN] = [
            FeedKind(value) for value in hidden if isinstance(value, str) and value in known
        ]
    grounds = raw.get(_GROUNDS)
    if isinstance(grounds, Mapping):
        offered = {ground.value for ground in FeedGround}
        fields[_GROUNDS] = {
            FeedKind(kind): FeedGround(ground)
            for kind, ground in grounds.items()
            if kind in known and isinstance(ground, str) and ground in offered
        }
    return FeedPreferences.model_validate(fields)


def _stored(preferences: FeedPreferences) -> dict[str, Any]:
    return {
        _REFRESH: preferences.refresh_minutes,
        _DEPTH: preferences.depth_days,
        _HIDDEN: [kind.value for kind in preferences.hidden_kinds],
        _SEEN: preferences.seen_at.isoformat() if preferences.seen_at else None,
        # The person's choices alone: a default may change without overriding one.
        _GROUNDS: {
            kind.value: ground.value
            for kind, ground in preferences.grounds.items()
            if ground is not default_ground(kind)
        },
    }


async def _locked(db: AsyncSession, user_id: UUID) -> User:
    user = (
        await db.execute(select(User).where(User.id == user_id).with_for_update())
    ).scalar_one_or_none()
    if user is None:
        raise_user_not_found(user_id)
    return user


async def load_feed_preferences(db: AsyncSession, user_id: UUID) -> FeedPreferences:
    """The person's feed preferences, read tolerantly.

    Args:
        db: A session of the caller's.
        user_id: The account.

    Returns:
        The preferences (the defaults for an account that never chose).
    """
    raw = (
        await db.execute(select(User.feed_preferences).where(User.id == user_id))
    ).scalar_one_or_none()
    return read_feed_preferences(raw)


async def save_feed_preferences(
    db: AsyncSession, user_id: UUID, update: FeedPreferencesUpdate
) -> FeedPreferences:
    """Apply a change on the locked row, as a new dict; the caller commits.

    Args:
        db: A session of the caller's, committed by them.
        user_id: The account.
        update: The fields to change.

    Returns:
        The preferences after the change.
    """
    user = await _locked(db, user_id)
    current = read_feed_preferences(user.feed_preferences)
    change = update.model_dump(exclude_none=True)
    if update.grounds is not None:
        change[_GROUNDS] = {**current.grounds, **update.grounds}
    applied = FeedPreferences.model_validate({**current.model_dump(), **change})
    user.feed_preferences = {**(user.feed_preferences or {}), **_stored(applied)}
    return applied


async def advance_seen(db: AsyncSession, user_id: UUID, up_to: datetime) -> FeedPreferences:
    """Move « the last card seen » forward to ``up_to``, never back, never past now.

    Args:
        db: A session of the caller's, committed by them.
        user_id: The account.
        up_to: When the newest card the person saw was added.

    Returns:
        The preferences after the move (unchanged when ``up_to`` is not newer).
    """
    user = await _locked(db, user_id)
    current = read_feed_preferences(user.feed_preferences)
    target = min(up_to.astimezone(UTC), datetime.now(UTC))
    if current.seen_at is not None and current.seen_at >= target:
        return current
    applied = FeedPreferences.model_validate({**current.model_dump(), _SEEN: target})
    user.feed_preferences = {**(user.feed_preferences or {}), **_stored(applied)}
    return applied
