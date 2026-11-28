"""What an MCP token endpoint answered: JSON or a form, never its body in a log.

Moved from ``test_oauth_flow.py`` with the parser (``oauth_token_response``, 2026-11-25).
"""

import httpx
import pytest
from structlog.testing import capture_logs

from src.infrastructure.mcp import oauth_token_response
from src.infrastructure.mcp.oauth_token_response import parse_token_response
from tests.support.structlog_capture import fresh_module_logger


@pytest.fixture(autouse=True)
def _fresh_module_logger():
    """Keep `capture_logs` reliable under xdist — see `tests/support`."""
    yield from fresh_module_logger(oauth_token_response)


class TestParseTokenResponse:
    """Test parse_token_response() JSON and form-urlencoded parsing."""

    def test_json_content_type(self):
        """Standard JSON response parses correctly."""
        resp = httpx.Response(
            200,
            json={"access_token": "gho_abc", "token_type": "bearer", "scope": "repo"},
            headers={"content-type": "application/json"},
        )
        tokens = parse_token_response(resp)
        assert tokens["access_token"] == "gho_abc"
        assert tokens["token_type"] == "bearer"

    def test_json_without_content_type(self):
        """JSON response without proper Content-Type still parses."""
        resp = httpx.Response(
            200,
            content=b'{"access_token": "tok_123", "token_type": "bearer"}',
            headers={"content-type": "text/plain"},
        )
        tokens = parse_token_response(resp)
        assert tokens["access_token"] == "tok_123"

    def test_form_urlencoded_github_style(self):
        """GitHub-style form-urlencoded response parses correctly."""
        resp = httpx.Response(
            200,
            content=b"access_token=gho_xyz&token_type=bearer&scope=repo%2Cuser",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        tokens = parse_token_response(resp)
        assert tokens["access_token"] == "gho_xyz"
        assert tokens["token_type"] == "bearer"
        assert tokens["scope"] == "repo,user"

    def test_form_urlencoded_with_empty_values(self):
        """Form-urlencoded with empty scope still parses."""
        resp = httpx.Response(
            200,
            content=b"access_token=abc&token_type=bearer&scope=",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        tokens = parse_token_response(resp)
        assert tokens["access_token"] == "abc"
        assert tokens["scope"] == ""

    def test_unparseable_response_raises(self):
        """Completely unparseable response raises ValueError."""
        resp = httpx.Response(
            200,
            content=b"<html>Error</html>",
            headers={"content-type": "text/html"},
        )
        with pytest.raises(ValueError, match="unparseable response"):
            parse_token_response(resp)


class TestNoProviderBodyReachesLogs:
    """SEC-030: an MCP authorization server's response body must never be logged.

    The body is third-party text: it can carry a code, a token, PII, or CRLF
    injection, and a generic PII filter cannot reliably sanitise opaque vendor
    content. These tests assert absence, which is the only assertion that
    actually protects the log stream.
    """

    _SENTINEL = "SENTINEL-c0de-and-t0ken-in-body"

    def test_unparseable_response_does_not_log_the_body(self):
        """The unparseable-response error logs size, never content."""
        resp = httpx.Response(
            200,
            content=f"<html>{self._SENTINEL}</html>".encode(),
            headers={"content-type": "text/html"},
        )

        with capture_logs() as logs:
            with pytest.raises(ValueError):
                parse_token_response(resp)

        assert logs, "the failure path must still emit a diagnostic event"
        serialized = repr(logs)
        assert self._SENTINEL not in serialized
        assert any(
            entry.get("body_bytes") for entry in logs
        ), "size must remain observable so an operator can still triage"
