"""``lia-ops-get``: one GET to a service on the host's loopback, and nothing else.

A general HTTP client is never read-allowed: it reaches anywhere and sends
anything. The monitoring stack listens on the host's loopback, and reading it
is what an operations task needs — so the kit has a helper that can do only
that: this host, one port, one path, a bounded answer, no redirect followed.
"""

from __future__ import annotations

import io
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from lia_ops import get

pytestmark = pytest.mark.unit


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the base class names it
        if self.path == "/elsewhere":
            self.send_response(302)
            self.send_header("Location", "http://example.org/")
            self.end_headers()
            return
        if self.path == "/missing":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"no such series")
            return
        body = b"x" * 500_000 if self.path == "/big" else f"path={self.path}".encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        return


@pytest.fixture(scope="module")
def port() -> Iterator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def _get(*words: str) -> tuple[int, str]:
    out = io.StringIO()
    return get.main(list(words), stdout=out), out.getvalue()


class TestReadingALoopbackService:
    def test_the_body_is_printed(self, port: int) -> None:
        status, text = _get(str(port), "/api/v1/query?query=up")

        assert status == 0 and text.strip() == "path=/api/v1/query?query=up"

    def test_a_refusal_of_the_service_is_said_with_its_status(self, port: int) -> None:
        status, text = _get(str(port), "/missing")

        assert status == 1 and text.startswith("HTTP 404") and "no such series" in text

    def test_a_redirect_is_never_followed(self, port: int) -> None:
        """It would lead off the host."""
        status, text = _get(str(port), "/elsewhere")

        assert status == 1 and text.startswith("HTTP 302")

    def test_a_long_answer_is_cut_and_the_cut_is_stated(self, port: int) -> None:
        status, text = _get(str(port), "/big")

        assert status == 0
        assert text.count("x") == get.MAX_BYTES
        assert f"cut at {get.MAX_BYTES} bytes" in text

    def test_nothing_listening_is_said(self) -> None:
        status, text = _get("1", "/")

        assert status == 1 and text.startswith("no answer from 127.0.0.1:1")


class TestItReachesNothingElse:
    @pytest.mark.parametrize(
        "words",
        [
            [],
            ["9090"],
            ["9090", "/a", "extra"],
            ["0", "/"],
            ["65536", "/"],
            ["http", "/"],
            ["9090", "metrics"],
            ["9090", "http://example.org/"],
            ["9090", "/a b"],
            ["9090", "/a\r\nHost: example.org"],
            ["9090@example.org", "/"],
            ["9090", "/" + "a" * 2001],
        ],
    )
    def test_anything_but_a_port_and_a_path_is_refused(self, words: list[str]) -> None:
        status, text = _get(*words)

        assert status == 2 and text.startswith("usage: lia-ops-get <port> <path>")

    @pytest.mark.parametrize(
        "path",
        [
            "/ingester/shutdown",
            "/shutdown",
            "/flush",
            "/-/quit",
            "/-/reload",
            "/alerts/publish?message=x",
            "/alerts/trigger",
            "/ingester/shutdown/",
            "/Ingester/Shutdown?flush=true",
        ],
    )
    def test_a_path_that_makes_a_service_act_is_not_a_read(self, port: int, path: str) -> None:
        """The helper runs with no confirmation: it reads. The log and trace stores of the
        monitoring stack stop or flush on a plain GET of these paths, and nothing was sent."""
        status, text = _get(str(port), path)

        assert status == 2 and "only reads" in text
        assert "path=" not in text, "the request was sent"

    @pytest.mark.parametrize(
        "path",
        ["/api/v1/query?query=shutdown", "/loki/api/v1/labels", "/flushed", "/ready", "/-/healthy"],
    )
    def test_a_read_that_only_names_such_a_word_is_still_a_read(self, port: int, path: str) -> None:
        status, _ = _get(str(port), path)

        assert status == 0
