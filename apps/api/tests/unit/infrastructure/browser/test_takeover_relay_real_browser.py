"""The live view's relay on a real Chromium: one person's socket, one waiting page (ADR-403).

Frames go out as Chromium draws them; a command out of its bounds is refused and the view goes
on; « done » ends it, keeps the sign-in when asked and leaves the page waiting for the person's
« go on ». A page a task is driving is not handed over; a dropped connection leaves the page
waiting for its person to come back.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.domains.agents.browser import site_sessions
from src.domains.agents.browser.takeover import TakeoverRequest
from src.domains.agents.browser.takeover_live import serve_live_view
from src.infrastructure.browser.pool import BrowserPool
from tests.helpers.browser_harness import CorpusServer

pytestmark = pytest.mark.integration

#: A command that drops the connection, as a phone losing its network would.
_DROP: dict[str, Any] = {"type": "__drop__"}
#: A binary frame, which the live view does not read.
_BINARY: dict[str, Any] = {"type": "__binary__"}


class _Socket:
    """The relay's side of a WebSocket: the person's commands in, its messages out."""

    def __init__(self, *commands: dict[str, Any]) -> None:
        self.sent: list[dict[str, Any]] = []
        self._commands = list(commands)

    async def receive(self) -> dict[str, Any]:
        """One ASGI event, as Starlette's socket hands it: text, bytes or a disconnect."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 10
        while not any(m["type"] == "frame" for m in self.sent) and loop.time() < deadline:
            await asyncio.sleep(0.05)  # the person acts on what they see
        command = self._commands.pop(0)
        if command is _DROP:
            return {"type": "websocket.disconnect", "code": 1006}
        if command is _BINARY:
            return {"type": "websocket.receive", "bytes": b"\x00\x01"}
        return {"type": "websocket.receive", "text": json.dumps(command)}

    async def send_json(self, message: dict[str, Any]) -> None:
        self.sent.append(message)


def _request(scope: BrowserScope) -> TakeoverRequest:
    return TakeoverRequest(
        takeover_id="t-1",
        user_id=str(scope.owner_id),
        runtime_id=str(scope.runtime_id),
        site="127.0.0.1",
        reason="sign_in",
        expires_at=(datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    )


async def _serve(pool: BrowserPool, socket: _Socket, scope: BrowserScope) -> tuple[str, AsyncMock]:
    keep = AsyncMock(return_value=True)
    with (
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
        patch.object(site_sessions, "keep", keep),
    ):
        outcome = await serve_live_view(socket, _request(scope))  # type: ignore[arg-type]
    return outcome, keep


async def _waiting_page(pool: BrowserPool, corpus: CorpusServer) -> BrowserScope:
    scope = BrowserScope(uuid4(), uuid4())
    session = await pool.acquire_session(scope)
    await session.navigate(corpus.public_url("/login"))
    return scope


async def test_the_person_sees_the_page_a_wrong_command_is_refused_and_done_keeps_the_sign_in(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = await _waiting_page(real_pool, corpus)
    socket = _Socket({"type": "key", "key": "F12"}, {"type": "done", "keep": True})

    outcome, keep = await _serve(real_pool, socket, scope)

    assert outcome == "done"
    assert any(message["type"] == "frame" for message in socket.sent)
    assert {"type": "refused", "code": "invalid_command"} in socket.sent
    keep.assert_awaited_once()
    (owner, _context, url), _ = keep.call_args
    assert owner == scope.owner_id and url == corpus.public_url("/login")
    session = real_pool._sessions[scope]
    assert session.awaiting_until > time.monotonic()  # it waits for the person's « go on »


async def test_cancelled_nothing_is_kept_and_the_page_waits_for_nobody(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = await _waiting_page(real_pool, corpus)

    outcome, keep = await _serve(real_pool, _Socket({"type": "cancelled"}), scope)

    assert outcome == "cancelled"
    keep.assert_not_awaited()
    assert real_pool._sessions[scope].awaiting_until == 0.0


async def test_a_dropped_connection_leaves_the_page_waiting_for_its_person(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = await _waiting_page(real_pool, corpus)

    outcome, _keep = await _serve(real_pool, _Socket(_DROP), scope)

    assert outcome == "left"
    assert real_pool._sessions[scope].awaiting_until > time.monotonic()


async def test_a_page_a_task_drives_is_not_handed_over(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = await _waiting_page(real_pool, corpus)
    session = real_pool._sessions[scope]

    async with session.task_lock:
        outcome, _keep = await _serve(real_pool, _Socket({"type": "done"}), scope)

    assert outcome == "busy"


async def test_a_view_whose_page_moved_to_another_worker_ends(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A turn began on another worker and took the page over: this view acts on it no more."""
    scope = await _waiting_page(real_pool, corpus)
    real_pool._sessions[scope].lost = True

    outcome, keep = await _serve(real_pool, _Socket({"type": "key", "key": "Tab"}), scope)

    assert outcome == "lost"
    keep.assert_not_awaited()


async def test_a_malformed_message_is_refused_and_the_view_goes_on(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = await _waiting_page(real_pool, corpus)
    socket = _Socket(_BINARY, {"type": "done"})

    outcome, _keep = await _serve(real_pool, socket, scope)

    assert outcome == "done"
    assert {"type": "refused", "code": "too_fast_or_malformed"} in socket.sent
