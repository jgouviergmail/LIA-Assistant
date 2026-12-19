"""A background source is never alone a reason to interrupt.

What the person did in Focus and in the Theatre this week, tonight's picks of the Media
section, the day's unread articles: there is some for everyone, every day. The rule was held
at ONE level — none of them makes a context « meaningful », so none alone buys a decision —
and the model was told nothing: beside any other source, a decision could still notify from
a television programme alone, every evening.

One declaration (``BACKGROUND_SOURCE_LABELS``) now holds the rule at both levels, and the
decision prompt states what the code enforces (ADR-284): a notification that cites nothing
but background sources is withheld, counted apart from a silence the model chose.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, get_args
from unittest.mock import AsyncMock

import pytest

from src.core.prompt_store import read_prompt_file
from src.domains.heartbeat.schemas import (
    BACKGROUND_SOURCE_LABELS,
    HeartbeatContext,
    HeartbeatDecision,
    HeartbeatOutcome,
    HeartbeatSourceLabel,
    withhold_background_alone,
)

pytestmark = pytest.mark.unit

#: What each background source places on the context, on the field named after its label.
_PLACED: dict[str, Any] = {
    "FOCUS_SESSIONS": ["FOCUS SESSIONS (last 7 days): 2 session(s)"],
    "THEATRE_REHEARSALS": ["THEATRE REHEARSALS (last 7 days): 1 rehearsal(s)"],
    "TONIGHT_ON_SCREENS": [{"screen": "cinema", "title": "A film"}],
    "NEWS_FEED": {
        "unread": 1,
        "hours": 24,
        "headlines": [{"title": "A title", "source": "A source", "published": "today"}],
    },
}


def _notify(*sources: str, priority: str = "medium") -> HeartbeatDecision:
    return HeartbeatDecision.model_validate(
        {
            "action": "notify",
            "reason": "a signal",
            "message_draft": "A draft.",
            "priority": priority,
            "sources_used": list(sources),
        }
    )


class TestTheDeclaration:
    def test_every_background_label_is_one_a_decision_may_cite(self) -> None:
        assert BACKGROUND_SOURCE_LABELS
        assert BACKGROUND_SOURCE_LABELS <= set(get_args(HeartbeatSourceLabel))

    def test_this_suite_places_every_background_source(self) -> None:
        """A background source this file forgot would be held by the floor alone."""
        assert set(_PLACED) == set(BACKGROUND_SOURCE_LABELS)

    @pytest.mark.parametrize("label", sorted(_PLACED))
    def test_alone_it_buys_no_decision(self, label: str) -> None:
        context = HeartbeatContext(**{label.lower(): _PLACED[label]})

        assert context.has_meaningful_context() is False

    def test_all_of_them_together_buy_none_either(self) -> None:
        context = HeartbeatContext(**{label.lower(): placed for label, placed in _PLACED.items()})

        assert context.has_meaningful_context() is False

    def test_what_concerns_the_person_does(self) -> None:
        context = HeartbeatContext(
            calendar_events=[{"summary": "Dentist"}], news_feed=_PLACED["NEWS_FEED"]
        )

        assert context.has_meaningful_context() is True


class TestTheFloor:
    @pytest.mark.parametrize("label", sorted(_PLACED))
    def test_a_notification_resting_on_it_alone_is_withheld(self, label: str) -> None:
        withheld = withhold_background_alone(_notify(label))

        assert withheld.action == "skip"
        assert withheld.message_draft is None
        assert withheld.outcome is HeartbeatOutcome.BACKGROUND_ONLY_WITHHELD

    def test_two_background_sources_are_still_background(self) -> None:
        withheld = withhold_background_alone(_notify("TONIGHT_ON_SCREENS", "NEWS_FEED"))

        assert withheld.outcome is HeartbeatOutcome.BACKGROUND_ONLY_WITHHELD

    @pytest.mark.parametrize(
        "anchor", ["USER_INTERESTS", "USER_MEMORIES", "UPCOMING_CALENDAR_EVENTS"]
    )
    def test_one_that_meets_something_of_the_persons_passes(self, anchor: str) -> None:
        decision = _notify("NEWS_FEED", anchor)

        assert withhold_background_alone(decision) is decision

    def test_one_centred_on_a_real_interest_passes_whatever_it_forgot_to_cite(self) -> None:
        """The topic IS the interest it meets: a forgotten label never costs the message."""
        decision = _notify("NEWS_FEED").model_copy(update={"interest_topic": "astronomy"})

        assert withhold_background_alone(decision, interest_topics={"astronomy"}) is decision

    def test_a_topic_the_person_does_not_have_anchors_nothing(self) -> None:
        decision = _notify("NEWS_FEED").model_copy(update={"interest_topic": "celebrities"})

        withheld = withhold_background_alone(decision, interest_topics={"astronomy"})

        assert withheld.outcome is HeartbeatOutcome.BACKGROUND_ONLY_WITHHELD

    def test_the_chain_reads_the_interests_the_decision_was_shown(self) -> None:
        from src.domains.heartbeat.prompts import held_to_the_floors

        decision = _notify("NEWS_FEED").model_copy(update={"interest_topic": "astronomy"})
        shown = HeartbeatContext(
            trending_interests=[{"topic": "astronomy"}], news_feed=_PLACED["NEWS_FEED"]
        )

        assert held_to_the_floors(decision, shown) is decision
        assert (
            held_to_the_floors(decision, HeartbeatContext(news_feed=_PLACED["NEWS_FEED"])).outcome
            is HeartbeatOutcome.BACKGROUND_ONLY_WITHHELD
        )

    def test_a_notification_that_cites_nothing_is_left_as_decided(self) -> None:
        """No citation is no evidence of what it rests on: not this floor's to judge."""
        decision = _notify()

        assert withhold_background_alone(decision) is decision

    def test_a_silence_stays_the_models_own(self) -> None:
        decision = HeartbeatDecision(action="skip", reason="nothing")

        assert withhold_background_alone(decision) is decision


class TestTheDecisionDoorAppliesIt:
    async def test_a_programme_told_for_itself_is_withheld(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.domains.heartbeat import prompts
        from src.infrastructure.llm.token_capture import TokenCaptureHandler

        capture = TokenCaptureHandler("decision-model")

        async def decide(**kwargs: object) -> HeartbeatDecision:
            capture.tokens_in = 41
            capture.tokens_out = 9
            return _notify("TONIGHT_ON_SCREENS", priority="high")

        monkeypatch.setattr(prompts, "TokenCaptureHandler", lambda name: capture)
        monkeypatch.setattr(prompts, "sms_signal_current", AsyncMock(return_value=True))
        monkeypatch.setattr(
            "src.infrastructure.llm.get_llm",
            lambda slot: SimpleNamespace(model_name="decision-model"),
        )
        monkeypatch.setattr(
            "src.core.llm_config_helper.get_llm_config_for_agent",
            lambda *args: SimpleNamespace(
                provider="openai", model="decision-model", context_window=128000
            ),
        )
        monkeypatch.setattr(
            "src.infrastructure.llm.structured_output.get_structured_output", decide
        )

        decision, spent_in, spent_out, *_ = await prompts.get_heartbeat_decision(
            HeartbeatContext(tonight_on_screens=_PLACED["TONIGHT_ON_SCREENS"]), "en"
        )

        assert decision.outcome is HeartbeatOutcome.BACKGROUND_ONLY_WITHHELD
        # What the model spent is owed whatever becomes of its answer (ADR-272).
        assert (spent_in, spent_out) == (41, 9)


class TestThePromptStatesWhatTheCodeHolds:
    def test_it_names_every_background_section_and_says_it_is_withheld(self) -> None:
        prompt = read_prompt_file("heartbeat_decision_prompt")
        rule = next((line for line in prompt.splitlines() if "BACKGROUND ALONE" in line), None)

        assert rule is not None, "the decision prompt no longer states the background rule"
        start = prompt.index(rule)
        stated = prompt[start : start + 700]
        for label in BACKGROUND_SOURCE_LABELS:
            assert label.replace("_", " ") in stated, f"{label} is held by the code, unsaid"
        assert "withheld by the system" in stated
