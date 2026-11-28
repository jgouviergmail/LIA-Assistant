"""Owned loopback HTTP server for refresh deadlines across real streamed responses."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TokenReply:
    """A provider response, optionally delivered one fragment at a time."""

    parts: tuple[bytes, ...] = (b'{"access_token":"fresh","refresh_token":"rotated"}',)
    interval: float = 0
    status: int = 200


@dataclass
class TokenServer:
    """Observable provider traffic; every connection and handler belongs to this fixture."""

    replies: tuple[TokenReply, ...]
    url: str = ""
    requests: int = 0
    arrivals: asyncio.Queue[int] = field(default_factory=asyncio.Queue)
    disconnected: asyncio.Queue[int] = field(default_factory=asyncio.Queue)
    tasks: list[asyncio.Task[None]] = field(default_factory=list)

    def accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Keep a reference to every handler until fixture teardown awaits it."""
        self.tasks.append(asyncio.create_task(self._respond(reader, writer)))

    async def _respond(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer: asyncio.Task[bytes] | None = None
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            length = next(
                int(line.partition(b":")[2])
                for line in headers.split(b"\r\n")
                if line.lower().startswith(b"content-length:")
            )
            await reader.readexactly(length)
            self.requests += 1
            request = self.requests
            self.arrivals.put_nowait(request)
            reply = self.replies[min(request - 1, len(self.replies) - 1)]
            writer.write(
                f"HTTP/1.1 {reply.status} Test\r\nContent-Length: {sum(map(len, reply.parts))}"
                "\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n".encode()
            )
            await writer.drain()
            peer = asyncio.create_task(reader.read())
            for index, part in enumerate(reply.parts):
                if index:
                    await asyncio.sleep(reply.interval)
                if peer.done():
                    break
                writer.write(part)
                await writer.drain()
            # The client closes on normal completion as well as on deadline/cancellation.
            await peer
            self.disconnected.put_nowait(request)
        except ConnectionError, asyncio.IncompleteReadError:
            self.disconnected.put_nowait(self.requests)
        finally:
            if peer is not None:
                peer.cancel()
                await asyncio.gather(peer, return_exceptions=True)
            writer.close()
            # A cancelled client can reset the socket while its server closes it.
            with suppress(ConnectionError):
                await writer.wait_closed()


@asynccontextmanager
async def token_server(*replies: TokenReply) -> AsyncIterator[TokenServer]:
    """Serve only synthetic OAuth answers on an ephemeral loopback port."""
    assert replies
    state = TokenServer(replies)
    server = await asyncio.start_server(state.accept, "127.0.0.1", 0)
    state.url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/token"
    try:
        yield state
    finally:
        server.close()
        await server.wait_closed()
        for task in state.tasks:
            if not task.done():
                task.cancel()
        results = await asyncio.gather(*state.tasks, return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
                raise result
