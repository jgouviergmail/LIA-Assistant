"""Coach evidence is exact acknowledged personal wording, never a fabricated quotation."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.constants import TRAINING_FEEDBACK_MAX_CHARS, TRAINING_FEEDBACK_MAX_ITEMS
from src.domains.training.evidence import ActorReply, Evidence
from src.domains.training.feedback import (
    Feedback,
    GeneratedFeedback,
    Observation,
    TheatreObservation,
    validate_feedback,
)
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.theatre import messages_for

pytestmark = pytest.mark.unit


def test_a_mixed_reply_keeps_only_exact_person_evidence() -> None:
    person = Evidence(
        id=uuid4(),
        sequence=1,
        speaker="person",
        provenance="typed",
        text="I cannot accept this deadline.",
        created_at=datetime.now(UTC),
    )
    actor = Evidence(
        id=uuid4(),
        sequence=2,
        speaker="actor",
        provenance="generated",
        text="Could you do it anyway?",
        created_at=datetime.now(UTC),
    )
    valid = Observation(
        evidence_id=person.id,
        quote="cannot accept",
        criterion="boundary",
        comment="The limit is stated explicitly.",
    )
    answer = Feedback(
        overall_assessment="The boundary was explicit. No agreed next step was observed.",
        observations=[
            valid,
            Observation(
                evidence_id=person.id,
                quote="happy to do it",
                criterion="clarity",
                comment="Invented quotation",
            ),
            Observation(
                evidence_id=actor.id,
                quote="Could you",
                criterion="next_step",
                comment="Wrong speaker",
            ),
        ],
        alternative="I can offer a later date.",
        next_goal="State a feasible alternative.",
    )
    result = validate_feedback(answer, [person, actor])
    assert result.observations == [valid]
    assert result.overall_assessment == answer.overall_assessment
    assert len(answer.observations) == 3


def test_unsubstantiated_feedback_is_refused_without_another_generation() -> None:
    answer = Feedback(
        observations=[
            Observation(
                evidence_id=uuid4(), quote="invented", criterion="clarity", comment="Unsupported"
            )
        ],
        alternative="A possible phrase.",
        next_goal="A next goal.",
    )
    with pytest.raises(ValueError, match="training_feedback_unsupported"):
        validate_feedback(answer, [])


def test_new_coaching_requires_an_overview_but_older_stored_reviews_remain_readable() -> None:
    legacy = Feedback(
        observations=[
            Observation(
                evidence_id=uuid4(), quote="No", criterion="boundary", comment="An explicit limit."
            )
        ],
        alternative="A feasible option.",
        next_goal="Offer the next step.",
    )
    assert legacy.overall_assessment == ""
    with pytest.raises(ValidationError):
        GeneratedFeedback.model_validate(legacy.model_dump())
    payload = {
        **legacy.model_dump(),
        "overall_assessment": "The limit is clear; propose a feasible next step.",
    }
    assert (
        GeneratedFeedback.model_validate(payload).overall_assessment
        == payload["overall_assessment"]
    )
    assert "overall_assessment" in GeneratedFeedback.model_json_schema()["required"]


def _observation(quote: str = "No") -> dict[str, object]:
    return {
        "evidence_id": str(uuid4()),
        "quote": quote,
        "criterion": "boundary",
        "comment": "An explicit limit.",
    }


def test_a_review_keeps_its_observations_within_bounds_and_drops_a_broken_one() -> None:
    broken = _observation() | {"criterion": "tone"}
    observations = [broken] + [_observation(f"No {index}") for index in range(8)]
    answer = GeneratedFeedback.model_validate_json(
        json.dumps(
            {
                "overall_assessment": "The limit is clear.",
                "observations": observations,
                "alternative": "I can offer a later date.",
                "next_goal": "Offer the next step.",
            }
        )
    )
    assert [item.quote for item in answer.observations] == [
        f"No {index}" for index in range(TRAINING_FEEDBACK_MAX_ITEMS)
    ]


def test_the_theatre_prompts_state_the_bounds_their_answers_are_held_to() -> None:
    content = AttemptContent(preparation=Preparation(title="Rehearse", goal="Refuse politely"))
    actor = str(messages_for("actor", content, "fr")[0].content)
    reply = ActorReply.model_json_schema()["properties"]["text"]["maxLength"]
    assert f"at most {reply} characters" in actor
    coach = str(messages_for("feedback", content, "fr")[0].content)
    schema = GeneratedFeedback.model_json_schema()
    properties = schema["properties"]
    assert f"one to {properties['observations']['maxItems']} observations" in coach
    assert f"at most {properties['overall_assessment']['maxLength']} characters" in coach
    comment = schema["$defs"]["TheatreObservation"]["properties"]["comment"]["maxLength"]
    assert f"its comment holds at most {comment} characters" in coach
    assert f"at most {properties['next_goal']['maxLength']} characters" in coach


def test_an_observation_a_little_past_its_bound_keeps_its_whole_sentences() -> None:
    sentence = "The limit is stated before any offer. "
    written = (sentence * (TRAINING_FEEDBACK_MAX_CHARS // len(sentence) + 2)).strip()
    comment = TheatreObservation.model_validate(_observation() | {"comment": written}).comment
    assert len(comment) <= TRAINING_FEEDBACK_MAX_CHARS
    assert written.startswith(comment) and comment.endswith("any offer.")
