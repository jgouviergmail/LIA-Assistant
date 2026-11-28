"""The mail source endpoints are mounted on the RAG Spaces router (ADR-262).

Registered under the router's own prefix, with the HTTP methods the frontend
hook relies on — and the sync trigger refuses a second concurrent sync.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Coroutine
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status

from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces import mail_router
from src.domains.rag_spaces.router import router
from src.domains.rag_spaces.source_worker_lease import SourceWorkerLease, current_source_worker
from tests._routes import served_routes
from tests.helpers.source_worker_sql import source_worker_sql_stub as source_worker_sql_stub

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _source_sql(source_worker_sql_stub: None) -> None:
    """Source orchestration uses SQL doubles; the real lease has integration coverage."""


def _methods(path: str) -> set[str]:
    return {
        method
        for route in served_routes(router)
        if route.path == path
        for method in route.methods or ()
    }


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/rag-spaces/{space_id}/mail-labels", {"GET"}),
        ("/rag-spaces/{space_id}/mail-sources", {"GET", "POST"}),
        ("/rag-spaces/{space_id}/mail-sources/{source_id}", {"DELETE"}),
        ("/rag-spaces/{space_id}/mail-sources/{source_id}/sync", {"POST"}),
        ("/rag-spaces/{space_id}/mail-sources/{source_id}/sync-status", {"GET"}),
    ],
)
def test_mail_routes_are_mounted_with_their_methods(path: str, expected: set[str]) -> None:
    assert expected <= _methods(path), path


async def test_sync_refuses_a_second_concurrent_run() -> None:
    service = MagicMock()
    service.get_sync_status = AsyncMock(return_value=MagicMock())
    service.try_acquire_sync_lock = AsyncMock(return_value=False)
    user = MagicMock()
    user.id = uuid.uuid4()
    with (
        patch.object(mail_router, "RAGMailSyncService", return_value=service),
        patch.object(mail_router, "safe_fire_and_forget") as fire,
        pytest.raises(BaseAPIException) as exc,
    ):
        await mail_router.sync_mail_label(uuid.uuid4(), uuid.uuid4(), user=user, db=AsyncMock())
    assert exc.value.status_code == status.HTTP_409_CONFLICT
    fire.assert_not_called()


async def test_sync_launches_the_background_sync_once_locked() -> None:
    source = MagicMock(
        sync_status="syncing",
        last_sync_at=None,
        thread_count=0,
        synced_thread_count=0,
        error_message=None,
    )
    service = MagicMock()
    service.get_sync_status = AsyncMock(return_value=source)
    service.try_acquire_sync_lock = AsyncMock(return_value=True)
    user = MagicMock()
    user.id = uuid.uuid4()
    source_id = uuid.uuid4()
    space_id = uuid.uuid4()
    tasks: list[asyncio.Task[None]] = []
    seen: list[SourceWorkerLease] = []

    async def worker(identity: uuid.UUID, owner: uuid.UUID) -> None:
        lease = current_source_worker()
        assert lease is not None
        assert (identity, owner) == (source_id, user.id)
        seen.append(lease)

    def launch(work: Coroutine[object, object, None], *, name: str) -> asyncio.Task[None]:
        assert name == f"mail_sync_{source_id}"
        task = asyncio.create_task(work, name=name)
        tasks.append(task)
        return task

    with (
        patch.object(mail_router, "RAGMailSyncService", return_value=service),
        patch.object(mail_router, "sync_label_background", worker),
        patch.object(mail_router, "safe_fire_and_forget", launch),
    ):
        response = await mail_router.sync_mail_label(space_id, source_id, user=user, db=AsyncMock())
        await asyncio.gather(*tasks)
    assert response.sync_status == "syncing"
    assert len(tasks) == len(seen) == 1
    assert (seen[0].source_id, seen[0].space_id, seen[0].actor_id) == (source_id, space_id, user.id)
    assert seen[0].authority == "sync"
    service.try_acquire_sync_lock.assert_awaited_once_with(source_id, worker_id=seen[0].worker_id)
