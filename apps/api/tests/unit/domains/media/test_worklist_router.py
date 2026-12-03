"""Mixed-list HTTP ownership, provider independence and one identity per namespace."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEDIA_WATCHLIST_MAX
from src.domains.media import api_access, worklist_router
from src.domains.media.models import MediaPreferences, MediaWatchlistItem
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import StreamWork
from src.domains.media.watchlist import WatchlistFull
from src.domains.media.works import WatchlistScope, WorkKind, WorkRef, WorkSnapshot
from tests.unit.domains.media.test_router import USER_ID, app_for

pytestmark = pytest.mark.unit


class ListDoor:
    def __init__(self) -> None:
        self.saved: dict[WorkRef, MediaWatchlistItem] = {}
        self.calls: list[tuple[str, UUID, WorkRef | None]] = []
        self.full = False
        self.provider_down = False
        self.sessions = 0
        self.scopes: list[WatchlistScope] = []

    def row(self, ref: WorkRef) -> MediaWatchlistItem:
        return MediaWatchlistItem(
            id=uuid4(),
            user_id=USER_ID,
            kind=ref.kind,
            tmdb_id=ref.tmdb_id,
            title="Server title",
            created_at=datetime.now(UTC),
        )


@pytest.fixture
def door(monkeypatch: pytest.MonkeyPatch) -> ListDoor:
    state = ListDoor()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession() as db:
            state.sessions += 1
            try:
                yield db
            finally:
                state.sessions -= 1

    async def prefs(db: AsyncSession, user_id: UUID) -> MediaPreferences | None:
        return None

    async def find(db: AsyncSession, user_id: UUID, ref: WorkRef) -> MediaWatchlistItem | None:
        state.calls.append(("find", user_id, ref))
        return state.saved.get(ref)

    async def keep(db: AsyncSession, user_id: UUID, snapshot: WorkSnapshot) -> MediaWatchlistItem:
        assert snapshot.title == "Source title"
        state.calls.append(("keep", user_id, snapshot.ref))
        if state.full:
            raise WatchlistFull
        value = state.row(snapshot.ref)
        state.saved[snapshot.ref] = value
        return value

    async def drop(db: AsyncSession, user_id: UUID, ref: WorkRef) -> bool:
        state.calls.append(("drop", user_id, ref))
        return state.saved.pop(ref, None) is not None

    async def page(
        db: AsyncSession,
        user_id: UUID,
        *,
        scope: WatchlistScope,
        kind: WorkKind | None,
        offset: int,
        limit: int,
    ) -> tuple[list[MediaWatchlistItem], int]:
        state.scopes.append(scope)
        state.calls.append(("page", user_id, None))
        rows = [r for r in state.saved.values() if kind is None or r.kind == kind]
        return rows[offset : offset + limit], len(rows)

    async def ids(db: AsyncSession, user_id: UUID, *, scope: WatchlistScope) -> list[WorkRef]:
        state.scopes.append(scope)
        state.calls.append(("ids", user_id, None))
        return list(state.saved)

    async def detail(ref: WorkRef, *, country: str, language: str) -> WorkDetail:
        assert state.sessions == 0
        assert not state.provider_down, "A retained record must not depend on TMDB"
        return WorkDetail(work=StreamWork(ref=ref, title="Source title"))

    monkeypatch.setattr(api_access, "get_db_context", session)
    monkeypatch.setattr(api_access, "load_preferences", prefs)
    monkeypatch.setattr(worklist_router, "get_db_context", session)
    monkeypatch.setattr(worklist_router, "find_kept_work", find)
    monkeypatch.setattr(worklist_router, "keep_work", keep)
    monkeypatch.setattr(worklist_router, "drop_work", drop)
    monkeypatch.setattr(worklist_router, "read_work_page", page)
    monkeypatch.setattr(worklist_router, "kept_work_refs", ids)
    monkeypatch.setattr(api_access, "read_work_detail", detail)
    return state


def test_same_number_two_kinds_and_idempotent_drop(door: ListDoor) -> None:
    client = TestClient(app_for(guarded=False))
    for kind in ("movie", "tv"):
        response = client.put(f"/media/watchlist/works/{kind}/42")
        assert response.status_code == 200 and response.json()["ref"] == {
            "kind": kind,
            "tmdb_id": 42,
        }
    ids = client.get("/media/watchlist/works/ids").json()
    assert len(ids["refs"]) == 2 and ids["total"] == 2 and ids["maximum"] == MEDIA_WATCHLIST_MAX
    assert client.delete("/media/watchlist/works/tv/42").status_code == 204
    assert client.delete("/media/watchlist/works/tv/42").status_code == 204
    assert client.get("/media/watchlist/works").json()["items"][0]["ref"]["kind"] == "movie"
    assert all(user_id == USER_ID for _, user_id, _ in door.calls)


def test_already_saved_at_full_or_provider_down_keeps_same_record(door: ListDoor) -> None:
    ref = WorkRef(kind="tv", tmdb_id=42)
    door.saved[ref] = door.row(ref)
    door.full = door.provider_down = True
    client = TestClient(app_for(guarded=False))
    assert client.put("/media/watchlist/works/tv/42").status_code == 200
    assert [action for action, _, _ in door.calls] == ["find"]
    assert client.delete("/media/watchlist/works/tv/42").status_code == 204


def test_quota_conflict_and_no_client_snapshot(door: ListDoor) -> None:
    door.full = True
    client = TestClient(app_for(guarded=False))
    assert client.put("/media/watchlist/works/tv/42").status_code == 409
    assert not door.saved


@pytest.mark.parametrize("scope", ["cinema", "stream"])
def test_record_reads_pass_the_list_and_reject_unknown_scopes(door: ListDoor, scope: str) -> None:
    client = TestClient(app_for(guarded=False))
    assert client.get(f"/media/watchlist/works?scope={scope}").status_code == 200
    assert client.get(f"/media/watchlist/works/ids?scope={scope}").status_code == 200
    assert door.scopes == [scope, scope]
    assert client.get("/media/watchlist/works?scope=television").status_code == 422
    assert client.get("/media/watchlist/works/ids?scope=television").status_code == 422


def test_records_stay_readable_off_with_exact_total_past_last_page(
    door: ListDoor, monkeypatch: pytest.MonkeyPatch
) -> None:
    ref = WorkRef(kind="tv", tmdb_id=42)
    door.saved[ref] = door.row(ref)
    door.provider_down = True

    async def off(capability: object) -> bool:
        return False

    monkeypatch.setattr("src.domains.feature_switches.guard.is_capability_enabled", off)
    client = TestClient(app_for(guarded=True))
    result = client.get("/media/watchlist/works?offset=1").json()
    assert result["items"] == [] and result["total"] == 1
    assert client.get("/media/watchlist/works/ids").status_code == 200
    assert client.get("/media/watchlist/works?user_id=another").status_code == 422
