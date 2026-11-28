"""What one source of a brief's context gave, and why (ADR-292's vocabulary).

« I could not look » is neither « I found nothing » nor « you have nothing connected »: a brief
told « none » of a calendar nobody could read concludes the time is free. Every source of the
context answers one of four outcomes, and the items it read, its cut stated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: ``used`` (read, items given), ``empty`` (read, nothing there), ``disabled`` (no connector
#: to read), ``unavailable`` (a read that failed or timed out).
SourceStatus = Literal["used", "empty", "disabled", "unavailable"]


@dataclass(frozen=True, slots=True)
class Section[T]:
    """One source's answer.

    Attributes:
        status: Its outcome.
        items: What it read, in its order.
        cut: It holds more than what was read.
    """

    status: SourceStatus
    items: tuple[T, ...] = ()
    cut: bool = False


__all__ = ["Section", "SourceStatus"]
