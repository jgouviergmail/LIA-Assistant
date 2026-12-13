"""The person's takeover of a page: request, ticket, card, the agent's tool (ADR-403).

A request names the site, never the address; its ticket opens ONE connection; its card is
the question its task pauses on; the agent hands the page over only to a person who can take
it — never in a run nobody typed — and only the live view that ends « done » attests the page
was given back: a word typed or spoken beside the card attests nothing.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langgraph.store.memory import InMemoryStore
from redis.exceptions import RedisError

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.core.constants import BROWSER_TAKEOVER_TICKET_SECONDS
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.browser import takeover
from src.domains.agents.tools import browser_tool_support
from src.domains.agents.tools.browser_page_tools import browser_request_takeover_tool
from src.infrastructure.browser.sign_in import SignInAsked
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


class _Redis:
    """Strings with their lifetime: what the takeover records need of Redis."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.store[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def getdel(self, key: str) -> str | None:
        return self.store.pop(key, None)

    async def delete(self, *keys: str) -> int:
        return sum(self.store.pop(key, None) is not None for key in keys)


@pytest.fixture
def redis() -> Any:
    fake = _Redis()
    with patch.object(takeover, "get_redis_cache", AsyncMock(return_value=fake)):
        yield fake


async def _opened(**overrides: str) -> takeover.TakeoverRequest:
    fields = {
        "user_id": str(uuid4()),
        "runtime_id": str(uuid4()),
        "url": "https://www.shop.example.co.uk/account/login?token=secret-abc",
        "reason": "sign_in",
    }
    return await takeover.open_request(**{**fields, **overrides})  # type: ignore[arg-type]


async def test_a_request_names_the_site_never_the_address_and_waits_its_time(redis: Any) -> None:
    request = await _opened()

    assert request.site == "example.co.uk"  # the registrable domain
    assert "secret-abc" not in json.dumps(request.to_card())
    assert await takeover.request_of(request.takeover_id) == request
    assert (
        redis.ttls[f"browser:takeover:{request.takeover_id}"] == settings.browser_takeover_seconds
    )
    assert 0 < request.seconds_left() <= settings.browser_takeover_seconds


async def test_an_ended_request_opens_nothing(redis: Any) -> None:
    request = await _opened()

    await takeover.close_request(request.takeover_id)

    assert await takeover.request_of(request.takeover_id) is None


async def test_a_ticket_opens_its_request_once_within_a_minute(redis: Any) -> None:
    request = await _opened()

    ticket = await takeover.issue_ticket(request)

    assert redis.ttls[f"browser:takeover_ticket:{ticket}"] == BROWSER_TAKEOVER_TICKET_SECONDS
    assert await takeover.redeem_ticket(ticket) == request
    assert await takeover.redeem_ticket(ticket) is None  # spent
    assert await takeover.redeem_ticket("never-issued-ticket-xyz") is None


async def test_a_record_out_of_the_vocabulary_reads_as_nothing(redis: Any) -> None:
    request = await _opened()
    stored = json.loads(redis.store[f"browser:takeover:{request.takeover_id}"])
    redis.store[f"browser:takeover:{request.takeover_id}"] = json.dumps(
        {**stored, "reason": "solve_it_yourself"}
    )

    assert await takeover.request_of(request.takeover_id) is None


async def test_a_page_given_back_is_attested_and_opens_no_more(redis: Any) -> None:
    """The live view ended « done »: the record says so, and no ticket opens the page again."""
    request = await _opened()

    await takeover.mark_given_back(request)

    assert await takeover.given_back(request.takeover_id) is True
    assert await takeover.request_of(request.takeover_id) is None
    kept = redis.ttls[f"browser:takeover:{request.takeover_id}"]
    assert BROWSER_TAKEOVER_TICKET_SECONDS <= kept <= settings.browser_takeover_seconds


async def test_a_page_given_back_at_its_last_second_stays_attested_for_a_minute(
    redis: Any,
) -> None:
    """The card's answer follows the hand-back: it must not find the attestation expired."""
    nearly_over = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    request = replace(await _opened(), expires_at=nearly_over)

    await takeover.mark_given_back(request)

    assert redis.ttls[f"browser:takeover:{request.takeover_id}"] == BROWSER_TAKEOVER_TICKET_SECONDS


async def test_a_word_attests_nothing(redis: Any) -> None:
    """A page still waiting, an ended one, one never opened: none of them was given back."""
    waiting = await _opened()
    ended = await _opened()
    given = await _opened()
    await takeover.close_request(ended.takeover_id)
    await takeover.mark_given_back(given)
    await takeover.close_request(given.takeover_id)  # its answer was settled: attested once

    assert await takeover.given_back(waiting.takeover_id) is False
    assert await takeover.given_back(ended.takeover_id) is False
    assert await takeover.given_back(given.takeover_id) is False
    assert await takeover.given_back("never-opened") is False
    assert await takeover.given_back("") is False


async def test_a_hand_back_is_attested_to_the_account_that_gave_it_and_to_no_other(
    redis: Any,
) -> None:
    """The ticket route says « already given back » to the page's owner alone."""
    owner = str(uuid4())
    given = await _opened(user_id=owner)
    waiting = await _opened(user_id=owner)
    await takeover.mark_given_back(given)

    assert await takeover.given_back(given.takeover_id, by=owner) is True
    assert await takeover.given_back(given.takeover_id, by=str(uuid4())) is False
    assert await takeover.given_back(given.takeover_id, by="") is False
    assert await takeover.given_back(waiting.takeover_id, by=owner) is False


async def test_a_store_that_cannot_answer_attests_nothing() -> None:
    """Fail-closed: no model is ever told the person acted on the strength of an error."""
    with patch.object(takeover, "get_redis_cache", AsyncMock(side_effect=RedisError("away"))):
        assert await takeover.given_back("t-1") is False


def _session(page_url: str) -> MagicMock:
    page = MagicMock(url=page_url)
    page.is_closed.return_value = False
    return MagicMock(
        action_lock=asyncio.Lock(),
        lost=False,
        page=page,
        scope=BrowserScope(uuid4(), uuid4()),
        commitments=[],
        handed_over=None,
        sign_in_asked=None,
    )


async def _request_takeover(session: MagicMock, **context: Any) -> Any:
    runtime = make_tool_runtime(store=InMemoryStore(), **context)
    assert browser_request_takeover_tool.coroutine is not None
    with patch.object(
        browser_tool_support,
        "get_browser_session",
        AsyncMock(return_value=(MagicMock(), session)),
    ):
        return await browser_request_takeover_tool.coroutine(reason="sign_in", runtime=runtime)


async def test_the_agent_hands_the_page_to_a_person_and_its_task_carries_the_request(
    redis: Any,
) -> None:
    """The request is left on the session: the task hands it up as the question it pauses on."""
    session = _session("https://accounts.example.org/signin")
    runtime_id = uuid4()

    output = await _request_takeover(session, runtime_id=runtime_id)

    assert output.success is True
    card = output.structured_data["takeover"]
    assert card["site"] == "example.org" and card["reason"] == "sign_in"
    assert session.handed_over == card["takeover_id"]
    assert "goes on by itself" in output.message, "the agent is told the task only pauses"
    request = await takeover.request_of(card["takeover_id"])
    assert request is not None
    assert (request.user_id, request.runtime_id) == (
        str(session.scope.owner_id),
        str(session.scope.runtime_id),
    )
    session.await_person.assert_called_once_with(settings.browser_takeover_seconds)


async def test_a_run_nobody_typed_hands_nothing_and_says_the_step_needs_the_person(
    redis: Any,
) -> None:
    session = _session("https://accounts.example.org/signin")
    runtime_id = uuid4()

    output = await _request_takeover(session, runtime_id=runtime_id, is_automated_source=True)

    assert output.success is False
    assert output.error_code == "CAPABILITY_DISABLED"
    assert session.handed_over is None
    assert redis.store == {}
    session.await_person.assert_not_called()


async def test_a_turn_whose_cards_are_never_drawn_hands_nothing_and_names_the_web_chat(
    redis: Any,
) -> None:
    """A messaging channel shows no card, hence no live view: nothing to take the wheel from.

    The page used to be handed over all the same: the channel asked « take the wheel from
    the card » under a keyboard whose « Confirm » could give no page back (ADR-327's rule:
    a tool that can only act through its card refuses where the card is never drawn).
    """
    session = _session("https://accounts.example.org/signin")

    token = answer_surface_ctx.set(AnswerSurface.TELEGRAM)
    try:
        output = await _request_takeover(session, runtime_id=uuid4())
    finally:
        answer_surface_ctx.reset(token)

    assert output.success is False
    assert output.error_code == "CAPABILITY_DISABLED"
    assert "web chat" in output.message, "the agent can tell the person where the step waits"
    assert session.handed_over is None
    assert redis.store == {}
    session.await_person.assert_not_called()


async def test_a_page_whose_act_already_awaits_the_person_is_not_handed_over_too(
    redis: Any,
) -> None:
    """One question per part: the page cannot wait for a confirmation AND be taken."""
    session = _session("https://shop.example.org/checkout")
    session.commitments = [("e12", MagicMock())]

    output = await _request_takeover(session, runtime_id=uuid4())

    assert output.success is False and output.error_code == "CONFLICT"
    assert session.handed_over is None
    assert redis.store == {}
    session.await_person.assert_not_called()


async def test_a_page_whose_sign_in_lia_was_asked_is_not_handed_over_too(redis: Any) -> None:
    """ADR-419: the sign-in asked stays the part's one question, never dropped for a takeover."""
    session = _session("https://shop.example.org/login")
    session.sign_in_asked = SignInAsked(site="shop.example.org", login_id="l-1", identifier="p")

    output = await _request_takeover(session, runtime_id=uuid4())

    assert output.success is False and output.error_code == "CONFLICT"
    assert session.handed_over is None
    assert redis.store == {}
    session.await_person.assert_not_called()


async def test_a_page_handed_twice_is_handed_once(redis: Any) -> None:
    """A model repeats a call: one request waits, the one its task hands up."""
    session = _session("https://accounts.example.org/signin")
    runtime_id = uuid4()
    first = await _request_takeover(session, runtime_id=runtime_id)
    handed = session.handed_over

    again = await _request_takeover(session, runtime_id=runtime_id)

    assert again.success is True and "act on the page no more" in again.message
    assert session.handed_over == handed == first.structured_data["takeover"]["takeover_id"]
    assert list(redis.store) == [f"browser:takeover:{handed}"], "no second request waits"
    session.await_person.assert_called_once_with(settings.browser_takeover_seconds)
