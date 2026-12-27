"""One reminder per authorization to give again, and one place that repairs it.

A provider revokes an ACCOUNT, not a service: the five Google services of one person fail
together, and one consent brings them all back. Each used to send its own reminder and to
hold its own cooldown: 145 of them in seven days for three accounts, measured in production
on 2026-12-26, each naming a link that repaired one service out of five.

The job runs whole here, over a Redis played by its semantics.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_api_messages import APIMessages
from src.domains.connectors.models import (
    Connector,
    ConnectorStatus,
    ConnectorType,
    get_connector_authorize_path,
    get_connector_display_name,
)
from src.domains.connectors.oauth_bulk import plan_reconnection
from src.infrastructure.scheduler import oauth_health

pytestmark = pytest.mark.unit

_GOOGLE = (
    ConnectorType.GOOGLE_GMAIL,
    ConnectorType.GOOGLE_CALENDAR,
    ConnectorType.GOOGLE_CONTACTS,
    ConnectorType.GOOGLE_DRIVE,
    ConnectorType.GOOGLE_TASKS,
)
_CONNECTORS_SETTINGS = "/dashboard/settings?section=connectors"


class _Redis:
    """The keys the job reads and writes, and the notices it publishes."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.lifetimes: dict[str, int] = {}
        self.published: list[dict[str, Any]] = []

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def exists(self, key: str) -> int:
        return int(key in self.store)

    async def ttl(self, key: str) -> int:
        return self.lifetimes.get(key, -2)

    async def set(self, key: str, value: str, ex: int) -> None:
        self.store[key], self.lifetimes[key] = value, ex

    async def publish(self, _channel: str, payload: str) -> None:
        self.published.append(json.loads(payload))


class _Instance:
    """The job over the connectors a test declares, and what it sent."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.redis = _Redis()
        self.pushes: list[dict[str, Any]] = []
        self._connectors: Sequence[Connector] = ()
        users = MagicMock(get_by_id=AsyncMock(return_value=SimpleNamespace(language="fr")))
        monkeypatch.setattr("src.domains.users.repository.UserRepository", lambda _db: users)
        push = MagicMock(send_to_user=AsyncMock(side_effect=self._push))
        monkeypatch.setattr(
            "src.domains.notifications.service.FCMNotificationService", lambda _db: push
        )
        listed = AsyncMock(side_effect=lambda: list(self._connectors))
        repository = MagicMock(get_oauth_connectors_for_health_check=listed)
        monkeypatch.setattr(oauth_health, "ConnectorRepository", lambda _db: repository)
        monkeypatch.setattr(oauth_health, "get_db_context", self._session)

    @staticmethod
    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncMock]:
        yield AsyncMock()

    async def _push(self, **sent: Any) -> None:
        self.pushes.append(sent)

    async def check(self, *connectors: Connector) -> list[dict[str, Any]]:
        """One run of the job; the notices it published."""
        self._connectors = connectors
        before = len(self.redis.published)
        await oauth_health._execute_oauth_health_check(self.redis)  # type: ignore[arg-type]
        return self.redis.published[before:]


@pytest.fixture
def instance(monkeypatch: pytest.MonkeyPatch) -> _Instance:
    return _Instance(monkeypatch)


def _failed(kind: ConnectorType, owner: UUID, grant: UUID | None = None) -> Connector:
    return Connector(
        id=uuid4(),
        user_id=owner,
        connector_type=kind,
        status=ConnectorStatus.ERROR,
        oauth_grant_id=grant,
    )


def _account(*kinds: ConnectorType) -> list[Connector]:
    """One person's services on one provider account, all in error."""
    owner, grant = uuid4(), uuid4()
    return [_failed(kind, owner, grant) for kind in kinds]


def _names(*kinds: ConnectorType) -> set[str]:
    return {get_connector_display_name(kind) for kind in kinds}


def _named_in(text: str) -> set[str]:
    return {name for name in _names(*ConnectorType.get_oauth_types()) if name in text}


async def test_a_revoked_account_sends_one_reminder_that_names_its_services(
    instance: _Instance,
) -> None:
    notices = await instance.check(*_account(*_GOOGLE))

    assert len(notices) == len(instance.pushes) == 1
    assert _named_in(notices[0]["content"]) == _names(*_GOOGLE)
    assert _named_in(instance.pushes[0]["body"]) == _names(*_GOOGLE)


async def test_the_push_of_several_services_opens_the_place_that_reconnects_them_all(
    instance: _Instance,
) -> None:
    """No single authorization address repairs them: offering one would repair one of five."""
    [notice] = await instance.check(*_account(*_GOOGLE))

    data = instance.pushes[0]["data"]
    assert data["url"] == f"{settings.frontend_url}{_CONNECTORS_SETTINGS}"
    assert data["authorize_url"] == notice["authorize_url"] == ""


async def test_a_service_alone_keeps_its_own_words_and_its_own_authorization(
    instance: _Instance,
) -> None:
    [calendar] = _account(ConnectorType.GOOGLE_CALENDAR)

    [notice] = await instance.check(calendar)

    kind = calendar.connector_type
    assert notice == {
        "type": "oauth_health_critical",
        "title": APIMessages.oauth_health_critical_title("fr"),
        "content": "Google Calendar nécessite une reconnexion manuelle.",
        "connector_id": str(calendar.id),
        "connector_type": kind.value,
        "display_name": get_connector_display_name(kind),
        "authorize_url": f"/connectors{get_connector_authorize_path(kind)}",
    }
    assert instance.pushes[0]["data"]["url"].endswith(_CONNECTORS_SETTINGS)


async def test_every_field_the_page_reads_is_text(instance: _Instance) -> None:
    """The page refuses whole a notice with a field it cannot read; a push carries text alone."""
    [notice] = await instance.check(*_account(*_GOOGLE))

    assert {"type", "content", "connector_id", "connector_type", "display_name"} <= set(notice)
    assert all(isinstance(value, str) for value in notice.values())
    assert all(isinstance(value, str) for value in instance.pushes[0]["data"].values())


async def test_one_cooldown_holds_the_whole_account(instance: _Instance) -> None:
    account = _account(*_GOOGLE)

    first, second = await instance.check(*account), await instance.check(*account)

    assert (len(first), len(second)) == (1, 0)
    [lifetime] = instance.redis.lifetimes.values()
    assert lifetime == settings.oauth_health_critical_cooldown_hours * 3600


async def test_a_service_that_fails_during_the_cooldown_is_told_with_its_account(
    instance: _Instance,
) -> None:
    """The last reminder did not name it: waiting out the cooldown would hide it."""
    mail, calendar = _account(ConnectorType.GOOGLE_GMAIL, ConnectorType.GOOGLE_CALENDAR)
    await instance.check(mail)

    [notice] = await instance.check(mail, calendar)

    assert _named_in(notice["content"]) == {"Gmail", "Google Calendar"}
    assert await instance.check(mail, calendar) == []


async def test_a_service_repaired_during_the_cooldown_reminds_of_nothing(
    instance: _Instance,
) -> None:
    mail, calendar = _account(ConnectorType.GOOGLE_GMAIL, ConnectorType.GOOGLE_CALENDAR)
    await instance.check(mail, calendar)

    assert await instance.check(calendar) == []


async def test_two_accounts_of_one_provider_are_two_reconnections(instance: _Instance) -> None:
    owner = uuid4()
    work = _failed(ConnectorType.GOOGLE_GMAIL, owner, uuid4())
    home = _failed(ConnectorType.GOOGLE_CALENDAR, owner, uuid4())

    assert len(await instance.check(work, home)) == 2


async def test_services_authorized_one_by_one_meet_by_provider_and_by_person(
    instance: _Instance,
) -> None:
    """Connected before the shared grants, they hold none: one consent still repairs them."""
    owner, someone = uuid4(), uuid4()
    failed = [
        _failed(ConnectorType.GOOGLE_GMAIL, owner),
        _failed(ConnectorType.GOOGLE_CALENDAR, owner),
        _failed(ConnectorType.MICROSOFT_CONTACTS, owner),
        _failed(ConnectorType.MICROSOFT_TASKS, owner),
        _failed(ConnectorType.GOOGLE_GMAIL, someone),
    ]

    told = [_named_in(notice["content"]) for notice in await instance.check(*failed)]

    assert told == [
        _names(ConnectorType.GOOGLE_GMAIL, ConnectorType.GOOGLE_CALENDAR),
        _names(ConnectorType.MICROSOFT_CONTACTS, ConnectorType.MICROSOFT_TASKS),
        _names(ConnectorType.GOOGLE_GMAIL),
    ]


async def test_services_told_together_are_services_one_consent_accepts(
    instance: _Instance,
) -> None:
    """The reminder promises one reconnection: the grouped consent must agree, for every type."""
    owner = uuid4()
    failed = {kind: _failed(kind, owner) for kind in ConnectorType.get_oauth_types()}

    groups = oauth_health._reconnections(list(failed.values()))

    together = [group.connectors for group in groups if len(group.connectors) > 1]
    assert len(together) == 2
    for connectors in together:
        kinds = [connector.connector_type for connector in connectors]
        provider = "google" if kinds[0].is_google else "microsoft"
        assert plan_reconnection(provider, list(connectors), kinds).connector_types == tuple(kinds)
    alone = {group.connectors[0].connector_type for group in groups if len(group.connectors) == 1}
    # LIA's own mailbox is another account; the legacy type has its own journey.
    assert alone == {ConnectorType.GOOGLE_LIA_MAILBOX, ConnectorType.GMAIL}


async def test_a_cooldown_of_the_former_keys_holds_nothing_back(instance: _Instance) -> None:
    """A deployment sends at most one reminder more per account; the former keys then expire."""
    [mail] = _account(ConnectorType.GOOGLE_GMAIL)
    instance.redis.store[f"oauth:health:notified:{mail.user_id}:{mail.id}"] = "1"

    assert len(await instance.check(mail)) == 1


async def test_a_person_the_page_reaches_receives_no_push(instance: _Instance) -> None:
    [mail] = _account(ConnectorType.GOOGLE_GMAIL)
    instance.redis.store[f"sse:connection:{mail.user_id}"] = "1"

    assert len(await instance.check(mail)) == 1
    assert instance.pushes == []


def test_several_services_are_named_in_the_six_languages() -> None:
    names = ["Gmail", "Google Calendar", "Google Drive"]

    bodies = {
        language: APIMessages.oauth_health_critical_body(names, language)
        for language in SUPPORTED_LANGUAGES
    }

    assert len(set(bodies.values())) == len(SUPPORTED_LANGUAGES)
    for body in bodies.values():
        assert all(name in body for name in names)
        assert "[" not in body
