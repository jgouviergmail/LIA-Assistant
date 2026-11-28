"""Only the final answer's selected records may become HTML cards.

A weather reading is the exception an undeclared answer makes (ADR-332, 2026-11-25):
it is what the person asked for, not a candidate the answer picks among.
"""

from typing import Any

import pytest

from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.response_node import (
    _apply_relevant_ids_filtering,
    _render_response_html,
)

pytestmark = pytest.mark.unit


def test_cards_without_a_model_selection_do_not_display_every_search_result() -> None:
    content, selected = _apply_relevant_ids_filtering(
        final_content="Only one appointment matters.",
        original_content="Only one appointment matters.",
        current_turn_registry={"event_a": {"type": "EVENT"}, "event_b": {"type": "EVENT"}},
        state=MessagesState(),
        result_domains={"events"},
        last_user_message="Find a useful appointment.",
        run_id="selection-proof",
        require_selection=True,
    )
    assert selected == {}
    assert content == "Only one appointment matters."


def test_empty_selection_in_a_mixed_weather_email_turn_stays_empty() -> None:
    content, selected = _apply_relevant_ids_filtering(
        final_content="<relevant_ids></relevant_ids>No useful matches.",
        original_content="<relevant_ids></relevant_ids>No useful matches.",
        current_turn_registry={
            "email_a": {"type": "EMAIL", "payload": {"subject": "Discarded email"}},
            "weather_a": {"type": "WEATHER", "payload": {"temperature": 12}},
        },
        state=MessagesState(),
        result_domains={"emails", "weathers"},
        last_user_message="Find a useful appointment.",
        run_id="selection-proof",
    )
    assert selected == {}
    assert content == "No useful matches."


@pytest.mark.parametrize("display_mode", ["cards", "html_cards"])
def test_rejected_reference_records_are_not_reintroduced_by_html_fallback(
    display_mode: str,
) -> None:
    answer = _render_response_html(
        final_content="No useful matches.",
        current_turn_registry={},
        resolved_context_for_html={
            "items": [{"id": "discarded", "subject": "Discarded email", "from": "a@example.com"}]
        },
        user_display_mode=display_mode,
        user_viewport="desktop",
        user_language="en",
        user_timezone="UTC",
        run_id="selection-proof",
    )
    assert answer == "No useful matches."


def test_selection_keeps_only_answer_records_and_required_widgets() -> None:
    content, selected = _apply_relevant_ids_filtering(
        final_content="<relevant_ids>email_useful</relevant_ids>Here is the useful email.",
        original_content="<relevant_ids>email_useful</relevant_ids>Here is the useful email.",
        current_turn_registry={
            "email_useful": {"type": "EMAIL", "payload": {"subject": "Useful"}},
            "email_unused": {"type": "EMAIL", "payload": {"subject": "Unused"}},
            "draft_action": {"type": "DRAFT", "payload": {}},
        },
        state=MessagesState(),
        result_domains={"emails"},
        last_user_message="Find the useful email.",
        run_id="selection-proof",
    )
    assert selected is not None
    assert set(selected) == {"email_useful", "draft_action"}
    answer = _render_response_html(
        final_content=content,
        current_turn_registry={
            key: value for key, value in selected.items() if key != "draft_action"
        },
        resolved_context_for_html=None,
        user_display_mode="cards",
        user_viewport="desktop",
        user_language="en",
        user_timezone="UTC",
        run_id="selection-proof",
    )
    assert "Useful" in answer
    assert "Unused" not in answer


def test_proactive_search_candidates_also_need_selection_in_cards_mode() -> None:
    _, selected = _apply_relevant_ids_filtering(
        final_content="<relevant_ids>email_useful</relevant_ids>Useful email.",
        original_content="<relevant_ids>email_useful</relevant_ids>Useful email.",
        current_turn_registry={
            "email_useful": {"type": "EMAIL"},
            "event_unused": {"type": "EVENT"},
        },
        state=MessagesState(initiative_results=[{"registry_ids": ["event_unused"]}]),
        result_domains={"emails", "events"},
        last_user_message="Find a useful email.",
        run_id="selection-proof",
        require_selection=True,
    )
    assert selected is not None
    assert set(selected) == {"email_useful"}


_WEATHER: dict[str, Any] = {
    "type": "WEATHER",
    "payload": {
        "location": {"name": "Annecy", "country": "FR"},
        "date": "2026-11-26",
        "temp_min": 3,
        "temp_max": 9,
        "description": "Nuageux",
        "type": "forecast",
        "source": "google_weather",
    },
}
_EMAIL: dict[str, Any] = {"type": "EMAIL", "payload": {"subject": "Discarded email"}}


def _select(
    answer: str, registry: dict[str, Any], *, initiative: tuple[str, ...] = ()
) -> dict[str, Any]:
    _, selected = _apply_relevant_ids_filtering(
        final_content=answer,
        original_content=answer,
        current_turn_registry=registry,
        state=MessagesState(initiative_results=[{"registry_ids": list(initiative)}]),
        result_domains={"weathers"},
        last_user_message="What is the weather tomorrow?",
        run_id="selection-proof",
        require_selection=True,
    )
    assert selected is not None
    return selected


@pytest.mark.parametrize("display_mode", ["cards", "html_cards"])
def test_a_weather_reading_is_drawn_when_the_answer_declares_nothing(display_mode: str) -> None:
    answer = "Cloudy tomorrow, between 3 and 9 degrees."
    selected = _select(answer, {"weather_a": _WEATHER, "weather_b": _WEATHER})
    assert list(selected) == ["weather_a", "weather_b"]
    drawn = _render_response_html(
        final_content=answer,
        current_turn_registry=selected,
        resolved_context_for_html=None,
        user_display_mode=display_mode,
        user_viewport="desktop",
        user_language="en",
        user_timezone="UTC",
        run_id="selection-proof",
    )
    assert answer in drawn
    assert "lia-weather" in drawn
    assert "Annecy" in drawn


def test_a_weather_reading_is_recognised_as_a_registry_item_too() -> None:
    item = RegistryItem(
        id="weather_a",
        type=RegistryItemType.WEATHER,
        payload=_WEATHER["payload"],
        meta=RegistryItemMeta(source="google_weather", domain="weather"),
    )
    assert list(_select("Cloudy tomorrow.", {"weather_a": item})) == ["weather_a"]


def test_an_undeclared_mixed_turn_draws_its_weather_and_no_search_result() -> None:
    selected = _select("Cloudy tomorrow.", {"email_a": _EMAIL, "weather_a": _WEATHER})
    assert set(selected) == {"weather_a"}


def test_the_weather_an_initiative_fetched_still_needs_a_selection() -> None:
    assert _select("Nothing new.", {"weather_a": _WEATHER}, initiative=("weather_a",)) == {}


@pytest.mark.parametrize(
    "declaration", ["<relevant_ids></relevant_ids>", "<relevant_ids>email_a</relevant_ids>"]
)
def test_a_declaration_is_obeyed_even_when_it_leaves_the_weather_out(declaration: str) -> None:
    selected = _select(declaration + "Done.", {"email_a": _EMAIL, "weather_a": _WEATHER})
    assert "weather_a" not in selected
