"""The person's Composio catalogue, read for the assistant through its port (ADR-413).

The account's access is checked, the request's session committed, then the port reads
the vendor's catalogue on the person's key (cached) beside their own servers: nothing is
held while the vendor answers (ADR-304), and nothing is connected or changed.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.application.composio_read_schemas import (
    ComposioReadInput,
    ComposioReadItem,
    ComposioReadProjection,
)
from src.domains.agents.application.personal_mcp_read import require_personal_mcp_access
from src.infrastructure.mcp.composio_contract import get_composio_port


async def read_composio_catalogue(
    db: AsyncSession, actor_id: UUID, request: ComposioReadInput
) -> ComposioReadProjection:
    """One page of the person's Composio catalogue, its exact total and next offset.

    Args:
        db: The tool's session (committed before the vendor is asked).
        actor_id: The authenticated account.
        request: The bounded query.

    Returns:
        The page.

    Raises:
        AuthorizationError: The personal MCP servers are not the account's to use.
        ComposioPortRefusal: Composio refused (its closed code).
    """
    selected = ComposioReadInput.model_validate(request.model_dump())
    await require_personal_mcp_access(db, actor_id)
    await db.commit()
    page = await get_composio_port().catalogue(
        actor_id,
        query=selected.query,
        category=selected.category,
        state=selected.state,
        offset=selected.offset,
        limit=selected.limit,
    )
    end = selected.offset + len(page.items)
    return ComposioReadProjection(
        observed_at=datetime.now(UTC),
        items=tuple(
            ComposioReadItem(
                slug=item.slug,
                name=item.name,
                description=item.description,
                tools_count=item.tools_count,
                connection=item.connection,
                state=item.state,
                server_id=item.server_id,
            )
            for item in page.items
        ),
        total=page.total,
        next_offset=end if end < page.total else None,
    )
