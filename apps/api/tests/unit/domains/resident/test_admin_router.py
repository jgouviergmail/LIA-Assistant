"""The administration's routes of the lived-in accounts over HTTP.

Who may call them (an administrator, on every route the router serves), what the
operator's switch closes (the one act that starts a session, never a record nor an act
that narrows), what a request may carry, and what a cache may keep (nothing).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.constants import RESIDENT_PAUSE_NOTE_MAX_CHARS
from src.core.dependencies import get_db
from src.core.pagination_helpers import MAX_PAGE_SIZE
from src.core.session_dependencies import get_current_active_session
from src.domains.resident import admin_router
from src.domains.resident.admin_service import Actor, ResidentAdminService
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.schemas import ResidentAdminRow
from src.domains.resident.vocabulary import ResidentState, SessionEnd, WakeTrigger
from tests._routes import capabilities_closing, served_routes

pytestmark = pytest.mark.unit

ADMIN = SimpleNamespace(id=uuid.uuid4(), is_superuser=True)
PERSON = SimpleNamespace(id=uuid.uuid4(), is_superuser=False)
ACCOUNT = uuid.uuid4()
DB = object()
ROW = ResidentAdminRow(
    user_id=ACCOUNT,
    email="resident@example.org",
    full_name="A lived-in account",
    enabled=True,
    state=ResidentState.ASLEEP,
    paused_at=None,
    pause_note=None,
    next_wake_at=datetime(2027, 3, 28, 12, 0, tzinfo=UTC),
    wake_trigger=None,
    sessions_today=3,
    last_ending=SessionEnd.RESTED,
    last_ended_at=datetime(2027, 3, 28, 9, 0, tzinfo=UTC),
    cycle_cost_eur=Decimal("0.07"),
    own_model_cost_eur=Decimal("0.05"),
)


def _client(caller: SimpleNamespace) -> TestClient:
    app = FastAPI()
    app.include_router(admin_router.router)
    app.dependency_overrides[get_current_active_session] = lambda: caller
    app.dependency_overrides[get_db] = lambda: DB
    app.dependency_overrides[admin_router.rate_limit_writes] = lambda: None
    return TestClient(app)


@pytest.fixture
def admin() -> TestClient:
    return _client(ADMIN)


@pytest.fixture
def service() -> Iterator[SimpleNamespace]:
    """The four acts and the two readings, each answering without a database."""
    resident = SimpleNamespace(user_id=ACCOUNT)
    with (
        patch.object(ResidentAdminService, "set_enabled", AsyncMock(return_value=resident)) as on,
        patch.object(ResidentAdminService, "pause", AsyncMock(return_value=resident)) as pause,
        patch.object(ResidentAdminService, "resume", AsyncMock(return_value=resident)) as resume,
        patch.object(ResidentAdminService, "wake_now", AsyncMock(return_value=resident)) as wake,
        patch.object(admin_router, "resident_admin_rows", AsyncMock(return_value=[ROW])) as rows,
        patch.object(admin_router, "resident_admin_row", AsyncMock(return_value=ROW)) as row,
        patch.object(
            ResidentRepository, "sessions_page", AsyncMock(return_value=([], 0))
        ) as sessions,
    ):
        yield SimpleNamespace(
            set_enabled=on,
            pause=pause,
            resume=resume,
            wake_now=wake,
            rows=rows,
            row=row,
            sessions=sessions,
        )


def _door(open_: bool) -> AbstractContextManager[AsyncMock]:
    """The operator's switch, as the route guard reads it."""
    return patch(
        "src.domains.feature_switches.guard.is_capability_enabled",
        AsyncMock(return_value=open_),
    )


def _calls() -> list[tuple[str, str]]:
    """Every operation the router serves, with a path a request can name."""
    return [
        (method, (route.path or "").replace("{user_id}", str(ACCOUNT)))
        for route in served_routes(admin_router.router)
        for method in sorted(route.methods or ())
    ]


class TestWhoMayCall:
    def test_the_router_serves_the_six_operations(self) -> None:
        assert sorted(_calls()) == sorted(
            [
                ("GET", "/residents/admin"),
                ("PUT", f"/residents/admin/{ACCOUNT}"),
                ("POST", f"/residents/admin/{ACCOUNT}/pause"),
                ("POST", f"/residents/admin/{ACCOUNT}/resume"),
                ("POST", f"/residents/admin/{ACCOUNT}/wake"),
                ("GET", f"/residents/admin/{ACCOUNT}/sessions"),
            ]
        )

    def test_an_ordinary_account_is_refused_on_every_route(self, service: SimpleNamespace) -> None:
        client = _client(PERSON)

        with _door(True):
            answers = {
                (method, path): client.request(method, path, json={"enabled": True})
                for method, path in _calls()
            }

        assert {key: answer.status_code for key, answer in answers.items()} == dict.fromkeys(
            answers, 403
        )
        for act in (service.set_enabled, service.pause, service.resume, service.wake_now):
            act.assert_not_awaited()
        service.rows.assert_not_awaited()


class TestWhatAnAdministratorReads:
    def test_the_list_carries_every_row_and_its_exact_total(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        answer = admin.get("/residents/admin")

        assert answer.status_code == 200
        body = answer.json()
        assert body["total"] == 1
        (row,) = body["items"]
        assert (row["sessions_today"], row["state"], row["last_ending"]) == (3, "asleep", "rested")
        assert (row["cycle_cost_eur"], row["own_model_cost_eur"]) == ("0.07", "0.05")
        assert answer.headers["cache-control"] == "no-store"

    def test_nothing_of_the_notebook_nor_of_what_was_said_is_in_a_row(self) -> None:
        assert not {"notes", "notebook", "rest_line", "messages"} & set(
            ResidentAdminRow.model_fields
        )

    def test_the_journal_is_paged_within_bounds(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        answer = admin.get(f"/residents/admin/{ACCOUNT}/sessions?page=2&page_size=10")

        assert answer.status_code == 200
        assert answer.json() == {"items": [], "total": 0, "page": 2, "page_size": 10}
        service.sessions.assert_awaited_once_with(ACCOUNT, page=2, page_size=10)

    @pytest.mark.parametrize("query", ["page=0", f"page_size={MAX_PAGE_SIZE + 1}", "page_size=0"])
    def test_a_page_out_of_bounds_is_refused(
        self, admin: TestClient, service: SimpleNamespace, query: str
    ) -> None:
        answer = admin.get(f"/residents/admin/{ACCOUNT}/sessions?{query}")

        assert answer.status_code == 422
        service.sessions.assert_not_awaited()


class TestTheActs:
    def test_the_switch_names_the_administrator_and_answers_the_row(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        answer = admin.put(
            f"/residents/admin/{ACCOUNT}", json={"enabled": True}, headers={"user-agent": "probe"}
        )

        assert answer.status_code == 200 and answer.json()["user_id"] == str(ACCOUNT)
        (actor, account, enabled), _ = service.set_enabled.await_args
        assert isinstance(actor, Actor)
        assert (actor.user_id, actor.user_agent) == (ADMIN.id, "probe")
        assert (account, enabled) == (ACCOUNT, True)
        service.row.assert_awaited_once()

    def test_a_pause_carries_its_reason(self, admin: TestClient, service: SimpleNamespace) -> None:
        answer = admin.post(f"/residents/admin/{ACCOUNT}/pause", json={"note": "a reason"})

        assert answer.status_code == 200
        assert service.pause.await_args.args[1:] == (ACCOUNT, "a reason")

    def test_a_pause_needs_no_reason(self, admin: TestClient, service: SimpleNamespace) -> None:
        answer = admin.post(f"/residents/admin/{ACCOUNT}/pause", json={})

        assert answer.status_code == 200
        assert service.pause.await_args.args[1:] == (ACCOUNT, None)

    def test_a_reason_longer_than_its_bound_is_refused(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        answer = admin.post(
            f"/residents/admin/{ACCOUNT}/pause",
            json={"note": "x" * (RESIDENT_PAUSE_NOTE_MAX_CHARS + 1)},
        )

        assert answer.status_code == 422
        service.pause.assert_not_awaited()

    def test_resuming_and_waking_answer_the_row(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        with _door(True):
            resumed = admin.post(f"/residents/admin/{ACCOUNT}/resume")
            woken = admin.post(f"/residents/admin/{ACCOUNT}/wake")

        assert (resumed.status_code, woken.status_code) == (200, 200)
        assert woken.json()["wake_trigger"] == ROW.wake_trigger
        service.resume.assert_awaited_once()
        service.wake_now.assert_awaited_once()


class TestWhatTheOperatorsSwitchCloses:
    def test_a_closed_capability_refuses_the_wake_and_starts_nothing(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        with _door(False):
            answer = admin.post(f"/residents/admin/{ACCOUNT}/wake")

        assert answer.status_code == 403
        assert answer.json()["detail"]["capability"] == "resident"
        service.wake_now.assert_not_awaited()

    def test_the_records_and_the_acts_that_narrow_stay_open(
        self, admin: TestClient, service: SimpleNamespace
    ) -> None:
        with _door(False):
            statuses = [
                admin.get("/residents/admin").status_code,
                admin.get(f"/residents/admin/{ACCOUNT}/sessions").status_code,
                admin.put(f"/residents/admin/{ACCOUNT}", json={"enabled": False}).status_code,
                admin.post(f"/residents/admin/{ACCOUNT}/pause", json={}).status_code,
            ]

        assert statuses == [200, 200, 200, 200]
        # The switch asked for « off », and that is what was passed on.
        assert service.set_enabled.await_args.args[1:] == (ACCOUNT, False)

    def test_only_the_wake_carries_the_guard(self) -> None:
        guarded = {
            route.path
            for route in served_routes(admin_router.router)
            if "resident" in capabilities_closing(route)
        }
        assert guarded == {"/residents/admin/{user_id}/wake"}


def test_the_wake_trigger_of_a_row_speaks_the_vocabulary() -> None:
    row = ROW.model_copy(update={"wake_trigger": WakeTrigger.MANUAL})
    assert row.model_dump(mode="json")["wake_trigger"] == "manual"
