"""What a section's model work cost its reader today, by function: one shape for every section.

A reader keeps control of a spend only when they see it beside what causes it. A section
that spends model tokens publishes the day's lines through this one shape (News and Media
first): one line per function and per trigger, the calls made, the tokens read and written,
the amount billed. The figures are the ledger's own (`token_usage_logs`), never recomputed:
what this shows is what the account's statistics and its limits already count.

The day is the UTC day the allowances are counted on, so that a counter and a ceiling never
tell two different days; `resets_at` lets a screen say the reset in its reader's own zone.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

#: Who started the work: the section on its own, or a gesture of the reader's.
UsageTrigger = Literal["automatic", "asked"]


class UsageLine(BaseModel):
    """One function's model work of the day under one trigger."""

    model_config = ConfigDict(frozen=True)
    feature: str = Field(description="The section's function, in its own closed vocabulary.")
    trigger: UsageTrigger = Field(description="Started by the section itself, or asked for.")
    calls: int = Field(ge=0, description="Model calls billed today.")
    input_tokens: int = Field(ge=0, description="Tokens read, cache included.")
    output_tokens: int = Field(ge=0, description="Tokens written, reasoning included.")
    cost_eur: Decimal = Field(ge=0, description="Amount billed for these calls.")


class UsageToday(BaseModel):
    """A section's lines of the day and their exact sums."""

    model_config = ConfigDict(frozen=True)
    day_start: AwareDatetime = Field(description="First instant of the day counted.")
    resets_at: AwareDatetime = Field(description="Instant the next day starts from zero.")
    lines: tuple[UsageLine, ...] = Field(description="One line per function and trigger.")
    calls: int = Field(ge=0, description="Every call of the lines.")
    input_tokens: int = Field(ge=0, description="Every token read by the lines.")
    output_tokens: int = Field(ge=0, description="Every token written by the lines.")
    cost_eur: Decimal = Field(ge=0, description="Everything the lines were billed.")
    allowance_eur: Decimal | None = Field(
        default=None,
        description="The section's own daily allowance for this account, where it has one.",
    )


def usage_day(now: datetime) -> tuple[datetime, datetime]:
    """The UTC day an instant belongs to: the one the allowances are counted on.

    Args:
        now: An aware instant.

    Returns:
        The day's first instant and the next day's.

    Raises:
        ValueError: The instant carries no zone.
    """
    if now.tzinfo is None:
        raise ValueError("usage_aware_instant_required")
    start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def usage_today(
    lines: tuple[UsageLine, ...], *, now: datetime, allowance_eur: Decimal | None = None
) -> UsageToday:
    """Close a day's lines with their sums: the totals are the lines', never a second count.

    Args:
        lines: The section's lines, in the order it shows them.
        now: The instant the day is read at.
        allowance_eur: The section's daily allowance for the account, where it has one.

    Returns:
        The published day.
    """
    start, end = usage_day(now)
    return UsageToday(
        day_start=start,
        resets_at=end,
        lines=lines,
        calls=sum(line.calls for line in lines),
        input_tokens=sum(line.input_tokens for line in lines),
        output_tokens=sum(line.output_tokens for line in lines),
        cost_eur=sum((line.cost_eur for line in lines), Decimal(0)),
        allowance_eur=allowance_eur,
    )
