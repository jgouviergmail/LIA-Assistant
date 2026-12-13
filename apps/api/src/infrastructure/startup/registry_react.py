"""Boot-time completeness of the ReAct loop's declarations (extracted from ``registries``).

Two tables the loop reads on every turn are keyed by a closed vocabulary: where a provider
places a turn's context after the question (``CONTEXT_PLACEMENT``, every ``ProviderType``,
ADR-308), and whether a failed read leaves its turn a chance (``FAILED_READ_LEAVES_A_CHANCE``,
every ``ToolErrorCode``, ADR-336). A member missing from either would take a fallback in
silence — the shape every client accepts, a recovery pass forced or skipped — so the boot
refuses it (ADR-085 pattern).
"""

from __future__ import annotations

import structlog

from src.infrastructure.startup.errors import StartupCompletenessError

logger = structlog.get_logger(__name__)


def validate_react_registries() -> None:
    """Refuse the boot when a ReAct declaration misses a member of its vocabulary.

    Raises:
        RuntimeError: A provider that does not declare where its context goes (ADR-308).
        StartupCompletenessError: An error code without a failed-read verdict (ADR-336).
    """
    _validate_context_placement()
    _validate_failed_read_verdicts()


def _validate_context_placement() -> None:
    """Refuse a provider that does not declare where a ReAct turn's context goes (ADR-308)."""
    from src.domains.agents.nodes.react_turn_layout import (
        assert_context_placement_completeness,
    )

    try:
        assert_context_placement_completeness()
    except AssertionError as exc:
        logger.error("react_context_placement_incomplete", error=str(exc), exc_info=True)
        raise RuntimeError(f"ReAct context placement incomplete: {exc}") from exc


def _validate_failed_read_verdicts() -> None:
    """Refuse an error code that does not say whether a failed read leaves a chance (ADR-336)."""
    from src.domains.agents.nodes.react_observed_gaps import (
        assert_failed_read_verdicts_completeness,
    )

    try:
        assert_failed_read_verdicts_completeness()
    except AssertionError as exc:
        logger.error("react_failed_read_verdicts_incomplete", error=str(exc), exc_info=True)
        raise StartupCompletenessError(f"ReAct failed-read verdicts incomplete: {exc}") from exc
