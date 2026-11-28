"""Remove provider cookies HTTPX cannot encode, before it constructs a redirect."""

from http.cookiejar import Cookie

import httpx
import structlog

from src.infrastructure.observability.log_facts import url_host

logger = structlog.get_logger(__name__)


def _sendable(cookie: Cookie) -> bool:
    """Whether a ``Cookie:`` header can carry this cookie: every string it may quote is ASCII.

    RFC 6265 §4.1.1 admits US-ASCII alone in a cookie; a server that sends
    anything else is answered by no header httpx can build.
    """
    return all(
        part is None or part.isascii()
        for part in (cookie.name, cookie.value, cookie.path, cookie.domain, cookie.port)
    )


def drop_unsendable_cookies(cookies: httpx.Cookies, logical_url: str) -> None:
    """Remove from the client's jar every cookie no request header can carry, and count them.

    httpx keeps a cookie a server set whatever its characters, then fails to
    build every later request of that client: it reads the request headers as
    ASCII before it adds ``Cookie:`` — measured on production on 2026-11-20, a
    redirect chain's second hop died on ``UnicodeEncodeError`` (an ``é`` in a
    news site's consent cookie). Every cookie a header can carry still travels.
    The drop is logged with its count and the host of the hop it was about to
    be sent to (not the host that set it), never a cookie's name or value.
    """
    jar = cookies.jar
    unsendable = [cookie for cookie in jar if not _sendable(cookie)]
    for cookie in unsendable:
        jar.clear(cookie.domain, cookie.path, cookie.name)
    if unsendable:
        logger.info(
            "pinned_fetch_cookies_dropped", url_host=url_host(logical_url), dropped=len(unsendable)
        )
