"""A call repeated through a session sends the same system message every turn (ADR-309).

The partner's and the counterpart's replies and the language help read the same instructions
and the same scene at every turn: they make the system message, ending on the marker's line
where every provider's cache stops, and the conversation follows in the human message. A call
made once (a card, a debrief, a search) keeps its scene beside the conversation and carries no
marker: a cache write that nothing reads again would only cost (owner decision, 25 Nov 2026).
"""

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from src.core.constants import DYNAMIC_CONTEXT_MARKER, EXTERNAL_CONTENT_CLOSE_TAG
from src.core.prompt_layout import split_at_marker
from src.core.training import TrainingFeature
from src.domains.training.evidence import Evidence
from src.domains.training.features import training_policy
from src.domains.training.language_schemas import HelpRequest
from src.domains.training.schemas import AttemptContent, Preparation
from src.infrastructure.llm.providers.anthropic_payload import mark_static_system_prefix
from src.infrastructure.llm.providers.responses_adapter import compute_prompt_cache_key
from tests.helpers.language_sessions import card, preparation, turn
from tests.helpers.training_calls import private_blocks, read_by

pytestmark = pytest.mark.unit

_LANGUAGE, _THEATRE = TrainingFeature.LANGUAGE, TrainingFeature.THEATRE
#: The calls a session repeats, turn after turn.
_REPEATED = [(_LANGUAGE, "actor"), (_LANGUAGE, "help"), (_THEATRE, "actor")]
#: The calls a session makes once.
_ONCE = [
    (_LANGUAGE, "prepare"),
    (_LANGUAGE, "feedback"),
    (_THEATRE, "feedback"),
    (_THEATRE, "research_before"),
    (_THEATRE, "research_during"),
]


def _exchange(pieces: int) -> list[Evidence]:
    return [
        turn(f"Turno {index}", speaker="person" if index % 2 else "actor", sequence=index + 1)
        for index in range(pieces)
    ]


def _content(feature: TrainingFeature, pieces: int) -> AttemptContent:
    if feature is _LANGUAGE:
        content = AttemptContent(preparation=preparation())
        content.card = card()
        content.help_request = HelpRequest(kind="ask", question="Come si dice ?")
    else:
        content = AttemptContent(
            preparation=Preparation(title="Entretien", goal="Rester calme", context="Un bureau")
        )
    content.evidence = _exchange(pieces)
    return content


def _texts(messages: list[SystemMessage | HumanMessage]) -> tuple[str, str]:
    system, human = (str(message.content) for message in messages)
    return system, human


def test_every_call_of_both_policies_has_its_layout_decided() -> None:
    declared = set(_REPEATED) | set(_ONCE)
    assert declared == {
        (feature, purpose)
        for feature in (_LANGUAGE, _THEATRE)
        for purpose in training_policy(feature).purposes
    }


@pytest.mark.parametrize(("feature", "purpose"), _REPEATED)
def test_a_repeated_call_sends_the_same_system_message_every_turn(
    feature: TrainingFeature, purpose: str
) -> None:
    policy = training_policy(feature)
    early, later = _content(feature, 2), _content(feature, 7)
    first = policy.messages_for(purpose, early, "fr")
    again = policy.messages_for(purpose, later, "fr", omitted=3)
    assert first[0] == again[0]
    system, _ = _texts(first)
    split = split_at_marker(system)
    assert split is not None and split.dynamic == ""
    assert not any(piece.text in system for piece in later.evidence)
    _, human = _texts(again)
    assert set(read_by([human])) <= {"dialogue", "evidence", "question"}
    # The key a provider routes its cache by stops at the marker: the same every turn.
    assert compute_prompt_cache_key(first, "m") == compute_prompt_cache_key(again, "m")


@pytest.mark.parametrize(("feature", "purpose"), _REPEATED)
def test_the_prefix_a_provider_caches_ends_with_the_scene(
    feature: TrainingFeature, purpose: str
) -> None:
    system, _ = _texts(training_policy(feature).messages_for(purpose, _content(feature, 4), "fr"))
    prefix, rest = mark_static_system_prefix(system)
    assert prefix["cache_control"] == {"type": "ephemeral"}
    assert prefix["text"].endswith(EXTERNAL_CONTENT_CLOSE_TAG)
    assert rest["text"].startswith(DYNAMIC_CONTEXT_MARKER)


def test_moving_the_scene_loses_nothing_a_reply_or_a_help_read() -> None:
    # The partner reads its private brief; the help never does: what each call read is what
    # it read beside the conversation before.
    language = _content(_LANGUAGE, 4)
    partner = read_by(_texts(training_policy(_LANGUAGE).messages_for("actor", language, "fr")))
    assert set(partner) == {"activity", "situation_seed", "card", "dialogue"}
    assert partner["card"]["partner_brief"] == language.card.partner_brief  # type: ignore[union-attr]
    helper = read_by(_texts(training_policy(_LANGUAGE).messages_for("help", language, "fr")))
    assert set(helper) == {"activity", "situation_seed", "card", "dialogue", "question"}
    assert "partner_brief" not in helper["card"] and "partner_gender" not in helper["card"]
    # The partner reads who it plays: in a gendered language it speaks of itself accordingly.
    assert "partner_gender" in partner["card"]
    theatre = _content(_THEATRE, 4)
    actor = read_by(_texts(training_policy(_THEATRE).messages_for("actor", theatre, "fr")))
    assert set(actor) == {"language", "preparation", "source", "evidence"}
    assert [piece["id"] for piece in actor["evidence"]] == [str(p.id) for p in theatre.evidence]


@pytest.mark.parametrize(("feature", "purpose"), _ONCE)
def test_a_call_made_once_keeps_its_scene_beside_the_conversation(
    feature: TrainingFeature, purpose: str
) -> None:
    system, human = _texts(
        training_policy(feature).messages_for(purpose, _content(feature, 4), "fr")
    )
    assert DYNAMIC_CONTEXT_MARKER not in system
    assert private_blocks(system) == []
    assert len(private_blocks(human)) == 1
