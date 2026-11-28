"""The OAuth auth flow's database work ends even when the MCP transport cancels its task.

The MCP SDK sends every request from a task of its transport's AnyIO task group
and cancels that group when the session ends or fails. AnyIO re-delivers that
cancellation at EVERY await of the cancelled task — it is level-triggered,
where asyncio's is delivered once. :class:`MCPOAuth2Auth` reads the stored
credentials (and writes a rotation or an « auth required ») from inside that
task, through ``get_db_context()``: a read cut there could not even terminate
its connection. Measured in production on 2026-11-19 (18:00 UTC): SQLAlchemy
logged « Exception terminating connection » with ``CancelledError: Cancelled via
cancel scope … by <Task … StreamableHTTPTransport.post_writer … _handle_message>``,
and the garbage collector reclaimed a connection nobody had checked in two
seconds later. Replayed on the dev database with the real flow, a real
``httpx2`` client and a production-shaped pool: 20 cancellations out of 20 ended
in that pool error; 0 once the database work is shielded.

The doubles below stand for a pooled read: several awaits (checkout, query,
commit, close), each one a point where AnyIO delivers the cancellation again.
"""

from uuid import uuid4

import anyio
import httpx2

from src.infrastructure.mcp.auth import MCPOAuth2Auth

#: Awaits a pooled read goes through (checkout, query, commit, close).
POOLED_READ_AWAITS = 4
AWAIT_SECONDS = 0.03
#: Lands the cancellation on the read's second await.
CANCEL_AFTER_SECONDS = AWAIT_SECONDS * 1.5


async def _pooled_work(ended: list[str], label: str) -> None:
    for _ in range(POOLED_READ_AWAITS):
        await anyio.sleep(AWAIT_SECONDS)
    ended.append(label)


async def _send_then_cancel(auth: MCPOAuth2Auth, status_code: int = 200) -> None:
    """One request from a task of a group cancelled mid-flow, as the MCP transport does."""
    transport = httpx2.MockTransport(lambda request: httpx2.Response(status_code))
    async with httpx2.AsyncClient(transport=transport, auth=auth) as client:
        async with anyio.create_task_group() as group:
            group.start_soon(client.post, "https://mcp.example.invalid/mcp")
            await anyio.sleep(CANCEL_AFTER_SECONDS)
            group.cancel_scope.cancel()


class TestTransportCancellation:
    """Each database door of the flow runs to its end under the transport's cancellation."""

    async def test_the_credentials_read_runs_to_its_end(self) -> None:
        ended: list[str] = []

        async def read_credentials() -> dict[str, str]:
            await _pooled_work(ended, "read")
            return {"access_token": "token", "refresh_token": "refresh"}

        async def unexpected(*_args: object) -> None:
            raise AssertionError("nothing is written on a request that was never answered")

        auth = MCPOAuth2Auth(
            server_id=uuid4(),
            get_creds_fn=read_credentials,
            update_creds_fn=unexpected,
            mark_auth_required_fn=unexpected,
            token_endpoint="https://auth.example.invalid/token",
        )

        await _send_then_cancel(auth)

        assert ended == ["read"]

    async def test_the_auth_required_write_runs_to_its_end(self) -> None:
        ended: list[str] = []

        async def read_credentials() -> dict[str, object]:
            # Expired, and no refresh token: a 401 requires the person.
            return {"access_token": "expired", "expires_at": 1}

        async def mark_auth_required() -> None:
            await _pooled_work(ended, "marked")

        async def unexpected(*_args: object) -> None:
            raise AssertionError("no rotation without a refresh token")

        auth = MCPOAuth2Auth(
            server_id=uuid4(),
            get_creds_fn=read_credentials,
            update_creds_fn=unexpected,
            mark_auth_required_fn=mark_auth_required,
            token_endpoint="https://auth.example.invalid/token",
        )

        await _send_then_cancel(auth, status_code=401)

        assert ended == ["marked"]

    async def test_the_guarded_persistence_runs_to_its_end(self) -> None:
        ended: list[str] = []

        async def read_credentials() -> dict[str, object]:
            return {"access_token": "expired", "expires_at": 1}

        async def guarded(expected: dict | None, replacement: dict | None) -> bool:
            await _pooled_work(ended, "guarded")
            return True

        async def unexpected(*_args: object) -> None:
            raise AssertionError("the guarded door is the one that writes")

        auth = MCPOAuth2Auth(
            server_id=uuid4(),
            get_creds_fn=read_credentials,
            update_creds_fn=unexpected,
            mark_auth_required_fn=unexpected,
            token_endpoint="https://auth.example.invalid/token",
            guarded_persistence=guarded,
        )

        await _send_then_cancel(auth, status_code=401)

        assert ended == ["guarded"]
