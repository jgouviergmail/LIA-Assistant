"""A journey goes to its last page, one agreement per act (ADR-059 amendment (k)).

And a page the task hands to the person is a PAUSE of that journey (ADR-403): theirs until
they give it back, then the task's again, on the page as they left it.

Real Chromium, the product's session, post net and executor: a cart whose order carries the
person's e-mail, a payment page, a receipt. The order is held (it carries a way to reach
them); confirmed, it is sent once and leads to the payment page. That page's own act carries
nothing of theirs — and is held all the same, because the site now holds their contact:
what is sent there is sent in their name. Confirmed in turn, it is sent once and the browser
stands on the receipt, which the task that goes on can read.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.domains.agents.browser import takeover
from src.domains.agents.browser.takeover import TakeoverRequest
from src.domains.agents.tools import browser_handover, browser_tools
from src.domains.agents.tools.browser_commitments import (
    drafts_for,
    execute_browser_commitment_draft,
    release_browser_commitment_draft,
)
from src.domains.agents.tools.browser_handover import (
    drafts_for_handover,
    execute_browser_takeover_draft,
)
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.browser.takeover import LiveView
from tests.helpers.browser_harness import CorpusServer, ref_for
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.integration

#: The run whose task hands the acts up.
_RUN = "run-journey"


@asynccontextmanager
async def _answered(pool: BrowserPool, scope: BrowserScope) -> AsyncIterator[None]:
    """The run the person's answer resumes: the discussion's scope, its browser pool."""
    context = make_runtime_context(
        user_id=scope.owner_id, thread_id=str(scope.runtime_id), runtime_id=scope.runtime_id
    )
    with (
        installed_runtime_context(context),
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
        patch("src.infrastructure.browser.pool.running_browser_pool", return_value=pool),
    ):
        yield


async def _held(session: BrowserSession, label: str) -> dict[str, Any]:
    """The act behind a control, held as a part of the task holds it, then handed up."""
    view = await session.snapshot()
    ref = ref_for(view.content, label)
    pending = await session.commitment(ref, enter=False)
    assert pending is not None, f"« {label} » commits the person: it is held"
    session.commitments.append((ref, pending))
    held_acts, session.commitments = session.commitments, []
    session.await_person(settings.browser_commitment_hold_seconds, asked_by=_RUN)
    (draft,), _items = drafts_for(held_acts, "fr")
    content: dict[str, Any] = draft["draft_content"]
    return content


async def test_each_act_is_asked_once_and_the_journey_reaches_its_receipt(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = BrowserScope(uuid4(), uuid4())
    session = await real_pool.acquire_session(scope)
    await session.navigate(corpus.public_url("/journey-cart"))
    page = session.page
    assert page is not None
    await page.get_by_label("E-mail", exact=True).fill("jean@example.test")

    order = await _held(session, "Commander")
    assert order["reasons"] == ["contact"]
    assert "POST /journey-pay" not in corpus.public_hits, "nothing leaves before the answer"
    assert session.awaits_an_answer_of(_RUN), "no other task of the run drives this page"
    assert not session.awaits_an_answer_of("another-run"), "a new request abandons the card"
    async with _answered(real_pool, scope):
        paying = await execute_browser_commitment_draft(order, scope.owner_id, None)

    assert paying["success"] is True and paying["url"] == corpus.public_url("/journey-pay")
    assert not session.awaits_an_answer_of(_RUN), "answered: the journey may go on"
    payment = await _held(session, "Payer")
    assert payment["reasons"] == ["account"], "the site holds their contact: sent in their name"
    assert "POST /journey-receipt" not in corpus.public_hits
    async with _answered(real_pool, scope):
        receipt = await execute_browser_commitment_draft(payment, scope.owner_id, None)

    assert receipt["success"] is True and receipt["url"] == corpus.public_url("/journey-receipt")
    assert corpus.public_hits.count("POST /journey-pay") == 1, "the order was sent once"
    assert corpus.public_hits.count("POST /journey-receipt") == 1, "the payment was sent once"
    last = await session.snapshot()
    assert "Commande 4242 confirmée" in last.content, "the part that goes on reads the receipt"


async def test_a_refused_payment_leaves_the_journey_on_the_page_it_reached(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = BrowserScope(uuid4(), uuid4())
    session = await real_pool.acquire_session(scope)
    await session.navigate(corpus.public_url("/journey-cart"))
    page = session.page
    assert page is not None
    await page.get_by_label("E-mail", exact=True).fill("jean@example.test")
    order = await _held(session, "Commander")
    async with _answered(real_pool, scope):
        await execute_browser_commitment_draft(order, scope.owner_id, None)

    payment = await _held(session, "Payer")  # asked, and the person says no
    assert session.awaits_an_answer_of(_RUN)
    async with _answered(real_pool, scope):
        await release_browser_commitment_draft(payment)  # what the refusal's door does

    assert not session.awaits_an_answer_of(_RUN), "declined: the page waits no more"
    assert "POST /journey-receipt" not in corpus.public_hits
    assert (await session.where())[0] == corpus.public_url("/journey-pay")


#: Long enough for Chromium to draw a frame, or for a request to leave.
_WAIT_SECONDS = 10.0


async def _sign_in_by_hand(session: BrowserSession, corpus: CorpusServer) -> None:
    """The person takes the wheel: the page as Chromium draws it, their own taps and keys."""
    page = session.page
    assert page is not None and page.viewport_size is not None
    size = page.viewport_size
    async with LiveView(session, max_width=1280) as live:
        await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
        spot = await page.locator("[data-id=user]").evaluate(
            "e => { const r = e.getClientRects()[0];"
            " return [r.x + r.width / 2, r.y + r.height / 2]; }"
        )
        await live.run({"type": "tap", "x": spot[0] / size["width"], "y": spot[1] / size["height"]})
        await live.run({"type": "text", "text": "ada-lovelace-1815"})
        await live.run({"type": "key", "key": "Tab"})
        await live.run({"type": "text", "text": "s3cret-Pa55"})
        await live.run({"type": "key", "key": "Enter"})  # their act: the net lets it pass
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _WAIT_SECONDS
        while "POST /echo?login" not in corpus.public_hits and loop.time() < deadline:
            await asyncio.sleep(0.1)


async def test_a_page_handed_to_the_person_is_theirs_until_given_back_then_the_task_goes_on(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """ADR-403 as a pause of the task (amendment (k)): handed over, taken, given back, resumed."""
    scope = BrowserScope(uuid4(), uuid4())
    session = await real_pool.acquire_session(scope)
    await session.navigate(corpus.public_url("/login"))
    request = TakeoverRequest(
        takeover_id="t-journey",
        user_id=str(scope.owner_id),
        runtime_id=str(scope.runtime_id),
        site="corpus.test",
        reason="sign_in",
        expires_at="2999-01-01T00:00:00+00:00",
    )

    # The agent hands the page over: from then on the task acts on it no more.
    session.handed_over = request.takeover_id  # what browser_request_takeover_tool leaves
    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(corpus.public_url("/forms"))
    assert refused.value.reason is BrowserRefusalReason.HANDED_OVER
    assert (await session.snapshot()).url == corpus.public_url("/login"), "reading stays"

    # The task ends and ASKS: the request leaves with it, the page waits under its run.
    with patch.object(browser_tools, "request_of", AsyncMock(return_value=request)):
        held_acts, handed, sign_in = await browser_tools._asked(session, True, _RUN)
    assert held_acts == [] and handed is request and session.handed_over is None
    assert sign_in is None, "a page handed over asks no sign-in of LIA's (one question per part)"
    assert session.awaits_an_answer_of(_RUN), "no other task of the run drives this page"
    (draft,), _items = drafts_for_handover(request, "fr")
    assert draft["draft_content"] == request.to_card()
    assert "/login" not in str(draft["draft_content"]), "the card never carries the address"

    # The person signs in with their own hands; nothing of theirs is LIA's act.
    await _sign_in_by_hand(session, corpus)
    assert "POST /echo?login" in corpus.public_hits

    # Given back: the request ends, the page waits no more — and nothing of it is returned.
    # The live view that ended « done » is what attests it (``takeover_router``): the store's
    # record is doubled here, the page and the session are real.
    closed = AsyncMock()
    async with _answered(real_pool, scope):
        with (
            patch.object(browser_handover, "close_request", closed),
            patch.object(takeover, "given_back", AsyncMock(return_value=True)) as attested,
        ):
            result = await execute_browser_takeover_draft(
                draft["draft_content"], scope.owner_id, None
            )
    attested.assert_awaited_once_with("t-journey")
    assert result == {"success": True, "site": "corpus.test", "reason": "sign_in"}
    closed.assert_awaited_once_with("t-journey")
    assert not session.awaits_an_answer_of(_RUN)

    # The same task goes on: the page is as the person left it, and the task acts again.
    assert "/echo" in (await session.snapshot()).url, "the page their sign-in led to"
    after = await session.navigate(corpus.public_url("/forms"))
    assert after.url == corpus.public_url("/forms")
