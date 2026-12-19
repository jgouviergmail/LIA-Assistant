"""Which source draws each kind of the feed (ADR-422): one module per kind, declared here."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from src.domains.feed.constants import FeedKind
from src.domains.feed.sources.base import FeedSource
from src.domains.feed.sources.birthdays import BirthdaySource
from src.domains.feed.sources.calendar import EventSource
from src.domains.feed.sources.cinema import CinemaSource
from src.domains.feed.sources.discussions import DiscussionSource
from src.domains.feed.sources.health import HealthSource
from src.domains.feed.sources.initiatives import InitiativeSource
from src.domains.feed.sources.interests import InterestSource
from src.domains.feed.sources.mail import EmailSource
from src.domains.feed.sources.meetings import MeetingSource
from src.domains.feed.sources.news import NewsSource
from src.domains.feed.sources.peers import PeerMessageSource, PeerShareSource
from src.domains.feed.sources.reminders import ReminderSource
from src.domains.feed.sources.routines import RoutineSource
from src.domains.feed.sources.sms import SmsSource
from src.domains.feed.sources.stream import StreamSource
from src.domains.feed.sources.tasks import TaskSource
from src.domains.feed.sources.tv import TvSource
from src.domains.feed.sources.weather import WeatherSource
from src.domains.feed.sources.workboard import WorkboardSource

#: Each kind and its source, in ``FeedKind`` order.
FEED_SOURCES: Final[Mapping[FeedKind, FeedSource]] = MappingProxyType(
    {
        FeedKind.EMAIL: EmailSource(),
        FeedKind.EVENT: EventSource(),
        FeedKind.TASK: TaskSource(),
        FeedKind.SMS: SmsSource(),
        FeedKind.REMINDER: ReminderSource(),
        FeedKind.BIRTHDAY: BirthdaySource(),
        FeedKind.WEATHER: WeatherSource(),
        FeedKind.TV: TvSource(),
        FeedKind.CINEMA: CinemaSource(),
        FeedKind.STREAM: StreamSource(),
        FeedKind.NEWS: NewsSource(),
        FeedKind.MEETING: MeetingSource(),
        FeedKind.WORKBOARD: WorkboardSource(),
        FeedKind.HEALTH: HealthSource(),
        FeedKind.INITIATIVE: InitiativeSource(),
        FeedKind.DISCUSSION: DiscussionSource(),
        FeedKind.INTEREST: InterestSource(),
        FeedKind.ROUTINE: RoutineSource(),
        FeedKind.PEER_MESSAGE: PeerMessageSource(),
        FeedKind.PEER_SHARE: PeerShareSource(),
    }
)


def assert_feed_registry_completeness(
    sources: Mapping[FeedKind, FeedSource] = FEED_SOURCES,
) -> None:
    """Refuse a feed whose kinds a source does not draw, or a source drawing another kind.

    A kind with no source would be offered as a filter and never filled — the silent
    fallback the registries' boot asserts exist to prevent (ADR-085).

    Args:
        sources: The registry checked (the module's own by default).

    Raises:
        RuntimeError: A kind has no source, or a source declares another kind than its key.
    """
    missing = sorted(kind.value for kind in FeedKind if kind not in sources)
    if missing:
        raise RuntimeError(f"feed kinds without a source: {missing}")
    wrong = sorted(kind.value for kind, source in sources.items() if source.kind is not kind)
    if wrong:
        raise RuntimeError(f"feed sources drawing another kind than their key: {wrong}")
