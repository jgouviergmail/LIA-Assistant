"""A loopback-only provider socket with owned handlers and explicit response loss."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field


@dataclass
class LostAnswerWire:
    """Count actual HTTP bodies reaching the inert local provider."""

    url: str = ""
    requests: list[bytes] = field(default_factory=list)
    entered: asyncio.Event = field(default_factory=asyncio.Event)


@asynccontextmanager
async def lost_answer_wire(*, disconnect: bool) -> AsyncIterator[LostAnswerWire]:
    """Serve only loopback; close and await every handler before leaving the loop."""
    wire = LostAnswerWire()
    release = asyncio.Event()
    handlers: list[asyncio.Task[None]] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            fields = dict(
                line.lower().split(b":", 1) for line in headers.split(b"\r\n")[1:] if b":" in line
            )
            body = await reader.readexactly(int(fields[b"content-length"].strip()))
            wire.requests.append(body)
            wire.entered.set()
            if not disconnect:
                await release.wait()
        finally:
            writer.close()
            await writer.wait_closed()

    def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        handlers.append(asyncio.create_task(handle(reader, writer)))

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    wire.url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"
    try:
        yield wire
    finally:
        server.close()
        release.set()
        await asyncio.gather(*handlers)
        await server.wait_closed()
