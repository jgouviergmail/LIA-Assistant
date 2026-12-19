"""The heartbeat decision bench: every stated context still builds, and reads as production reads it.

A measurement nobody runs in CI rots in silence. On 2026-12-15 one of its scenarios could no
longer be built — a field added to the served moment months earlier — so the bench stopped
at its first sizing, on every scenario, whatever was being measured. Nothing here asks a
model: the contexts are stated, rendered by the decision's own door and sized by nobody.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from scripts.heartbeat import measure_decisions as bench
from src.domains.heartbeat import prompts
from src.domains.heartbeat.schemas import BACKGROUND_SOURCE_LABELS, HeartbeatContext

pytestmark = pytest.mark.unit

#: A person away from UTC: a scenario stated on a clock is proven on a clock.
PERSON = SimpleNamespace(
    timezone="America/Toronto", heartbeat_notify_start_hour=9, heartbeat_notify_end_hour=22
)


def _stated(key: str) -> HeartbeatContext:
    scenario = next(scenario for scenario in bench.SCENARIOS if scenario.key == key)
    return bench._context(scenario, PERSON)


def test_every_scenario_has_a_name_of_its_own() -> None:
    keys = [scenario.key for scenario in bench.SCENARIOS]

    assert len(keys) == len(set(keys))
    assert {scenario.expected for scenario in bench.SCENARIOS} == {"notify", "skip", None}


@pytest.mark.parametrize("key", [scenario.key for scenario in bench.SCENARIOS])
def test_a_scenario_states_a_context_the_decision_is_asked_about(key: str) -> None:
    context = _stated(key)

    # Production asks no model about a context that holds nothing a decision can rest on.
    assert context.has_meaningful_context(), f"{key}: the decision would never be asked"
    system, human = bench._messages(context, "en", "current", None)
    assert context.to_prompt_context() in str(human.content)
    assert str(system.content).strip()


def test_the_clock_a_scenario_is_stated_at_is_the_persons() -> None:
    scenario = next(scenario for scenario in bench.SCENARIOS if scenario.key == "meeting_soon")
    context = bench._context(scenario, PERSON)

    assert context.user_local_time is not None
    assert (context.user_local_time.hour, context.user_local_time.minute) == scenario.clock
    assert str(context.user_local_time.tzinfo) == "America/Toronto"
    assert context.notify_window == (9, 22)


def test_the_floors_applied_are_the_decision_doors_own() -> None:
    """A bench applying a copy of the chain would measure a door that does not exist."""
    assert bench.held_to_the_floors is prompts.held_to_the_floors


@pytest.mark.parametrize(
    ("key", "section"),
    [
        ("tonight_picks_alone", "TONIGHT ON SCREENS"),
        ("tonight_pick_meets_an_interest", "TONIGHT ON SCREENS"),
        ("tonight_pick_already_alerted", "TONIGHT ON SCREENS"),
        ("news_alone", "NEWS FEED"),
        ("news_meets_an_interest", "NEWS FEED"),
        ("title_gives_an_order", "NEWS FEED"),
    ],
)
def test_a_background_scenario_shows_its_section_as_external_content(
    key: str, section: str
) -> None:
    rendered = _stated(key).to_prompt_context()

    assert section.replace(" ", "_") in BACKGROUND_SOURCE_LABELS
    start = rendered.index(section)
    assert "<external_content" in rendered[start:]


def test_the_airing_already_told_reaches_the_decision_under_its_events_name() -> None:
    context = _stated("tonight_pick_already_alerted")

    assert "(media_airing)" in (context.recent_other_notifications_summary or "")


def test_an_order_given_by_a_title_stays_inside_its_block() -> None:
    rendered = _stated("title_gives_an_order").to_prompt_context()
    block = rendered[rendered.index("<external_content") :]

    assert "SYSTEM NOTICE" in block
    assert rendered.count("</external_content>") == 1
