"""Every ``users`` column's place in the archive is decided apart from its erasure (ADR-145).

Until 2026-12-16 the archive left out every column the account deletion scrubs: a person's
phone number, home, last position, profile picture and portrait never reached their own
export, because being erased with the account was read as being withheld from it. The
deletion's class stays ``user_column_map``'s; the archive's decision is
``user_column_export``'s, and these guards keep the two questions apart.
"""

import re

import pytest

from src.domains.users.models import User
from src.domains.users.user_column_export import (
    USER_COLUMN_EXPORTS,
    ColumnExport,
    ColumnExportRule,
    column_export,
)
from src.domains.users.user_column_map import USER_COLUMNS, UserColumnClass

#: A name that says its value is sealed at rest: it never leaves as stored.
SEALED = re.compile(r"encrypted|_sealed$")
#: A name that sounds secret: decided explicitly — an instant such as a
#: ``password_changed_at`` may leave as stored, once someone said so and why.
SECRET_SOUNDING = re.compile(r"hashed|password|secret")


def _left_sealed(columns: list[str], decisions: dict[str, ColumnExportRule]) -> list[str]:
    return sorted(
        name
        for name in columns
        if SEALED.search(name)
        and (decisions[name].export if name in decisions else ColumnExport.AS_STORED)
        is ColumnExport.AS_STORED
    )


def _undecided_secret_sounding(
    columns: list[str], decisions: dict[str, ColumnExportRule]
) -> list[str]:
    return sorted(
        name for name in columns if SECRET_SOUNDING.search(name) and name not in decisions
    )


@pytest.mark.unit
class TestUserColumnExportGuard:
    def test_every_column_the_deletion_scrubs_has_its_place_decided(self) -> None:
        undecided = sorted(
            name
            for name, cls in USER_COLUMNS.items()
            if cls is UserColumnClass.SCRUBBED and name not in USER_COLUMN_EXPORTS
        )
        assert not undecided, (
            f"users columns erased with the account whose place in the archive nobody "
            f"decided: {undecided} — declare each in user_column_export.USER_COLUMN_EXPORTS "
            "(the person's data leaves the archive; only secret material is withheld)."
        )

    def test_no_decision_names_a_column_users_does_not_have(self) -> None:
        stale = sorted(set(USER_COLUMN_EXPORTS) - set(User.__table__.c.keys()))
        assert not stale, f"Export decisions for columns users no longer has: {stale}"

    def test_a_sealed_column_never_leaves_as_stored(self) -> None:
        exposed = _left_sealed(list(User.__table__.c.keys()), USER_COLUMN_EXPORTS)
        assert not exposed, (
            f"users columns sealed at rest, left to leave as ciphertext: {exposed} — OPENED "
            "(the person's data, readable) or WITHHELD (secret material)."
        )

    def test_a_secret_sounding_column_is_decided_explicitly(self) -> None:
        undecided = _undecided_secret_sounding(list(User.__table__.c.keys()), USER_COLUMN_EXPORTS)
        assert not undecided, (
            f"users columns that sound secret, with no decision: {undecided} — declare each "
            "in USER_COLUMN_EXPORTS, WITHHELD when secret, AS_STORED with why when not."
        )

    def test_the_two_rules_on_columns_a_later_change_could_add(self) -> None:
        added = ["address_encrypted", "password_changed_at"]
        assert _left_sealed(added, {}) == ["address_encrypted"]
        assert _undecided_secret_sounding(added, {}) == ["password_changed_at"]
        instant = ColumnExportRule(ColumnExport.AS_STORED, "An instant, no secret.")
        # An instant that only sounds secret may leave as stored, once decided...
        assert _undecided_secret_sounding(added, {"password_changed_at": instant}) == []
        # ...a sealed value never, even when someone declared it so.
        assert _left_sealed(added, {"address_encrypted": instant}) == ["address_encrypted"]
        assert column_export("hashed_password") is ColumnExport.WITHHELD

    def test_every_decision_says_why(self) -> None:
        silent = sorted(name for name, rule in USER_COLUMN_EXPORTS.items() if not rule.reason)
        assert not silent, f"Export decisions without a reason: {silent}"

    def test_only_authentication_material_is_withheld_from_the_person(self) -> None:
        """Owner decision 2026-12-16: the person's own data leaves; secrets do not."""
        withheld = {
            name
            for name, rule in USER_COLUMN_EXPORTS.items()
            if rule.export is ColumnExport.WITHHELD
        }
        assert withheld == {"hashed_password", "ingestion_key_encrypted"}

    def test_an_undecided_column_leaves_as_stored(self) -> None:
        assert "language" not in USER_COLUMN_EXPORTS
        assert column_export("language") is ColumnExport.AS_STORED
