"""Boot-time completeness of the draft registries (extracted from ``registries``).

Four tables are keyed by ``DraftType``: what a result card shows, how a
confirmation is previewed, how a draft is summarised for the model, and where
an execution's result is read. A draft type missing from one of them is a
feature that dies in silence — a card with no fields, a preview that falls
back to « Draft (tool_call) », an answer nobody reads — so the boot refuses it
(ADR-085 pattern).

A fifth is keyed by application OPERATION: the 146 acting operations share one
draft type, so each declares its own card (ADR-410) and the boot refuses the
one that has none.

A sixth says, for every draft type, whether the person may stop being asked
about it and what it reaches (ADR-418): an undeclared type would ask forever
without anyone deciding it should.

A seventh says how what a lived-in account sends tells that a model holds it, or
why nothing needs saying (ADR-430): an undeclared type, or an application
operation that names somebody and declares nothing, would let a model pass for a
person.
"""

from __future__ import annotations

from collections.abc import Callable

import structlog

from src.infrastructure.startup.errors import StartupCompletenessError

logger = structlog.get_logger(__name__)


def validate_draft_registries() -> None:
    """Refuse the boot when a ``DraftType`` is missing from a draft registry.

    Raises:
        StartupCompletenessError: Naming the incomplete registry and the types it lacks.
    """
    from src.domains.agents.application.cards.completeness import (
        assert_operation_card_completeness,
    )
    from src.domains.agents.authority.acts import assert_act_registry_completeness
    from src.domains.agents.drafts.disclosure_check import assert_disclosure_complete
    from src.domains.agents.drafts.display import assert_registry_completeness
    from src.domains.agents.drafts.preview_renderer import assert_preview_renderer_completeness
    from src.domains.agents.drafts.result_channel import assert_result_reading_completeness
    from src.domains.agents.drafts.summary_renderer import assert_summary_renderer_completeness

    checks: tuple[tuple[str, str, Callable[[], None]], ...] = (
        (
            "draft_display_registry_incomplete",
            "Draft display registry incomplete",
            assert_registry_completeness,
        ),
        (
            "draft_preview_renderer_incomplete",
            "Draft preview renderer registry incomplete",
            assert_preview_renderer_completeness,
        ),
        (
            "draft_summary_renderer_incomplete",
            "Draft summary renderer registry incomplete",
            assert_summary_renderer_completeness,
        ),
        (
            "draft_result_readings_incomplete",
            "Draft result readings incomplete",
            assert_result_reading_completeness,
        ),
        (
            "application_operation_cards_incomplete",
            "Application operation cards incomplete",
            assert_operation_card_completeness,
        ),
        (
            "act_authority_registry_incomplete",
            "Act authority registry incomplete",
            assert_act_registry_completeness,
        ),
        (
            "draft_disclosures_incomplete",
            "Draft disclosures incomplete",
            assert_disclosure_complete,
        ),
    )
    for event, title, check in checks:
        try:
            check()
        except (AssertionError, StartupCompletenessError) as exc:
            logger.error(event, error=str(exc), exc_info=True)
            raise StartupCompletenessError(f"{title}: {exc}") from exc
