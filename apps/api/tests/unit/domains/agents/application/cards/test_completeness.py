"""Every acting application operation has its card, or a stated reason to have none.

The guard is proven both ways: it holds on the real registry, and it bites on
a failing fixture — an operation nobody carded, a word nobody wrote.
"""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.application import draft_rendering
from src.domains.agents.application.cards import completeness
from src.domains.agents.application.cards.completeness import (
    assert_operation_card_completeness,
    card_defects,
    drawable_icons,
)
from src.domains.agents.application.cards.model import Consequence, Fact, Nature, View
from src.domains.agents.application.cards.registry import OPERATION_VIEWS
from src.domains.agents.application.confirmation_policy import never_requires_confirmation
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.operation_spec import OperationKind
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.drafts.card_spec import Note
from tests._repo_paths import repo_root_or_skip
from tests.unit.domains.agents.application.cards.drafts import recorded

pytestmark = pytest.mark.unit

ACTING = [spec for spec in APPLICATION_OPERATIONS.all() if spec.kind is not OperationKind.READ]


def test_every_acting_operation_has_a_complete_card() -> None:
    assert card_defects() == []
    assert_operation_card_completeness()


def test_an_operation_nobody_carded_stops_the_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    orphan = "reminder.create"
    views = {operation: view for operation, view in OPERATION_VIEWS.items() if operation != orphan}
    monkeypatch.setattr(completeness, "OPERATION_VIEWS", views)
    with pytest.raises(AssertionError, match=re.escape(f"no declared card: {orphan}")):
        assert_operation_card_completeness()


def test_a_card_for_an_operation_that_never_asks_stops_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A card nobody can be shown is a declaration that lies about the operation."""
    silent = next(
        spec.operation_id
        for spec in ACTING
        if never_requires_confirmation(spec.operation_id, spec.input_model.model_fields)
    )
    shown = View(Nature.UPDATE, "settings", flat=True)
    monkeypatch.setattr(completeness, "OPERATION_VIEWS", {**OPERATION_VIEWS, silent: shown})
    with pytest.raises(
        AssertionError, match=re.escape(f"a card for an operation that never asks: {silent}")
    ):
        assert_operation_card_completeness()


def test_an_operation_with_no_card_reaching_the_door_is_said_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defence in depth: the boot refuses it, and the door never dumps its envelope."""
    orphan = "reminder.create"
    views = {operation: view for operation, view in OPERATION_VIEWS.items() if operation != orphan}
    monkeypatch.setattr(draft_rendering, "OPERATION_VIEWS", views)
    labels = get_draft_preview_labels("fr")
    lines = render_application_preview(recorded(orphan), labels, lambda value: value or "")
    assert lines == [Note(text=labels["application_unavailable"])]


def test_a_card_naming_a_word_nobody_wrote_stops_the_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    wordless = View(
        Nature.CREATE, "reminder", (Fact("reminder_to_create.id", "card.label.nowhere"),)
    )
    monkeypatch.setattr(
        completeness, "OPERATION_VIEWS", {**OPERATION_VIEWS, "reminder.create": wordless}
    )
    defects = card_defects()
    assert len(defects) == len(APPLICATION_CARD_TITLES)
    assert all("reminder.create: no word" in defect for defect in defects)
    assert all("card.label.nowhere" in defect for defect in defects)


def test_a_card_of_an_unknown_family_or_with_nothing_to_say_stops_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mute = View(Nature.RUN, "nowhere")
    monkeypatch.setattr(
        completeness, "OPERATION_VIEWS", {**OPERATION_VIEWS, "reminder.create": mute}
    )
    assert card_defects() == [
        "reminder.create: unknown family 'nowhere'",
        "reminder.create: a card that says nothing (no fact, no consequence)",
    ]


def test_a_card_with_only_what_follows_says_something(monkeypatch: pytest.MonkeyPatch) -> None:
    """An act with nothing to show (an export's preparation) still says what follows it."""
    announced = View(Nature.RUN, "reminder", consequences=(Consequence("card.note.permanent"),))
    monkeypatch.setattr(
        completeness, "OPERATION_VIEWS", {**OPERATION_VIEWS, "reminder.create": announced}
    )
    assert card_defects() == []


def test_an_operation_that_never_asks_cannot_be_asked_an_empty_request() -> None:
    """« Never asks » is derived from the settings a request names: it must name one."""
    silent = [
        spec
        for spec in ACTING
        if never_requires_confirmation(spec.operation_id, spec.input_model.model_fields)
    ]
    assert silent, "the derived category is exercised"
    for spec in silent:
        with pytest.raises(ValidationError):
            spec.input_model.model_validate({})


def test_every_icon_a_card_can_draw_is_known_to_the_chat() -> None:
    """An unknown name keeps the font's glyph beside cards drawn in the person's icon style."""
    source = (
        repo_root_or_skip() / "apps/web/src/components/chat/material-symbol-icons.ts"
    ).read_text(encoding="utf-8")
    known = set(re.findall(r"^\s*'?([a-z_0-9]+)'?:", source, re.MULTILINE))
    assert len(known) > 100
    assert drawable_icons() - known == set()
