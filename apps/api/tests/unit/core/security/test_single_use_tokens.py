"""A single-use token's spent fact is read once, and only its caller decides.

``read_single_use_token`` decodes the token and says whether its JTI was already
spent, refusing only what is invalid or of another type. ``verify_single_use_token``
stays the strict door: a password reset link spent is refused, whatever follows.
The e-mail verification weighs the fact itself (``AuthService.verify_email``).
"""

from unittest.mock import AsyncMock

import pytest

from src.core.config import settings
from src.core.exceptions import AuthenticationError
from src.core.security import utils
from src.core.security.utils import (
    create_verification_token,
    read_single_use_token,
    verify_single_use_token,
)

pytestmark = pytest.mark.unit

_SECRET = "single-use-secret-0123456789abcdef-single-use"  # gitleaks:allow — a test signing key
_ADDRESS = "person@example.com"


@pytest.fixture(autouse=True)
def signing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    # Production mints a JTI and checks it; development does neither.
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "secret_key", _SECRET)
    monkeypatch.setattr(settings, "algorithm", "HS256")


def _spent(monkeypatch: pytest.MonkeyPatch, spent: bool) -> AsyncMock:
    check = AsyncMock(return_value=spent)
    monkeypatch.setattr(utils, "is_token_used", check)
    return check


async def test_an_unspent_token_reads_its_payload_and_jti(monkeypatch: pytest.MonkeyPatch) -> None:
    check = _spent(monkeypatch, False)
    payload, jti, spent = await read_single_use_token(
        create_verification_token(_ADDRESS), "email_verification"
    )
    assert payload["sub"] == _ADDRESS
    assert jti
    assert spent is False
    check.assert_awaited_once_with(jti)


async def test_a_spent_token_is_said_spent_and_never_refused_by_the_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _spent(monkeypatch, True)
    payload, _jti, spent = await read_single_use_token(
        create_verification_token(_ADDRESS), "email_verification"
    )
    assert spent is True
    assert payload["sub"] == _ADDRESS


async def test_a_token_of_another_type_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _spent(monkeypatch, False)
    with pytest.raises(AuthenticationError):
        await read_single_use_token(create_verification_token(_ADDRESS), "password_reset")


async def test_a_token_signed_by_another_key_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    token = create_verification_token(_ADDRESS)
    monkeypatch.setattr(settings, "secret_key", "another-key-0123456789abcdef-another-key")
    _spent(monkeypatch, False)
    with pytest.raises(AuthenticationError):
        await read_single_use_token(token, "email_verification")


async def test_the_strict_door_refuses_a_spent_token(monkeypatch: pytest.MonkeyPatch) -> None:
    _spent(monkeypatch, True)
    with pytest.raises(AuthenticationError) as refused:
        await verify_single_use_token(create_verification_token(_ADDRESS), "email_verification")
    assert refused.value.status_code == 401


async def test_the_strict_door_lets_an_unspent_token_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _spent(monkeypatch, False)
    payload, jti = await verify_single_use_token(
        create_verification_token(_ADDRESS), "email_verification"
    )
    assert payload["sub"] == _ADDRESS
    assert jti


async def test_without_a_jti_nothing_is_checked_and_nothing_is_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "environment", "development")
    check = _spent(monkeypatch, True)
    _payload, jti, spent = await read_single_use_token(
        create_verification_token(_ADDRESS), "email_verification"
    )
    assert jti is None
    assert spent is False
    check.assert_not_awaited()
