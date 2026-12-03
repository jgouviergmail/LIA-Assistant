"""Private source capture belongs to the current execution, never a client singleton."""

import asyncio
from uuid import uuid4

import pytest

from src.core.content_source import (
    ContentSourceIdentity,
    content_source_binding,
    content_source_scope,
    observe_content_source,
)
from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService

pytestmark = pytest.mark.unit


async def test_interleaved_readers_keep_their_actual_account_and_restore_the_sink() -> None:
    ready = asyncio.Event()
    clients = [
        MicrosoftCalendarClient(
            uuid4(),
            ConnectorCredentials(access_token="opaque", account_binding=str(uuid4())),
            DetachedConnectorService(),
        )
        for _ in range(2)
    ]
    records: list[list[ContentSourceIdentity]] = [[], []]

    async def read(index: int) -> None:
        with content_source_scope(records[index].append):
            if index == 0:
                await ready.wait()
            else:
                ready.set()
                await asyncio.sleep(0)
            client = clients[index]
            observe_content_source(client, client.connector_type.value, "calendar")

    try:
        await asyncio.gather(read(0), read(1))
        for index, client in enumerate(clients):
            assert len(records[index]) == 1
            identity = records[index][0]
            assert identity.owner == str(client.user_id)
            assert identity.binding == content_source_binding(client)
        observe_content_source(clients[0], clients[0].connector_type.value, "calendar")
        assert [len(record) for record in records] == [1, 1]
    finally:
        await asyncio.gather(*(client.close() for client in clients))


async def test_client_from_a_different_provider_cannot_be_stamped_as_the_selected_provider() -> (
    None
):
    client = MicrosoftCalendarClient(
        uuid4(),
        ConnectorCredentials(access_token="opaque", account_binding=str(uuid4())),
        DetachedConnectorService(),
    )
    records: list[ContentSourceIdentity] = []
    try:
        with content_source_scope(records.append):
            observe_content_source(client, ConnectorType.GOOGLE_CALENDAR.value, "calendar")
        assert len(records) == 1
        assert records[0].binding == ""
    finally:
        await client.close()
