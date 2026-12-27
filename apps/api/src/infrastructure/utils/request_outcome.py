"""Whether a failed HTTP request may have reached the server (ADR-221 amendment, S1).

One definition for every caller that decides whether to send a request again — the
model clients' relaunch policy (``infrastructure/llm``) and the connectors' retry
policy (``domains/connectors/clients/retry_policy.py``). ``httpcore`` retries exactly
these failures on its own: a connection that was refused, timed out while connecting,
or never got a pooled connection has not sent a byte of the request. Anything else —
a read timeout, a connection cut mid-answer — may have reached the server, which may
have acted.
"""

from __future__ import annotations

from collections.abc import Iterator

import httpx

#: Failures of a request that never reached the server: sending it again cannot act twice.
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)

#: The methods that request no change on the server (RFC 9110 § 9.2.1).
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def error_chain(error: BaseException) -> Iterator[BaseException]:
    """The error, then what caused it (``__cause__``, else ``__context__``), each once."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def answered_status(error: BaseException) -> tuple[int | None, str | None]:
    """The HTTP status ONE failure carries, and its server's retry hint, if any.

    Not a walk: the caller says how far a failure's chain is read. An ``httpx``
    response first — its ``x-should-retry`` header is the hint the vendor SDKs
    honour —, then the integer an SDK error exposes as ``status_code`` or ``code``
    (google-genai's ``ClientError`` says its status in ``code``).

    Args:
        error: One exception of a failure's chain.

    Returns:
        The status and the hint; ``(None, None)`` when this exception carries none.
    """
    response = getattr(error, "response", None)
    if isinstance(response, httpx.Response):
        return response.status_code, response.headers.get("x-should-retry")
    for attribute in ("status_code", "code"):
        status = getattr(error, attribute, None)
        if isinstance(status, int) and not isinstance(status, bool):
            return status, None
    return None, None


def never_reached_the_server(error: BaseException) -> bool:
    """Whether a failed attempt is known never to have reached the server.

    Args:
        error: What the attempt raised, possibly wrapped by an SDK or a client.

    Returns:
        True only for a connection that was refused, timed out while connecting, or
        never got a pooled connection — the request did not leave.
    """
    return any(isinstance(link, NOT_SENT) for link in error_chain(error))


def was_a_read(error: BaseException) -> bool:
    """Whether the failed request is known to have been a READ — a safe method acts on nothing.

    RFC 9110 § 9.2.1: ``GET``, ``HEAD`` and ``OPTIONS`` request no change on the
    server, so a read whose answer was lost left nothing behind it (measured in dev
    2026-12-16: a vendor cut the connection under a GET of an agent's version, and a
    Live opening was retained as if a write might have landed). A failure that names
    no request stays unknown.

    Args:
        error: What the request raised, possibly wrapped by an SDK or a client.

    Returns:
        True when an ``httpx`` failure in the chain carries a safe-method request.
    """
    for link in error_chain(error):
        if isinstance(link, httpx.RequestError):
            try:
                method = link.request.method
            except RuntimeError:  # an httpx error raised with no request attached
                continue
            if method.upper() in SAFE_METHODS:
                return True
    return False


def outcome_unknown(error: BaseException) -> bool:
    """Whether a failed request may still have been acted on by the server.

    Args:
        error: What the request raised, possibly wrapped by an SDK or a client.

    Returns:
        True for a timeout, or a transport failure once the request may have left.
        False for a request that never left, for a READ (a safe method acts on
        nothing, whatever became of its answer), and for an answer the server gave
        (an error status is an outcome).
    """
    if never_reached_the_server(error) or was_a_read(error):
        return False
    return any(
        isinstance(link, (TimeoutError, ConnectionError, httpx.TransportError))
        for link in error_chain(error)
    )
