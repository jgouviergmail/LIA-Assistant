"""A request to an MCP authorization server follows a redirect one checked hop at a time.

An authorization server may answer on another host than the one its metadata names (an apex
that redirects to ``www``, measured 2026-11-18): the door follows such a redirect, but every
hop is checked BEFORE it is contacted, the count is bounded, and a request carrying a body is
only resent where the redirect keeps its method. These tests drive the door with a real
``httpx`` client over a scripted network, so the oracle is what actually left the client.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from src.core.constants import MCP_OAUTH_MAX_REDIRECTS
from src.infrastructure.mcp import oauth_transport
from src.infrastructure.mcp.oauth_transport import (
    OAuthRedirection,
    OAuthRedirectRefused,
    RedirectRefusal,
    merge_redirections,
    redirections_from_metadata,
    redirections_to_metadata,
    send_following_redirects,
)

pytestmark = pytest.mark.unit

_ASKED = "https://vendor.example/token"
_CANONICAL = "https://www.vendor.example/token"

_Answer = Callable[[httpx.Request], httpx.Response]


class _Wire:
    """A scripted network: what each address answers, and what it received, in order."""

    def __init__(self, answers: dict[str, _Answer]) -> None:
        self.answers = answers
        self.seen: list[tuple[str, str, bytes]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.method, str(request.url), request.content))
        answer = self.answers.get(str(request.url))
        return answer(request) if answer else httpx.Response(404)

    @property
    def contacted(self) -> list[str]:
        """The addresses that received a request, in order."""
        return [url for _, url, _ in self.seen]


def _redirect(target: str | None, status: int = 308) -> _Answer:
    headers = {"Location": target} if target is not None else {}
    return lambda _request: httpx.Response(status, headers=headers)


def _document(payload: dict[str, object], status: int = 200) -> _Answer:
    return lambda _request: httpx.Response(status, json=payload)


class _Check:
    """An address check that says yes, and proves each hop was asked before it was contacted."""

    def __init__(self, wire: _Wire, refused: frozenset[str] = frozenset()) -> None:
        self._wire = wire
        self._refused = refused
        self.asked: list[str] = []

    async def __call__(self, url: str) -> bool:
        assert url not in self._wire.contacted, "a hop was contacted before it was checked"
        self.asked.append(url)
        return url not in self._refused


async def _get(wire: _Wire, url: str, check: _Check) -> httpx.Response:
    async with httpx.AsyncClient(transport=httpx.MockTransport(wire)) as client:
        response, _ = await send_following_redirects(
            lambda target: client.get(target), url, method="GET", is_safe=check, phase="test"
        )
        return response


async def _post(
    wire: _Wire, url: str, check: _Check
) -> tuple[httpx.Response, tuple[OAuthRedirection, ...]]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(wire)) as client:
        return await send_following_redirects(
            lambda target: client.post(target, data={"code": "one-time"}),
            url,
            method="POST",
            is_safe=check,
            phase="test",
        )


async def test_an_answer_that_is_no_redirect_is_returned_from_one_request() -> None:
    wire = _Wire({_ASKED: _document({"ok": True})})
    check = _Check(wire)

    response = await _get(wire, _ASKED, check)

    assert response.json() == {"ok": True}
    assert wire.contacted == [_ASKED]
    # The first address is the caller's to check: the door checks the hops it adds.
    assert check.asked == []


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
async def test_a_read_follows_any_redirect_to_its_checked_target(status: int) -> None:
    wire = _Wire({_ASKED: _redirect(_CANONICAL, status), _CANONICAL: _document({"issuer": "x"})})
    check = _Check(wire)

    response = await _get(wire, _ASKED, check)

    assert response.status_code == 200
    assert wire.contacted == [_ASKED, _CANONICAL]
    assert check.asked == [_CANONICAL]


@pytest.mark.parametrize("status", [307, 308])
async def test_a_request_with_a_body_is_resent_whole_where_the_method_is_kept(status: int) -> None:
    wire = _Wire({_ASKED: _redirect(_CANONICAL, status), _CANONICAL: _document({"ok": True})})

    response, redirections = await _post(wire, _ASKED, _Check(wire))

    assert response.status_code == 200
    first, second = wire.seen
    assert (first[0], second[0]) == ("POST", "POST")
    assert second[1] == _CANONICAL
    assert second[2] == first[2] != b""
    assert redirections == (OAuthRedirection("vendor.example", "www.vendor.example"),)


@pytest.mark.parametrize("status", [301, 302, 303])
async def test_a_request_with_a_body_never_follows_a_redirect_that_drops_the_method(
    status: int,
) -> None:
    wire = _Wire({_ASKED: _redirect(_CANONICAL, status), _CANONICAL: _document({"ok": True})})

    with pytest.raises(OAuthRedirectRefused) as refusal:
        await _post(wire, _ASKED, _Check(wire))

    assert refusal.value.reason is RedirectRefusal.METHOD_NOT_KEPT
    assert wire.contacted == [_ASKED]


async def test_a_target_the_check_refuses_is_never_contacted() -> None:
    wire = _Wire({_ASKED: _redirect(_CANONICAL), _CANONICAL: _document({"ok": True})})

    with pytest.raises(OAuthRedirectRefused) as refusal:
        await _post(wire, _ASKED, _Check(wire, refused=frozenset({_CANONICAL})))

    assert refusal.value.reason is RedirectRefusal.UNSAFE_TARGET
    assert wire.contacted == [_ASKED]


async def test_a_redirect_that_names_no_target_is_refused() -> None:
    wire = _Wire({_ASKED: _redirect(None)})

    with pytest.raises(OAuthRedirectRefused) as refusal:
        await _get(wire, _ASKED, _Check(wire))

    assert refusal.value.reason is RedirectRefusal.NO_LOCATION


async def test_a_chain_longer_than_the_published_bound_is_refused() -> None:
    def hop(index: int) -> str:
        return f"https://vendor.example/hop/{index}"

    # Three hops more than the bound: the refusal is the bound's, not the chain's end.
    wire = _Wire({hop(i): _redirect(hop(i + 1)) for i in range(MCP_OAUTH_MAX_REDIRECTS + 3)})

    with pytest.raises(OAuthRedirectRefused) as refusal:
        await _get(wire, hop(0), _Check(wire))

    assert refusal.value.reason is RedirectRefusal.TOO_MANY_HOPS
    # The first request, then exactly the bound of followed hops.
    assert len(wire.seen) == MCP_OAUTH_MAX_REDIRECTS + 1


async def test_a_relative_target_stays_on_its_host_and_names_no_other_host() -> None:
    moved = "https://vendor.example/oauth/token"
    wire = _Wire({_ASKED: _redirect("/oauth/token"), moved: _document({"ok": True})})

    response, redirections = await _post(wire, _ASKED, _Check(wire))

    assert response.status_code == 200
    assert wire.contacted == [_ASKED, moved]
    assert redirections == ()


async def test_every_host_of_a_chain_is_named_once() -> None:
    middle = "https://login.vendor.example/token"
    wire = _Wire(
        {
            _ASKED: _redirect(middle),
            middle: _redirect(_CANONICAL),
            _CANONICAL: _document({"ok": True}),
        }
    )

    _, redirections = await _post(wire, _ASKED, _Check(wire))

    assert redirections == (
        OAuthRedirection("vendor.example", "login.vendor.example"),
        OAuthRedirection("login.vendor.example", "www.vendor.example"),
    )


def _clients_following_redirects_themselves(source: str) -> list[int]:
    """Lines where a call lets its client follow redirects (anything but a literal ``False``)."""
    return [
        keyword.value.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == "follow_redirects"
        and not (isinstance(keyword.value, ast.Constant) and keyword.value.value is False)
    ]


def test_the_guard_sees_a_client_that_follows_redirects_itself() -> None:
    """The guard is proven on what it must refuse, a non-literal value included."""
    assert _clients_following_redirects_themselves("httpx.AsyncClient(follow_redirects=True)")
    assert _clients_following_redirects_themselves("client.get(url, follow_redirects=flag)")
    assert not _clients_following_redirects_themselves("httpx.AsyncClient(follow_redirects=False)")


def test_no_mcp_client_follows_a_redirect_past_the_door() -> None:
    """A client that follows redirects itself contacts a hop nobody checked.

    Every request of the MCP stack is sent by a client that follows none: the OAuth calls
    go through ``send_following_redirects``, the MCP connection through the SDK's
    same-origin rule (``user_pool.py``).
    """
    stack = Path(oauth_transport.__file__).parent
    modules = sorted(stack.glob("*.py"))
    assert len(modules) > 10, "the MCP stack moved: update this guard"

    offenders = {
        module.name: lines
        for module in modules
        if (lines := _clients_following_redirects_themselves(module.read_text(encoding="utf-8")))
    }

    assert offenders == {}


def test_redirections_survive_the_metadata_they_are_stored_in() -> None:
    recorded = (
        OAuthRedirection("vendor.example", "www.vendor.example"),
        OAuthRedirection("auth.vendor.example", "login.vendor.example"),
    )

    assert redirections_from_metadata({"redirections": redirections_to_metadata(recorded)}) == (
        recorded
    )


@pytest.mark.parametrize(
    "stored",
    [
        None,
        {},
        {"redirections": "vendor.example"},
        {"redirections": [{"asked_host": "vendor.example"}, 7, {"contacted_host": ""}]},
    ],
)
def test_metadata_that_holds_no_readable_redirection_gives_none(stored: object) -> None:
    assert redirections_from_metadata(stored) == ()


def test_merging_keeps_the_first_mention_of_each_redirection() -> None:
    first = OAuthRedirection("vendor.example", "www.vendor.example")
    second = OAuthRedirection("auth.vendor.example", "login.vendor.example")

    assert merge_redirections((first,), (second, first)) == (first, second)
