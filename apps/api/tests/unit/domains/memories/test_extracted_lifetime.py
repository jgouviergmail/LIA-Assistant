"""The lifetime an extraction states of a fact is read, and never costs the fact (ADR-415).

The extraction decides what is worth keeping, so it says for how long: ``lasting`` or
``passing``. It is a secondary field: a word outside the two is a statement nobody made,
and the fact is kept, born as a fact whose lifetime nobody stated.
"""

from __future__ import annotations

import json

import pytest

from src.domains.agents.services.memory_extraction_parsing import parse_extraction_result
from src.domains.memories.protection import stated_lasting

pytestmark = pytest.mark.unit


def _parsed(**fields: object) -> object:
    entry = {"action": "create", "content": "We are in Porto in April", "category": "event"}
    (action,) = parse_extraction_result(json.dumps([{**entry, **fields}]))
    return action.lifetime


@pytest.mark.parametrize("lifetime", ["lasting", "passing"])
def test_a_stated_lifetime_is_read(lifetime: str) -> None:
    assert _parsed(lifetime=lifetime) == lifetime


@pytest.mark.parametrize("lifetime", ["Passing", " passing ", "PASSING"])
def test_its_case_and_its_spaces_are_no_other_word(lifetime: str) -> None:
    assert _parsed(lifetime=lifetime) == "passing"


@pytest.mark.parametrize("lifetime", ["temporary", "", None, 3, ["passing"], {"a": 1}, True])
def test_any_other_value_states_nothing_and_the_fact_is_kept(lifetime: object) -> None:
    assert _parsed(lifetime=lifetime) is None


def test_a_fact_that_states_none_is_read_as_before() -> None:
    assert _parsed() is None


@pytest.mark.parametrize(
    ("lifetime", "lasting"), [("lasting", True), ("passing", False), (None, None)]
)
def test_a_statement_reads_as_a_judgement_does(lifetime: str | None, lasting: bool | None) -> None:
    assert stated_lasting(lifetime) is lasting
