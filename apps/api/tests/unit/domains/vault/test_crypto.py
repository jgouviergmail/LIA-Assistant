"""The vault's sealing opens where it was sealed, and nowhere else (ADR-419)."""

from __future__ import annotations

import base64
from uuid import UUID, uuid4

import pytest

from src.domains.vault.crypto import VAULT_KEY_VERSION, VaultSealError, open_sealed, seal

pytestmark = pytest.mark.unit

OWNER, OTHER = uuid4(), uuid4()
LOGIN, OTHER_LOGIN = uuid4(), uuid4()
SECRET = "correct horse battery staple"


def _sealed(value: str = SECRET) -> str:
    return seal(value, user_id=OWNER, login_id=LOGIN, field="password")


def test_a_seal_opens_where_it_was_made() -> None:
    assert open_sealed(_sealed(), user_id=OWNER, login_id=LOGIN, field="password") == SECRET


def test_spaces_and_any_script_come_back_exactly() -> None:
    value = "  pässwörd 密码 \t "

    assert open_sealed(_sealed(value), user_id=OWNER, login_id=LOGIN, field="password") == value


def test_a_seal_names_its_key_version_and_never_carries_the_secret() -> None:
    sealed = _sealed()

    assert sealed.startswith(f"v{VAULT_KEY_VERSION}:")
    assert "horse" not in sealed


def test_two_seals_of_one_secret_differ() -> None:
    """A fresh nonce per seal: equal secrets are not seen equal at rest."""
    assert _sealed() != _sealed()


@pytest.mark.parametrize(
    ("user_id", "login_id", "field"),
    [
        (OTHER, LOGIN, "password"),
        (OWNER, OTHER_LOGIN, "password"),
        (OWNER, LOGIN, "username"),
    ],
)
def test_a_seal_moved_to_another_account_login_or_field_does_not_open(
    user_id: UUID, login_id: UUID, field: str
) -> None:
    with pytest.raises(VaultSealError):
        open_sealed(_sealed(), user_id=user_id, login_id=login_id, field=field)


@pytest.mark.parametrize(
    "broken",
    [
        "",
        "no-version",
        f"v{VAULT_KEY_VERSION}:",
        "vx:AAAA",
        f"v{VAULT_KEY_VERSION + 1}:{_sealed().partition(':')[2]}",
        f"v{VAULT_KEY_VERSION}:not*base64",
        f"v{VAULT_KEY_VERSION}:QUJD",
    ],
    # Fixed ids: a seal is fresh (random nonce) in each process, and xdist's workers must
    # collect the same tests.
    ids=["empty", "no-version", "no-body", "not-a-version", "other-version", "not-b64", "short"],
)
def test_an_altered_short_or_unknown_seal_does_not_open(broken: str) -> None:
    with pytest.raises(VaultSealError):
        open_sealed(broken, user_id=OWNER, login_id=LOGIN, field="password")


def test_a_seal_made_under_a_key_version_no_one_declared_does_not_open() -> None:
    """Only the declared versions open: a retired or future key is no way in, even
    when its seal is authentic under that key."""
    from src.domains.vault import crypto

    undeclared = VAULT_KEY_VERSION + 1
    nonce = bytes(range(12))
    body = crypto._cipher(undeclared).encrypt(
        nonce, SECRET.encode(), crypto._bound_to(undeclared, OWNER, LOGIN, "password")
    )
    sealed = f"v{undeclared}:{base64.urlsafe_b64encode(nonce + body).decode()}"

    with pytest.raises(VaultSealError):
        open_sealed(sealed, user_id=OWNER, login_id=LOGIN, field="password")


@pytest.mark.parametrize("stray", ["!", " ", "\n", "+", "/"])
def test_a_seal_with_a_stray_character_does_not_open(stray: str) -> None:
    """A seal is read as written: a character outside its alphabet is refused, never skipped."""
    head, _, body = _sealed().partition(":")

    with pytest.raises(VaultSealError):
        open_sealed(
            f"{head}:{body[:8]}{stray}{body[8:]}", user_id=OWNER, login_id=LOGIN, field="password"
        )


def test_a_flipped_character_does_not_open() -> None:
    head, _, body = _sealed().partition(":")
    flipped = body[:10] + ("A" if body[10] != "A" else "B") + body[11:]

    with pytest.raises(VaultSealError):
        open_sealed(f"{head}:{flipped}", user_id=OWNER, login_id=LOGIN, field="password")
