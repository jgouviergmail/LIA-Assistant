"""Research is opt-in, public-query-only and separate from fictional speech."""

import pytest
from pydantic import ValidationError

from src.core.constants import BRAVE_SEARCH_MAX_QUERY_WORDS
from src.domains.training.research_schemas import SearchIntent
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.theatre import messages_for, slot_for

pytestmark = pytest.mark.unit


def test_research_options_are_independent_and_default_off() -> None:
    default = Preparation(title="Practice", goal="Explain")
    assert not default.research_before and not default.research_during
    assert Preparation(title="Practice", goal="Explain", research_before=True).research_before
    assert not Preparation(title="Practice", goal="Explain", research_before=True).research_during


def test_research_uses_its_slot_and_never_requests_actor_speech() -> None:
    content = AttemptContent(
        preparation=Preparation(title="Negotiation", goal="Agree a scope", research_before=True)
    )
    messages = messages_for("research_before", content, "en")
    assert slot_for("research_before") == slot_for("research_during") == "theatre_research"
    assert "query" in str(messages[0].content)
    assert "Negotiation" in str(messages[1].content)


def test_query_is_bounded_without_silent_provider_clamping() -> None:
    assert SearchIntent(query=None).query is None
    with pytest.raises(ValidationError):
        SearchIntent(query="word " * (BRAVE_SEARCH_MAX_QUERY_WORDS + 1))
    with pytest.raises(ValidationError):
        SearchIntent(query="   ")
