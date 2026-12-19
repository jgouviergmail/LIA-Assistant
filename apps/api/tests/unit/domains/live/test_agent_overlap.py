"""A direct session's agent is prepared while its mandate renders (latency lot, 2026-12-16)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from src.domains.live import direct_mandate
from src.domains.live.agent_overlap import context_read_ahead, render_beside_agent
from src.domains.live.errors import LiveRefusedError
from src.domains.live.opening_clock import OpeningClock

pytestmark = pytest.mark.unit

INPUTS = SimpleNamespace(system_instruction="the mandate")


class _Service:
    """The preparation door, scripted: it may wait for the render, refuse, or finish late."""

    def __init__(self, *, refuse: bool = False, after: asyncio.Event | None = None) -> None:
        self.refuse = refuse
        self.after = after
        self.started = asyncio.Event()
        self.finished = False

    async def _sync_agent(self, *_: Any, **__: Any) -> None:
        self.started.set()
        if self.after is not None:
            await self.after.wait()
        if self.refuse:
            raise LiveRefusedError(status_code=422, code="provider_refused", message="no")
        self.finished = True


async def _overlap(service: _Service, render: Any) -> Any:
    return await render_beside_agent(
        service,  # type: ignore[arg-type]
        SimpleNamespace(),  # type: ignore[arg-type]
        SimpleNamespace(),  # type: ignore[arg-type]
        "k",
        OpeningClock("start"),
        agent_inputs=SimpleNamespace(),  # type: ignore[arg-type]
        render=render,
        language="fr",
    )


async def test_the_agent_is_prepared_while_the_mandate_renders() -> None:
    service = _Service()

    async def render() -> Any:
        # Sequential, this would wait forever: the preparation must already run.
        await asyncio.wait_for(service.started.wait(), timeout=2)
        return INPUTS

    assert await _overlap(service, render()) is INPUTS
    assert service.finished


async def test_a_refused_preparation_cancels_the_render_and_is_said() -> None:
    service = _Service(refuse=True)
    cancelled = asyncio.Event()

    async def render() -> Any:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return INPUTS

    with pytest.raises(LiveRefusedError) as raised:
        await asyncio.wait_for(_overlap(service, render()), timeout=5)
    assert raised.value.code == "provider_refused"
    assert cancelled.is_set()


async def test_a_failed_render_never_cuts_the_preparation_mid_write() -> None:
    release = asyncio.Event()
    service = _Service(after=release)

    async def render() -> Any:
        await service.started.wait()
        asyncio.get_running_loop().call_later(0.05, release.set)
        raise RuntimeError("context unreadable")

    with pytest.raises(RuntimeError, match="context unreadable"):
        await asyncio.wait_for(_overlap(service, render()), timeout=5)
    assert service.finished  # the preparation ran to its end, its holding kept


async def test_a_cancelled_request_cancels_and_joins_both_branches() -> None:
    hold = asyncio.Event()
    service = _Service(after=hold)
    render_cancelled = asyncio.Event()

    async def render() -> Any:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            render_cancelled.set()
            raise
        return INPUTS

    task = asyncio.create_task(_overlap(service, render()))
    await service.started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert render_cancelled.is_set()
    assert not service.finished


# -- the direct context, read from the opening's first instant (2026-12-17) ---------

USER_ID = UUID(int=7)


class _Context:
    """The context read, scripted: it may wait to be released, and sees its cancel."""

    def __init__(self, *, release: asyncio.Event | None = None) -> None:
        self.release = release
        self.started = asyncio.Event()
        self.cancelled = False
        self.calls = 0

    async def __call__(self, user_id: Any, *, language: str, timezone: str) -> str:
        self.calls += 1
        self.started.set()
        try:
            if self.release is not None:
                await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return "AGENDA"


async def test_the_context_is_read_while_the_opening_reads_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = asyncio.Event()
    context = _Context(release=release)
    monkeypatch.setattr(direct_mandate, "direct_context", context)

    async with context_read_ahead(USER_ID, "direct", language="fr", timezone="UTC") as read:
        # The opening's own reads (the key, the expression) run now; the context
        # is already being read beside them.
        await asyncio.wait_for(context.started.wait(), timeout=2)
        release.set()
        assert read is not None and await read == "AGENDA"
    assert context.calls == 1


async def test_a_context_read_the_opening_never_awaited_is_cancelled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = _Context(release=asyncio.Event())  # never released
    monkeypatch.setattr(direct_mandate, "direct_context", context)

    with pytest.raises(RuntimeError, match="key unreadable"):
        async with context_read_ahead(USER_ID, "direct", language="fr", timezone="UTC"):
            await context.started.wait()
            raise RuntimeError("key unreadable")
    assert context.cancelled


async def test_a_delegated_session_reads_no_context(monkeypatch: pytest.MonkeyPatch) -> None:
    context = _Context()
    monkeypatch.setattr(direct_mandate, "direct_context", context)

    async with context_read_ahead(USER_ID, "delegated", language="fr", timezone="UTC") as read:
        assert read is None
    assert context.calls == 0
