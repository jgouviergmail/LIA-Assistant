"""The SMS sent from LIA, counted as the page reads each one (ADR-394, ADR-185).

ONE count for every figure about sent SMS — Settings › SMS's statistics over the whole archive,
the sending fold's last day — so two screens never disagree. Settled hand-offs are counted by an
aggregate (exact, no row read); the few still on their way are read and judged by the one rule
of what a hand-off reads as (``displayed_state``): a ``sending`` row nobody settled reads
« unknown » past its bound, a ``queued`` one never attempted reads « failed ». A sent SMS erased
from the archive takes its hand-off row with it (cascade): the count is the archive's.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.sending_schemas import displayed_state, read_state

#: States a hand-off ends in: counted by the aggregate, as stored.
_SETTLED: Final = ("emailed", "failed", "unknown")
#: States a hand-off passes through: read, then judged by ``displayed_state``.
_ON_ITS_WAY: Final = ("queued", "sending")


@dataclass(frozen=True, slots=True)
class SentOutcomes:
    """What became of the SMS sent from LIA, as the page shows each one.

    Attributes:
        emailed: Handed to the person's iPhone (never « sent »: LIA cannot see it leave).
        failed: Certainly not handed over.
        unknown: May have left: never sent twice by itself.
        in_progress: Still on its way.
    """

    emailed: int = 0
    failed: int = 0
    unknown: int = 0
    in_progress: int = 0

    @property
    def total(self) -> int:
        """Every SMS sent from LIA the archive holds."""
        return self.emailed + self.failed + self.unknown + self.in_progress


async def sent_outcomes(
    db: AsyncSession, owner: UUID, *, now: datetime, since: datetime | None = None
) -> SentOutcomes:
    """Count an account's sent SMS, each as the page reads it.

    Args:
        db: The reader's session.
        owner: The account.
        now: The instant the hand-offs on their way are judged at.
        since: Only the SMS created from then on; the whole archive when None.

    Returns:
        The exact counts.

    Raises:
        ValueError: A stored state the vocabulary does not hold.
    """
    scope = [SmsOutgoing.user_id == owner]
    if since is not None:
        scope.append(SmsOutgoing.created_at >= since)
    settled = await db.execute(
        select(SmsOutgoing.state, func.count())
        .where(*scope, SmsOutgoing.state.in_(_SETTLED))
        .group_by(SmsOutgoing.state)
    )
    shown: Counter[str] = Counter({state: int(count) for state, count in settled.all()})
    on_its_way = await db.execute(
        select(SmsOutgoing.state, SmsOutgoing.updated_at).where(
            *scope, SmsOutgoing.state.in_(_ON_ITS_WAY)
        )
    )
    for state, updated_at in on_its_way.all():
        shown[displayed_state(read_state(state), updated_at, now)] += 1
    return SentOutcomes(
        emailed=shown["emailed"],
        failed=shown["failed"],
        unknown=shown["unknown"],
        in_progress=shown["queued"] + shown["sending"],
    )


__all__ = ["SentOutcomes", "sent_outcomes"]
