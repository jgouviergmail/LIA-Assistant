"""The chat's ticket card says a built-in lane and who holds its tickets (ADR-276, 2026-12-24).

A ticket filed in « Ideas » or « Bugs » is held by the administration, a role
and no account. Three things only the rendered card can prove:

- **the holder is said as what it is**: « the administration », in the
  interface's own words — never « a person », which is what the card said of
  every holder that was not LIA;
- **the lane takes the category's place under the board's name for it**, in the
  six languages, and a value the board does not have is left out, never shown
  as a raw code;
- **whose ticket an administrator reads is a name**, drawn as text: an
  account's name is somebody else's words.
"""

from typing import Any

import pytest

from src.core.i18n import SUPPORTED_LANGUAGES
from src.core.i18n_cards import card_label
from src.domains.agents.application.setting_choices import setting_choices
from src.domains.agents.display.components.base import RenderContext, escape_html
from src.domains.agents.display.components.snapshot_cards import TicketCard
from src.domains.agents.display.ticket_labels import (
    ticket_administration_label,
    ticket_filed_by_label,
    ticket_lane_label,
)
from src.domains.workboard.constants import AssigneeKind, FeedbackLane

pytestmark = pytest.mark.unit

LANES = list(FeedbackLane)


def _card(language: str = "en", **facts: Any) -> str:
    ticket = {"title": "The reminder never rang", "status": "todo", "priority": "medium", **facts}
    return TicketCard().render(ticket, RenderContext(language=language))


class TestTheWordsAreTheBoards:
    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    def test_the_administration_has_a_name_in_every_language(self, language: str) -> None:
        said = ticket_administration_label(language)
        assert said == setting_choices()["workboard.party"][language]["admin"]
        assert said and said != AssigneeKind.ADMIN.value

    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    @pytest.mark.parametrize("lane", LANES, ids=lambda lane: lane.value)
    def test_each_lane_has_a_name_in_every_language(
        self, lane: FeedbackLane, language: str
    ) -> None:
        said = ticket_lane_label(lane, language)
        assert said == setting_choices()["workboard.lane"][language][lane.value]
        assert said and said != lane.value

    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    def test_whose_ticket_it_is_is_a_sentence_around_the_name(self, language: str) -> None:
        said = ticket_filed_by_label("Marie Curie", language)
        assert "Marie Curie" in said and "{{" not in said
        # The interface's own sentence, never the bare name: a name alone beside
        # « the administration » would read as a second holder.
        assert said != "Marie Curie"

    def test_a_language_written_another_way_reads_the_same_words(self) -> None:
        assert ticket_administration_label("zh") == ticket_administration_label("zh-CN")


class TestTheCard:
    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    @pytest.mark.parametrize("lane", LANES, ids=lambda lane: lane.value)
    def test_it_says_the_lane_and_that_the_administration_holds_it(
        self, lane: FeedbackLane, language: str
    ) -> None:
        card = _card(language, assignee_kind="admin", lane=lane.value)
        assert escape_html(ticket_administration_label(language)) in card
        assert escape_html(ticket_lane_label(lane, language)) in card
        # A role is no person: the card stops saying one holds it.
        assert f">{escape_html(card_label('person', language))}<" not in card

    def test_an_ordinary_ticket_is_still_held_by_a_person_and_shows_no_lane(self) -> None:
        card = _card("en", assignee_kind="human", lane=None)
        assert f">{card_label('person', 'en')}<" in card
        assert ticket_administration_label("en") not in card
        assert card.count(">label<") == 0

    def test_lia_still_holds_what_lia_holds(self) -> None:
        assert ">LIA<" in _card("en", assignee_kind="lia")

    def test_a_lane_the_board_does_not_have_is_left_out(self) -> None:
        card = _card("en", assignee_kind="admin", lane="praise")
        assert "praise" not in card and card.count(">label<") == 0

    def test_an_administrator_reads_whose_ticket_it_is_as_text(self) -> None:
        card = _card("en", assignee_kind="admin", lane="bugs", filed_by="<b>Marie</b> & co")
        assert escape_html(ticket_filed_by_label("<b>Marie</b> & co", "en")) in card
        assert "<b>Marie</b>" not in card

    def test_nobody_is_named_when_no_name_was_read(self) -> None:
        with_name = _card("en", assignee_kind="admin", lane="bugs", filed_by="Marie Curie")
        without = _card("en", assignee_kind="admin", lane="bugs", filed_by=None)
        assert "Marie Curie" in with_name
        chip = 'class="lia-chip'
        assert with_name.count(chip) == without.count(chip) + 1

    def test_a_step_says_its_own_lane(self) -> None:
        """A step is not filed where its parent is: each says where it is."""
        card = _card(
            "en",
            assignee_kind="human",
            children=[
                {"title": "Filed", "status": "todo", "assignee_kind": "admin", "lane": "ideas"},
                {"title": "Kept", "status": "todo", "assignee_kind": "human", "lane": None},
            ],
        )
        assert card.count(f">{ticket_lane_label(FeedbackLane.IDEAS, 'en')}<") == 1
