"""What LIA types to sign in never shows in a representation (ADR-419, A2)."""

from __future__ import annotations

import pytest

from src.infrastructure.browser.sign_in import Credentials, SignInRefusal, SignInRefused

pytestmark = pytest.mark.unit


def test_credentials_never_show_their_values() -> None:
    login = Credentials(username="p@example.org", password=" s3cret ")

    assert "s3cret" not in repr(login) and "example.org" not in repr(login)
    assert "s3cret" not in str(login)


def test_a_refusal_says_its_reason_and_nothing_typed() -> None:
    refused = SignInRefused(SignInRefusal.ELSEWHERE)

    assert str(refused) == "elsewhere"
