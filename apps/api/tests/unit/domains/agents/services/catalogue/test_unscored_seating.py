"""A turn the selector could not score still offers the tool its request ends with.

Plan lot 6, reproduced on the 2026-11-29 countercheck and on the corpus held out of the
tuning (native semantics implementation journal, lot 6): with no scores (no
English pivot, selector not ready, embedding failure), each domain was seated by its first
registered tool and the first domain drained the cap. « Send an email to the contact » was
offered every contact tool and two mailbox settings, never ``send_email_tool``, even in panic
mode; « tomorrow's weather at the event's place » was offered the current weather, never the
forecast. An unscored turn now takes, within each domain, the tools of the category its intent
names first, and is offered the panic cap. A first candidate that also interleaved the
domains' fill was rejected by the held-out corpus. A scored turn is seated exactly as before;
the panic retry now receives its scores (``test_planner_panic_relevance.py``).
"""

from unittest.mock import MagicMock

import pytest

from src.core.config import get_settings
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.analysis.query_intelligence import IMMEDIATE_INTENTS
from src.domains.agents.services.catalogue.seats import INTENT_CATEGORIES, seat_tools
from src.domains.agents.services.catalogue.strategies.normal_filtering import (
    NormalFilteringStrategy,
)
from src.domains.agents.services.smart_catalogue_service import (
    CatalogueMetrics,
)
from tests.unit.domains.agents.services.catalogue.conftest import (
    make_catalogue_intelligence,
    make_catalogue_manifest,
    wire_placement_domain,
)

pytestmark = pytest.mark.unit


Candidates = list[tuple[dict[str, str], str]]


def _domain(*tools: tuple[str, str]) -> Candidates:
    return [({"name": name}, category) for name, category in tools]


CONTACT_EMAIL = {
    "contact": _domain(
        ("get_contacts_tool", "search"),
        ("create_contact_tool", "create"),
        ("update_contact_tool", "update"),
        ("delete_contact_tool", "delete"),
    ),
    "email": _domain(
        ("get_mailbox_settings_tool", "search"),
        ("set_vacation_responder_tool", "utility"),
        ("send_email_tool", "send"),
        ("get_emails_tool", "search"),
    ),
}
EVENT_WEATHER = {
    "event": _domain(
        ("get_events_tool", "search"),
        ("create_event_tool", "create"),
        ("update_event_tool", "update"),
        ("delete_event_tool", "delete"),
        ("find_availability_tool", "search"),
        ("list_calendars_tool", "search"),
    ),
    "weather": _domain(
        ("get_current_weather_tool", "search"),
        ("get_air_quality_tool", "search"),
        ("get_pollen_forecast_tool", "search"),
        ("get_weather_forecast_tool", "search"),
    ),
}


def _names(
    tools_by_domain: dict[str, Candidates], scores: dict[str, float], cap: int, intent: str
) -> list[str]:
    seats = seat_tools(tools_by_domain, scores, cap, intent=intent)
    return [tool["name"] for tool in seats.tools]


def test_an_unscored_turn_seats_each_domain_by_the_tool_its_intent_names() -> None:
    assert _names(CONTACT_EMAIL, {}, 2, "send") == ["get_contacts_tool", "send_email_tool"]


def test_a_reader_stays_before_writers_for_a_question() -> None:
    assert _names(CONTACT_EMAIL, {}, 4, "search")[:2] == [
        "get_contacts_tool",
        "get_mailbox_settings_tool",
    ]


def test_an_intent_naming_no_category_keeps_registration_order() -> None:
    assert _names(CONTACT_EMAIL, {}, 2, "chat") == [
        "get_contacts_tool",
        "get_mailbox_settings_tool",
    ]


def test_a_scored_turn_is_seated_as_before() -> None:
    scores = {"send_email_tool": 0.9, "get_contacts_tool": 0.8}
    # Relevance within a domain, the first domain filled first: the intent is not read.
    assert _names(CONTACT_EMAIL, scores, 4, "send") == [
        "get_contacts_tool",
        "send_email_tool",
        "create_contact_tool",
        "update_contact_tool",
    ]


def _menu(scores: dict[str, float] | None) -> list[str]:
    """The normal strategy's menu for two domains holding more tools than either cap."""
    panic_cap = get_settings().planner_catalogue_panic_max_tools
    manifests = [
        make_catalogue_manifest(f"get_{domain}_{index}_tool", agent=f"{domain}_agent")
        for domain in ("event", "weather")
        for index in range(panic_cap)
    ]
    service = MagicMock()
    service._metrics = CatalogueMetrics()
    service.TOKEN_ESTIMATES = {}
    service._extract_domain = lambda manifest: manifest.agent.removesuffix("_agent")
    wire_placement_domain(service)
    service._manifest_to_dict = lambda manifest: {"name": manifest.name}
    service._estimate_full_tokens = lambda domains: 0
    token = request_tool_manifests_ctx.set(manifests)
    try:
        catalogue = NormalFilteringStrategy(service=service).filter(
            make_catalogue_intelligence(domains=["event", "weather"]),
            {"all_scores": scores} if scores is not None else None,
        )
    finally:
        request_tool_manifests_ctx.reset(token)
    return catalogue.get_tool_names()


def test_an_unscored_turn_is_offered_the_panic_cap() -> None:
    settings = get_settings()
    assert settings.planner_catalogue_panic_max_tools > settings.planner_catalogue_max_tools
    assert len(_menu(None)) == settings.planner_catalogue_panic_max_tools


def test_a_scored_turn_keeps_the_normal_cap() -> None:
    scores = dict.fromkeys(_menu(None), 0.9)
    assert len(_menu(scores)) == get_settings().planner_catalogue_max_tools


def test_every_analyzer_intent_names_its_category_or_none_on_purpose() -> None:
    """A new intent must be mapped: unmapped, its unscored turns fall back to position.

    ``chat`` is the one intent that names no tool category: a conversation has no tool
    to put first.
    """
    assert set(INTENT_CATEGORIES) == IMMEDIATE_INTENTS - {"chat"}
