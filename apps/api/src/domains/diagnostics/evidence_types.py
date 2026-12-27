"""The value types of the diagnostics evidence recipes (ADR-266).

Kept apart from the registry, as ``query_types`` is from the query catalogue: the
registry is data, and what reads a recipe names its shape without loading every recipe.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.core.constants import DIAGNOSTICS_CONTEXT_WINDOW_MINUTES
from src.domains.diagnostics.logql import DiagService


@dataclass(frozen=True)
class LogRecipe:
    """Which log lines to read for an incident (bounded by the LogQL builder).

    Attributes:
        service: Compose service whose stream is read (closed enum).
        events: structlog event names kept; EMPTY means every line of the
            service — for containers that do not log structlog JSON (the backup
            sidecar), where the level and the raw line are all there is.
        levels: Levels kept when a line carries one; a line without a level
            label (non-structlog container) is kept regardless.
    """

    service: DiagService = DiagService.API
    events: tuple[str, ...] = ()
    levels: tuple[str, ...] = ("error", "warning")


@dataclass(frozen=True)
class EvidenceRecipe:
    """The evidence worth fetching for one correlation key.

    Attributes:
        correlation_key: The alertname a check mirrors, else its check id.
        prom_queries: Catalogue query ids rendered with ``window_minutes``.
        logs: What to read from Loki, or None for no log excerpt.
        window_minutes: Look-back for both sources (clamped by the builders).
        reason_for_none: Written justification when the recipe fetches nothing
            — the boot assert refuses an empty recipe that stays silent.
    """

    correlation_key: str
    prom_queries: tuple[str, ...] = ()
    logs: LogRecipe | None = None
    window_minutes: int = DIAGNOSTICS_CONTEXT_WINDOW_MINUTES
    reason_for_none: str = ""
