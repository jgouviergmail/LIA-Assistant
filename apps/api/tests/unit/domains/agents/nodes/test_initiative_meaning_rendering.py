"""The initiative evaluator reads each card by the fields its producer gives a meaning (ADR-062).

Measured 2026-12-07 on the Initiative bench (18 turns with their expected decision, five
light models and the large reference): the summary handed to the evaluator lost what the
decision rests on BEFORE any model read it — only a card's first eight raw fields were kept
(a Google event's own fields pushed its place and time past the cut), nested objects were
skipped (a meeting's end) and every text was cut at 150 characters (the date a mail
proposes). Even the large model then checked the calendar of the day the mail was RECEIVED.
Rendered by meaning, with the tools' first sentence instead of their whole description, the
light models decided right 99 % of the time (101/102) against 94 % for the large one on the
former summary, on 5.2k input tokens instead of 8.5k.
"""

from collections.abc import Iterator

import pytest

from src.core.constants import INITIATIVE_SUMMARY_LIST_MAX_ITEMS
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.application.reminder_catalogue import REMINDERS_READ_MANIFEST
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.emails.get_emails_manifest import get_emails_catalogue_manifest
from src.domains.agents.nodes.initiative_node import (
    _format_execution_summary,
    _format_tools_for_prompt,
)
from src.domains.agents.routes.catalogue_manifests import get_route_catalogue_manifest
from src.domains.agents.tools.card_aliases import bind_event_aliases
from src.domains.agents.weather.catalogue_manifests import get_weather_forecast_catalogue_manifest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _offered() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(
        [get_events_catalogue_manifest, get_emails_catalogue_manifest]
    )
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _rich_event(attendees: int = 4) -> dict[str, object]:
    """A recurring event as Google returns it: its own fields come before the reader's aliases."""
    start = {"dateTime": "2026-12-08T18:30:00+01:00", "timeZone": "Europe/Paris"}
    payload: dict[str, object] = {
        "id": "e16",
        "kind": "calendar#event",
        "status": "confirmed",
        "summary": "Cours de tennis",
        "location": "Tennis Club du Parc, 12 Avenue Verguin, 69006 Lyon",
        "description": "Cours collectif en extérieur, maintenu sauf pluie forte.",
        "recurringEventId": "e16base",
        "transparency": "opaque",
        "visibility": "default",
        "guestsCanInviteOthers": False,
        "privateCopy": False,
        "anyoneCanAddSelf": False,
        "start": start,
        "end": {"dateTime": "2026-12-08T20:00:00+01:00", "timeZone": "Europe/Paris"},
        "attendees": [{"email": f"guest{i}@example.test"} for i in range(attendees)],
        "eventType": "default",
    }
    bind_event_aliases(payload, start)
    return {
        "id": "event_e16",
        "type": "EVENT",
        "payload": payload,
        "meta": {"domain": "event", "tool_name": "get_events_tool"},
    }


def test_an_event_keeps_its_place_and_its_time_whatever_fields_come_first() -> None:
    summary = _format_execution_summary({}, registry={"e": _rich_event()}, current_turn_id=3)
    assert "start.dateTime: 2026-12-08T18:30:00+01:00" in summary
    assert "end.dateTime: 2026-12-08T20:00:00+01:00" in summary
    assert "Tennis Club du Parc, 12 Avenue Verguin, 69006 Lyon" in summary
    for noise in ("transparency", "visibility", "recurringEventId", "privateCopy", "{'"):
        assert noise not in summary


def test_the_former_summary_lost_that_time_the_meaning_keeps_it() -> None:
    """The same card from a producer nobody declared falls back to the raw fields."""
    card = _rich_event()
    card["meta"] = {"domain": "event"}
    summary = _format_execution_summary({}, registry={"e": card}, current_turn_id=3)
    assert "2026-12-08T18:30" not in summary


def test_a_list_is_bounded_and_says_how_many_it_left() -> None:
    attendees = INITIATIVE_SUMMARY_LIST_MAX_ITEMS + 4
    summary = _format_execution_summary(
        {}, registry={"e": _rich_event(attendees)}, current_turn_id=3
    )
    assert f"guest{INITIATIVE_SUMMARY_LIST_MAX_ITEMS - 1}@example.test" in summary
    assert f"guest{INITIATIVE_SUMMARY_LIST_MAX_ITEMS}@example.test" not in summary
    assert "(+4 more)" in summary


def test_a_mail_s_body_keeps_the_date_it_proposes_past_a_label_s_length() -> None:
    body = (
        "Bonjour, suite à votre appel de la semaine dernière concernant la mise à jour de "
        "votre dossier et les pièces justificatives demandées par l'administration, nous "
        "avons bien reçu l'ensemble des documents. Nous vous proposons un rendez-vous le "
        "mardi 15 décembre à 9 h 30 à notre cabinet. Cordialement."
    )
    card = {
        "id": "email_m1",
        "type": "EMAIL",
        "payload": {
            "id": "m1",
            "subject": "Votre rendez-vous",
            "from": "Cabinet Dupont <accueil@cabinet.example>",
            "from_email": "accueil@cabinet.example",
            "body": body,
        },
        "meta": {"domain": "email", "tool_name": "get_emails_tool"},
    }
    summary = _format_execution_summary({}, registry={"m": card}, current_turn_id=3)
    assert "mardi 15 décembre à 9 h 30" in summary
    assert "accueil@cabinet.example" in summary


def test_a_card_its_producer_declares_too_thinly_says_as_much_as_before() -> None:
    """17 producers declare one typed field (an id): meaning never says LESS than before."""
    token = request_tool_manifests_ctx.set([REMINDERS_READ_MANIFEST])
    try:
        card = {
            "id": "reminder_r1",
            "type": "REMINDER",
            "payload": {
                "id": "r1",
                "content": "Appeler le plombier",
                "next_trigger_at": "2026-12-08T08:00:00+00:00",
            },
            "meta": {"domain": "reminder", "tool_name": "get_lia_reminders_tool"},
        }
        summary = _format_execution_summary({}, registry={"r": card}, current_turn_id=3)
    finally:
        request_tool_manifests_ctx.reset(token)
    assert "Appeler le plombier" in summary
    assert "2026-12-08T08:00:00+00:00" in summary


def test_a_snippet_the_body_already_holds_is_not_said_twice() -> None:
    body = "Bonjour, peux-tu passer jeudi 10 décembre à 15 h pour faire le point sur le budget ?"
    card = {
        "id": "email_m2",
        "type": "EMAIL",
        "payload": {"id": "m2", "subject": "Point budget", "snippet": body[:60], "body": body},
        "meta": {"domain": "email", "tool_name": "get_emails_tool"},
    }
    summary = _format_execution_summary({}, registry={"m": card}, current_turn_id=3)
    assert summary.count(body[:60]) == 1
    assert body in summary


def test_the_tools_say_what_they_are_for_and_the_words_of_their_anchors() -> None:
    text = _format_tools_for_prompt(
        [get_route_catalogue_manifest, get_weather_forecast_catalogue_manifest]
    )
    route = next(line for line in text.splitlines() if line.startswith("- get_route_tool:"))
    assert route.startswith(
        "- get_route_tool: Get directions and travel time between two locations."
    )
    assert "**" not in route and "MODES" not in route
    assert "arrival_time:event_start_datetime (" in route and "CALENDAR EVENTS" in route
    assert "avoid_tolls" in route
    weather = next(
        line for line in text.splitlines() if line.startswith("- get_weather_forecast_tool:")
    )
    assert "date:event_start_datetime (" in weather
    assert len(text) < 3_000
