"""Who the account owner is, read one way and told one way (ADR-412).

The proactive discussion of 2026-12-08 told the owner about a mail they had SENT as if a
friend had sent it to them: no model call knew who the person was. These tests hold the
value every model call now reads — its parsing of a header, its comparison of a number,
its state round trip — and the block a model is told, which says only what is known.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from src.infrastructure import owner_identity_reader
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block

pytestmark = pytest.mark.unit


def _identity(
    *,
    full_name: str | None = "Alex Martin",
    login_email: str | None = "alex@example.com",
    account_addresses: tuple[str, ...] = ("alex.work@example.org",),
    phone_number: str | None = "+33612345678",
    phone_verified: bool = True,
) -> OwnerIdentity:
    return OwnerIdentity.build(
        full_name=full_name,
        login_email=login_email,
        account_addresses=account_addresses,
        phone_number=phone_number,
        phone_verified=phone_verified,
    )


class TestBuild:
    def test_addresses_are_casefolded_deduplicated_and_login_first(self) -> None:
        identity = _identity(
            full_name=None,
            login_email=" Alex@Example.com ",
            account_addresses=("ALEX@example.com", "Alex.Work@Example.org", ""),
            phone_number=None,
        )

        assert identity.addresses == ("alex@example.com", "alex.work@example.org")

    def test_the_display_name_is_the_one_every_surface_already_uses(self) -> None:
        assert _identity().display_name == "Alex"
        assert _identity(full_name=None).display_name == "alex"

    def test_a_blank_name_is_no_name(self) -> None:
        assert _identity(full_name="   ").full_name is None

    def test_an_absent_number_is_never_verified(self) -> None:
        assert _identity(phone_number=None, phone_verified=True).phone_verified is False

    def test_nothing_known_is_empty(self) -> None:
        identity = _identity(
            full_name=None, login_email=None, account_addresses=(), phone_number=None
        )

        assert identity.is_empty
        assert identity == OwnerIdentity.empty()


class TestOwnsAddress:
    @pytest.mark.parametrize(
        "header",
        [
            "alex@example.com",
            "Alex Martin <alex@example.com>",
            "ALEX@EXAMPLE.COM",
            '"Martin, Alex" <Alex.Work@Example.org>',
            "Bob <bob@example.net>, Alex <alex.work@example.org>",
        ],
    )
    def test_a_header_naming_one_of_their_addresses_is_theirs(self, header: str) -> None:
        assert _identity().owns_address(header)

    @pytest.mark.parametrize(
        "header",
        [
            "Bob <bob@example.net>",
            "",
            None,
            "not an address",
            "alex@example.com.other.net",
            "Alex Martin <alex@example.net>",
        ],
    )
    def test_anything_else_is_not(self, header: str | None) -> None:
        assert not _identity().owns_address(header)

    def test_an_identity_with_no_address_owns_none(self) -> None:
        assert not OwnerIdentity.empty().owns_address("alex@example.com")


class TestOwnsNumber:
    def test_the_same_line_written_otherwise_is_theirs(self) -> None:
        assert _identity().owns_number("+33 6 12 34 56 78")

    def test_another_line_is_not(self) -> None:
        assert not _identity().owns_number("+33698765432")

    @pytest.mark.parametrize("value", [None, ""])
    def test_no_number_is_not_theirs(self, value: str | None) -> None:
        assert not _identity().owns_number(value)

    def test_without_a_declared_number_no_line_is_theirs(self) -> None:
        assert not _identity(phone_number=None).owns_number("+33612345678")


class TestFingerprint:
    def test_equal_identities_sign_alike(self) -> None:
        assert _identity().fingerprint() == _identity().fingerprint()

    @pytest.mark.parametrize(
        "other",
        [
            _identity(full_name="Alex Durand"),
            _identity(account_addresses=("alex.other@example.org",)),
            _identity(phone_number="+33698765432"),
        ],
    )
    def test_what_identifies_the_person_moves_it(self, other: OwnerIdentity) -> None:
        assert other.fingerprint() != _identity().fingerprint()

    def test_verifying_the_number_does_not_change_who_the_person_is(self) -> None:
        assert _identity(phone_verified=False).fingerprint() == _identity().fingerprint()


class TestBlock:
    def test_nothing_known_tells_nothing(self) -> None:
        assert owner_identity_block(OwnerIdentity.empty()) == ""

    def test_every_known_fact_is_told(self) -> None:
        block = owner_identity_block(_identity())

        assert "Alex Martin" in block
        assert "alex@example.com" in block
        assert "alex.work@example.org" in block
        assert "+33612345678 (verified)" in block

    def test_an_unverified_number_says_so(self) -> None:
        block = owner_identity_block(_identity(phone_verified=False))

        assert "+33612345678 (declared, not verified)" in block

    def test_an_unknown_fact_has_no_line(self) -> None:
        full = owner_identity_block(_identity()).splitlines()
        partial = owner_identity_block(_identity(full_name=None, phone_number=None)).splitlines()

        assert len(full) - len(partial) == 2
        assert "None" not in "\n".join(partial)

    def test_the_rule_comes_with_any_known_fact(self) -> None:
        block = owner_identity_block(
            _identity(full_name=None, account_addresses=(), phone_number=None)
        )

        # The incident's own failure: the person's mail told as one sent to them.
        assert "nor as something sent to them" in block
        # A fact, never a register: a memory is written in the person's first person.
        assert '"you wrote"' not in block and "third person" not in block


class TestLoad:
    @pytest.fixture
    def unreachable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        @asynccontextmanager
        async def unreachable() -> AsyncIterator[object]:
            raise OperationalError("SELECT", {}, OSError("connection refused"))
            yield  # pragma: no cover - never reached: the session never opens

        monkeypatch.setattr(owner_identity_reader, "get_db_context", unreachable)

    @pytest.mark.usefixtures("unreachable")
    async def test_a_database_that_cannot_answer_leaves_the_caller_knowing_nothing(
        self,
    ) -> None:
        assert await owner_identity_reader.load_owner_identity(uuid4()) == OwnerIdentity.empty()

    @pytest.mark.usefixtures("unreachable")
    async def test_work_kept_under_the_identity_is_stopped_never_told_nobody(self) -> None:
        with pytest.raises(OperationalError):
            await owner_identity_reader.require_owner_identity(uuid4())
