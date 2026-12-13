"""The takeover routes: a ticket for the page's owner alone, a socket for a ticket alone (ADR-403).

Another account's waiting page, an ended one, or one asked while the switch is off are « not
found », never « forbidden »; a page its owner already gave back is SAID so (a conflict), so
that a page which forgot it answers the card instead of declining; a socket whose ticket is
unknown or spent closes before it opens.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.domains.agents.browser import takeover_router
from src.domains.agents.browser.takeover import TakeoverRequest
from src.domains.agents.browser.takeover_router import issue_takeover_ticket, takeover_live

pytestmark = pytest.mark.unit


def _request(owner: str) -> TakeoverRequest:
    return TakeoverRequest(
        takeover_id="t-1",
        user_id=owner,
        runtime_id=str(uuid4()),
        site="example.org",
        reason="human_check",
        expires_at=(datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    )


def _limiter(allowed: bool = True) -> MagicMock:
    return MagicMock(acquire=AsyncMock(return_value=allowed))


async def test_the_owner_gets_a_ticket_naming_the_site_and_why() -> None:
    user = MagicMock(id=uuid4())
    with (
        patch.object(
            takeover_router.takeover, "request_of", AsyncMock(return_value=_request(str(user.id)))
        ),
        patch.object(
            takeover_router.takeover, "issue_ticket", AsyncMock(return_value="ticket-123")
        ),
        patch.object(takeover_router, "get_rate_limiter", AsyncMock(return_value=_limiter())),
    ):
        answer = await issue_takeover_ticket("t-1", user=user)

    assert (answer.ticket, answer.site, answer.reason) == (
        "ticket-123",
        "example.org",
        "human_check",
    )


@pytest.mark.parametrize("case", ["another_account", "ended", "switched_off", "rate_limited"])
async def test_anything_else_is_not_found(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    user = MagicMock(id=uuid4())
    owner = str(uuid4()) if case == "another_account" else str(user.id)
    request = None if case == "ended" else _request(owner)
    if case == "switched_off":
        monkeypatch.setattr(settings, "browser_takeover_enabled", False)
    issue = AsyncMock(return_value="ticket-123")
    with (
        patch.object(takeover_router.takeover, "request_of", AsyncMock(return_value=request)),
        patch.object(takeover_router.takeover, "given_back", AsyncMock(return_value=False)),
        patch.object(takeover_router.takeover, "issue_ticket", issue),
        patch.object(
            takeover_router,
            "get_rate_limiter",
            AsyncMock(return_value=_limiter(allowed=case != "rate_limited")),
        ),
        pytest.raises(ResourceNotFoundError),
    ):
        await issue_takeover_ticket("t-1", user=user)
    issue.assert_not_awaited()


@pytest.mark.parametrize("switch", [True, False])
async def test_a_page_its_owner_already_gave_back_is_said_so_and_opens_nothing(
    switch: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reloaded page, or one that never heard the view end: the server says what it saw.

    The record outlives the switch (ADR-280): saying « given back » opens nothing.
    """
    monkeypatch.setattr(settings, "browser_takeover_enabled", switch)
    user = MagicMock(id=uuid4())
    given_back = AsyncMock(return_value=True)
    issue = AsyncMock(return_value="ticket-123")
    with (
        patch.object(takeover_router.takeover, "request_of", AsyncMock(return_value=None)),
        patch.object(takeover_router.takeover, "given_back", given_back),
        patch.object(takeover_router.takeover, "issue_ticket", issue),
        patch.object(takeover_router, "get_rate_limiter", AsyncMock(return_value=_limiter())),
        pytest.raises(ResourceConflictError) as refusal,
    ):
        await issue_takeover_ticket("t-1", user=user)

    assert refusal.value.detail == {"error_code": "GIVEN_BACK"}
    given_back.assert_awaited_once_with("t-1", by=str(user.id))  # its owner alone
    issue.assert_not_awaited()


async def test_a_waiting_page_never_asks_whether_it_was_given_back() -> None:
    """The ordinary road reads the request once: one store read per ticket, no more."""
    user = MagicMock(id=uuid4())
    given_back = AsyncMock(return_value=False)
    with (
        patch.object(
            takeover_router.takeover, "request_of", AsyncMock(return_value=_request(str(user.id)))
        ),
        patch.object(takeover_router.takeover, "given_back", given_back),
        patch.object(
            takeover_router.takeover, "issue_ticket", AsyncMock(return_value="ticket-123")
        ),
        patch.object(takeover_router, "get_rate_limiter", AsyncMock(return_value=_limiter())),
    ):
        await issue_takeover_ticket("t-1", user=user)

    given_back.assert_not_awaited()


async def test_a_socket_whose_ticket_is_unknown_or_spent_closes_before_it_opens() -> None:
    socket = MagicMock(accept=AsyncMock(), close=AsyncMock())
    serve = AsyncMock()
    with (
        patch.object(takeover_router.takeover, "redeem_ticket", AsyncMock(return_value=None)),
        patch.object(takeover_router, "serve_live_view", serve),
    ):
        await takeover_live(socket, ticket="a-spent-ticket-0000")

    socket.close.assert_awaited_once()
    assert socket.close.call_args.kwargs["code"] == 4001
    socket.accept.assert_not_awaited()
    serve.assert_not_awaited()


@pytest.mark.parametrize(
    ("outcome", "attested", "ends"),
    [
        ("done", True, False),
        ("cancelled", False, True),
        ("expired", False, True),
        ("left", False, False),
        ("lost", False, False),
    ],
)
async def test_a_view_given_back_is_attested_an_ended_one_ends_and_a_dropped_one_waits(
    outcome: str, attested: bool, ends: bool
) -> None:
    """« done » is what the SERVER saw: it writes the attestation before the client hears of it."""
    order: list[str] = []
    socket = MagicMock(accept=AsyncMock(), close=AsyncMock())
    socket.send_json = AsyncMock(side_effect=lambda _message: order.append("told"))
    close_request = AsyncMock()
    request = _request(str(uuid4()))
    mark = AsyncMock(side_effect=lambda _request: order.append("attested"))
    with (
        patch.object(takeover_router.takeover, "redeem_ticket", AsyncMock(return_value=request)),
        patch.object(takeover_router.takeover, "close_request", close_request),
        patch.object(takeover_router.takeover, "mark_given_back", mark),
        patch.object(takeover_router, "serve_live_view", AsyncMock(return_value=outcome)),
    ):
        await takeover_live(socket, ticket="a-valid-ticket-0000")

    socket.accept.assert_awaited_once()
    assert mark.await_count == (1 if attested else 0)
    assert close_request.await_count == (1 if ends else 0)
    socket.send_json.assert_awaited_once_with({"type": "ended", "outcome": outcome})
    if attested:
        mark.assert_awaited_once_with(request)
        assert order == ["attested", "told"], "the answer that follows must find it written"
