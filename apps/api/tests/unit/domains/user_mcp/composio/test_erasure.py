"""An erased account takes with it what LIA created at Composio in the person's name.

Best effort, like every external step of an erasure: each connected account of LIA's
user for the person, and each session LIA created, is deleted on every distinct key the
person stored; one failure never stops the rest, and nothing ever fails the erasure.
"""

from __future__ import annotations

from uuid import UUID

import pytest

from src.domains.connectors.clients.composio_models import (
    ComposioConnectedAccount,
    ComposioError,
    ComposioErrorCode,
)
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.user_mcp import platform_erasure
from src.domains.user_mcp.composio import erasure
from src.domains.user_mcp.composio.erasure import Erasable
from src.domains.user_mcp.composio.identity import composio_user_id
from src.domains.user_mcp.platforms import ManagedPlatform

pytestmark = pytest.mark.unit

OWNER = UUID(int=21)


class _Vendor:
    """One Composio project, as the erasure asks it."""

    def __init__(self, key: str, accounts: list[str], failing: set[str] | None = None) -> None:
        self.key = key
        self.accounts = accounts
        self.failing = failing or set()
        self.deleted: list[str] = []
        self.listed_for: list[str] = []
        self.closed = False

    async def list_connected_accounts(self, user_id: str) -> tuple[ComposioConnectedAccount, ...]:
        self.listed_for.append(user_id)
        return tuple(
            ComposioConnectedAccount(id=a, toolkit="gmail", status="ACTIVE", user_id=user_id)
            for a in self.accounts
        )

    async def delete_connected_account(self, account_id: str) -> None:
        self._delete(account_id)

    async def delete_session(self, session_id: str) -> None:
        self._delete(session_id)

    def _delete(self, item: str) -> None:
        if item in self.failing:
            raise ComposioError(ComposioErrorCode.UNAVAILABLE)
        self.deleted.append(item)

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def vendors(monkeypatch: pytest.MonkeyPatch) -> dict[str, _Vendor]:
    projects: dict[str, _Vendor] = {}

    def client(user_id: UUID | None, credentials: APIKeyCredentials) -> _Vendor:
        assert user_id == OWNER
        return projects[credentials.api_key]

    monkeypatch.setattr(erasure, "ComposioClient", client)
    return projects


def _stored(monkeypatch: pytest.MonkeyPatch, keys: list[str], sessions: list[str]) -> None:
    async def erasable(owner: UUID) -> Erasable:
        assert owner == OWNER
        return Erasable(keys=tuple(keys), sessions=tuple(sessions))

    monkeypatch.setattr(erasure, "_erasable", erasable)


async def test_lia_s_accounts_and_sessions_are_deleted(
    monkeypatch: pytest.MonkeyPatch, vendors: dict[str, _Vendor]
) -> None:
    vendors["k1"] = _Vendor("k1", ["ca_1", "ca_2"])
    _stored(monkeypatch, ["k1"], ["trs_1"])

    removed = await erasure.erase_composio_account(OWNER)

    assert removed == 3
    assert vendors["k1"].deleted == ["ca_1", "ca_2", "trs_1"]
    assert vendors["k1"].listed_for == [composio_user_id(OWNER)]
    assert vendors["k1"].closed


async def test_no_stored_key_asks_nothing(
    monkeypatch: pytest.MonkeyPatch, vendors: dict[str, _Vendor]
) -> None:
    _stored(monkeypatch, [], ["trs_1"])

    assert await erasure.erase_composio_account(OWNER) == 0


async def test_one_failure_never_stops_the_rest(
    monkeypatch: pytest.MonkeyPatch, vendors: dict[str, _Vendor]
) -> None:
    vendors["k1"] = _Vendor("k1", ["ca_1", "ca_2"], failing={"ca_1"})
    _stored(monkeypatch, ["k1"], ["trs_1"])

    removed = await erasure.erase_composio_account(OWNER)

    assert removed == 2
    assert vendors["k1"].deleted == ["ca_2", "trs_1"]


async def test_every_distinct_key_is_asked_once(
    monkeypatch: pytest.MonkeyPatch, vendors: dict[str, _Vendor]
) -> None:
    vendors["k1"] = _Vendor("k1", ["ca_1"])
    vendors["k2"] = _Vendor("k2", ["ca_9"])
    _stored(monkeypatch, ["k1", "k2", "k1"], [])

    removed = await erasure.erase_composio_account(OWNER)

    assert removed == 2
    assert (vendors["k1"].listed_for, vendors["k2"].listed_for) == (
        [composio_user_id(OWNER)],
        [composio_user_id(OWNER)],
    )


async def test_a_project_that_cannot_be_listed_still_has_its_sessions_tried(
    monkeypatch: pytest.MonkeyPatch, vendors: dict[str, _Vendor]
) -> None:
    class _Unlistable(_Vendor):
        async def list_connected_accounts(
            self, user_id: str
        ) -> tuple[ComposioConnectedAccount, ...]:
            raise ComposioError(ComposioErrorCode.UNAVAILABLE)

    project = _Unlistable("k1", [])
    vendors["k1"] = project
    _stored(monkeypatch, ["k1"], ["trs_1"])

    assert await erasure.erase_composio_account(OWNER) == 1
    assert project.deleted == ["trs_1"] and project.closed


class TestEveryPlatform:
    def test_every_managed_platform_declares_its_erasure(self) -> None:
        assert set(platform_erasure.ERASERS) == set(ManagedPlatform)

    async def test_a_failing_platform_never_fails_the_erasure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[UUID] = []

        async def broken(owner: UUID) -> int:
            asked.append(owner)
            raise RuntimeError("vendor down")

        monkeypatch.setattr(platform_erasure, "ERASERS", dict.fromkeys(ManagedPlatform, broken))

        await platform_erasure.erase_platform_accounts(OWNER)

        assert asked == [OWNER] * len(ManagedPlatform)
