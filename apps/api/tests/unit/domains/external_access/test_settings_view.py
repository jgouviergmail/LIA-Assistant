"""The settings view says what a Complete key answers in the person's place here (ADR-420)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.agents.authority import external_keys
from src.domains.agents.authority.acts import Act
from src.domains.external_access import settings_view
from src.domains.external_access.settings_view import full_dispenses
from src.domains.users.models import User

pytestmark = pytest.mark.unit


def test_the_acts_a_complete_key_dispenses_in_the_registry_s_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", True)

    listed = full_dispenses()

    assert listed == [act.value for act in Act if act in external_keys.KEY_DISPENSED_ACTS]
    assert listed[0] == Act.MAIL.value


def test_the_second_step_names_the_sign_in_with_the_vault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owner's decision of 2026-12-11: a Complete key signs in without a card."""
    monkeypatch.setattr(settings, "act_authorizations_enabled", True)

    assert Act.SIGN_IN.value in full_dispenses()


def test_nothing_is_dispensed_when_the_operator_switched_permissions_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", False)

    assert full_dispenses() == []


def test_an_act_a_key_keeps_asking_for_is_not_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "act_authorizations_enabled", True)
    monkeypatch.setattr(external_keys, "KEY_DISPENSED_ACTS", frozenset({Act.SMS}))

    assert full_dispenses() == [Act.SMS.value]


async def test_the_view_publishes_this_instance_s_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "external_access_default_wait_seconds", 40)
    monkeypatch.setattr(settings, "external_access_max_wait_seconds", 60)
    user = User(id=uuid4(), email="waits@example.com", hashed_password="x", is_active=True)

    with patch.object(settings_view, "list_keys", AsyncMock(return_value=[])):
        view = await settings_view.external_access_view(AsyncMock(), user)

    assert (view.wait_default_seconds, view.wait_max_seconds) == (40, 60)
