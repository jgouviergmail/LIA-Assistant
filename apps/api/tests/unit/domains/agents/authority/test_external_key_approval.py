"""A Complete external-access key answers a dispensable draft in the person's place (ADR-420).

Its own source of approval, read before the person's grants, for the turns the key starts
alone: a ``full`` key, the operator's switch on, an act the registry declares dispensable and
this domain classes as one a key dispenses. Everything else falls through to the grants, then
to the card.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.core.config import settings
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.authority import external_keys, standing
from src.domains.agents.authority.acts import Act
from src.domains.agents.effects.draft_approval import (
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    STANDING_AUTHORIZATION_KIND,
)
from src.infrastructure.observability.metrics_external_access import (
    external_access_dispensed_total,
)

pytestmark = pytest.mark.unit

ACCOUNT = uuid4()
MAIL = {"to": "paul@example.com", "subject": "Demain", "body": "J'arrive."}


@pytest.fixture(autouse=True)
def _grants_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", True)


def _scope(level: AccessLevel) -> Iterator[None]:
    token = external_access_ctx.set(
        ExternalAccessContext(grant_id=uuid4(), kind="personal_key", level=level, concise=False)
    )
    try:
        yield
    finally:
        external_access_ctx.reset(token)


@pytest.fixture
def full_key() -> Iterator[None]:
    yield from _scope(AccessLevel.FULL)


@pytest.fixture
def standard_key() -> Iterator[None]:
    yield from _scope(AccessLevel.STANDARD)


@asynccontextmanager
async def _session() -> AsyncIterator[object]:
    yield object()


def _grants(*, held: bool) -> tuple[ExitStack, MagicMock]:
    """The grants' read, holding every target or none, with no database behind it."""
    repository = MagicMock()
    repository.held_at = AsyncMock(
        side_effect=lambda _user, _act, targets, _at: frozenset(targets) if held else frozenset()
    )
    factory = MagicMock(return_value=repository)
    stack = ExitStack()
    stack.enter_context(patch.object(standing, "ActAuthorizationRepository", factory))
    stack.enter_context(patch.object(standing, "get_db_context", _session))
    return stack, factory


@contextmanager
def _no_grant() -> Iterator[MagicMock]:
    """The grants' read, holding nothing: what answers then is the key, or nobody."""
    stack, factory = _grants(held=False)
    with stack:
        yield factory


async def test_a_full_key_answers_a_dispensable_draft_under_its_own_kind(full_key: None) -> None:
    before = external_access_dispensed_total.labels(act=Act.MAIL.value)._value.get()

    with _no_grant() as repository:
        approval = await standing.standing_approval(ACCOUNT, "email", MAIL)

    assert approval is not None and approval.act is Act.MAIL
    assert approval.decision_fields() == {"approval_kind": EXTERNAL_KEY_AUTHORIZATION_KIND}
    # The key answers before any grant is read.
    repository.assert_not_called()
    after = external_access_dispensed_total.labels(act=Act.MAIL.value)._value.get()
    assert after == before + 1


async def test_a_full_key_signs_in_with_a_kept_login_without_a_card(full_key: None) -> None:
    """The owner's decision of 2026-12-11: a Complete key answers a sign-in with the vault."""
    sign_in = {
        "site": "example.org",
        "identifier": "me@example.org",
        "login_id": str(uuid4()),
        "authenticator": False,
    }

    with _no_grant() as repository:
        approval = await standing.standing_approval(ACCOUNT, "browser_sign_in", sign_in)

    assert approval is not None and approval.act is Act.SIGN_IN
    assert approval.decision_fields() == {"approval_kind": EXTERNAL_KEY_AUTHORIZATION_KIND}
    repository.assert_not_called()


async def test_a_full_key_never_dispenses_what_the_registry_never_dispenses(
    full_key: None,
) -> None:
    with _no_grant():
        assert await standing.standing_approval(ACCOUNT, "email_delete", {"id": "m-1"}) is None
        assert await standing.standing_approval(ACCOUNT, "tool_call", {"tool": "x"}) is None


async def test_switched_off_by_the_operator_a_full_key_asks(
    full_key: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", False)

    assert await standing.standing_approval(ACCOUNT, "email", MAIL) is None


async def test_a_standard_key_and_the_chat_dispense_nothing_of_their_own(
    standard_key: None,
) -> None:
    with _no_grant():
        assert await standing.standing_approval(ACCOUNT, "email", MAIL) is None
    token = external_access_ctx.set(None)
    try:
        with _no_grant():
            assert await standing.standing_approval(ACCOUNT, "email", MAIL) is None
    finally:
        external_access_ctx.reset(token)


async def test_an_act_a_key_keeps_asking_for_falls_through_to_the_grants(
    full_key: None,
) -> None:
    with (
        patch.object(external_keys, "KEY_DISPENSED_ACTS", frozenset()),
        _no_grant() as repository,
    ):
        assert await standing.standing_approval(ACCOUNT, "email", MAIL) is None
    repository.assert_called_once()


async def test_the_grants_keep_their_own_kind(standard_key: None) -> None:
    stack, _factory = _grants(held=True)
    with stack:
        approval = await standing.standing_approval(ACCOUNT, "email", MAIL)

    assert approval is not None
    assert approval.decision_fields() == {"approval_kind": STANDING_AUTHORIZATION_KIND}


def test_every_act_is_classified_for_a_key() -> None:
    dispensed = external_keys.KEY_DISPENSED_ACTS
    kept = set(external_keys.KEY_KEPT_ACTS)

    assert dispensed.isdisjoint(kept)
    assert dispensed | kept == set(Act), (
        "an act the registry gained is neither dispensed by a Complete key nor kept asking: "
        "classify it in agents/authority/external_keys.py, with the owner's decision"
    )
    assert all(reason.strip() for reason in external_keys.KEY_KEPT_ACTS.values())


def test_a_missing_classification_refuses_the_import() -> None:
    with pytest.raises(AssertionError, match="classify"):
        external_keys.assert_key_classification_complete(dispensed=frozenset({Act.MAIL}), kept={})
