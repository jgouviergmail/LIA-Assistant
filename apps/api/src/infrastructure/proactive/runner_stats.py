"""What one execution of a proactive runner counted, and the reasons other modules read.

``RunnerStats`` is the runner's tally. The reasons below are the ones a sweep
settles its own records from — the moment sweep and the wake sweep read a
selection that failed, or found nothing, from the stats of the run they asked
for: writer and reader share the constant, never a spelling.

Moved out of ``runner`` unchanged (2026-12-08), so that the runner keeps room
under the logical-size cap.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final

SKIP_NO_TARGET: Final = "no_target"
SKIP_USAGE_LIMIT: Final = "usage_limit_exceeded"
SKIP_TASK_REFUSED: Final = "task_eligibility_failed"
FAILURE_SELECTION: Final = "selection_failed"


@dataclass
class RunnerStats:
    """
    Statistics from a proactive task runner execution.

    Invariant: processed == success + skipped + failed

    Attributes:
        processed: Number of users processed
        success: Number of successful notifications sent
        failed: Number of failures (content generation, dispatch, exceptions)
        skipped: Number of skipped users (not eligible, probabilistic, no target)
        duration_seconds: Total execution time
        skip_reasons: Breakdown of skip reasons
        failure_reasons: Breakdown of failure reasons
    """

    processed: int = 0
    success: int = 0
    failed: int = 0
    skipped: int = 0
    duration_seconds: float = 0.0
    skip_reasons: dict[str, int] = field(default_factory=dict)
    failure_reasons: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dict for logging and metrics."""
        return {
            "processed": self.processed,
            "success": self.success,
            "failed": self.failed,
            "skipped": self.skipped,
            "duration_seconds": round(self.duration_seconds, 3),
            "skip_reasons": self.skip_reasons,
            "failure_reasons": self.failure_reasons,
        }

    def record_skip(self, reason: str) -> None:
        """Record a skip with reason."""
        self.skipped += 1
        self.skip_reasons[reason] = self.skip_reasons.get(reason, 0) + 1

    def record_failure(self, reason: str) -> None:
        """Record a failure with reason."""
        self.failed += 1
        self.failure_reasons[reason] = self.failure_reasons.get(reason, 0) + 1
