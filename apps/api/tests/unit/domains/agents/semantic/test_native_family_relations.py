"""The other relations lot 5c's typing creates: each proposed where it holds, nowhere else.

Beside the five named relations (inbox analysis, RAG document, ticket order, contact groups,
mailbox handles, each in its own module), typing a parameter makes the planner's generator
propose a source for it. Each such relation is proven here by its positive path and by a
neighbour of the same JSON shape the generator must not propose.
"""

import pytest

from src.domains.agents.calendar.answer_manifest import respond_to_event_catalogue_manifest
from src.domains.agents.calendar.calendars_manifest import list_calendars_catalogue_manifest
from src.domains.agents.calendar.catalogue_manifests import (
    create_event_catalogue_manifest,
    get_events_catalogue_manifest,
)
from src.domains.agents.emails.inbox_analysis_manifest import (
    get_inbox_analysis_catalogue_manifest,
)
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.google_contacts.person_overview_manifest import (
    get_person_overview_catalogue_manifest,
)
from src.domains.agents.peer.catalogue_manifests import (
    get_peer_availability_catalogue_manifest,
    get_peer_tasks_catalogue_manifest,
    list_peer_connections_catalogue_manifest,
    send_peer_message_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.tasks.catalogue_manifests import (
    create_task_catalogue_manifest,
    list_task_lists_catalogue_manifest,
)
from src.domains.agents.workboard.catalogue_manifests import list_tickets_catalogue_manifest
from tests.helpers.semantic_links import suggested

pytestmark = pytest.mark.unit


class TestTheCalendarAnInvitationIsAnsweredIn:
    def test_a_listed_calendar_names_it(self) -> None:
        assert suggested(
            list_calendars_catalogue_manifest, respond_to_event_catalogue_manifest, "calendar_id"
        ) == ["$steps.source.calendars[0].id"]

    def test_a_task_list_never_stands_for_a_calendar(self) -> None:
        assert (
            suggested(
                list_task_lists_catalogue_manifest,
                respond_to_event_catalogue_manifest,
                "calendar_id",
            )
            == []
        )


NAME_DESIGNATIONS = [
    (get_person_overview_catalogue_manifest, "person_name"),
    (get_peer_availability_catalogue_manifest, "peer_name"),
    (get_peer_tasks_catalogue_manifest, "peer_name"),
    (send_peer_message_catalogue_manifest, "recipient_name"),
]


class TestANameTheToolResolvesKeepsItsResolver:
    """A pronounceable name the tool resolves is no handle (ADR-183, tool creation guide).

    Typing it would publish its description to every catalogue and offer every listed name,
    without fixing anything: it keeps a control disposition and proposes no source.
    """

    @pytest.mark.parametrize(("consumer", "leaf"), NAME_DESIGNATIONS)
    def test_it_carries_no_type_and_says_why(self, consumer: ToolManifest, leaf: str) -> None:
        parameter = next(p for p in consumer.parameters if p.name == leaf)
        assert parameter.semantic_type is None
        assert parameter.semantic_disposition is not None
        assert "resolved by the tool" in parameter.semantic_disposition.reason

    @pytest.mark.parametrize(("consumer", "leaf"), NAME_DESIGNATIONS)
    @pytest.mark.parametrize(
        "source", [get_contacts_catalogue_manifest, list_peer_connections_catalogue_manifest]
    )
    def test_no_listed_name_is_forced_on_it(
        self, source: ToolManifest, consumer: ToolManifest, leaf: str
    ) -> None:
        assert suggested(source, consumer, leaf) == []


class TestTheLastDayOfAnEventSeries:
    def test_a_civil_day_ends_the_series(self) -> None:
        assert "$steps.source.rows[0].deadline" in suggested(
            get_inbox_analysis_catalogue_manifest, create_event_catalogue_manifest, "until_date"
        )

    def test_an_event_s_start_instant_never_ends_a_series(self) -> None:
        assert (
            suggested(get_events_catalogue_manifest, create_event_catalogue_manifest, "until_date")
            == []
        )


class TestWhenATaskReminds:
    def test_the_reminder_is_an_instant_like_the_due_date(self) -> None:
        parameters = {p.name: p for p in create_task_catalogue_manifest.parameters}
        assert parameters["reminder"].semantic_type == parameters["due"].semantic_type

    def test_an_instant_feeds_it(self) -> None:
        assert "$steps.source.tickets[0].due_at" in suggested(
            list_tickets_catalogue_manifest, create_task_catalogue_manifest, "reminder"
        )

    def test_a_civil_day_or_an_event_start_never_does(self) -> None:
        assert (
            suggested(
                get_inbox_analysis_catalogue_manifest, create_task_catalogue_manifest, "reminder"
            )
            == []
        )
