"""Offering SMS reads requires live consent without disabling settings that grant it."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.exceptions import AuthorizationError
from src.domains.agents.application.sms_manifests import SMS_ACTION_MANIFESTS
from src.domains.agents.sms import availability
from src.domains.agents.sms.catalogue_manifests import (
    SMS_SEND_TOOL_MANIFESTS,
    SMS_TOOL_MANIFESTS,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [True, False])
async def test_catalogue_consent_is_shared_but_does_not_hide_management(monkeypatch, allowed):
    @asynccontextmanager
    async def context():
        yield object()

    check = AsyncMock(side_effect=None if allowed else AuthorizationError())
    monkeypatch.setattr(availability, "get_db_context", context)
    monkeypatch.setattr(availability, "require_read", check)
    manifests = [*SMS_TOOL_MANIFESTS, *SMS_ACTION_MANIFESTS]
    offered = await availability.without_unconsented_sms(manifests, uuid4())
    assert all(item in offered for item in SMS_ACTION_MANIFESTS)
    assert any(item.agent == "sms_agent" for item in offered) is allowed
    check.assert_awaited_once()
    assert check.await_args.kwargs == {"assistant": True}


@pytest.mark.asyncio
async def test_catalogue_without_sms_never_opens_a_source(monkeypatch):
    check = AsyncMock()
    monkeypatch.setattr(availability, "require_read", check)
    assert await availability.without_unconsented_sms(list(SMS_ACTION_MANIFESTS), uuid4()) == list(
        SMS_ACTION_MANIFESTS
    )
    check.assert_not_awaited()


_SEND, _REPLY = SMS_SEND_TOOL_MANIFESTS


def _conditions(
    monkeypatch: pytest.MonkeyPatch, *, consented: bool, enabled: bool, switched_on: bool = True
) -> None:
    """Consent, the operator's switches and the person's activation, as told."""

    @asynccontextmanager
    async def context():
        yield object()

    async def row(_db, _owner):
        return type("Row", (), {"enabled": enabled})()

    async def capability(_capability):
        return switched_on

    monkeypatch.setattr(availability, "get_db_context", context)
    monkeypatch.setattr(
        availability,
        "require_read",
        AsyncMock(side_effect=None if consented else AuthorizationError()),
    )
    monkeypatch.setattr(availability, "sending_row", row)
    monkeypatch.setattr(availability, "is_capability_enabled", capability)


@pytest.mark.asyncio
async def test_a_new_sms_reads_nothing_so_it_needs_no_consent(monkeypatch):
    """Spec 2026-11-18, § 5.8: sending a new SMS reads no archive; an answer reads its thread."""
    _conditions(monkeypatch, consented=False, enabled=True)
    offered = await availability.without_unconsented_sms(
        [*SMS_TOOL_MANIFESTS, _SEND, _REPLY], uuid4(), {"google_gmail"}
    )
    assert offered == [_SEND]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("enabled", "switched_on", "connectors"),
    [
        (False, True, {"google_gmail"}),
        (True, False, {"google_gmail"}),
        (True, True, {"google_calendar"}),
    ],
    ids=["not-activated", "switched-off", "no-mail-connector"],
)
async def test_sending_is_offered_only_while_its_conditions_hold(
    monkeypatch, enabled, switched_on, connectors
):
    _conditions(monkeypatch, consented=True, enabled=enabled, switched_on=switched_on)
    offered = await availability.without_unconsented_sms(
        [*SMS_TOOL_MANIFESTS, _SEND, _REPLY], uuid4(), connectors
    )
    assert offered == list(SMS_TOOL_MANIFESTS)


@pytest.mark.asyncio
async def test_sending_and_reading_both_offered_when_everything_holds(monkeypatch):
    _conditions(monkeypatch, consented=True, enabled=True)
    manifests = [*SMS_TOOL_MANIFESTS, _SEND, _REPLY]
    assert (
        await availability.without_unconsented_sms(manifests, uuid4(), {"apple_email"}) == manifests
    )
