"""How long the account keeps what fades: each person's own counts of days (ADR-415, ADR-416)."""

from sqlalchemy import Boolean, CheckConstraint, Integer, text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import (
    EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT,
    EXCHANGE_HISTORY_RETENTION_DAYS_MAX,
    EXCHANGE_HISTORY_RETENTION_DAYS_MIN,
    MEMORY_PASSING_RETENTION_DAYS_DEFAULT,
    MEMORY_PASSING_RETENTION_DAYS_MAX,
    MEMORY_PASSING_RETENTION_DAYS_MIN,
)


def retention_checks() -> tuple[CheckConstraint, ...]:
    """The CHECKs holding each count between its bounds, declared with the table.

    Returns:
        One constraint per count, under the name its migration created it with.
    """
    return (
        CheckConstraint(
            "memory_passing_retention_days BETWEEN "
            f"{MEMORY_PASSING_RETENTION_DAYS_MIN} AND {MEMORY_PASSING_RETENTION_DAYS_MAX}",
            name="ck_users_memory_passing_retention_days",
        ),
        CheckConstraint(
            "exchange_history_retention_days BETWEEN "
            f"{EXCHANGE_HISTORY_RETENTION_DAYS_MIN} AND {EXCHANGE_HISTORY_RETENTION_DAYS_MAX}",
            name="ck_users_exchange_history_retention_days",
        ),
    )


class RetentionColumns:
    """Keep the person's retention settings apart from their other preferences."""

    memory_passing_retention_days: Mapped[int] = mapped_column(
        Integer(),
        nullable=False,
        default=MEMORY_PASSING_RETENTION_DAYS_DEFAULT,
        server_default=str(MEMORY_PASSING_RETENTION_DAYS_DEFAULT),
        comment=(
            "Days without a recall after which a passing (unpinned) fact fades; "
            "the person's own setting."
        ),
    )
    exchange_history_enabled: Mapped[bool] = mapped_column(
        Boolean(),
        nullable=False,
        default=True,
        server_default=text("true"),
        comment=(
            "Whether what is said in the person's discussions is kept in their exchange "
            "history; off, nothing new is kept and what was stays until it ages out."
        ),
    )
    exchange_history_retention_days: Mapped[int] = mapped_column(
        Integer(),
        nullable=False,
        default=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT,
        server_default=str(EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT),
        comment=(
            "Days the exchange history keeps what was said, counted from when it was "
            "said; the person's own setting."
        ),
    )
