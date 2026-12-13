"""The chat's answer and plan are told who the person is (ADR-412).

The incident was a model reading « From: <the owner's own name> » with nothing saying that
name was theirs. The answer states the identity first, at the head of its governance
block; the planner reads it beside the turn's frame, so « my work address » or « me »
fill a parameter. An account that states nothing adds nothing: no empty header.
"""

from __future__ import annotations

import pytest

from src.domains.agents.prompts import get_response_prompt, get_smart_planner_prompt
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit

_HEADER = owner_identity_block(FICTIONAL_OWNER).splitlines()[0]


def _planner(identity: OwnerIdentity | None) -> str:
    return get_smart_planner_prompt(
        user_goal="act",
        intent="send",
        domains="email",
        anticipated_needs="",
        catalogue="[]",
        original_query="send the slides to my work address",
        owner_identity=identity,
    )


def test_the_answer_states_who_the_person_is_before_anything_else() -> None:
    prompt = get_response_prompt(user_query="who wrote to me?", owner_identity=FICTIONAL_OWNER)

    assert "<OwnerIdentity>" in prompt
    assert "Robin Fictional" in prompt and "robin.work@example.test" in prompt
    # Primacy: the governance block opens on it, the person's request comes last.
    assert prompt.index("<OwnerIdentity>") < prompt.index("<UserQuery>")


@pytest.mark.parametrize("identity", [None, OwnerIdentity.empty()])
def test_an_account_stating_nothing_adds_nothing(identity: OwnerIdentity | None) -> None:
    assert "<OwnerIdentity>" not in get_response_prompt(user_query="hi", owner_identity=identity)
    assert _HEADER not in _planner(identity)


def test_the_planner_reads_who_the_person_is() -> None:
    prompt = _planner(FICTIONAL_OWNER)

    assert _HEADER in prompt
    assert "robin.work@example.test" in prompt
    # Beside the turn's frame, ahead of the tools it plans with.
    assert prompt.index(_HEADER) < prompt.index("--- AVAILABLE TOOLS ---")
