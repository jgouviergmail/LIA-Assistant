"""A personal MCP server whose contract changed is told to its owner (event ``mcp_contract``).

The contract is what the tools declare and accept (``infrastructure/mcp/contract_changes``).
Both catalogue writers — the conditional publication and the manual test — ARM a notice on
the session that writes the new catalogue (``commit_signals``): it leaves only once that
transaction commits, and a rollback drops it. Never for a first discovery, never for the
person's own change of address or credentials (the old catalogue was taken under another
configuration), never for a reworded description.

Delivery is best effort, like every notice of the kind (the incidents' doctrine): one
``SET NX EX`` per new contract makes two writers that saw one change notify once, and a
lost Redis notifies anyway (worst case, one duplicate). One notification names every
server of one person a transaction changed, with what changed, in their language — under
the event the person switches in Settings › Notifications (ADR-406). It is no act of
LIA's (a third party changed): the effect register records nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import (
    MCP_CONTRACT_NOTICE_COOLDOWN_SECONDS,
    REDIS_KEY_MCP_CONTRACT_NOTICE_PREFIX,
)
from src.core.i18n import normalize_language
from src.core.i18n_mcp_contract import get_mcp_contract_notification
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.commit_signals import CommitSignal, arm_after_commit
from src.infrastructure.database.session import get_db_context
from src.infrastructure.mcp.catalogue_snapshot import (
    CatalogueSnapshot,
    CatalogueSnapshotRead,
    ValidSnapshot,
)
from src.infrastructure.mcp.contract_changes import (
    ContractChange,
    contract_change,
    contract_fingerprint,
)
from src.infrastructure.proactive.notification import NotificationDispatcher

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.users.models import User

logger = structlog.get_logger(__name__)

#: The dispatcher's task type, mapped to its event in ``shared/notification_events``.
MCP_CONTRACT_TASK_TYPE: Final = "mcp_contract"


@dataclass(frozen=True, slots=True)
class ContractNotice:
    """One server's contract change, waiting for its write to commit.

    Attributes:
        user_id: The server's owner, who is told.
        server_id: The server.
        server_name: Its name, as the person labelled it (never translated).
        change: What the new catalogue added, removed and changed.
        contract: The new contract's fingerprint: what a notice is told once for.
    """

    user_id: UUID
    server_id: UUID
    server_name: str
    change: ContractChange
    contract: str


def notice_for(
    user_id: UUID,
    server_id: UUID,
    server_name: str,
    previous: CatalogueSnapshotRead | None,
    current: CatalogueSnapshot,
) -> ContractNotice | None:
    """The notice a new catalogue calls for, if any.

    Args:
        user_id: The owner.
        server_id: The server.
        server_name: Its name.
        previous: What the row held before the write (None: nothing read).
        current: The catalogue being written.

    Returns:
        A notice, or None: no catalogue known before (or one LIA cannot compare), one
        taken under another configuration (the person's own change), or no change of
        contract.
    """
    if not isinstance(previous, ValidSnapshot):
        return None
    if previous.snapshot.configuration_fingerprint != current.configuration_fingerprint:
        return None
    change = contract_change(previous.snapshot.tools, current.tools)
    if change.empty:
        return None
    return ContractNotice(
        user_id, server_id, server_name, change, contract_fingerprint(current.tools)
    )


def arm_contract_notice(
    db: AsyncSession,
    *,
    user_id: UUID,
    server_id: UUID,
    server_name: str,
    previous: CatalogueSnapshotRead | None,
    current: CatalogueSnapshot,
) -> None:
    """Arm, on the session writing a new catalogue, the notice it calls for.

    Args:
        db: The session whose transaction writes the catalogue.
        user_id: The owner.
        server_id: The server.
        server_name: Its name.
        previous: What the row held before the write.
        current: The catalogue being written.
    """
    notice = notice_for(user_id, server_id, server_name, previous, current)
    if notice is not None:
        arm_after_commit(db, CONTRACT_NOTICES, {server_id: notice})


def _merge(destination: dict[UUID, ContractNotice], source: Mapping[UUID, ContractNotice]) -> None:
    # The newest write of a server is the one its transaction commits.
    destination.update(source)


def _deliver(batch: dict[UUID, ContractNotice]) -> None:
    safe_fire_and_forget(deliver_notices(dict(batch)), name="mcp_contract_notices")


def _no_loop(batch: dict[UUID, ContractNotice]) -> None:
    logger.info("mcp_contract_notices_without_loop", count=len(batch))


CONTRACT_NOTICES: Final[CommitSignal[UUID, ContractNotice]] = CommitSignal(
    slot="lia_mcp_contract_notices",
    merge=_merge,
    # Read at call time: the module's own function, never a copy taken at import.
    deliver=lambda batch: _deliver(batch),
    no_loop=_no_loop,
)


async def _claim_notice(key: str) -> bool:
    """Take the right to tell one contract (atomic ``SET NX EX``)."""
    redis = await get_redis_cache()
    return bool(await redis.set(key, "1", nx=True, ex=MCP_CONTRACT_NOTICE_COOLDOWN_SECONDS))


async def _active_owner(db: AsyncSession, user_id: UUID) -> User | None:
    """The owner, when the account can still be told anything."""
    from src.domains.users.models import User

    user = await db.get(User, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        return None
    return user


def _settings_url() -> str:
    """Absolute deep link to the MCP servers section (locale-less)."""
    return f"{settings.frontend_url}/dashboard/settings?section=mcp-servers"


async def _fresh(notice: ContractNotice) -> bool:
    """Whether this contract was not told yet; a lost Redis says yes (fail-open)."""
    try:
        return await _claim_notice(
            f"{REDIS_KEY_MCP_CONTRACT_NOTICE_PREFIX}{notice.server_id}:{notice.contract}"
        )
    except Exception as error:
        logger.warning("mcp_contract_notice_claim_unavailable", error_type=type(error).__name__)
        return True


async def deliver_notices(batch: Mapping[UUID, ContractNotice]) -> None:
    """Tell each owner, once, every server of theirs whose contract a write changed.

    Never raises: a notice is information, and one owner's failure is not another's.

    Args:
        batch: The committed notices, by server.
    """
    by_owner: dict[UUID, list[ContractNotice]] = {}
    for notice in batch.values():
        if await _fresh(notice):
            by_owner.setdefault(notice.user_id, []).append(notice)
    for owner_id, notices in by_owner.items():
        try:
            async with get_db_context() as db:
                owner = await _active_owner(db, owner_id)
                if owner is None:
                    continue
                title, body = get_mcp_contract_notification(
                    # The person's stored language: this runs after someone's commit,
                    # never inside the owner's own request scope.
                    normalize_language(owner.language),
                    [
                        (
                            n.server_name,
                            len(n.change.added),
                            len(n.change.removed),
                            len(n.change.changed),
                        )
                        for n in notices
                    ],
                    _settings_url(),
                )
                await NotificationDispatcher().dispatch(
                    user=owner,
                    content=body,
                    task_type=MCP_CONTRACT_TASK_TYPE,
                    target_id=str(notices[0].server_id),
                    metadata={"server_ids": [str(n.server_id) for n in notices]},
                    db=db,
                    title=title,
                )
            logger.info("mcp_contract_change_notified", user_id=str(owner_id), servers=len(notices))
        except Exception as error:
            logger.warning(
                "mcp_contract_notice_failed", user_id=str(owner_id), error_type=type(error).__name__
            )


__all__ = [
    "CONTRACT_NOTICES",
    "MCP_CONTRACT_TASK_TYPE",
    "ContractNotice",
    "arm_contract_notice",
    "deliver_notices",
    "notice_for",
]
