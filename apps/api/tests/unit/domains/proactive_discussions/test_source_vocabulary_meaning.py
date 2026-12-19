"""Where the meaning of a discussion source is declared, and where it must never travel.

A field of the assistant's tools typed by a source says, for the agents' semantic census,
that it is a word of a closed vocabulary. The declaration sits on each public field, never
on the vocabulary's own type: that type is also part of the answer schemas a provider
COMPILES, where a keyword it does not know may be refused — and the discussions would stop
on every account at once.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import BaseModel

from src.domains.agents.application.discussion_schemas import (
    DiscussionPageRequest,
    DiscussionPreferencesIntent,
)
from src.domains.proactive_discussions.api_schemas import DiscussionSettingsResponse
from src.domains.proactive_discussions.llm_contracts import ContextInterpretation, DecisionEnvelope
from src.domains.proactive_discussions.rule_controls import RuleCompilation
from src.domains.shared.discussion_sources import SOURCE_MEANING, SourceKey

pytestmark = pytest.mark.unit

_KEYWORD = next(iter(SOURCE_MEANING))


def _carriers(node: Any) -> int:
    """How many nodes of a schema carry the declaration."""
    if isinstance(node, dict):
        return int(_KEYWORD in node) + sum(_carriers(value) for value in node.values())
    if isinstance(node, list):
        return sum(_carriers(value) for value in node)
    return 0


@pytest.mark.parametrize("answer", [RuleCompilation, ContextInterpretation, DecisionEnvelope])
def test_no_schema_a_provider_compiles_carries_the_declaration(answer: type[BaseModel]) -> None:
    assert _carriers(answer.model_json_schema()) == 0


def test_the_vocabulary_is_in_a_compiled_schema_so_the_check_above_is_not_vacuous() -> None:
    compiled = json.dumps(RuleCompilation.model_json_schema())

    assert all(f'"{key.value}"' in compiled for key in SourceKey)


@pytest.mark.parametrize(
    ("public", "at_least"),
    [(DiscussionPageRequest, 1), (DiscussionPreferencesIntent, 1), (DiscussionSettingsResponse, 3)],
)
def test_every_public_field_typed_by_a_source_says_what_it_is(
    public: type[BaseModel], at_least: int
) -> None:
    assert _carriers(public.model_json_schema(mode="serialization")) >= at_least
