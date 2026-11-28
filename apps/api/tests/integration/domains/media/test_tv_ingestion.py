"""A TV guide refresh switches a whole generation, or changes nothing (real PostgreSQL).

Only the download is replaced: every claim, batch, switch and deletion is real SQL,
committed on independent sessions exactly as the scheduler leader runs them.
"""

from __future__ import annotations

import asyncio
import gzip
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import MEDIA_TV_MIN_BROADCASTS, MEDIA_TV_ON_DEMAND_RETRY_SECONDS
from src.domains.media import tv_ingestion, tv_repository
from src.domains.media.models import (
    GenerationState,
    MediaTvBroadcast,
    MediaTvChannel,
    MediaTvGeneration,
    MediaTvSource,
)
from src.domains.media.tv_ingestion import (
    GuideDownload,
    GuideDownloadError,
    RefreshOutcome,
    fetch_guide,
    note_guide_read,
    refresh_tv_source,
    run_media_tv_sweep,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


def _guide(count: int, *, title: str = "Programme") -> bytes:
    programmes = []
    start = datetime(2026, 11, 26, 6, 0, tzinfo=UTC)
    for index in range(count):
        begin = start + timedelta(minutes=30 * index)
        end = begin + timedelta(minutes=30)
        channel = "TF1.fr" if index % 2 == 0 else "France2.fr"
        programmes.append(
            f'<programme start="{begin:%Y%m%d%H%M%S} +0000" stop="{end:%Y%m%d%H%M%S} +0000" '
            f'channel="{channel}"><title>{title} {index}</title><category>Série</category></programme>'
        )
    xml = (
        '<?xml version="1.0"?><tv>'
        '<channel id="TF1.fr"><display-name>TF1</display-name></channel>'
        '<channel id="France2.fr"><display-name>France 2</display-name></channel>'
        f"{''.join(programmes)}</tv>"
    )
    return gzip.compress(xml.encode("utf-8"))


class _Fetcher:
    """A guide address that answers what the test tells it to, and remembers what it was asked."""

    def __init__(self, *answers: GuideDownload | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, str]] = []

    async def __call__(self, url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
        self.calls.append(dict(headers))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _ok(body: bytes, etag: str = '"v1"') -> GuideDownload:
    return GuideDownload(200, body, etag, "Thu, 26 Nov 2026 03:22:28 GMT")


@pytest.fixture(autouse=True)
def matching_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    """The matching pass has its own suite (test_title_matching): a recorder here."""
    monkeypatch.setattr(tv_ingestion, "run_title_matching", AsyncMock(return_value=0))


async def _count(engine: AsyncEngine, statement: Select[tuple[int]]) -> int:
    async with AsyncSession(engine) as db:
        return int(await db.scalar(statement) or 0)


async def _source(engine: AsyncEngine) -> MediaTvSource:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        source = await db.scalar(select(MediaTvSource).where(MediaTvSource.key == "FR"))
    assert source is not None
    return source


async def _active(engine: AsyncEngine) -> MediaTvGeneration | None:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        found = await db.execute(
            select(MediaTvGeneration).where(MediaTvGeneration.state == GenerationState.ACTIVE)
        )
        return found.scalar_one_or_none()


async def test_a_first_refresh_builds_a_generation_and_switches_it_on(
    sessions: AsyncEngine,
) -> None:
    fetch = _Fetcher(_ok(_guide(60)))

    outcome = await refresh_tv_source("FR", fetch=fetch, clock=lambda: NOW)

    assert outcome is RefreshOutcome.UPDATED
    # No generation served yet: the first download is unconditional.
    assert fetch.calls == [{}]
    active = await _active(sessions)
    assert active is not None
    assert (active.channel_count, active.broadcast_count) == (2, 60)
    assert active.coverage_start == datetime(2026, 11, 26, 6, 0, tzinfo=UTC)
    assert await _count(sessions, select(func.count()).select_from(MediaTvBroadcast)) == 60
    source = await _source(sessions)
    assert source.etag == '"v1"' and source.claim_token is None and source.last_outcome == "updated"


async def test_an_unchanged_guide_is_asked_conditionally_and_keeps_its_generation(
    sessions: AsyncEngine,
) -> None:
    await refresh_tv_source("FR", fetch=_Fetcher(_ok(_guide(60))), clock=lambda: NOW)
    first = await _active(sessions)
    fetch = _Fetcher(GuideDownload(304, None, None, None))

    outcome = await refresh_tv_source("FR", fetch=fetch, clock=lambda: NOW + timedelta(hours=3))

    assert outcome is RefreshOutcome.NOT_MODIFIED
    assert fetch.calls == [
        {"If-None-Match": '"v1"', "If-Modified-Since": "Thu, 26 Nov 2026 03:22:28 GMT"}
    ]
    second = await _active(sessions)
    assert first is not None and second is not None and second.id == first.id


async def test_a_new_guide_replaces_the_previous_generation_whole(sessions: AsyncEngine) -> None:
    await refresh_tv_source("FR", fetch=_Fetcher(_ok(_guide(60))), clock=lambda: NOW)
    first = await _active(sessions)

    outcome = await refresh_tv_source(
        "FR", fetch=_Fetcher(_ok(_guide(70, title="Nouveau"), '"v2"')), clock=lambda: NOW
    )

    assert outcome is RefreshOutcome.UPDATED
    second = await _active(sessions)
    assert first is not None and second is not None and second.id != first.id
    # The previous generation went with its channels and broadcasts.
    assert await _count(sessions, select(func.count()).select_from(MediaTvGeneration)) == 1
    assert await _count(sessions, select(func.count()).select_from(MediaTvChannel)) == 2
    titles = await _count(
        sessions, select(func.count()).where(MediaTvBroadcast.title.like("Nouveau%"))
    )
    assert titles == 70


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (_ok(gzip.compress(b"<tv><channel></tv>")), RefreshOutcome.UNREADABLE),
        (_ok(gzip.compress(b"<tv>")[:-6]), RefreshOutcome.UNREADABLE),
        (_ok(_guide(MEDIA_TV_MIN_BROADCASTS - 1)), RefreshOutcome.EMPTY),
        (GuideDownload(500, None, None, None), RefreshOutcome.DOWNLOAD_FAILED),
        (GuideDownloadError(RefreshOutcome.TOO_LARGE, "body_too_large"), RefreshOutcome.TOO_LARGE),
        (
            GuideDownloadError(RefreshOutcome.DOWNLOAD_FAILED, "ConnectTimeout"),
            RefreshOutcome.DOWNLOAD_FAILED,
        ),
    ],
)
async def test_a_guide_that_fails_keeps_the_previous_generation_serving(
    sessions: AsyncEngine, answer: GuideDownload | Exception, expected: RefreshOutcome
) -> None:
    await refresh_tv_source("FR", fetch=_Fetcher(_ok(_guide(60))), clock=lambda: NOW)
    first = await _active(sessions)

    outcome = await refresh_tv_source("FR", fetch=_Fetcher(answer), clock=lambda: NOW)

    assert outcome is expected
    kept = await _active(sessions)
    assert first is not None and kept is not None and kept.id == first.id
    assert await _count(sessions, select(func.count()).select_from(MediaTvGeneration)) == 1
    source = await _source(sessions)
    assert source.claim_token is None and source.last_outcome == expected.value


async def test_a_refresh_held_by_another_answers_busy_and_downloads_nothing(
    sessions: AsyncEngine,
) -> None:
    async with AsyncSession(sessions) as db:
        db.add(
            MediaTvSource(
                key="FR",
                claim_token=uuid4(),
                claim_expires_at=NOW + timedelta(minutes=5),
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await db.commit()
    fetch = _Fetcher()

    assert await refresh_tv_source("FR", fetch=fetch, clock=lambda: NOW) is RefreshOutcome.BUSY
    assert fetch.calls == []


async def test_a_refresh_whose_claim_was_taken_over_switches_nothing(sessions: AsyncEngine) -> None:
    await refresh_tv_source("FR", fetch=_Fetcher(_ok(_guide(60))), clock=lambda: NOW)
    first = await _active(sessions)
    intruder = uuid4()

    class _TakenOverDuringDownload(_Fetcher):
        async def __call__(
            self, url: str, headers: Mapping[str, str], max_bytes: int
        ) -> GuideDownload:
            async with AsyncSession(sessions) as db:
                await db.execute(
                    update(MediaTvSource)
                    .where(MediaTvSource.key == "FR")
                    .values(claim_token=intruder)
                )
                await db.commit()
            return await super().__call__(url, headers, max_bytes)

    later = NOW + timedelta(hours=1)
    outcome = await refresh_tv_source(
        "FR", fetch=_TakenOverDuringDownload(_ok(_guide(80), '"v3"')), clock=lambda: later
    )

    assert outcome is RefreshOutcome.LOST_CLAIM
    kept = await _active(sessions)
    assert first is not None and kept is not None and kept.id == first.id
    # The half-built generation is gone; the intruder's claim is left to its owner.
    assert await _count(sessions, select(func.count()).select_from(MediaTvGeneration)) == 1
    assert (await _source(sessions)).claim_token == intruder


async def test_a_dead_refresh_leaves_nothing_the_next_one_does_not_clean(
    sessions: AsyncEngine,
) -> None:
    dead = uuid4()
    async with AsyncSession(sessions) as db:
        db.add(
            MediaTvSource(
                key="FR",
                claim_token=dead,
                claim_expires_at=NOW - timedelta(minutes=1),
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await db.flush()
        db.add(
            MediaTvGeneration(
                source_key="FR",
                state=GenerationState.BUILDING,
                claim_token=dead,
                channel_count=0,
                broadcast_count=0,
            )
        )
        await db.commit()

    outcome = await refresh_tv_source("FR", fetch=_Fetcher(_ok(_guide(60))), clock=lambda: NOW)

    assert outcome is RefreshOutcome.UPDATED
    assert await _count(sessions, select(func.count()).select_from(MediaTvGeneration)) == 1


async def test_the_sweep_refreshes_only_guides_read_lately_and_due(
    sessions: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tv_ingestion.settings, "media_enabled", True)
    monkeypatch.setattr(tv_ingestion, "is_capability_enabled", AsyncMock(return_value=True))
    fetch = _Fetcher(_ok(_guide(60)))
    monkeypatch.setattr(tv_ingestion, "fetch_guide", fetch)

    # Nobody read any guide: nothing is downloaded.
    await run_media_tv_sweep(clock=lambda: NOW)
    assert fetch.calls == []

    assert await note_guide_read("fr", clock=lambda: NOW) is True
    await run_media_tv_sweep(clock=lambda: NOW)
    assert len(fetch.calls) == 1
    assert await note_guide_read("FR", clock=lambda: NOW) is False

    # Checked a moment ago: not due again before the refresh interval.
    await run_media_tv_sweep(clock=lambda: NOW + timedelta(minutes=20))
    assert len(fetch.calls) == 1


async def test_the_sweep_matches_films_after_its_refreshes_and_survives_a_failure(
    sessions: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tv_ingestion.settings, "media_enabled", True)
    monkeypatch.setattr(tv_ingestion, "is_capability_enabled", AsyncMock(return_value=True))
    order: list[str] = []
    fetch = _Fetcher(_ok(_guide(60)))

    async def fetched(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
        order.append("refresh")
        return await fetch(url, headers, max_bytes)

    async def matching(**_kwargs: object) -> int:
        order.append("matching")
        raise RuntimeError("matching broke")

    monkeypatch.setattr(tv_ingestion, "fetch_guide", fetched)
    monkeypatch.setattr(tv_ingestion, "run_title_matching", matching)
    await note_guide_read("FR", clock=lambda: NOW)

    await run_media_tv_sweep(clock=lambda: NOW)

    assert order == ["refresh", "matching"]
    assert (await _active(sessions)) is not None


async def test_a_switched_off_section_downloads_nothing(
    sessions: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tv_ingestion.settings, "media_enabled", True)
    monkeypatch.setattr(tv_ingestion, "is_capability_enabled", AsyncMock(return_value=False))
    fetch = _Fetcher(_ok(_guide(60)))
    monkeypatch.setattr(tv_ingestion, "fetch_guide", fetch)
    await note_guide_read("FR", clock=lambda: NOW)

    await run_media_tv_sweep(clock=lambda: NOW)

    assert fetch.calls == []


async def test_a_guide_address_on_a_private_network_is_refused_before_any_request() -> None:
    with pytest.raises(GuideDownloadError) as refused:
        await fetch_guide("https://127.0.0.1/guide.xml.gz", {}, 1024)
    assert refused.value.reason == "address_refused"


async def test_a_guide_read_again_within_the_hour_writes_nothing(sessions: AsyncEngine) -> None:
    await note_guide_read("FR", clock=lambda: NOW)
    await note_guide_read("FR", clock=lambda: NOW + timedelta(minutes=59))
    assert (await _source(sessions)).last_requested_at == NOW

    await note_guide_read("FR", clock=lambda: NOW + timedelta(minutes=61))
    assert (await _source(sessions)).last_requested_at == NOW + timedelta(minutes=61)


async def test_a_cancelled_refresh_releases_its_claim_and_its_half_built_generation(
    sessions: AsyncEngine,
) -> None:
    started = asyncio.Event()

    async def hanging(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
        started.set()
        await asyncio.sleep(3600)
        raise AssertionError("never reached")

    task = asyncio.create_task(refresh_tv_source("FR", fetch=hanging, clock=lambda: NOW))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    source = await _source(sessions)
    assert source.claim_token is None and source.last_outcome == "cancelled"
    assert await _count(sessions, select(func.count()).select_from(MediaTvGeneration)) == 0


async def test_a_read_after_a_failed_refresh_waits_before_starting_another(
    sessions: AsyncEngine,
) -> None:
    """A failing source is never downloaded again per read: one attempt holds the next back."""
    outcome = await refresh_tv_source("FR", fetch=_Fetcher(_ok(_guide(10))), clock=lambda: NOW)
    assert outcome is RefreshOutcome.EMPTY

    soon = NOW + timedelta(seconds=MEDIA_TV_ON_DEMAND_RETRY_SECONDS - 1)
    later = NOW + timedelta(seconds=MEDIA_TV_ON_DEMAND_RETRY_SECONDS + 1)
    assert await note_guide_read("FR", clock=lambda: soon) is False
    assert await note_guide_read("FR", clock=lambda: later) is True


async def test_a_read_while_a_refresh_holds_the_source_starts_none(sessions: AsyncEngine) -> None:
    async with AsyncSession(sessions) as db:
        claim = await tv_repository.claim_source(
            db, "FR", uuid4(), now=NOW, lease=timedelta(minutes=10)
        )
        await db.commit()
    assert claim is not None

    assert await note_guide_read("FR", clock=lambda: NOW + timedelta(minutes=1)) is False
    # The lease ran out (its refresh died): a read may start one.
    assert await note_guide_read("FR", clock=lambda: NOW + timedelta(minutes=11)) is True
