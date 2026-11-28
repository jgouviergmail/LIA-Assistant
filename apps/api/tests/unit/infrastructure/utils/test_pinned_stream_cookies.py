"""A cookie no header can carry never stops the next pinned hop (ADR-326).

Measured on production on 2026-11-20 (05:21 UTC): a news site answered the
first hop of a redirect chain with a ``Set-Cookie`` whose value held an ``é`` —
RFC 6265 §4.1.1 admits US-ASCII alone in a cookie. httpx kept it in the
client's jar and, building the NEXT hop, froze the request headers' encoding as
ASCII (``_CookieCompatRequest`` reads them as a dict) before adding ``Cookie:``:
``UnicodeEncodeError: 'ascii' codec can't encode character '\\xe9' in position
55``, raised by ``client.build_request`` inside :func:`pinned_stream`, past
every handler of the web-fetch tool, which failed the whole read.

A pinned hop drops what it could not send and says how many; every cookie a
header can carry still travels, so a site that sets its session on a redirect
keeps working.
"""

import httpx
import structlog

from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import UrlValidationResult, pinned_stream

ADDRESS = "93.184.216.34"
UNSENDABLE = "consent=café; Path=/".encode()


def _verdict(url: str) -> UrlValidationResult:
    return UrlValidationResult(valid=True, url=url, resolved_ips=(ADDRESS,))


def _redirect_then_page(seen: list[httpx.Request]) -> httpx.MockTransport:
    """Hop 1 sets a valid and an unsendable cookie and redirects; hop 2 answers."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(
                302,
                headers=[
                    (b"location", b"https://example.com/next"),
                    (b"set-cookie", UNSENDABLE),
                    (b"set-cookie", b"session=abc123; Path=/"),
                ],
            )
        return httpx.Response(200, content=b"<html>ok</html>")

    return httpx.MockTransport(handler)


class TestUnsendableCookie:
    """The redirect chain of 2026-11-20, replayed hop by hop as the web-fetch tool walks it."""

    async def test_the_next_hop_is_requested_and_carries_only_the_cookies_a_header_can_hold(
        self,
    ) -> None:
        seen: list[httpx.Request] = []
        async with PinnedAsyncClient(transport=_redirect_then_page(seen)) as client:
            async with pinned_stream(client, "GET", _verdict("https://example.com/start")) as first:
                assert first.status_code == 302
            async with pinned_stream(client, "GET", _verdict("https://example.com/next")) as second:
                assert second.status_code == 200
                assert await second.aread() == b"<html>ok</html>"

        assert len(seen) == 2
        assert seen[1].headers.get("cookie") == "session=abc123"

    async def test_the_drop_is_said_by_its_count_and_host_never_by_the_cookie(self) -> None:
        seen: list[httpx.Request] = []
        async with PinnedAsyncClient(transport=_redirect_then_page(seen)) as client:
            with structlog.testing.capture_logs() as captured:
                async with pinned_stream(client, "GET", _verdict("https://example.com/start")):
                    pass
                async with pinned_stream(client, "GET", _verdict("https://example.com/next")):
                    pass

        drops = [entry for entry in captured if entry["event"] == "pinned_fetch_cookies_dropped"]
        assert drops == [
            {
                "event": "pinned_fetch_cookies_dropped",
                "log_level": "info",
                "url_host": "example.com",
                "dropped": 1,
            }
        ]

    async def test_a_jar_holding_only_sendable_cookies_is_left_untouched(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, headers=[(b"set-cookie", b"session=abc123; Path=/")])

        async with PinnedAsyncClient(transport=httpx.MockTransport(handler)) as client:
            for _ in range(2):
                with structlog.testing.capture_logs() as captured:
                    async with pinned_stream(client, "GET", _verdict("https://example.com/a")):
                        pass
                assert not [e for e in captured if e["event"] == "pinned_fetch_cookies_dropped"]
            assert [cookie.name for cookie in client.cookies.jar] == ["session"]

        assert seen[1].headers.get("cookie") == "session=abc123"
