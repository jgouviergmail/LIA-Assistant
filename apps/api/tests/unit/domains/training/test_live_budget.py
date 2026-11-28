"""A rehearsal's voice reads the whole scene and as much of the conversation as its budget holds.

OpenAI Realtime caps instructions and tools at 16 384 tokens; a Gemini project's window may be
32 000. A scene pasted at length or a long resumed exchange made a start fail at the vendor; now
the earliest turns leave first, said to the voice, and a scene too long alone is refused first.
"""

from typing import Any

import pytest

from src.core.config import settings
from src.core.constants import TRAINING_LIVE_INSTRUCTION_MAX_TOKENS
from src.core.token_budget import count_external_tokens
from src.core.training import TrainingFeature
from src.domains.live.preferences import LivePreferences
from src.domains.live.schemas import LiveConnectorSettings
from src.domains.training import history_window
from src.domains.training.features import training_policy
from src.domains.training.live_budget import compression_window
from src.domains.training.live_inputs import private_inputs
from src.domains.training.schemas import AttemptContent, Preparation
from tests.helpers.language_sessions import card, preparation, turn
from tests.helpers.refusals import refusal_code_sync

pytestmark = pytest.mark.unit

_LANGUAGE = training_policy(TrainingFeature.LANGUAGE)
_THEATRE = training_policy(TrainingFeature.THEATRE)


def _language(turns: int, **overrides: Any) -> AttemptContent:
    content = AttemptContent(preparation=preparation(**overrides))
    content.card = card()
    content.evidence = [
        turn(f"Turno {index}: " + "parola " * 200, sequence=index + 1) for index in range(turns)
    ]
    return content


def test_a_scene_within_the_budget_is_read_whole_and_nothing_is_said_left_out() -> None:
    spoken = _LANGUAGE.live_prompt(_language(3), "fr")
    assert "Turno 0:" in spoken and "Turno 2:" in spoken
    assert "earliest turns" not in spoken
    assert count_external_tokens(spoken) <= TRAINING_LIVE_INSTRUCTION_MAX_TOKENS


def test_the_earliest_turns_leave_first_and_the_voice_is_told_how_many() -> None:
    content = _language(60)
    spoken = _LANGUAGE.live_prompt(content, "fr")
    assert count_external_tokens(spoken) <= TRAINING_LIVE_INSTRUCTION_MAX_TOKENS
    assert "Turno 59:" in spoken and "Turno 0:" not in spoken
    left_out = next(index for index in range(60) if f"Turno {index}:" in spoken)
    assert history_window.omitted_note(left_out) in spoken
    assert left_out > 0
    # The fewest turns left out: keeping one more would not fit.
    kept_one_more = history_window.omitted_note(left_out - 1)
    assert kept_one_more not in spoken
    # The offer exchange renders what the start bound: the same text from the same content.
    assert _LANGUAGE.live_prompt(content, "fr") == spoken


def test_a_scene_too_long_for_the_voice_alone_is_refused_before_any_provider() -> None:
    custom = {"setting": "长" * 12_000, "objective": "完成对话"}
    content = AttemptContent(
        preparation=preparation(activity="custom", situation=None, custom=custom)
    )
    assert (
        refusal_code_sync(lambda: _LANGUAGE.live_prompt(content, "fr"))
        == "training_live_context_too_long"
    )


def test_the_theatre_holds_the_same_budget_with_its_documents_and_turns() -> None:
    content = AttemptContent(
        preparation=Preparation(title="Entretien", goal="Rester calme", context="contexte " * 800)
    )
    content.evidence = [
        turn(f"Tour {index}: " + "mot " * 300, sequence=index + 1) for index in range(40)
    ]
    spoken = _THEATRE.live_prompt(content, "fr")
    assert count_external_tokens(spoken) <= TRAINING_LIVE_INSTRUCTION_MAX_TOKENS
    assert "Tour 39:" in spoken and "Tour 0:" not in spoken


def test_a_short_instruction_keeps_the_configured_compression() -> None:
    trigger, target = settings.live_context_trigger_tokens, settings.live_context_target_tokens
    assert compression_window(target - 1) == (trigger, target)


def test_an_instruction_past_the_target_still_leaves_turns_for_the_compression_to_keep() -> None:
    # Gemini's Live reference: a compression keeps the system instruction whole and drops the
    # earliest turns down to the target. An instruction past the target left it none to keep:
    # every compression wiped the whole exchange. The target now sits halfway between the
    # instruction and the trigger; the trigger never moves.
    trigger, target = settings.live_context_trigger_tokens, settings.live_context_target_tokens
    for instruction in (target, (target + trigger) // 2, trigger - 100):
        kept_trigger, kept_target = compression_window(instruction)
        assert kept_trigger == trigger
        assert instruction < kept_target < trigger
        assert abs((kept_target - instruction) - (trigger - kept_target)) <= 1


def test_an_instruction_the_trigger_cannot_hold_is_left_to_the_operators_settings() -> None:
    trigger, target = settings.live_context_trigger_tokens, settings.live_context_target_tokens
    assert compression_window(trigger) == (trigger, target)


def test_a_long_voice_session_starts_with_a_compression_that_keeps_its_latest_turns() -> None:
    chosen = LiveConnectorSettings(
        model="voice-model",
        voice="Kore",
        thinking_level=None,
        idle_timeout_seconds=0,
        session_max_minutes=0,
    )
    inputs = private_inputs(
        chosen, LivePreferences(), _language(60), TrainingFeature.LANGUAGE, "fr"
    )
    instruction = count_external_tokens(inputs.system_instruction)
    assert instruction >= settings.live_context_target_tokens  # the case this guards
    assert instruction < inputs.target_tokens < inputs.trigger_tokens
