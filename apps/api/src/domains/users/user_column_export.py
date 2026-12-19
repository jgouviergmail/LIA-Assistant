"""Where each ``users`` column goes in the account archive, decided apart from its erasure.

``user_column_map`` says what the account deletion does with a column (ADR-067); the
archive is another question (ADR-145 amendment 2026-12-16). Until then the archive left
out every column the deletion scrubs, so a person's phone number, home, last position,
profile picture, sign-in identity and LIA's portrait of them never reached their own
export: being erased with the account is no reason to be withheld from it.

Every column the deletion scrubs (personal or secret) declares its place here, and so does
every column whose name says it is sealed or secret (guarded by
``tests/unit/domains/users/test_user_column_export_guard.py``); any other column leaves as
stored.
"""

from dataclasses import dataclass
from enum import StrEnum


class ColumnExport(StrEnum):
    """How one ``users`` column leaves the account archive."""

    AS_STORED = "as_stored"
    """Leaves as it is stored."""
    OPENED = "opened"
    """Sealed at rest, leaves readable through its domain's own reader."""
    WITHHELD = "withheld"
    """Secret material: never leaves the server."""


@dataclass(frozen=True, slots=True)
class ColumnExportRule:
    """The archive's decision for one ``users`` column, and why."""

    export: ColumnExport
    reason: str


def _as_stored(reason: str) -> ColumnExportRule:
    return ColumnExportRule(ColumnExport.AS_STORED, reason)


def _opened(reason: str) -> ColumnExportRule:
    return ColumnExportRule(ColumnExport.OPENED, reason)


def _withheld(reason: str) -> ColumnExportRule:
    return ColumnExportRule(ColumnExport.WITHHELD, reason)


USER_COLUMN_EXPORTS: dict[str, ColumnExportRule] = {
    # Authentication material: the only columns the person's own archive leaves out.
    "hashed_password": _withheld("A password hash is authentication material."),
    "ingestion_key_encrypted": _withheld(
        "The key that signs the account's ingestion tokens: a credential, never data."
    ),
    # The person's own data, erased with the account and theirs to read while it lives.
    "oauth_provider": _as_stored("The provider the person signs in with."),
    "oauth_provider_id": _as_stored("The person's own identifier at that provider."),
    "picture_url": _as_stored("The address of the person's profile picture."),
    "home_location_encrypted": _opened(
        "The home the person gave, opened by the users domain's home reader."
    ),
    "last_known_location_encrypted": _opened(
        "The last position the person's device shared, opened with the instant it was seen."
    ),
    "last_known_location_updated_at": _as_stored("When that position was seen."),
    "phone_number_encrypted": _opened(
        "The number the person declared, opened by the one reader of the column (telephony)."
    ),
    "phone_number_verified_at": _as_stored("When the person proved the number theirs."),
    "journal_portrait_full": _as_stored(
        "LIA's portrait of the person (ADR-343): inferred about them, theirs to read."
    ),
    "journal_portrait_brief": _as_stored("The short form of that portrait."),
    "journal_portrait_compiled_at": _as_stored("When that portrait was compiled."),
    "journal_portrait_sources": _as_stored("What each source gave that portrait (ADR-292)."),
}


def column_export(name: str) -> ColumnExport:
    """How a ``users`` column leaves the archive; an undeclared one leaves as stored.

    Args:
        name: The column.

    Returns:
        Its declared export, or ``AS_STORED``.
    """
    rule = USER_COLUMN_EXPORTS.get(name)
    return rule.export if rule else ColumnExport.AS_STORED
