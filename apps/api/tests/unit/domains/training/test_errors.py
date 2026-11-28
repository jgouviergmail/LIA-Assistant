"""An answer outside its contract is refused once, and its log names fields, never words."""

import json

import pytest
import structlog

from src.domains.training.errors import InvocationRefused
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.theatre import read_answer

pytestmark = pytest.mark.unit


def _content() -> AttemptContent:
    return AttemptContent(preparation=Preparation(title="Entretien", goal="Rester calme"))


def test_a_theatre_answer_outside_its_contract_is_said_by_its_fields() -> None:
    with structlog.testing.capture_logs() as logs:
        with pytest.raises(InvocationRefused, match="training_invalid_answer"):
            read_answer("actor", json.dumps({"text": "PRIVATE LINE", "extra": 1}), _content())
    (entry,) = [log for log in logs if log["event"] == "training_answer_invalid"]
    assert entry["call_kind"] == "actor" and entry["answer_model"] == "ActorReply"
    # The key the model invented is its own words: the log keeps that it was undeclared.
    assert entry["fields"] == ["<undeclared>"] and entry["error_types"] == ["extra_forbidden"]
    assert "PRIVATE LINE" not in json.dumps(logs, default=str)


def test_a_feedback_missing_a_field_names_the_declared_field() -> None:
    with structlog.testing.capture_logs() as logs:
        with pytest.raises(InvocationRefused, match="training_invalid_answer"):
            read_answer("feedback", "{}", _content())
    (entry,) = [log for log in logs if log["event"] == "training_answer_invalid"]
    assert entry["call_kind"] == "feedback" and entry["answer_model"] == "GeneratedFeedback"
    assert entry["error_count"] == len(entry["fields"]) >= 1
    assert set(entry["error_types"]) == {"missing"} and "<undeclared>" not in entry["fields"]
