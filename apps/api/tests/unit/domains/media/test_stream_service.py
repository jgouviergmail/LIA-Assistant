"""Read paths stay fast, retain old facts, and never turn a failed job into a cold miss."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest

from src.domains.connectors.clients.tmdb_admission import AdmissionLost
from src.domains.media import stream_service
from src.domains.media.stream_cache import OriginFact, OriginSnapshot
from src.domains.media.stream_jobs import BuildState
from src.domains.media.stream_models import (
    Availability,
    StreamQuery,
    StreamSnapshot,
    StreamWork,
    WatchOffer,
)
from src.domains.media.stream_service import read_stream
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit


def snapshot(*, stale: bool = False) -> StreamSnapshot:
    now = datetime.now(UTC)
    observed = now - timedelta(hours=2 if stale else 0)
    ref = WorkRef(kind="tv", tmdb_id=42)
    return StreamSnapshot(
        generation="fixed:1",
        country="FR",
        language="fr",
        published_at=now,
        works=(
            StreamWork(
                ref=ref,
                title="Series",
                availability=Availability(
                    ref=ref,
                    country="FR",
                    observed_at=observed,
                    expires_at=observed + timedelta(hours=1),
                    offers=(WatchOffer(provider_id=8, monetization="flatrate"),),
                ),
            ),
        ),
    )


@pytest.fixture
def authority(monkeypatch: pytest.MonkeyPatch) -> Mock:
    value = Mock()
    value.enqueue = AsyncMock(
        return_value=BuildState(status="queued", attempt="one", epoch="epoch", updated=0)
    )
    value.state = AsyncMock(return_value=None)
    monkeypatch.setattr(stream_service, "stream_authority", AsyncMock(return_value=value))
    monkeypatch.setattr(stream_service, "ensure_stream_available", AsyncMock())
    monkeypatch.setattr(stream_service, "kick_drain", Mock())
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=None))
    return value


async def test_cold_read_returns_preparing_and_does_not_wait_for_source(authority: Mock) -> None:
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation=None, offset=0, limit=20
    )
    assert result.status == "preparing" and result.page is None
    assert authority.enqueue.await_count == 1
    assert authority.enqueue.call_args.kwargs.get("explicit", False) is False


async def test_explicit_refresh_of_a_fresh_snapshot_still_reports_its_pending_work(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = snapshot()
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=full))
    authority.state.return_value = BuildState(status="running", attempt="new", epoch="e", updated=1)
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation=None, offset=0, limit=20
    )
    assert result.status == "preparing"
    assert result.page is not None and result.page.generation == full.generation
    authority.enqueue.assert_not_awaited()


async def test_retained_failure_is_deferred_and_never_automatically_rearmed(
    authority: Mock,
) -> None:
    authority.enqueue.return_value = BuildState(
        status="deferred", attempt="one", epoch="epoch", updated=0, reason="queue_expired"
    )
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation=None, offset=0, limit=20
    )
    assert result.status == "deferred" and result.reason == "queue_expired"
    assert authority.enqueue.call_args.kwargs.get("explicit", False) is False


async def test_stale_snapshot_remains_dated_while_refresh_is_deferred(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = snapshot(stale=True)
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=old))
    authority.enqueue.return_value = BuildState(
        status="failed", attempt="one", epoch="epoch", updated=0, reason="failed"
    )
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation=None, offset=0, limit=20
    )
    assert result.status == "deferred" and result.page is not None
    assert result.page.freshness == "stale" and result.page.fresh_until == old.fresh_until
    assert result.page.total == 1


async def test_a_missing_pinned_generation_is_not_replaced_by_a_new_catalogue(
    authority: Mock,
) -> None:
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation="gone", offset=20, limit=20
    )
    assert result.status == "unavailable" and result.reason == "generation_expired"
    authority.enqueue.assert_not_awaited()


async def test_fresh_valid_empty_snapshot_does_not_rebuild(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = snapshot()
    empty = full.model_copy(update={"works": (), "dependencies": full.observations()})
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=empty))
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation=None, offset=0, limit=20
    )
    assert result.status == "ready" and result.page is not None and result.page.total == 0
    authority.enqueue.assert_not_awaited()


async def test_an_admission_outage_keeps_the_stale_page_already_read(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = snapshot(stale=True)
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=old))
    authority.enqueue.side_effect = AdmissionLost("authority_unavailable")
    result = await read_stream(
        StreamQuery(country="FR", language="fr"), generation=None, offset=0, limit=20
    )
    assert result.status == "deferred" and result.page is not None
    assert result.page.generation == old.generation and result.page.freshness == "stale"


async def test_later_origin_page_requires_the_revision_that_selected_its_first_page(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = snapshot()
    movie = StreamWork(ref=WorkRef(kind="movie", tmdb_id=1), title="Film")
    base = base.model_copy(update={"works": (movie,), "dependencies": base.observations()})
    origins = OriginSnapshot(
        generation=base.generation,
        revision="origin:1",
        facts=(OriginFact(ref=movie.ref, countries=("FR",)),),
        unread=0,
    )
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=base))
    monkeypatch.setattr(stream_service, "read_origins", AsyncMock(return_value=origins))
    with pytest.raises(ValueError, match="origin revision"):
        await read_stream(
            StreamQuery.model_validate({"country": "FR", "language": "fr", "origin": "fr"}),
            generation=base.generation,
            offset=20,
            limit=20,
        )


async def test_explicit_origin_retry_rearms_only_the_fixed_generation(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = snapshot()
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=base))
    await stream_service.request_stream_refresh(
        country="FR", language="fr", generation=base.generation
    )
    scheduled = authority.enqueue.call_args.args[0]
    assert scheduled.kind == "origins" and scheduled.source == base.generation
    assert authority.enqueue.call_args.kwargs["explicit"] is True


async def test_failed_origin_read_publishes_the_generation_needed_for_an_explicit_retry(
    authority: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = snapshot()
    work = StreamWork(ref=WorkRef(kind="movie", tmdb_id=42), title="Film")
    base = base.model_copy(update={"works": (work,), "dependencies": base.observations()})
    monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=base))
    monkeypatch.setattr(stream_service, "read_origins", AsyncMock(return_value=None))
    authority.enqueue.return_value = BuildState(
        status="failed", attempt="a", epoch="e", updated=1, reason="failed"
    )
    result = await read_stream(
        StreamQuery(country="FR", language="fr", origin="fr"), generation=None, offset=0, limit=20
    )
    assert result.page is None and result.status == "deferred"
    assert result.origin_generation == base.generation


class TestCatalogueDoors:
    """What a reader outside the Stream page asks of a region's catalogue (the feed's update)."""

    async def test_an_absent_catalogue_is_scheduled_and_said_preparing(
        self, authority: Mock
    ) -> None:
        assert await stream_service.prepare_catalogue(country="FR", language="fr") == "preparing"
        assert authority.enqueue.await_count == 1
        assert authority.enqueue.call_args.kwargs["refresh_completed"] is False

    async def test_a_fresh_catalogue_is_left_as_it_is(
        self, authority: Mock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=snapshot()))
        assert await stream_service.prepare_catalogue(country="FR", language="fr") == "ready"
        authority.enqueue.assert_not_awaited()

    async def test_a_stale_catalogue_is_read_again(
        self, authority: Mock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stale = snapshot(stale=True)
        monkeypatch.setattr(stream_service, "read_snapshot", AsyncMock(return_value=stale))
        assert await stream_service.prepare_catalogue(country="FR", language="fr") == "preparing"
        assert authority.enqueue.call_args.kwargs["refresh_completed"] is True

    async def test_an_admission_lost_or_a_refusal_is_deferred(self, authority: Mock) -> None:
        authority.enqueue.side_effect = AdmissionLost()
        assert await stream_service.prepare_catalogue(country="FR", language="fr") == "deferred"
        authority.enqueue.side_effect = None
        authority.enqueue.return_value = BuildState(
            status="deferred", attempt="one", epoch="epoch", updated=0
        )
        assert await stream_service.prepare_catalogue(country="FR", language="fr") == "deferred"

    async def test_stream_not_served_is_unavailable_and_schedules_nothing(
        self, authority: Mock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            stream_service,
            "ensure_stream_available",
            AsyncMock(side_effect=stream_service.CinemaUnavailable("not_configured")),
        )
        assert await stream_service.prepare_catalogue(country="FR", language="fr") == "unavailable"
        authority.enqueue.assert_not_awaited()

    @pytest.mark.parametrize(
        ("status", "preparing"),
        [("queued", True), ("running", True), ("succeeded", False), ("failed", False)],
    )
    async def test_being_prepared_is_a_build_queued_or_running(
        self, authority: Mock, status: str, preparing: bool
    ) -> None:
        authority.state.return_value = BuildState.model_validate(
            {"status": status, "attempt": "one", "epoch": "epoch", "updated": 0}
        )
        assert await stream_service.catalogue_preparing(country="FR", language="fr") is preparing
        authority.enqueue.assert_not_awaited()

    async def test_no_build_or_a_lost_authority_is_not_being_prepared(
        self, authority: Mock
    ) -> None:
        assert await stream_service.catalogue_preparing(country="FR", language="fr") is False
        authority.state.side_effect = AdmissionLost()
        assert await stream_service.catalogue_preparing(country="FR", language="fr") is False
