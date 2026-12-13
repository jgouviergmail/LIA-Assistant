"""A request's handle: opened only by the key it names, only for its purpose, only while it lives."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import status

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.security.utils import encrypt_data
from src.domains.external_access import errors, handles
from src.domains.external_access.handles import RequestHandle, open_handle, seal_handle
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.vocabulary import AccessLevel, CredentialKind

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)


def _principal() -> ExternalPrincipal:
    return ExternalPrincipal(
        user_id=uuid4(),
        grant_id=uuid4(),
        kind=CredentialKind.PERSONAL_KEY,
        level=AccessLevel.STANDARD,
        concise_answers=False,
        language="fr",
        timezone="Europe/Paris",
    )


def _handle(principal: ExternalPrincipal, issued_at: datetime = NOW) -> RequestHandle:
    return RequestHandle(
        user_id=principal.user_id,
        grant_id=principal.grant_id,
        conversation_id=uuid4(),
        revision=3,
        run_id="run-1",
        issued_at=issued_at,
    )


@pytest.fixture(autouse=True)
def _clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handles, "_now", lambda: NOW + timedelta(minutes=5))


def _refused(token: str, principal: ExternalPrincipal) -> None:
    with pytest.raises(BaseAPIException) as refused:
        open_handle(token, principal)
    detail = refused.value.detail
    assert isinstance(detail, dict)
    assert (refused.value.status_code, detail["code"]) == (
        status.HTTP_404_NOT_FOUND,
        errors.REQUEST_UNKNOWN,
    )


def test_a_handle_opens_back_to_itself() -> None:
    principal = _principal()
    handle = _handle(principal)

    assert open_handle(seal_handle(handle), principal) == handle


def test_a_handle_holds_no_readable_fact() -> None:
    principal = _principal()
    token = seal_handle(_handle(principal))

    assert str(principal.user_id) not in token and "run-1" not in token


def test_another_key_of_the_same_account_cannot_open_it() -> None:
    principal = _principal()
    token = seal_handle(_handle(principal))

    _refused(token, replace(principal, grant_id=uuid4()))
    _refused(token, replace(principal, user_id=uuid4()))


@pytest.mark.parametrize("token", ["", "not-a-token", "gAAAAAB" + "x" * 80])
def test_an_unreadable_token_is_unknown(token: str) -> None:
    _refused(token, _principal())


def test_a_tampered_token_is_unknown() -> None:
    principal = _principal()
    token = seal_handle(_handle(principal))
    flipped = token[:-6] + ("A" if token[-6] != "A" else "B") + token[-5:]

    _refused(flipped, principal)


@pytest.mark.parametrize(
    "change",
    [{"p": "another_purpose"}, {"v": 2}, {"run": 7}, {"t": "yesterday"}, {"r": "three"}],
)
def test_another_purpose_version_or_shape_is_unknown(change: dict[str, object]) -> None:
    principal = _principal()
    payload: dict[str, object] = {
        "p": "external_access_handle",
        "v": 1,
        "u": str(principal.user_id),
        "g": str(principal.grant_id),
        "c": str(uuid4()),
        "r": 3,
        "run": "run-1",
        "t": NOW.isoformat(),
    }
    payload.update(change)

    _refused(encrypt_data(json.dumps(payload)), principal)


def test_a_handle_past_its_lifetime_is_unknown() -> None:
    principal = _principal()
    lifetime = timedelta(seconds=settings.external_access_handle_ttl_seconds)
    alive = _handle(principal, issued_at=NOW + timedelta(minutes=5) - lifetime)
    expired = _handle(principal, issued_at=alive.issued_at - timedelta(seconds=1))

    assert open_handle(seal_handle(alive), principal) == alive
    _refused(seal_handle(expired), principal)


def test_a_handle_from_the_future_is_unknown() -> None:
    principal = _principal()

    _refused(seal_handle(_handle(principal, issued_at=NOW + timedelta(hours=1))), principal)


def test_an_issue_instant_must_say_its_zone() -> None:
    principal = _principal()

    with pytest.raises(ValueError, match="aware"):
        seal_handle(_handle(principal, issued_at=datetime(2026, 12, 11, 8, 0)))
