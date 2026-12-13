"""What LIA learns of the person is learned knowing who the person is (ADR-412).

A memory held the owner's full name for months, and a decision still read their own mail
as a friend's: retrieval is not a declaration. The extractions are told the identity in
their dynamic context, so the person's own name, address or number is never filed as a
third party's, nor their own company as one of their interests.
"""

from __future__ import annotations

from collections.abc import Callable
from zoneinfo import ZoneInfo

import pytest

from src.domains.agents.services.memory_extraction_context import render_extraction_prompt
from src.domains.interests.services.extraction_service import _render_extraction_prompt
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit

_ZONE = ZoneInfo("Pacific/Auckland")
_MARKER = "--- DYNAMIC CONTEXT"


def _memory(identity: OwnerIdentity | None) -> str:
    return render_extraction_prompt(
        conversation="USER: call me back on my own number",
        existing_memories="",
        known_relationships=[],
        health_context="",
        zone=_ZONE,
        identity=identity,
    )


def _interests(identity: OwnerIdentity | None) -> str:
    return _render_extraction_prompt(
        "USER: I work at Fictional Corp", [], "en", zone=_ZONE, identity=identity
    )


@pytest.mark.parametrize("render", [_memory, _interests])
def test_an_extraction_is_told_who_the_person_is_among_its_data(
    render: Callable[[OwnerIdentity | None], str],
) -> None:
    prompt = render(FICTIONAL_OWNER)
    block = owner_identity_block(FICTIONAL_OWNER)

    assert block in prompt
    # Data, not doctrine: after the marker that opens what varies.
    assert prompt.index(_MARKER) < prompt.index(block)


@pytest.mark.parametrize("render", [_memory, _interests])
@pytest.mark.parametrize("identity", [None, OwnerIdentity.empty()])
def test_an_account_stating_nothing_adds_nothing(
    render: Callable[[OwnerIdentity | None], str], identity: OwnerIdentity | None
) -> None:
    assert owner_identity_block(FICTIONAL_OWNER).splitlines()[0] not in render(identity)
