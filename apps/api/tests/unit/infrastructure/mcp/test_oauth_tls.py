"""Native TLS verifies each logical OAuth origin, including hosts sharing one address."""

import select
import socket
import ssl
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import UrlValidationResult, pinned_stream

pytestmark = pytest.mark.unit


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format: str, *args: object) -> None:
        """Keep synthetic requests out of the test runner's stderr."""


def _tls_contexts(
    tmp_path: Path, hostname: str
) -> tuple[ssl.SSLContext, ssl.SSLContext, list[str | None]]:
    """Trust one synthetic hostname, independently for the origin and proxy."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_file = tmp_path / f"{hostname}.certificate.pem"
    key_file = tmp_path / f"{hostname}.key.pem"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert_file, key_file)
    names: list[str | None] = []

    def record_name(
        connection: ssl.SSLSocket | ssl.SSLObject, name: str | None, context: object
    ) -> None:
        names.append(name)

    server_context.set_servername_callback(record_name)
    return server_context, ssl.create_default_context(cafile=cert_file), names


@pytest.fixture
def tls_origin(tmp_path: Path) -> Iterator[tuple[int, ssl.SSLContext, list[str | None]]]:
    """Serve a certificate for first.example ONLY, trusted by this test's client."""
    server_context, client_context, names = _tls_contexts(tmp_path, "first.example")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.socket = server_context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, client_context, names
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


async def test_a_shared_address_never_reuses_another_origins_verified_tls_session(
    tls_origin: tuple[int, ssl.SSLContext, list[str | None]],
) -> None:
    """Keep same-origin pooling, but a different host must prove its certificate."""
    port, context, names = tls_origin

    async with PinnedAsyncClient(verify=context, trust_env=False) as client:
        for _ in range(2):
            response = await _checked_get(client, f"https://first.example:{port}/token")
            assert response.status_code == 200
        assert names == ["first.example"], "Same-origin keepalive must remain effective"
        with pytest.raises(httpx.ConnectError):
            await _checked_get(client, f"https://second.example:{port}/token")
    assert names == ["first.example", "second.example"]


@contextmanager
def _proxy(
    port: int,
    targets: list[str],
    *,
    tls: ssl.SSLContext | None = None,
    authorization: list[str | None] | None = None,
    address: str = "127.0.0.1",
) -> Iterator[str]:
    """Tunnel bytes to the one local TLS fixture; no external destination exists."""

    class Tunnel(_Handler):
        def do_CONNECT(self) -> None:
            targets.append(self.path)
            if authorization is not None:
                authorization.append(self.headers.get("Proxy-Authorization"))
            authority = f"[{address}]" if ":" in address else address
            if self.path != f"{authority}:{port}":
                self.send_error(403)
                return
            with socket.create_connection(("127.0.0.1", port), timeout=5) as upstream:
                self.send_response(200)
                self.end_headers()
                self.wfile.flush()
                # The TLS refusal closes either end; that shutdown is expected.
                with suppress(ConnectionError, OSError):
                    while True:
                        readable, _, _ = select.select([self.connection, upstream], [], [], 5)
                        if not readable:
                            return
                        for source in readable:
                            data = source.recv(65536)
                            if not data:
                                return
                            destination = upstream if source is self.connection else self.connection
                            destination.sendall(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Tunnel)
    if tls is not None:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield (
            f"https://localhost:{server.server_port}"
            if tls
            else f"http://127.0.0.1:{server.server_port}"
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


@pytest.mark.parametrize("address", ["127.0.0.1", "::1"])
async def test_proxy_connect_pins_the_address_but_tls_authenticates_the_hostname(
    tls_origin: tuple[int, ssl.SSLContext, list[str | None]],
    address: str,
) -> None:
    port, context, names = tls_origin

    targets: list[str] = []
    with _proxy(port, targets, address=address) as proxy:
        async with PinnedAsyncClient(verify=context, proxy=proxy, trust_env=False) as client:
            response = await _checked_get(client, f"https://first.example:{port}/token", address)
            assert response.status_code == 200
    authority = f"[{address}]" if ":" in address else address
    assert targets == [f"{authority}:{port}"]
    assert names == ["first.example"]


async def test_https_proxy_and_destination_each_verify_their_own_certificate(
    tls_origin: tuple[int, ssl.SSLContext, list[str | None]], tmp_path: Path
) -> None:
    port, context, names = tls_origin
    server_context, proxy_context, proxy_names = _tls_contexts(tmp_path, "localhost")
    targets: list[str] = []
    authorization: list[str | None] = []
    with _proxy(port, targets, tls=server_context, authorization=authorization) as proxy:
        proxy_config = httpx.Proxy(proxy, ssl_context=proxy_context, auth=("review", "synthetic"))
        async with PinnedAsyncClient(verify=context, proxy=proxy_config, trust_env=False) as client:
            for _ in range(2):
                assert (
                    await _checked_get(client, f"https://first.example:{port}/token")
                ).is_success
            with pytest.raises(httpx.ConnectError):
                await _checked_get(client, f"https://second.example:{port}/token")
    assert targets == [f"127.0.0.1:{port}"] * 2
    assert names == ["first.example", "second.example"]
    assert proxy_names == ["localhost"] * 2
    assert authorization == ["Basic cmV2aWV3OnN5bnRoZXRpYw=="] * 2


async def test_no_proxy_matches_the_logical_hostname_before_the_address_is_substituted(
    tls_origin: tuple[int, ssl.SSLContext, list[str | None]], monkeypatch: pytest.MonkeyPatch
) -> None:
    port, context, names = tls_origin
    targets: list[str] = []
    with _proxy(port, targets) as proxy:
        monkeypatch.setenv("HTTPS_PROXY", proxy)
        monkeypatch.setenv("NO_PROXY", "first.example")
        async with PinnedAsyncClient(verify=context) as client:
            assert (await _checked_get(client, f"https://first.example:{port}/token")).is_success
    assert names == ["first.example"]
    assert targets == []


async def _checked_get(
    client: PinnedAsyncClient, url: str, address: str = "127.0.0.1"
) -> httpx.Response:
    """Replace address admission alone; TCP, TLS and both HTTP libraries remain native."""
    verdict = UrlValidationResult(valid=True, url=url, resolved_ips=(address,))
    async with pinned_stream(client, "GET", verdict) as response:
        await response.aread()
        return response
