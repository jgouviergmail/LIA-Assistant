"""Bounded committed TTS/Google records required by archive and discussion billing.

LLM/image diagnostic copies are deliberately absent. Their authoritative rows
are persisted by accounting; optional observations consume the priced record
at creation. Run anchors are also used by persisted timing metadata.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from src.core.constants import RUN_RECORDS_MAX_RUNS

if TYPE_CHECKING:
    from src.domains.chat.service import (
        GoogleApiRecord,
        TTSUsageRecord,
    )

_run_google_api_records: dict[str, list[GoogleApiRecord]] = {}
_run_tts_records: dict[str, list[TTSUsageRecord]] = {}
# Run-level t0 (epoch seconds), anchored by the FIRST TrackingContext of the
# run. Every started_offset_ms is measured against it so pipeline and
# background contexts land on one timeline (debug-panel waterfall, v3.4).
_run_started_at: dict[str, float] = {}


def anchor_run_start(run_id: str) -> None:
    """Anchor the run t0 (first context of the run wins), bounded.

    A run that never records anything must not leak its anchor forever, so
    the anchor dict carries the same cap as the record collectors.

    Args:
        run_id: The pipeline run to anchor.
    """
    _run_started_at.setdefault(run_id, time.time())
    while len(_run_started_at) > RUN_RECORDS_MAX_RUNS:
        _run_started_at.pop(next(iter(_run_started_at)))


def run_is_anchored(run_id: str) -> bool:
    """Whether a context of this run already exists: the first one owns the run.

    Args:
        run_id: The run.

    Returns:
        True once a publishing context of the run was created, until the run is cleaned.
    """
    return run_id in _run_started_at


def run_offset_ms(run_id: str, started_at: float | None, duration_ms: float) -> float:
    """Position a call's start on the run timeline, in milliseconds.

    Measured against the run-level t0. Clamped at 0 (a start stamped before
    the anchor carries no usable position).

    Args:
        run_id: The run whose timeline the call belongs to.
        started_at: Epoch seconds when the call started, if known.
        duration_ms: Call duration, used to derive the start when
            ``started_at`` is absent (now − duration).

    Returns:
        Offset from the run t0 in milliseconds, >= 0.
    """
    t0 = _run_started_at.get(run_id)
    if t0 is None:
        # Anchor evicted or context built outside the normal path — re-anchor
        # now so subsequent calls of this run stay on one timeline.
        t0 = _run_started_at.setdefault(run_id, time.time())
    effective_start = started_at if started_at is not None else time.time() - duration_ms / 1000
    return max(0.0, (effective_start - t0) * 1000)


def cleanup_run(run_id: str) -> None:
    """Remove all collected records and the timeline anchor for a run.

    Args:
        run_id: The pipeline run_id to clean up.
    """
    _run_google_api_records.pop(run_id, None)
    _run_tts_records.pop(run_id, None)
    _run_started_at.pop(run_id, None)


def evict_excess_runs() -> list[str]:
    """Evict the OLDEST run_ids beyond the cap (leak guard, F23 2026-07).

    Runs that never reach ``cleanup_run`` (errors, abandoned HITL
    interrupts) used to accumulate forever on a long-running server.

    Returns:
        The evicted run_ids (for the caller to log).
    """
    evicted: list[str] = []
    while len(_run_google_api_records) > RUN_RECORDS_MAX_RUNS:
        oldest_run_id = next(iter(_run_google_api_records))
        cleanup_run(oldest_run_id)
        evicted.append(oldest_run_id)
    return evicted
