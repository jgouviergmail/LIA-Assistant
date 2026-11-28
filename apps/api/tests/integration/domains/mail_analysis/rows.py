"""Rows of the inbox analysis written for a test, committed so the production sessions see them.

Shared by the PostgreSQL tests of the analysis: a person whose analysis is on, one row per mail of
a mailbox, the row as it stands once the code under test wrote it, and a call the ledger billed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.chat.models import TokenUsageLog
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.models import MailAnalysisItem, MailAnalysisPreferences
from src.domains.mail_analysis.source import MailSource
from tests.helpers.committed_users import commit_owner

#: The instant the tests stand at.
NOW = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
#: The person's Gmail mailbox, and another mailbox of theirs.
GMAIL = MailSource(provider=ConnectorType.GOOGLE_GMAIL, binding="a" * 64)
OUTLOOK = MailSource(provider=ConnectorType.MICROSOFT_OUTLOOK, binding="b" * 64)


async def analysis_owner(engine: AsyncEngine, committed: list[UUID], **preferences: Any) -> UUID:
    """A committed account whose analysis is on (``preferences`` override the row)."""
    owner = await commit_owner(engine, committed)
    async with AsyncSession(engine) as db:
        values = {"enabled": True, "since_on": NOW.date(), **preferences}
        db.add(MailAnalysisPreferences(user_id=owner, **values))
        await db.commit()
    return owner


async def analysis_row(
    engine: AsyncEngine,
    owner: UUID,
    message_id: str,
    *,
    minutes_ago: int = 1,
    source: MailSource = GMAIL,
    **values: Any,
) -> UUID:
    """One committed row of ``source``, its mail received ``minutes_ago`` before :data:`NOW`."""
    row_id = uuid4()
    async with AsyncSession(engine) as db:
        db.add(
            MailAnalysisItem(
                id=row_id,
                user_id=owner,
                provider=source.provider,
                source_binding=source.binding,
                message_id=message_id,
                received_at=NOW - timedelta(minutes=minutes_ago),
                **{"sender_digest": "d" * 64, "header_encrypted": "sealed", **values},
            )
        )
        await db.commit()
    return row_id


async def stored_row(engine: AsyncEngine, row_id: UUID) -> MailAnalysisItem:
    """The row as it stands now."""
    async with AsyncSession(engine) as db:
        row = await db.get(MailAnalysisItem, row_id)
        assert row is not None
        return row


async def billed(engine: AsyncEngine, owner: UUID, node: str, euros: str, at: datetime) -> None:
    """One model call the ledger billed to ``owner`` at ``at``, under ``node``."""
    async with AsyncSession(engine) as db:
        db.add(
            TokenUsageLog(
                user_id=owner,
                run_id=f"run-{uuid4().hex[:8]}",
                node_name=node,
                model_name="some-model",
                cost_eur=Decimal(euros),
                created_at=at,
            )
        )
        await db.commit()
