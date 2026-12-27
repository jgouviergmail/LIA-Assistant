"""The boot refuses a draft type missing from one of the draft registries (ADR-085).

Four tables are keyed by ``DraftType``. The one that says where an execution's
result is read was added after a production instance answered « Action
executed » to a task that had returned its whole report: a registry nothing
holds complete is a feature that dies in silence.
"""

from __future__ import annotations

import pytest

from src.domains.agents.application.cards import completeness as card_completeness
from src.domains.agents.drafts import (
    disclosure_check,
    display,
    preview_renderer,
    result_channel,
    summary_renderer,
)
from src.infrastructure.startup.errors import StartupCompletenessError
from src.infrastructure.startup.registry_drafts import validate_draft_registries

pytestmark = pytest.mark.unit


def test_the_real_registries_are_complete() -> None:
    validate_draft_registries()


@pytest.mark.parametrize(
    ("module", "assertion", "title"),
    [
        (display, "assert_registry_completeness", "Draft display registry incomplete"),
        (
            preview_renderer,
            "assert_preview_renderer_completeness",
            "Draft preview renderer registry incomplete",
        ),
        (
            summary_renderer,
            "assert_summary_renderer_completeness",
            "Draft summary renderer registry incomplete",
        ),
        (
            result_channel,
            "assert_result_reading_completeness",
            "Draft result readings incomplete",
        ),
        # Keyed by application operation, not by draft type (ADR-410): one card each.
        (
            card_completeness,
            "assert_operation_card_completeness",
            "Application operation cards incomplete",
        ),
        # What a lived-in account sends says a model holds it (spec 2026-12-22).
        (disclosure_check, "assert_disclosure_complete", "Draft disclosures incomplete"),
    ],
)
def test_an_incomplete_registry_stops_the_boot_and_is_named(
    monkeypatch: pytest.MonkeyPatch, module: object, assertion: str, title: str
) -> None:
    def refuse() -> None:
        raise AssertionError("missing: some_draft_type")

    monkeypatch.setattr(module, assertion, refuse)

    with pytest.raises(RuntimeError, match=f"{title}: missing: some_draft_type"):
        validate_draft_registries()


def test_a_registry_that_names_its_own_failure_is_titled_all_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A check may raise the boot's own error: it is said like the others, never let by."""

    def refuse() -> None:
        raise StartupCompletenessError("undeclared draft type some_draft_type")

    monkeypatch.setattr(disclosure_check, "assert_disclosure_complete", refuse)

    with pytest.raises(StartupCompletenessError, match="Draft disclosures incomplete: undeclared"):
        validate_draft_registries()
