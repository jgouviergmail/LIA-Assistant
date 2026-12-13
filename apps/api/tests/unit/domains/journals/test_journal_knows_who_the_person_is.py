"""LIA's journal reflects on the person knowing who the person is (ADR-412).

The introspection reads a conversation, the consolidation the person's records for their
portrait: the person's own name, address or number must never be filed as a third
party's. Both builders state the identity last; an account stating nothing adds nothing.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from src.domains.journals.prompt_builders import (
    build_consolidation_prompt,
    build_introspection_prompt,
)
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit


def _introspection(identity: OwnerIdentity | None) -> str:
    return build_introspection_prompt(
        conversation="USER: I mailed the slides to Sam myself.",
        existing_entries="",
        current_chars=0,
        max_chars=4000,
        size_warning="",
        language_name="English",
        max_entry_chars=400,
        health_context="",
        inner_state_section="",
        previous_turn_directives_section="",
        personality_code=None,
        identity=identity,
    )


def _consolidation(identity: OwnerIdentity | None) -> str:
    return build_consolidation_prompt(
        all_entries="",
        current_chars=0,
        max_chars=4000,
        size_warning="",
        current_datetime="2026-12-09 08:00",
        conversation_history_section="",
        usage_patterns_section="",
        language_name="English",
        max_entry_chars=400,
        size_management_instruction="",
        health_signals_section="",
        personality_code=None,
        portrait_sources={},
        identity=identity,
    )


@pytest.mark.parametrize("build", [_introspection, _consolidation])
def test_the_journal_is_told_who_the_person_is(
    build: Callable[[OwnerIdentity | None], str],
) -> None:
    assert build(FICTIONAL_OWNER).endswith(owner_identity_block(FICTIONAL_OWNER))


@pytest.mark.parametrize("build", [_introspection, _consolidation])
@pytest.mark.parametrize("identity", [None, OwnerIdentity.empty()])
def test_an_account_stating_nothing_adds_nothing(
    build: Callable[[OwnerIdentity | None], str], identity: OwnerIdentity | None
) -> None:
    assert owner_identity_block(FICTIONAL_OWNER).splitlines()[0] not in build(identity)
