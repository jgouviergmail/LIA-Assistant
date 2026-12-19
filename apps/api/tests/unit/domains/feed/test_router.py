"""The feed's routes: the authenticated account, the capability read at call time, strict bodies."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches import guard
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.feed import router as router_module
from src.domains.feed.constants import FeedKind
from src.domains.feed.preferences import FeedPreferences, FeedPreferencesUpdate
from src.domains.feed.schemas import FeedDismissedResponse, FeedEntryRef, FeedResponse

pytestmark = pytest.mark.unit

USER_ID = uuid.uuid4()


@asynccontextmanager
async def _a_session() -> AsyncIterator[object]:
    yield object()


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    seen: list[tuple[str, Any]] = []

    async def load(_db: object, user_id: uuid.UUID) -> FeedPreferences:
        seen.append(("load", user_id))
        return FeedPreferences()

    async def save(
        _db: object, user_id: uuid.UUID, update: FeedPreferencesUpdate
    ) -> FeedPreferences:
        seen.append(("save", (user_id, update)))
        return FeedPreferences(refresh_minutes=update.refresh_minutes or 60)

    monkeypatch.setattr(router_module, "get_db_context", _a_session)
    monkeypatch.setattr(router_module, "load_feed_preferences", load)
    monkeypatch.setattr(router_module, "save_feed_preferences", save)
    return seen


@pytest.fixture
def switches(monkeypatch: pytest.MonkeyPatch) -> set[PlatformCapability]:
    off: set[PlatformCapability] = set()

    async def enabled(capability: PlatformCapability) -> bool:
        return capability not in off

    monkeypatch.setattr(guard, "is_capability_enabled", enabled)
    return off


@pytest.fixture
def client(calls: list[tuple[str, Any]], switches: set[PlatformCapability]) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(router_module.router)
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: SimpleNamespace(
        id=USER_ID, language="fr", timezone="Europe/Paris"
    )
    app.dependency_overrides[router_module.feed_read_rate] = lambda: None
    app.dependency_overrides[router_module.feed_write_rate] = lambda: None
    with TestClient(app) as test_client:
        yield test_client


def test_the_preferences_are_the_authenticated_account_s(
    client: TestClient, calls: list[tuple[str, Any]]
) -> None:
    response = client.get("/feed/preferences")
    assert response.status_code == 200
    assert response.json()["refresh_minutes"] == 60
    assert calls == [("load", USER_ID)]


def test_a_change_is_validated_then_applied_for_the_account(
    client: TestClient, calls: list[tuple[str, Any]]
) -> None:
    response = client.put(
        "/feed/preferences", json={"refresh_minutes": 15, "hidden_kinds": [FeedKind.NEWS.value]}
    )
    assert response.status_code == 200
    assert response.json()["refresh_minutes"] == 15
    user_id, update = calls[0][1]
    assert user_id == USER_ID
    assert update.hidden_kinds == [FeedKind.NEWS]


@pytest.mark.parametrize(
    "body", [{"refresh_minutes": 45}, {"depth_days": 3}, {"hidden_kinds": ["gone"]}, {"x": 1}]
)
def test_a_change_outside_the_choices_is_refused_before_any_write(
    client: TestClient, calls: list[tuple[str, Any]], body: dict[str, object]
) -> None:
    assert client.put("/feed/preferences", json=body).status_code == 422
    assert calls == []


def test_the_operator_s_switch_closes_every_route(
    client: TestClient, switches: set[PlatformCapability], calls: list[tuple[str, Any]]
) -> None:
    switches.add(PlatformCapability.FEED)
    assert client.get("/feed/preferences").status_code == 403
    assert client.put("/feed/preferences", json={"depth_days": 7}).status_code == 403
    assert calls == []


class _FakeFeed:
    """The service as the routes see it: what each route asked, for which account."""

    asked: list[tuple[str, object]] = []

    def __init__(self, user: SimpleNamespace) -> None:
        self.user_id = user.id

    async def read(self) -> FeedResponse:
        self.asked.append(("read", self.user_id))
        return _EMPTY

    async def refresh(self) -> FeedResponse:
        self.asked.append(("refresh", self.user_id))
        return _EMPTY

    async def dismissed(self) -> FeedDismissedResponse:
        self.asked.append(("dismissed", self.user_id))
        return FeedDismissedResponse(cards=[])

    async def dismiss(self, ref: FeedEntryRef) -> None:
        self.asked.append(("dismiss", ref))

    async def restore(self, ref: FeedEntryRef) -> None:
        self.asked.append(("restore", ref))

    async def mark_seen(self, up_to: datetime) -> None:
        self.asked.append(("seen", up_to))


_EMPTY = FeedResponse(
    cards=[],
    totals=[],
    built_at=None,
    next_refresh_at=None,
    seen_at=None,
    refresh_minutes=60,
    depth_days=14,
    cut=False,
    grounds=FeedPreferences().grounds,
)


@pytest.fixture
def feed(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, object]]:
    _FakeFeed.asked = []
    monkeypatch.setattr(router_module, "FeedService", _FakeFeed)
    return _FakeFeed.asked


def test_the_feed_and_its_refresh_are_the_authenticated_account_s(
    client: TestClient, feed: list[tuple[str, object]]
) -> None:
    assert client.get("/feed").status_code == 200
    assert client.post("/feed/refresh").status_code == 200
    assert client.get("/feed/dismissed").status_code == 200
    assert feed == [("read", USER_ID), ("refresh", USER_ID), ("dismissed", USER_ID)]


def test_a_removal_and_a_restore_name_one_card_and_answer_nothing(
    client: TestClient, feed: list[tuple[str, object]]
) -> None:
    body = {"kind": "news", "item_key": "a1"}
    assert client.post("/feed/entries/dismiss", json=body).status_code == 204
    assert client.post("/feed/entries/restore", json=body).status_code == 204
    assert feed == [
        ("dismiss", FeedEntryRef(kind=FeedKind.NEWS, item_key="a1")),
        ("restore", FeedEntryRef(kind=FeedKind.NEWS, item_key="a1")),
    ]


@pytest.mark.parametrize(
    "body",
    [{"kind": "gone", "item_key": "a1"}, {"kind": "news", "item_key": ""}, {"kind": "news"}],
)
def test_a_malformed_card_reference_is_refused(
    client: TestClient, feed: list[tuple[str, object]], body: dict[str, object]
) -> None:
    assert client.post("/feed/entries/dismiss", json=body).status_code == 422
    assert feed == []


def test_the_seen_mark_needs_an_instant_that_says_its_zone(
    client: TestClient, feed: list[tuple[str, object]]
) -> None:
    assert client.post("/feed/seen", json={"up_to": "2026-12-14T09:30:00"}).status_code == 422
    assert client.post("/feed/seen", json={"up_to": "2026-12-14T09:30:00+00:00"}).status_code == 204
    assert feed == [("seen", datetime(2026, 12, 14, 9, 30, tzinfo=UTC))]
