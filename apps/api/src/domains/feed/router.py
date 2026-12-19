"""The feed's routes (ADR-422).

Included in ``api/v1/routes.py`` behind ``feed_enabled``; every route needs the FEED capability,
read at call time (ADR-280). The account is the AUTHENTICATED one, never a request value.
Authentication holds no request session (``get_current_active_session_for_stream``): an update
waits on providers, and no session is held across that wait (ADR-304) — each read and write
opens its own short session.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from src.core.constants import RATE_LIMIT_FEED_READS_PER_MINUTE, RATE_LIMIT_FEED_WRITES_PER_MINUTE
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.feed.preferences import (
    FeedPreferences,
    FeedPreferencesUpdate,
    load_feed_preferences,
    save_feed_preferences,
)
from src.domains.feed.schemas import (
    FeedDismissedResponse,
    FeedEntryRef,
    FeedResponse,
    FeedSeenRequest,
)
from src.domains.feed.service import FeedService
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

FeedUser = Annotated[User, Depends(get_current_active_session_for_stream)]

feed_read_rate = create_user_rate_limiter(
    "feed_read",
    RATE_LIMIT_FEED_READS_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
feed_write_rate = create_user_rate_limiter(
    "feed_write",
    RATE_LIMIT_FEED_WRITES_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)

router = APIRouter(
    prefix="/feed",
    tags=["Feed"],
    dependencies=[*capability_dependencies(PlatformCapability.FEED), Depends(feed_read_rate)],
)


@router.get(
    "/preferences",
    response_model=FeedPreferences,
    summary="The person's feed preferences: interval, depth, hidden kinds, last card seen",
)
async def get_feed_preferences(user: FeedUser) -> FeedPreferences:
    """Read the preferences tolerantly (defaults for an account that never chose)."""
    async with get_db_context() as db:
        return await load_feed_preferences(db, user.id)


@router.put(
    "/preferences",
    response_model=FeedPreferences,
    summary="Change some of the person's feed preferences",
    dependencies=[Depends(feed_write_rate)],
)
async def put_feed_preferences(update: FeedPreferencesUpdate, user: FeedUser) -> FeedPreferences:
    """Apply the fields given, each one of the owner's choices, on the locked row."""
    async with get_db_context() as db:
        return await save_feed_preferences(db, user.id, update)


@router.get(
    "",
    response_model=FeedResponse,
    summary="The person's feed: the cards the last update met, the most recently added first",
)
async def get_feed(user: FeedUser) -> FeedResponse:
    """Read the feed, updating it first when nothing is kept or the interval has passed."""
    return await FeedService(user).read()


@router.post(
    "/refresh",
    response_model=FeedResponse,
    summary="Update the feed now (the refresh button), at most once per floor",
    dependencies=[Depends(feed_write_rate)],
)
async def refresh_feed(user: FeedUser) -> FeedResponse:
    """Run an update the person asked for, then read the feed."""
    return await FeedService(user).refresh()


@router.get(
    "/dismissed",
    response_model=FeedDismissedResponse,
    summary="The cards the person removed that their sources still hold",
)
async def get_dismissed(user: FeedUser) -> FeedDismissedResponse:
    """Read the removed cards, so the person can bring one back."""
    return await FeedService(user).dismissed()


@router.post(
    "/entries/dismiss",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a card from the feed (the item itself is never touched)",
    dependencies=[Depends(feed_write_rate)],
)
async def dismiss_entry(ref: FeedEntryRef, user: FeedUser) -> None:
    """Remove the card; removing it again changes nothing."""
    await FeedService(user).dismiss(ref)


@router.post(
    "/entries/restore",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Bring a removed card back into the feed",
    dependencies=[Depends(feed_write_rate)],
)
async def restore_entry(ref: FeedEntryRef, user: FeedUser) -> None:
    """Bring the card back."""
    await FeedService(user).restore(ref)


@router.post(
    "/seen",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark the newest card the person saw (what « new » is newer than)",
    dependencies=[Depends(feed_write_rate)],
)
async def mark_seen(seen: FeedSeenRequest, user: FeedUser) -> None:
    """Move the mark forward; an older or a future instant never moves it back or ahead."""
    await FeedService(user).mark_seen(seen.up_to)
