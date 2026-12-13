"""The reminder cards a person confirms, read through the application's own doors.

Each test builds a real draft (``drafts.py``) and reads the card the chat draws
(``build_card_spec``): the title, the icon, and what is said — in words, in the
reader's zone, never as the JSON the card used to dump.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.reminder_update_schemas import ReminderUpdateChanges
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_spec import CardSpec, Note, PreviewLine, Row
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import build_card_spec
from tests.unit.domains.agents.application.cards.drafts import (
    READER_ZONE,
    reminder_creation,
    reminder_removal,
    reminder_update,
)

pytestmark = pytest.mark.unit

UNAVAILABLE = DRAFT_PREVIEW_LABELS["fr"]["application_unavailable"]
#: The bell of a reminder, and the marks a change and a removal put before it
#: (the classic cards' own convention), by name: no invisible selector in the source.
BELL = "\N{BELL}"
CHANGED_BELL = "\N{MEMO}\N{BELL}"
REMOVED_BELL = "\N{WASTEBASKET}\N{VARIATION SELECTOR-16}\N{BELL}"


def _card(content: dict[str, object], language: str = "fr") -> CardSpec:
    draft = Draft(type=DraftType.APPLICATION_ACTION, content=content)
    return build_card_spec(draft, language, READER_ZONE)


def _said(spec: CardSpec) -> list[PreviewLine]:
    """What the card says, less its foot: how long the approval holds."""
    foot = spec.lines[-1]
    assert isinstance(foot, Note) and foot.icon == Icons.TIMER
    return list(spec.lines[:-1])


class TestCreation:
    def test_a_one_shot_reminder_says_what_and_when_in_the_readers_zone(self) -> None:
        spec = _card(reminder_creation())
        assert (spec.title, spec.icon, spec.emoji) == ("Créer un rappel", Icons.REMINDER, BELL)
        assert _said(spec) == [
            Row("Rappel", "Appeler le dentiste", icon=Icons.TEXT),
            Row("Prochain rappel", "jeudi 15 janvier 2099 à 04:03", icon=Icons.CALENDAR),
        ]

    def test_a_weekly_reminder_says_its_rhythm_and_the_zone_it_is_kept_in(self) -> None:
        assert _said(_card(reminder_creation(weekly=True))) == [
            Row("Rappel", "Appeler le dentiste", icon=Icons.TEXT),
            Row(
                "Répétition",
                "Toutes les semaines, le lundi, à 19:00 (Europe/Paris)",
                icon=Icons.SCHEDULE,
            ),
            Row("Prochain rappel", "lundi 05 janvier 2099 à 13:00", icon=Icons.CALENDAR),
        ]

    def test_the_card_ends_on_how_long_the_approval_holds(self) -> None:
        foot = _card(reminder_creation()).lines[-1]
        assert isinstance(foot, Note) and foot.icon == Icons.TIMER
        assert re.fullmatch(r"Valable jusqu’à (demain )?\d\d:\d\d", foot.text)

    @pytest.mark.parametrize(
        "tamper",
        [
            {"command_id": str(uuid4())},
            {"before": {"reminder_to_create": {"content": "already there"}}},
        ],
    )
    def test_a_creation_whose_sides_disagree_is_unavailable(
        self, tamper: dict[str, object]
    ) -> None:
        spec = _card({**reminder_creation(), **tamper})
        assert spec.lines == (Note(UNAVAILABLE),)


def test_a_card_that_cannot_be_read_says_so_and_never_breaks_the_turn() -> None:
    """A labels table missing a word of the card is a defect the boot refuses; a
    turn that meets one anyway shows the unavailable sentence, not a traceback."""
    for missing in ("card.language", "card.label.reminder", "card.validity"):
        partial = dict(DRAFT_PREVIEW_LABELS["fr"])
        del partial[missing]
        lines = render_application_preview(reminder_creation(), partial, lambda value: value or "")
        assert lines == [Note(UNAVAILABLE)], missing


class TestUpdate:
    def test_a_new_wording_reads_old_then_new_beside_what_stays(self) -> None:
        content = reminder_update(ReminderUpdateChanges(content="Appeler le médecin"))
        spec = _card(content)
        assert (spec.title, spec.icon, spec.emoji) == (
            "Modifier un rappel",
            Icons.EDIT,
            CHANGED_BELL,
        )
        assert _said(spec) == [
            Row("Rappel", "Appeler le dentiste → Appeler le médecin", icon=Icons.TEXT),
            Row("Prochain rappel", "jeudi 15 janvier 2099 à 04:03", icon=Icons.CALENDAR),
        ]

    def test_a_moved_reminder_reads_both_moments_and_its_new_zone(self) -> None:
        moved = datetime(2099, 1, 20, 9, 0, tzinfo=UTC)
        assert _said(_card(reminder_update(ReminderUpdateChanges(trigger_at=moved)))) == [
            Row("Rappel", "Appeler le dentiste", icon=Icons.TEXT),
            Row(
                "Prochain rappel",
                "jeudi 15 janvier 2099 à 04:03 → mardi 20 janvier 2099 à 04:00",
                icon=Icons.CALENDAR,
            ),
            Row("Fuseau horaire", "Europe/Paris → America/New_York", icon=Icons.PUBLIC),
        ]

    def test_an_update_whose_snapshot_moved_between_its_sides_is_unavailable(self) -> None:
        content = reminder_update(ReminderUpdateChanges(content="Appeler le médecin"))
        before = content["before"]
        assert isinstance(before, dict)
        configuration = before["reminder_configuration"]
        assert isinstance(configuration, dict)
        forged = {**configuration, "requested_timezone": "Asia/Tokyo"}
        spec = _card({**content, "before": {"reminder_configuration": forged}})
        assert spec.lines == (Note(UNAVAILABLE),)


class TestRemoval:
    def test_a_one_shot_reminder_names_what_goes(self) -> None:
        spec = _card(reminder_removal())
        assert (spec.title, spec.icon, spec.emoji) == (
            "Supprimer un rappel",
            Icons.DELETE,
            REMOVED_BELL,
        )
        assert _said(spec) == [
            Row("Rappel", "Appeler le dentiste", icon=Icons.TEXT),
            Row("Prochain rappel", "jeudi 15 janvier 2099 à 04:03", icon=Icons.CALENDAR),
        ]

    def test_a_repeating_reminder_says_the_whole_series_goes(self) -> None:
        assert _said(_card(reminder_removal(weekly=True))) == [
            Row("Rappel", "Appeler le dentiste", icon=Icons.TEXT),
            Row(
                "Répétition",
                "Toutes les semaines, le lundi, à 19:00 (Europe/Paris)",
                icon=Icons.SCHEDULE,
            ),
            Row("Prochain rappel", "lundi 05 janvier 2099 à 13:00", icon=Icons.CALENDAR),
            Note("Toutes ses occurrences à venir sont supprimées.", icon=Icons.INFO),
        ]


@pytest.mark.parametrize("language", list(DRAFT_PREVIEW_LABELS))
@pytest.mark.parametrize(
    "content",
    [reminder_creation(weekly=True), reminder_removal(weekly=True)],
    ids=["creation", "removal"],
)
def test_every_language_draws_the_card_in_its_own_words(
    language: Language, content: dict[str, object]
) -> None:
    spec = _card(content, language)
    said = " ".join(
        str(getattr(line, "value", "")) + getattr(line, "text", "") for line in spec.lines
    )
    assert spec.title == APPLICATION_CARD_TITLES[language][str(content["operation_id"])]
    assert len(spec.lines) >= 4 and "{" not in said and "freq" not in said
