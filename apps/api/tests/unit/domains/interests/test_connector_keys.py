"""Reading a person's connector key: no key, a revoked one and a failed read told apart (ADR-407).

A search of the person's own sources decides from these reads which services serve
them. Read as « no key », a failure would send the search elsewhere in silence — to
the instance's search, or to a note written without any article (ADR-303).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.domains.connectors.errors import ConnectorRevokedError
from src.domains.connectors.models import ConnectorType
from src.domains.interests import helpers
from src.domains.interests.helpers import (
    ConnectorKeyUnreadable,
    get_connector_api_key,
    read_connector_api_key,
)

pytestmark = pytest.mark.unit

USER = str(uuid4())


class FakeConnectors:
    """The connector service at its seam: what a credentials read answers or raises."""

    answer: Any = None

    def __init__(self, db: object) -> None:
        self.db = db

    async def get_api_key_credentials(self, *, user_id: Any, connector_type: Any) -> Any:
        if isinstance(FakeConnectors.answer, Exception):
            raise FakeConnectors.answer
        return FakeConnectors.answer


@pytest.fixture(autouse=True)
def store(monkeypatch: pytest.MonkeyPatch) -> None:
    @asynccontextmanager
    async def session() -> AsyncIterator[object]:
        yield object()

    FakeConnectors.answer = None
    monkeypatch.setattr("src.infrastructure.database.get_db_context", session)
    monkeypatch.setattr("src.domains.connectors.service.ConnectorService", FakeConnectors)


async def test_an_active_key_is_read() -> None:
    FakeConnectors.answer = SimpleNamespace(api_key="key")
    assert await read_connector_api_key(USER, ConnectorType.BRAVE_SEARCH) == "key"


@pytest.mark.parametrize(
    "answer",
    [None, SimpleNamespace(api_key=""), SimpleNamespace(api_key=None)],
    ids=["no_connector_or_inactive", "empty_key", "no_key"],
)
async def test_no_usable_key_is_none(answer: Any) -> None:
    FakeConnectors.answer = answer
    assert await read_connector_api_key(USER, ConnectorType.PERPLEXITY) is None


async def test_a_revoked_connector_is_no_key_not_a_failure() -> None:
    """Revoked by the person or an administrator: they have no key to use."""
    FakeConnectors.answer = ConnectorRevokedError(ConnectorType.BRAVE_SEARCH, uuid4())
    assert await read_connector_api_key(USER, ConnectorType.BRAVE_SEARCH) is None


async def test_a_failed_read_is_said_never_read_as_no_key() -> None:
    FakeConnectors.answer = RuntimeError("store down")

    with pytest.raises(ConnectorKeyUnreadable) as raised:
        await read_connector_api_key(USER, ConnectorType.BRAVE_SEARCH)

    assert raised.value.connector_type is ConnectorType.BRAVE_SEARCH
    assert isinstance(raised.value.__cause__, RuntimeError)


async def test_the_tolerant_reading_reads_a_failure_as_none_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The radio's reading keeps its contract — none — but the failure is no longer silent."""
    FakeConnectors.answer = RuntimeError("store down")
    warned: list[dict[str, Any]] = []

    class Logger:
        def warning(self, event: str, **fields: Any) -> None:
            warned.append({"event": event, **fields})

    monkeypatch.setattr(helpers, "logger", Logger())

    assert await get_connector_api_key(USER, ConnectorType.PERPLEXITY) is None
    assert warned == [
        {
            "event": "connector_api_key_unreadable",
            "user_id": USER,
            "connector_type": "perplexity",
            "error_type": "RuntimeError",
        }
    ]
