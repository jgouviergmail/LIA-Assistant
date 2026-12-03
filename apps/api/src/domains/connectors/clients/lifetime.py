"""The lexical owner of a newly constructed connector client closes it on every exit."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol


class ClosableClient(Protocol):
    """The lifecycle shared by native OAuth and Apple adapters."""

    async def close(self) -> None:
        """Release the client's transport on its owning event loop."""


@asynccontextmanager
async def owned_client[T: ClosableClient](client: T) -> AsyncIterator[T]:
    """Close a client's resources after its owner's work, including cancellation.

    Args:
        client: A newly constructed client whose entire lifetime the caller owns.

    Yields:
        That same client; never use this scope for borrowed singleton clients.
    """
    try:
        yield client
    finally:
        await client.close()
