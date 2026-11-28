"""A preparation no call could read, even before any turn, is refused before it is stored.

Leaving turns out cannot shorten the scene (a pasted setting, an objective, documents).
Simulated 24 Nov 2026: a Chinese scene of 12 000 + 4 000 characters outgrew a 32 768-token
local window before the first turn, so even the card was refused, after the person had
written everything. The preparation now says it at once.
"""

import pytest

from src.core.config import settings
from src.core.constants import (
    TRAINING_CONTEXT_MAX_CHARS,
    TRAINING_DOCUMENT_MAX_CHARS,
    TRAINING_GOAL_MAX_CHARS,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.training import TrainingFeature
from src.domains.training import scene_fit
from src.domains.training.features import POLICIES, training_policy
from src.domains.training.schemas import AttemptContent, Preparation
from tests.helpers.language_sessions import preparation
from tests.helpers.refusals import refusal_code_sync

pytestmark = pytest.mark.unit

_CHINESE = "星期二早上我和姐姐去市场买水果、面包和奶酪。我们和卖家谈了今年涨了很多的价格，然后在广场上喝咖啡。"


def _text(base: str, chars: int) -> str:
    return (base * (chars // len(base) + 1))[:chars]


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every training slot reads its output budget plus 20 000 tokens; the slots read are kept."""
    read: list[str] = []

    def config_for(app_settings: object, slot: str) -> LLMAgentConfig:
        read.append(slot)
        config = get_llm_config_for_agent(settings, slot).model_copy(deep=True)
        config.context_window = config.max_tokens + 20_000
        return config

    monkeypatch.setattr(scene_fit, "get_llm_config_for_agent", config_for)
    return read


def test_a_scene_every_call_can_read_is_stored(windows: list[str]) -> None:
    policy = training_policy(TrainingFeature.LANGUAGE)
    scene_fit.require_scene_fits(policy, AttemptContent(preparation=preparation()))
    assert set(windows) == {policy.slot_for(purpose) for purpose in policy.scene_purposes}


def test_a_pasted_scene_no_call_could_read_is_refused_before_it_is_stored(
    windows: list[str],
) -> None:
    custom = {
        "setting": _text(_CHINESE, TRAINING_CONTEXT_MAX_CHARS),
        "objective": _text(_CHINESE, TRAINING_GOAL_MAX_CHARS),
    }
    content = AttemptContent(
        preparation=preparation(activity="custom", situation=None, custom=custom)
    )
    policy = training_policy(TrainingFeature.LANGUAGE)
    assert (
        refusal_code_sync(lambda: scene_fit.require_scene_fits(policy, content))
        == "training_scene_too_long"
    )


def test_a_rehearsal_s_documents_are_part_of_its_scene(windows: list[str]) -> None:
    def rehearsal(base: str) -> AttemptContent:
        return AttemptContent(
            preparation=Preparation.model_validate(
                {
                    "title": "Négocier",
                    "goal": _text(base, TRAINING_GOAL_MAX_CHARS),
                    "context": _text(base, TRAINING_CONTEXT_MAX_CHARS),
                    "documents": [
                        {
                            "name": f"note-{index}.txt",
                            "text": _text(base, TRAINING_DOCUMENT_MAX_CHARS),
                        }
                        for index in range(2)
                    ],
                }
            )
        )

    policy = training_policy(TrainingFeature.THEATRE)
    scene_fit.require_scene_fits(
        policy, AttemptContent(preparation=Preparation(title="Court", goal="Rester calme"))
    )
    assert (
        refusal_code_sync(lambda: scene_fit.require_scene_fits(policy, rehearsal(_CHINESE)))
        == "training_scene_too_long"
    )


def test_each_policy_declares_the_calls_a_preparation_alone_renders() -> None:
    for policy in POLICIES.values():
        assert policy.scene_purposes and policy.scene_purposes <= policy.purposes
