"""What LIA told about an interest, remembered on a real database (ADR-407).

The reads a mocked session cannot prove: an array column written and read back, the
keys gathered across a person's interests and never another person's, the writer's own
recent words in order, and the stamp of a search that found nothing.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.interests.models import UserInterest
from src.domains.interests.notification_repository import InterestNotificationRepository
from src.domains.interests.repository import InterestRepository
from src.domains.interests.stories import InterestStory, interest_story, story_keys
from src.domains.users.models import User

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


async def _person(session: AsyncSession) -> User:
    user = User(
        email=f"stories-{uuid.uuid4().hex[:10]}@example.com",
        hashed_password="x",
        full_name="Story Reader",
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    await session.flush()
    return user


@pytest_asyncio.fixture
async def owner(async_session: AsyncSession) -> User:
    return await _person(async_session)


@pytest_asyncio.fixture
async def interests(async_session: AsyncSession) -> InterestRepository:
    return InterestRepository(async_session)


@pytest_asyncio.fixture
async def ledger(async_session: AsyncSession) -> InterestNotificationRepository:
    return InterestNotificationRepository(async_session)


def _story(slug: str) -> InterestStory:
    story = interest_story(
        url=f"https://example.org/{slug}",
        title=f"Headline about {slug}",
        summary="",
        outlet="Example Daily",
        published_at=NOW,
        found_at=NOW,
    )
    assert story is not None
    return story


async def test_the_last_messages_are_the_persons_whatever_the_interest(
    async_session: AsyncSession,
    owner: User,
    interests: InterestRepository,
    ledger: InterestNotificationRepository,
) -> None:
    """What a new story is held against: newest first, across interests, within the window,
    without the rows that kept no message, and never another person's."""
    other = await _person(async_session)
    probes = await interests.create(user_id=owner.id, topic="probes", category="science")
    chess = await interests.create(user_id=owner.id, topic="chess", category="other")
    theirs = await interests.create(user_id=other.id, topic="probes", category="science")
    await _told(ledger, owner, probes, content="Told two days ago.", days_ago=2)
    await _told(ledger, owner, chess, content="Told yesterday.", days_ago=1)
    await _told(ledger, owner, chess, content="Told long ago.", days_ago=40)
    await _told(ledger, owner, probes, content=None, days_ago=0)
    await _told(ledger, other, theirs, content="Told to someone else.", days_ago=0)

    since = NOW - timedelta(days=30)
    assert await ledger.get_recent_messages(owner.id, since=since, limit=10) == (
        "Told yesterday.",
        "Told two days ago.",
    )
    assert await ledger.get_recent_messages(owner.id, since=since, limit=1) == ("Told yesterday.",)


async def _told(
    ledger: InterestNotificationRepository,
    user: User,
    interest: UserInterest,
    *stories: InterestStory,
    content: str | None = "What was said.",
    days_ago: int = 0,
) -> None:
    row = await ledger.create(
        user_id=user.id,
        interest_id=interest.id,
        run_id=f"r_{uuid.uuid4().hex[:12]}",
        content_hash=uuid.uuid4().hex,
        source="brave",
        content=content,
        story_keys=story_keys(stories),
    )
    row.created_at = NOW - timedelta(days=days_ago)
    await ledger.db.flush()


class TestToldStories:
    async def test_a_story_told_under_one_interest_is_remembered_for_the_person(
        self,
        async_session: AsyncSession,
        interests: InterestRepository,
        ledger: InterestNotificationRepository,
        owner: User,
    ) -> None:
        first = await interests.create(user_id=owner.id, topic="oceans", category="science")
        second = await interests.create(user_id=owner.id, topic="climate", category="science")
        someone_else = await _person(async_session)
        theirs = await interests.create(user_id=someone_else.id, topic="oceans", category="science")
        await _told(ledger, owner, first, _story("a"), _story("b"))
        await _told(ledger, owner, second, _story("c"))
        await _told(ledger, owner, first, _story("old"), days_ago=20)
        await _told(ledger, owner, first)  # a note from knowledge: it told no story
        await _told(ledger, someone_else, theirs, _story("theirs"))

        told = await ledger.get_told_story_keys(owner.id, since=NOW - timedelta(days=8))

        assert told == frozenset(story_keys([_story("a"), _story("b"), _story("c")]))

    async def test_nothing_told_is_an_empty_memory(
        self, ledger: InterestNotificationRepository, owner: User
    ) -> None:
        assert (
            await ledger.get_told_story_keys(owner.id, since=NOW - timedelta(days=8)) == frozenset()
        )


class TestRecentTellings:
    async def test_the_writers_last_words_about_an_interest_come_newest_first(
        self,
        interests: InterestRepository,
        ledger: InterestNotificationRepository,
        owner: User,
    ) -> None:
        interest = await interests.create(user_id=owner.id, topic="oceans", category="science")
        other = await interests.create(user_id=owner.id, topic="climate", category="science")
        await _told(ledger, owner, interest, content="three days ago", days_ago=3)
        await _told(ledger, owner, interest, content="yesterday", days_ago=1)
        await _told(ledger, owner, interest, content="a week ago", days_ago=7)
        await _told(ledger, owner, interest, content=None, days_ago=0)  # it kept no message
        await _told(ledger, owner, other, content="about something else", days_ago=0)

        recent = await ledger.get_recent_tellings(interest.id, limit=2)

        assert [text for _, text in recent] == ["yesterday", "three days ago"]
        assert recent[0][0] > recent[1][0]


class TestADrySearch:
    async def test_a_search_that_found_nothing_is_stamped_and_read_back(
        self, async_session: AsyncSession, interests: InterestRepository, owner: User
    ) -> None:
        interest = await interests.create(user_id=owner.id, topic="oceans", category="science")
        assert interest.last_searched_at is None

        await interests.mark_searched(interest, now=NOW)
        await async_session.commit()

        [(row, _score)] = await interests.get_scored_active_interests(owner.id)
        assert row.last_searched_at == NOW
        # Nothing was said: the interest was not notified.
        assert row.last_notified_at is None
