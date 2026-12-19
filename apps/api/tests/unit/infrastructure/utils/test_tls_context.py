"""The shared HTTP/1.1 TLS context: one, verifying, and never handed to an HTTP/2 client."""

from __future__ import annotations

import ast
import ssl
from pathlib import Path

import pytest

from src.domains.telephony.client import ElevenLabsAgentsClient
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from src.infrastructure.utils.tls_context import shared_http1_tls_context

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"
DOOR = "shared_http1_tls_context"


def test_the_context_is_built_once_and_verifies() -> None:
    context = shared_http1_tls_context()
    assert context is shared_http1_tls_context()
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname is True


@pytest.mark.parametrize(
    "client",
    [FishAudioAgentsClient("k"), ElevenLabsAgentsClient("k")],
    ids=["fishaudio_agents", "elevenlabs_agents"],
)
def test_the_voice_agent_clients_build_on_the_shared_context(client: object) -> None:
    built = client._client()  # type: ignore[attr-defined]
    pool = built._transport._pool
    assert pool._ssl_context is shared_http1_tls_context()


def _http2_holders(source: str) -> list[int]:
    """Lines of a call passing ``http2=True`` beside the shared context."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        http2 = keywords.get("http2")
        verify = keywords.get("verify")
        if (
            isinstance(http2, ast.Constant)
            and http2.value is True
            and isinstance(verify, ast.Call)
            and isinstance(verify.func, ast.Name)
            and verify.func.id == DOOR
        ):
            lines.append(node.lineno)
    return lines


def test_the_guard_sees_an_http2_client_taking_the_shared_context() -> None:
    offending = f"httpx.AsyncClient(http2=True, verify={DOOR}())\n"
    assert _http2_holders(offending) == [1]
    assert _http2_holders(f"httpx.AsyncClient(verify={DOOR}())\n") == []


def _unverified_clients(source: str) -> list[int]:
    """Lines of an httpx client built with no ``verify=``: it loads the bundle again."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        func = node.func
        if func.attr not in ("AsyncClient", "Client"):
            continue
        if not (isinstance(func.value, ast.Name) and func.value.id == "httpx"):
            continue
        keywords = {keyword.arg: keyword.value for keyword in node.keywords}
        http2 = keywords.get("http2")
        if "verify" in keywords or (isinstance(http2, ast.Constant) and http2.value is True):
            continue
        lines.append(node.lineno)
    return lines


def test_the_guard_sees_a_client_built_without_the_shared_context() -> None:
    assert _unverified_clients("httpx.AsyncClient(timeout=5)\n") == [1]
    assert _unverified_clients(f"httpx.AsyncClient(timeout=5, verify={DOOR}())\n") == []
    # An HTTP/2 client builds its own context (the ALPN race above).
    assert _unverified_clients("httpx.AsyncClient(http2=True)\n") == []


def test_every_client_says_how_it_verifies() -> None:
    # Owner approval 2026-12-17: every client built per call takes the shared
    # context — about 7 ms of event loop each, up to 243 ms, saved. A client that
    # must verify otherwise (a local bridge's own certificate) says so with its
    # own ``verify=``.
    offenders = [
        f"{path.relative_to(SRC)}:{line}"
        for path in SRC.rglob("*.py")
        if "httpx" in (text := path.read_text(encoding="utf-8"))
        for line in _unverified_clients(text)
    ]
    assert offenders == []


def test_no_http2_client_takes_the_shared_context() -> None:
    # httpcore writes the ALPN protocols on the context at every connection: an
    # HTTP/2 holder would race every HTTP/1.1 one's handshake.
    offenders = [
        f"{path.relative_to(SRC)}:{line}"
        for path in SRC.rglob("*.py")
        if DOOR in (text := path.read_text(encoding="utf-8"))
        for line in _http2_holders(text)
    ]
    assert offenders == []
