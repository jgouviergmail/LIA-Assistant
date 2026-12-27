"""A mail wakes a lived-in account sooner than it asked (spec 2026-12-22, « The wake »).

A push says that a mailbox changed, never that a mail arrived: the account's own sending, a
label, an archiving push too. So the wake sweep asks the mailbox ONE thing — the id of a
mail that reached the inbox since the account last woke, its own mail and LIA's left out —,
only for a lived-in account that rests, and before every gate of the heartbeat, which decides
something else. What moves the wake, and how far, is proven on a server
(``test_claims_pg.py``).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.domains.connectors.active_client import ClientUnavailable
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.push_channels.wake import WakePayload
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import WakeTrigger
from src.infrastructure.scheduler import heartbeat_wake_sweep as sweep

pytestmark = pytest.mark.unit

_WOKE = datetime(2026, 12, 24, 20, 0, tzinfo=UTC)


class _Mailbox:
    """A Gmail client that lists what it is told, and keeps what it was asked."""

    def __init__(self, *ids: str) -> None:
        self.ids = ids
        self.asked: list[tuple[str, int]] = []

    async def list_message_refs(
        self, query: str, max_results: int, page_token: str | None = None
    ) -> Any:
        self.asked.append((query, max_results))
        return SimpleNamespace(ids=self.ids, next_page_token=None)


class _Stage:
    def __init__(self) -> None:
        self.mailbox: _Mailbox | ClientUnavailable = _Mailbox("m-1")
        self.since: datetime | None = _WOKE
        self.brought: list[tuple[uuid.UUID, WakeTrigger]] = []
        self.opened = 0
        self.open = True
        self.recorded: list[dict[str, Any]] = []


@pytest.fixture
def stage(monkeypatch: pytest.MonkeyPatch) -> _Stage:
    around = _Stage()

    @asynccontextmanager
    async def database() -> AsyncIterator[object]:
        yield object()

    @asynccontextmanager
    async def opened(*_: Any) -> AsyncIterator[Any]:
        around.opened += 1
        found = around.mailbox
        yield found if isinstance(found, ClientUnavailable) else SimpleNamespace(client=found)

    async def rests_since(_: Any, user_id: uuid.UUID, now: datetime) -> datetime | None:
        return around.since

    async def bring(_: Any, user_id: uuid.UUID, now: datetime, trigger: WakeTrigger) -> bool:
        around.brought.append((user_id, trigger))
        return True

    async def lia(_: uuid.UUID) -> frozenset[str]:
        return frozenset({"lia@example.com"})

    async def switch(capability: PlatformCapability) -> bool:
        assert capability is PlatformCapability.RESIDENT
        return around.open

    monkeypatch.setattr(ResidentRepository, "rests_since", rests_since)
    monkeypatch.setattr(ResidentRepository, "bring_wake_forward", bring)
    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", database)
    monkeypatch.setattr("src.domains.connectors.active_client.open_client_by_type", opened)
    monkeypatch.setattr(sweep, "lia_addresses_of", lia)
    monkeypatch.setattr(sweep, "is_capability_enabled", switch)
    monkeypatch.setattr(
        sweep, "record_surface_consultations", lambda **row: around.recorded.append(row)
    )
    monkeypatch.setattr(
        sweep,
        "settings",
        SimpleNamespace(
            resident_enabled=True,
            push_wake_payload_ttl_seconds=3600,
            push_wake_cooldown_minutes=20,
        ),
    )
    return around


def _payload(provider: str = "google_gmail") -> WakePayload:
    return WakePayload(
        user_id=uuid.uuid4(),
        provider=provider,
        enqueued_at=datetime.now(UTC) - timedelta(seconds=30),
    )


async def test_a_mail_in_the_inbox_since_it_woke_brings_its_wake_forward(stage: _Stage) -> None:
    payload = _payload()

    await sweep._serve_lived_in_account(payload)

    assert stage.brought == [(payload.user_id, WakeTrigger.MAIL)]
    # One listing, one id: that something arrived is all its holder is told.
    assert isinstance(stage.mailbox, _Mailbox)
    ((query, asked_for),) = stage.mailbox.asked
    assert asked_for == 1
    assert query == f"in:inbox after:{int(_WOKE.timestamp())} -from:me -from:lia@example.com"
    # The register says the mailbox was opened, never what it holds.
    (row,) = stage.recorded
    assert (row["surface"], row["opened"], list(row["failed"])) == ("wake", ["emails"], [])


async def test_a_push_with_no_new_mail_wakes_nobody(stage: _Stage) -> None:
    """Its own sending, a label, an archiving: the mailbox changed, nothing arrived."""
    stage.mailbox = _Mailbox()

    await sweep._serve_lived_in_account(_payload())

    assert stage.brought == []


async def test_an_account_nothing_may_wake_costs_its_mailbox_no_read(stage: _Stage) -> None:
    """Not lived in, paused, in session, or as soon as it may be already."""
    stage.since = None

    await sweep._serve_lived_in_account(_payload())

    assert (stage.opened, stage.brought, stage.recorded) == (0, [], [])


async def test_a_deployment_without_lived_in_accounts_reads_nothing(
    stage: _Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sweep, "settings", SimpleNamespace(resident_enabled=False))

    await sweep._serve_lived_in_account(_payload())

    assert (stage.opened, stage.brought) == (0, [])


async def test_a_closed_capability_opens_no_mailbox(stage: _Stage) -> None:
    """The operator closed it: no session would start, so nothing is read for one."""
    stage.open = False

    await sweep._serve_lived_in_account(_payload())

    assert (stage.opened, stage.brought) == (0, [])


async def test_a_mailbox_that_cannot_be_opened_wakes_nobody(stage: _Stage) -> None:
    stage.mailbox = ClientUnavailable.NO_CONNECTOR

    await sweep._serve_lived_in_account(_payload())

    # Nor does the register say that it was read, and failed.
    assert (stage.brought, stage.recorded) == ([], [])


async def test_a_failure_here_never_costs_the_push_its_own_wake(
    stage: _Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: Any) -> datetime | None:
        raise RuntimeError("the database is gone")

    monkeypatch.setattr(ResidentRepository, "rests_since", broken)

    await sweep._serve_lived_in_account(_payload())

    assert stage.brought == []


async def test_it_is_served_before_the_heartbeats_gates_and_for_a_mailbox_only(
    stage: _Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cooldown, the switch and the refused source are the heartbeat's, not its holder's."""
    monkeypatch.setattr(sweep, "_serve_mail_sources", AsyncMock())
    monkeypatch.setattr(sweep, "_serve_mail_watches", AsyncMock(return_value=None))
    monkeypatch.setattr(sweep, "try_acquire_wake_cooldown", AsyncMock(return_value=False))
    mail = _payload()

    assert await sweep._serve_one(object(), mail) == "cooldown"
    assert await sweep._serve_one(object(), _payload("google_calendar")) == "cooldown"

    assert stage.brought == [(mail.user_id, WakeTrigger.MAIL)]
