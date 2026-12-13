"""A session moves between workers WITH its page (ADR-059 amendment (i)).

Two pools — two workers — connect to ONE browser service, as production's four do. A card
confirmed on the worker that did not hold the page used to meet a new, empty page at the same
address: the act was « stale » and nothing left (measured red below with adoption switched
off). The worker that takes the session over now asks its holder to let go and adopts the page.
The channel between workers is delivered in process; everything else is the pools' own code on
one real Chromium.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.domains.agents.tools.browser_commitments import (
    drafts_for,
    execute_browser_commitment_draft,
)
from src.infrastructure.browser import handover
from src.infrastructure.browser.commitments import CommitmentHeld
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from tests.helpers.browser_harness import (
    CorpusServer,
    FakeCoordination,
    browser_service,
    ref_for,
    start_real_pool,
)
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.integration


@pytest.fixture
async def two_workers(
    tmp_path: Path,
    corpus: CorpusServer,
    coordination_stub: FakeCoordination,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[BrowserPool, BrowserPool]]:
    """Two pools on one browser service; a handoff reaches every pool, as the channel does."""
    endpoint = tmp_path / "browser" / "endpoint"
    monkeypatch.setattr(settings, "browser_server_endpoint_file", str(endpoint))
    async with browser_service(endpoint):
        holder = await start_real_pool(corpus, monkeypatch)
        taker = await start_real_pool(corpus, monkeypatch)

        async def deliver(scope_key: str, holder_id: str, asker_id: str) -> bool:
            message = {"scope": scope_key, "holder": holder_id, "asker": asker_id}
            for pool in (holder, taker):
                await pool._on_handoff(message)
            return True

        monkeypatch.setattr(handover, "ask_to_let_go", deliver)
        monkeypatch.setattr(handover, "acknowledge", AsyncMock())
        try:
            yield holder, taker
        finally:
            await taker.close()
            await holder.close()


async def _held_order(
    pool: BrowserPool, corpus: CorpusServer
) -> tuple[BrowserScope, CommitmentHeld]:
    """The order a link posts, filled and clicked on ``pool``: held, then handed up as a task does.

    The context acts under the person's account on the site: what it posts there waits.
    """
    scope = BrowserScope(uuid4(), uuid4())
    session = await pool.acquire_session(scope)
    await session.grant_account(corpus.public_url("/"))
    view = await session.navigate(corpus.public_url("/posting"))
    await session.fill(ref_for(view.content, "Article", "textbox"), "Livre")
    link = ref_for(view.content, "Commander par lien", "link")
    assert await session.commitment(link, enter=False) is None
    with pytest.raises(CommitmentHeld) as hold:
        await session.click(link)
    session.await_person(settings.browser_commitment_hold_seconds)  # the task's hand-up
    return scope, hold.value


async def _confirm_on(
    pool: BrowserPool, scope: BrowserScope, hold: CommitmentHeld
) -> dict[str, Any]:
    """The person's « yes », served by ``pool``: the executor acquires the session there."""
    (draft,), _items = drafts_for([(hold.ref, hold.commitment)], "fr")
    context = make_runtime_context(
        user_id=scope.owner_id, thread_id=str(scope.runtime_id), runtime_id=scope.runtime_id
    )
    with (
        installed_runtime_context(context),
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
    ):
        return await execute_browser_commitment_draft(draft["draft_content"], scope.owner_id, None)


async def test_a_card_confirmed_on_another_worker_replays_on_the_page_it_was_held_on(
    two_workers: tuple[BrowserPool, BrowserPool], corpus: CorpusServer
) -> None:
    holder, taker = two_workers
    scope, hold = await _held_order(holder, corpus)
    assert "POST /echo" not in corpus.public_hits

    result = await _confirm_on(taker, scope, hold)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo") == 1  # sent once, by the worker that took it
    assert scope not in holder._sessions  # the holder let go of the page, never closed it
    session = taker._sessions[scope]
    assert session.page is not None and "body=article=Livre" in await session.page.inner_text(
        "body"
    )


async def test_without_adoption_the_other_worker_meets_an_empty_page_and_sends_nothing(
    two_workers: tuple[BrowserPool, BrowserPool],
    corpus: CorpusServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The defect measured on the dev stack's reasoning, kept as the anti-vacuity witness."""
    holder, taker = two_workers
    scope, hold = await _held_order(holder, corpus)
    monkeypatch.setattr(taker, "_adopted_locked", AsyncMock(return_value=None))

    result = await _confirm_on(taker, scope, hold)

    assert result["success"] is False
    assert "POST /echo" not in corpus.public_hits


async def _booked_on_the_other_worker(
    holder: BrowserPool, taker: BrowserPool, corpus: CorpusServer
) -> None:
    """Signed in on ``holder``, the page is taken over by ``taker``, which books a court."""
    scope = BrowserScope(uuid4(), uuid4())
    session = await holder.acquire_session(scope)
    await session.grant_account(corpus.public_url("/"))  # as a kept sign-in loaded does
    await session.navigate(corpus.public_url("/stakes"))

    adopted = await taker.acquire_session(scope)

    assert adopted is not session
    court = ref_for((await adopted.snapshot()).content, "Court n° 4", "button")
    assert await adopted.commitment(court, enter=False) is None
    await adopted.click(court)


async def test_the_worker_that_adopts_a_page_still_acts_under_the_persons_account(
    two_workers: tuple[BrowserPool, BrowserPool], corpus: CorpusServer
) -> None:
    """The sign-in moves with the context's cookies: so does the account it puts the site under."""
    holder, taker = two_workers

    with pytest.raises(CommitmentHeld) as hold:
        await _booked_on_the_other_worker(holder, taker, corpus)

    assert hold.value.commitment.reasons == ("account",)
    assert "POST /echo?book" not in corpus.public_hits


async def test_without_the_contexts_mark_the_other_worker_would_book_unasked(
    two_workers: tuple[BrowserPool, BrowserPool],
    corpus: CorpusServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The anti-vacuity witness: the account forgotten, the same click books."""
    holder, taker = two_workers
    monkeypatch.setattr(handover, "bind_stakes", AsyncMock())

    await _booked_on_the_other_worker(holder, taker, corpus)

    assert corpus.public_hits.count("POST /echo?book") == 1


async def test_a_context_left_by_a_dead_worker_is_closed_and_a_live_ones_kept(
    two_workers: tuple[BrowserPool, BrowserPool], coordination_stub: FakeCoordination
) -> None:
    dead, alive = two_workers
    orphan, live = BrowserScope(uuid4(), uuid4()), BrowserScope(uuid4(), uuid4())
    await dead.acquire_session(orphan)
    await alive.acquire_session(live)
    del coordination_stub.records[orphan]  # its worker died: its record expired with it

    await alive._close_orphans()

    assert alive._browser is not None
    marks = [await handover.mark_of(context) for context in alive._browser.contexts]
    assert orphan.key not in marks
    assert live.key in marks
    assert dead._sessions[orphan].context_lost is True


async def test_a_session_whose_context_closed_under_it_is_opened_again(
    two_workers: tuple[BrowserPool, BrowserPool], corpus: CorpusServer
) -> None:
    pool, _other = two_workers
    scope = BrowserScope(uuid4(), uuid4())
    session = await pool.acquire_session(scope)
    await session.navigate(corpus.public_url("/forms"))
    await session.context.close()  # the service restarted it away, or a sweep closed it

    again = await pool.acquire_session(scope)

    assert again is not session
    view = await again.navigate(corpus.public_url("/forms"))
    assert "Formulaires" in view.title


async def _internal_socket(pool: BrowserPool, scope: BrowserScope, corpus: CorpusServer) -> None:
    """The adopted page opens a WebSocket to the internal host, as a hostile page would."""
    page = pool._sessions[scope].page
    assert page is not None
    socket_url = corpus.internal_base.replace("http://", "ws://") + "/socket"
    await page.evaluate("(url) => { window.__ws = new WebSocket(url); }", socket_url)
    await asyncio.sleep(1.0)  # long enough for a handshake to leave


async def test_an_adopted_pages_websockets_are_judged_by_its_holder_then_by_its_taker(
    two_workers: tuple[BrowserPool, BrowserPool], corpus: CorpusServer
) -> None:
    """Playwright gives a context's WebSocket routing to ONE connection, until it ends."""
    holder, taker = two_workers
    scope = BrowserScope(uuid4(), uuid4())
    held = await holder.acquire_session(scope)
    await held.navigate(corpus.public_url("/catalogue"))

    adopted = await taker.acquire_session(scope)  # taken over: the holder lets go
    assert adopted.page is not None and adopted.page.url == corpus.public_url("/catalogue")
    assert adopted._guard.websockets_routed is False  # still the holder's routing
    await _internal_socket(taker, scope, corpus)
    assert corpus.internal_hits == []  # judged by the holder's guard, by the same policy

    await holder.close()  # its connection ends: the routing is free
    again = await taker.acquire_session(scope)

    assert again is adopted and adopted._guard.websockets_routed is True
    await _internal_socket(taker, scope, corpus)
    assert corpus.internal_hits == []


async def test_a_task_still_running_on_the_holder_ends_instead_of_taking_the_page_back(
    two_workers: tuple[BrowserPool, BrowserPool], corpus: CorpusServer
) -> None:
    """A lost lease ends its task (ADR-059 (e)); the handover must not turn it into ping-pong."""
    holder, taker = two_workers
    scope = BrowserScope(uuid4(), uuid4())
    session = await holder.acquire_session(scope)
    await session.navigate(corpus.public_url("/forms"))

    async with session.task_lock:  # a task runs on the holder
        adopted = await taker.acquire_session(scope)  # a turn on the other worker takes it over
        assert session.lost is True
        with pytest.raises(BrowserRefusal) as moved:
            await holder.acquire_session(scope)  # the task's next act
    assert moved.value.reason is BrowserRefusalReason.SESSION_MOVED
    assert taker._sessions[scope] is adopted
    assert adopted.page is not None and adopted.page.url == corpus.public_url("/forms")

    await holder.close()  # the old holder stops: it forgets the page, never closes it
    view = await adopted.navigate(corpus.public_url("/catalogue"))
    assert view.url == corpus.public_url("/catalogue")
