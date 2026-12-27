"""A new event's card says which calendar it goes in, and what it could go in travels apart.

The calendar's name is part of what a person approves. The other calendars are not: held in
the content, an unrelated one renamed between the card and the « yes » would change the digest
of a draft nobody touched (``effects/digest``), and a ticket's approval would be lost.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.display.icons import Icons
from src.domains.agents.draft_destination import DESTINATIONS_FIELD, DraftDestination
from src.domains.agents.drafts import create_event_draft
from src.domains.agents.drafts.card_html import CardSurface
from src.domains.agents.drafts.card_spec import to_markdown_lines
from src.domains.agents.drafts.models import Draft, DraftType, EventDraftInput
from src.domains.agents.drafts.preview_event import render_event
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.orchestration.step_results import (
    PendingDraftInfo,
    drafts_of,
    pending_draft_infos,
)

pytestmark = pytest.mark.unit

_EVENT: dict[str, Any] = {
    "summary": "Dentist",
    "start_datetime": "2027-01-04T09:00:00",
    "end_datetime": "2027-01-04T10:00:00",
    "timezone": "America/New_York",
}
_PLACES = (
    DraftDestination(id="work@group.example.com", name="Work"),
    DraftDestination(id="me@example.com", name="me@example.com", main=True),
)


def _output(**fields: Any) -> Any:
    return create_event_draft(
        **_EVENT,
        calendar_id=_PLACES[0].id,
        user_language="en",
        **{"destinations": _PLACES, **fields},
    )


def _content(output: Any) -> dict[str, Any]:
    (item,) = output.registry_updates.values()
    content: dict[str, Any] = item.payload["content"]
    return content


class TestTheCard:
    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    def test_it_names_the_calendar_under_the_times(self, language: str) -> None:
        labels = get_draft_preview_labels(language)

        rows = render_event({**_EVENT, "calendar_name": "Work"}, labels, lambda s: s or "")

        assert labels["calendar"]
        lines = to_markdown_lines(rows, labels["separator"])
        row = next(line for line in lines if labels["calendar"] in line)
        assert row.endswith("Work")
        assert lines.index(row) > next(i for i, line in enumerate(lines) if "10:00" in line)

    def test_a_card_whose_calendar_is_not_known_says_nothing_of_it(self) -> None:
        labels = get_draft_preview_labels("en")

        lines = to_markdown_lines(render_event(_EVENT, labels, lambda s: s or ""), ": ")

        assert not [line for line in lines if labels["calendar"] in line]


class TestTheContent:
    def test_it_holds_the_name_of_the_calendar_and_nothing_of_the_others(self) -> None:
        output = _output(calendar_name="Work")

        assert _content(output)["calendar_name"] == "Work"
        assert "me@example.com" not in repr(output.registry_updates)

    def test_a_draft_that_names_no_calendar_reads_as_it_always_did(self) -> None:
        """Its digest is the one a card approved before this field existed."""
        assert "calendar_name" not in EventDraftInput(**_EVENT, user_language="en").model_dump()

    def test_the_calendars_of_the_account_do_not_change_what_was_approved(self) -> None:
        few, many = _output(calendar_name="Work"), _output(calendar_name="Work", destinations=())

        assert draft_digest(_content(few)) == draft_digest(_content(many))


class TestTheirJourneyToTheCorrection:
    def test_both_engines_hand_them_over_with_the_draft(self) -> None:
        """``drafts_of`` is the one reader the pipeline and the loop share."""
        (entry,) = drafts_of(_output(calendar_name="Work"), "create_event_tool", "step_1")

        assert [place["id"] for place in entry[DESTINATIONS_FIELD]] == [p.id for p in _PLACES]
        (pending,) = pending_draft_infos([entry])
        assert tuple(pending.destinations) == _PLACES
        assert PendingDraftInfo(**entry).destinations == pending.destinations

    def test_they_survive_the_state_they_are_kept_in(self) -> None:
        (pending,) = pending_draft_infos(drafts_of(_output(), "create_event_tool", None))

        assert PendingDraftInfo(**pending.model_dump(mode="json")) == pending

    def test_a_draft_that_can_go_nowhere_else_carries_none(self) -> None:
        (entry,) = drafts_of(_output(destinations=None), "create_event_tool", None)

        assert DESTINATIONS_FIELD not in entry
        assert pending_draft_infos([entry])[0].destinations == []


def test_the_chat_s_card_draws_the_calendar_like_the_other_rows() -> None:
    """Its icon, its label, its name; a name somebody else chose is text there too."""
    draft = Draft(type=DraftType.EVENT, content={**_EVENT, "calendar_name": "Work <b>"})

    card = render_confirmation_card(draft, "en", "America/New_York", surface=CardSurface.CHAT)

    row = card[card.index("Calendar") - 200 : card.index("Calendar") + 200]
    assert Icons.CALENDAR in row
    assert "Work &lt;b&gt;" in card and "<b>" not in card
