"""The one door for a request LIA sends to an MCP authorization server.

An authorization server may answer on another host than the one its metadata names. The
production case (2026-11-18): a server whose protected-resource document named the apex as
its authorization server, where every address — the metadata, the client registration, the
token endpoint — answered ``308`` to ``www``. A client that follows no redirect could not
discover it, register with it, exchange a code or refresh a token.

The door follows such a redirect by hand, never through the client:

- every hop is checked BEFORE it is contacted, by the same address check the first request
  passed (SEC-008): a redirect is an address the server chose;
- the count is bounded (``MCP_OAUTH_MAX_REDIRECTS``);
- a request that carries a body is resent only where the redirect keeps its method (307,
  308). A 301, 302 or 303 would turn the authorization code or the refresh token into a
  ``GET``: it is refused, never rewritten;
- a hop that leaves the host is NAMED (``OAuthRedirection``), so the person is told which
  other host their authorization goes through.

The MCP connection itself stays under its own, stricter rule: it never leaves the origin of
the registered endpoint (``user_pool.py``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from itertools import chain
from typing import Final, Literal, NoReturn
from urllib.parse import urldefrag, urljoin

import httpx
import structlog

from src.core.constants import MCP_OAUTH_MAX_REDIRECTS
from src.infrastructure.observability.log_facts import url_host

logger = structlog.get_logger(__name__)

#: Under which key a server's cached OAuth metadata keeps the redirections it crossed.
REDIRECTIONS_KEY: Final = "redirections"

_ASKED_HOST: Final = "asked_host"
_CONTACTED_HOST: Final = "contacted_host"
_REDIRECTS: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
#: The redirects that resend a request as it was sent, body included (RFC 9110 §15.4).
_REDIRECTS_KEEPING_THE_METHOD: Final[frozenset[int]] = frozenset({307, 308})


class RedirectRefusal(StrEnum):
    """Why a redirect was not followed."""

    #: The redirect would resend a request with a body as a ``GET``.
    METHOD_NOT_KEPT = "method_not_kept"
    #: The redirect names no address, or one that cannot be read.
    NO_LOCATION = "no_location"
    #: The address check refused the target (not HTTPS, or not a public host).
    UNSAFE_TARGET = "unsafe_target"
    #: The chain is longer than ``MCP_OAUTH_MAX_REDIRECTS``.
    TOO_MANY_HOPS = "too_many_hops"


class OAuthRedirectRefused(Exception):
    """A redirect the door did not follow: its target was not contacted."""

    def __init__(self, reason: RedirectRefusal) -> None:
        """Name the refusal.

        Args:
            reason: Why the redirect was not followed.
        """
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class OAuthRedirection:
    """A hop that left its host: the host that was asked, and the one that was contacted."""

    asked_host: str
    contacted_host: str


def merge_redirections(
    *groups: Iterable[OAuthRedirection],
) -> tuple[OAuthRedirection, ...]:
    """Every redirection of the groups, each said once, in the order first met.

    Args:
        *groups: Redirections recorded at different moments of a flow.

    Returns:
        The distinct redirections.
    """
    return tuple(dict.fromkeys(chain.from_iterable(groups)))


def redirections_to_metadata(redirections: Iterable[OAuthRedirection]) -> list[dict[str, str]]:
    """How redirections are stored in a server's cached OAuth metadata.

    Args:
        redirections: The redirections to store.

    Returns:
        A JSON list, read back by :func:`redirections_from_metadata`.
    """
    return [
        {_ASKED_HOST: redirection.asked_host, _CONTACTED_HOST: redirection.contacted_host}
        for redirection in redirections
    ]


def redirections_from_metadata(metadata: object) -> tuple[OAuthRedirection, ...]:
    """The redirections a server's cached OAuth metadata holds.

    Args:
        metadata: The stored ``oauth_metadata`` (any shape the column ever held).

    Returns:
        The readable redirections; none when the metadata holds none.
    """
    stored = metadata.get(REDIRECTIONS_KEY) if isinstance(metadata, Mapping) else None
    if not isinstance(stored, list):
        return ()
    found: list[OAuthRedirection] = []
    for item in stored:
        if not isinstance(item, Mapping):
            continue
        asked, contacted = item.get(_ASKED_HOST), item.get(_CONTACTED_HOST)
        if isinstance(asked, str) and asked and isinstance(contacted, str) and contacted:
            found.append(OAuthRedirection(asked, contacted))
    return merge_redirections(found)


def _refuse(reason: RedirectRefusal, *, phase: str, asked: str, target: str | None) -> NoReturn:
    """Log a refused redirect by its facts (hosts, never an address) and raise it.

    Args:
        reason: Why the redirect is not followed.
        phase: Which step of the flow this is.
        asked: The address that answered with the redirect.
        target: The address the redirect names, when it names one.

    Raises:
        OAuthRedirectRefused: Always.
    """
    logger.warning(
        "mcp_oauth_redirect_refused",
        phase=phase,
        reason=reason.value,
        asked_host=url_host(asked) or "unparseable",
        target_host=url_host(target) or "unparseable",
    )
    raise OAuthRedirectRefused(reason)


def _target_of(current: str, response: httpx.Response) -> str | None:
    """The absolute address a redirect names, or ``None`` when it names none it can be sent to."""
    location = response.headers.get("location")
    if not isinstance(location, str) or not location.strip():
        return None
    try:
        target = urldefrag(urljoin(current, location.strip())).url
    except ValueError:
        return None
    return target if url_host(target) else None


async def send_following_redirects(
    send: Callable[[str], Awaitable[httpx.Response]],
    url: str,
    *,
    method: Literal["GET", "POST"],
    is_safe: Callable[[str], Awaitable[bool]],
    phase: str,
) -> tuple[httpx.Response, tuple[OAuthRedirection, ...]]:
    """Send one request to an authorization server, following its redirects one checked hop at a time.

    The caller checks ``url`` itself, as it did before this door existed; the door checks every
    address a redirect adds, before contacting it.

    Args:
        send: Sends the request to an address with a client that follows NO redirect, and
            returns the answer. It is called once per hop with the same request.
        url: The address the request is for, already checked by the caller.
        method: ``POST`` for a request carrying a body, which only a 307 or a 308 may resend.
        is_safe: The address check a hop must pass before it is contacted.
        phase: Which step of the flow this is, for the log.

    Returns:
        The first answer that is not a redirect, and the hops that left their host, in order.

    Raises:
        OAuthRedirectRefused: A redirect was not followed; its target received nothing.
        httpx.HTTPError: The request itself failed.
    """
    current = url
    followed = 0
    crossed: list[OAuthRedirection] = []
    while True:
        response = await send(current)
        if response.status_code not in _REDIRECTS:
            return response, tuple(crossed)
        target = _target_of(current, response)
        if method == "POST" and response.status_code not in _REDIRECTS_KEEPING_THE_METHOD:
            _refuse(RedirectRefusal.METHOD_NOT_KEPT, phase=phase, asked=current, target=target)
        if target is None:
            _refuse(RedirectRefusal.NO_LOCATION, phase=phase, asked=current, target=None)
        if followed == MCP_OAUTH_MAX_REDIRECTS:
            _refuse(RedirectRefusal.TOO_MANY_HOPS, phase=phase, asked=current, target=target)
        if not await is_safe(target):
            _refuse(RedirectRefusal.UNSAFE_TARGET, phase=phase, asked=current, target=target)
        asked_host, contacted_host = url_host(current) or "", url_host(target) or ""
        logger.info(
            "mcp_oauth_redirect_followed",
            phase=phase,
            status=response.status_code,
            asked_host=asked_host,
            contacted_host=contacted_host,
        )
        followed += 1
        if asked_host != contacted_host:
            crossed.append(OAuthRedirection(asked_host, contacted_host))
        current = target
