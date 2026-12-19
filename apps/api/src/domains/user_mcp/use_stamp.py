"""When LIA last used a personal MCP server, stamped in a transaction of its own (2026-12-18).

The list of servers sorts by « last used ». A tool call runs on the pool's ephemeral connection,
far from any session; the stamp follows it as the API key's does (``connectors/api_key_use.py``,
ADR-304): ONE atomic statement in a short session of its own, under a bounded lock wait, never
on a caller's transaction and never across a network call. ``GREATEST`` keeps a late stamp from
moving the instant backwards, and the row's ``updated_at`` is written as it is: a use is no
change of configuration. « Last used » is informational: a stamp that cannot take the row in
time is skipped, never waited for, and nothing here raises.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy import func, text, update
from sqlalchemy.exc import DBAPIError

from src.core.constants import MCP_SERVER_USE_STAMP_LOCK_TIMEOUT_MS
from src.domains.user_mcp.models import UserMCPServer
from src.infrastructure.database.errors import DATABASE_FAILURES
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def stamp_mcp_server_use(server_id: UUID, *, at: datetime | None = None) -> None:
    """Record that one of a server's tools just answered a call. Never raises.

    Args:
        server_id: The server whose tool answered.
        at: The instant of the use; now when omitted.
    """
    used_at = at or datetime.now(UTC)
    try:
        async with get_db_context() as db:
            try:
                # A literal, not a bind: SET does not take parameters. The value is an
                # integer constant, so nothing reaches it from outside.
                await db.execute(
                    text(f"SET LOCAL lock_timeout = {MCP_SERVER_USE_STAMP_LOCK_TIMEOUT_MS}")
                )
                await db.execute(
                    update(UserMCPServer)
                    .where(UserMCPServer.id == server_id)
                    .values(
                        last_used_at=func.greatest(UserMCPServer.last_used_at, used_at),
                        # Named, so its `onupdate` does not fire: a use changes no setting.
                        updated_at=UserMCPServer.updated_at,
                    )
                )
            except DBAPIError as exc:
                # The row stayed busy past the bound, or the statement failed: skipped by
                # contract. The failed transaction ends HERE, so the session helper does not
                # report a database incident for an informational stamp.
                await db.rollback()
                logger.debug(
                    "mcp_server_use_stamp_skipped",
                    server_id=str(server_id),
                    error_type=type(exc).__name__,
                )
    except DATABASE_FAILURES as exc:
        # The session itself could not be had (a connection refused, unreachable or lost
        # on the way) or closed: same contract.
        logger.debug(
            "mcp_server_use_stamp_skipped",
            server_id=str(server_id),
            error_type=type(exc).__name__,
        )


__all__ = ["stamp_mcp_server_use"]
