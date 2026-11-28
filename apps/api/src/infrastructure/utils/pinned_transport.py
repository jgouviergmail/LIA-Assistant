"""HTTPX transport preserving logical TLS identity when a checked hop uses an IP.

HTTPX keeps URL-based proxy selection and cookies. The transport alone substitutes
the checked address. HTTPcore's public network-backend seam preserves the origin
name through both direct TLS and CONNECT (including a separately verified HTTPS
proxy). Its installed HTTPX adapter exposes that backend through its owned pool;
native TLS/proxy tests hold this version-specific integration to its contract.
"""

from __future__ import annotations

import asyncio
import ssl
from collections import OrderedDict
from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable, Iterable
from typing import TYPE_CHECKING

import httpcore
import httpx
from httpx._config import DEFAULT_LIMITS
from httpx._transports.default import AsyncResponseStream, map_httpcore_exceptions

from src.infrastructure.utils.http_cookies import drop_unsendable_cookies

if TYPE_CHECKING:
    from httpx._types import CertTypes

PINNED_ADDRESS_EXTENSION = "lia_pinned_address"


class _IdentityStream(httpcore.AsyncNetworkStream):
    """Keep the proxy's TLS name separate from the tunnel destination's name."""

    def __init__(self, stream: httpcore.AsyncNetworkStream, origin: str, proxy: str | None) -> None:
        self._stream = stream
        self._origin = origin
        self._proxy = proxy

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return await self._stream.read(max_bytes, timeout)

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        await self._stream.write(buffer, timeout)

    async def aclose(self) -> None:
        await self._stream.aclose()

    async def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.AsyncNetworkStream:
        name = self._proxy if self._proxy is not None else self._origin
        stream = await self._stream.start_tls(ssl_context, name, timeout)
        return _IdentityStream(stream, self._origin, None)

    def get_extra_info(self, info: str) -> object:
        return self._stream.get_extra_info(info)


class _IdentityBackend(httpcore.AsyncNetworkBackend):
    def __init__(
        self, backend: httpcore.AsyncNetworkBackend, origin: str, proxy: str | None
    ) -> None:
        self._backend = backend
        self._origin = origin
        self._proxy = proxy

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        stream = await self._backend.connect_tcp(host, port, timeout, local_address, socket_options)
        return _IdentityStream(stream, self._origin, self._proxy)

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        stream = await self._backend.connect_unix_socket(path, timeout, socket_options)
        return _IdentityStream(stream, self._origin, self._proxy)

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)


class _ReleasedStream(httpx.AsyncByteStream):
    """Hold a request slot until the response has actually closed."""

    def __init__(
        self, stream: httpx.AsyncByteStream, release: Callable[[], Awaitable[None]]
    ) -> None:
        self._stream = stream
        self._release = release
        self._closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for part in self._stream:
            yield part

    async def aclose(self) -> None:
        if not self._closed:
            self._closed = True
            try:
                await self._stream.aclose()
            finally:
                await self._release()


class _OriginRouter(httpx.AsyncBaseTransport):
    """One bounded cache of origin pools; an in-flight pool is never evicted."""

    def __init__(
        self,
        factory: Callable[[str], httpx.AsyncBaseTransport],
        limits: httpx.Limits,
        *,
        shared_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._factory = factory
        # An injected transport owns its own routing/pooling policy. It belongs
        # to this client once, never to several evictable origin entries.
        self._shared_transport = shared_transport
        self._maximum = limits.max_keepalive_connections if shared_transport is None else None
        self._pools: OrderedDict[str, httpx.AsyncBaseTransport] = OrderedDict()
        if shared_transport is not None:
            self._pools[""] = shared_transport
        self._active: dict[str, int] = {}
        self._slots = asyncio.Semaphore(limits.max_connections) if limits.max_connections else None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self._slots is not None:
            timeout = request.extensions.get("timeout", {}).get("pool")
            try:
                async with asyncio.timeout(timeout):
                    await self._slots.acquire()
            except TimeoutError as error:
                raise httpx.PoolTimeout(
                    "Pinned HTTP request capacity reached", request=request
                ) from error
        origin = (
            str(request.url.copy_with(path="/", query=None, fragment=None))
            if self._shared_transport is None
            else ""
        )
        try:
            transport = self._pools.get(origin)
            if transport is None:
                transport = self._shared_transport or self._factory(
                    request.url.raw_host.decode("ascii")
                )
                self._pools[origin] = transport
            self._pools.move_to_end(origin)
            self._active[origin] = self._active.get(origin, 0) + 1
            await self._trim()
            address = request.extensions.get(PINNED_ADDRESS_EXTENSION)
            wire = request
            if isinstance(address, str):
                wire = httpx.Request(
                    request.method,
                    request.url.copy_with(host=address),
                    headers=request.headers,
                    stream=request.stream,
                    extensions=request.extensions,
                )
            response = await transport.handle_async_request(wire)
            assert isinstance(response.stream, httpx.AsyncByteStream)
        except BaseException:
            await self._release(origin)
            raise
        response.stream = _ReleasedStream(response.stream, lambda: self._release(origin))
        return response

    async def _release(self, origin: str) -> None:
        if origin in self._active:
            self._active[origin] -= 1
        if self._slots is not None:
            self._slots.release()
        await self._trim()

    async def _trim(self) -> None:
        if self._maximum is None:
            return
        for origin in list(self._pools):
            if len(self._pools) <= self._maximum:
                break
            if self._active.get(origin, 0):
                continue
            transport = self._pools.pop(origin)
            self._active.pop(origin, None)
            await transport.aclose()

    async def aclose(self) -> None:
        pools, self._pools = list(self._pools.values()), OrderedDict()
        try:
            async with asyncio.TaskGroup() as group:
                for pool in pools:
                    group.create_task(pool.aclose())
        finally:
            self._active.clear()


class _ProxyTransport(httpx.AsyncBaseTransport):
    """Keep an IPv6 CONNECT authority bracketed through HTTPcore's native proxy pool.

    HTTPcore 1.0.9 concatenates the remote host and port for CONNECT without
    bracketing a literal IPv6 host. Its pool must receive that authority form;
    the owning identity backend still verifies the original logical TLS name.
    HTTPX's own response stream and exception mapper retain native behavior.
    """

    def __init__(self, transport: httpx.AsyncHTTPTransport) -> None:
        self._transport = transport

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if b":" not in request.url.raw_host:
            return await self._transport.handle_async_request(request)
        wire = httpcore.Request(
            method=request.method,
            url=httpcore.URL(
                scheme=request.url.raw_scheme,
                host=b"[" + request.url.raw_host + b"]",
                port=request.url.port,
                target=request.url.raw_path,
            ),
            headers=request.headers.raw,
            content=request.stream,
            extensions=request.extensions,
        )
        with map_httpcore_exceptions():
            response = await self._transport._pool.handle_async_request(wire)
        assert isinstance(response.stream, AsyncIterable)
        return httpx.Response(
            response.status,
            headers=response.headers,
            stream=AsyncResponseStream(response.stream),
            extensions=response.extensions,
        )

    async def aclose(self) -> None:
        await self._transport.aclose()


def _native_transport(
    origin: str,
    *,
    verify: ssl.SSLContext | str | bool,
    cert: CertTypes | None,
    trust_env: bool,
    http1: bool,
    http2: bool,
    limits: httpx.Limits,
    proxy: httpx.Proxy | None = None,
    uds: str | None = None,
) -> httpx.AsyncBaseTransport:
    # One idle connection per retained origin bounds the idle sockets by the
    # caller's keepalive limit; the router separately bounds active requests.
    transport = httpx.AsyncHTTPTransport(
        verify=verify,
        cert=cert,
        trust_env=trust_env,
        http1=http1,
        http2=http2,
        limits=httpx.Limits(
            max_connections=limits.max_connections,
            max_keepalive_connections=0 if limits.max_keepalive_connections == 0 else 1,
            keepalive_expiry=limits.keepalive_expiry,
        ),
        proxy=proxy,
        uds=uds,
    )
    pool = transport._pool
    pool._network_backend = _IdentityBackend(
        pool._network_backend,
        origin,
        proxy.url.host if proxy is not None and proxy.url.scheme == "https" else None,
    )
    return (
        _ProxyTransport(transport)
        if proxy is not None and proxy.url.scheme in {"http", "https"}
        else transport
    )


class PinnedAsyncClient(httpx.AsyncClient):
    """Retain native HTTPX cookies, proxy/no-proxy selection, timeouts and encoding."""

    def _build_redirect_request(
        self, request: httpx.Request, response: httpx.Response
    ) -> httpx.Request:
        # HTTPX builds next_request even when follow_redirects=False. Its jar
        # has already accepted the response's cookies at this point.
        drop_unsendable_cookies(self.cookies, str(request.url))
        return super()._build_redirect_request(request, response)

    def _init_transport(
        self,
        verify: ssl.SSLContext | str | bool = True,
        cert: CertTypes | None = None,
        trust_env: bool = True,
        http1: bool = True,
        http2: bool = False,
        limits: httpx.Limits = DEFAULT_LIMITS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> httpx.AsyncBaseTransport:
        def create(origin: str) -> httpx.AsyncBaseTransport:
            return _native_transport(
                origin,
                verify=verify,
                cert=cert,
                trust_env=trust_env,
                http1=http1,
                http2=http2,
                limits=limits,
            )

        return _OriginRouter(create, limits, shared_transport=transport)

    def _init_proxy_transport(
        self,
        proxy: httpx.Proxy,
        verify: ssl.SSLContext | str | bool = True,
        cert: CertTypes | None = None,
        trust_env: bool = True,
        http1: bool = True,
        http2: bool = False,
        limits: httpx.Limits = DEFAULT_LIMITS,
    ) -> httpx.AsyncBaseTransport:
        return _OriginRouter(
            lambda origin: _native_transport(
                origin,
                proxy=proxy,
                verify=verify,
                cert=cert,
                trust_env=trust_env,
                http1=http1,
                http2=http2,
                limits=limits,
            ),
            limits,
        )
