"""``profile.json``: the users row as its owner may read it (ADR-145 amendment 2026-12-16).

Every column leaves the archive except the authentication material
``user_column_export`` withholds. A column sealed at rest leaves opened by its own
domain's reader, never by a second decryption written here; one that no longer opens is
said with ``UNREADABLE``, never dropped and never failing the archive.
"""

from collections.abc import Callable
from typing import Any, Final

from pydantic import JsonValue

from src.domains.telephony.number_state import phone_number_from
from src.domains.users.home_location_commands import location_values, read_home_location
from src.domains.users.models import User
from src.domains.users.user_column_export import ColumnExport, column_export
from src.domains.users.user_column_map import USER_COLUMNS

#: What the archive says of a sealed value that no longer opens.
UNREADABLE: Final = "[undecryptable]"


def _home_location(user: User) -> JsonValue:
    home = read_home_location(user)
    return home.model_dump(mode="json") if home else None


def _last_known_location(user: User) -> JsonValue:
    return location_values(user, {"last_known_location"})["last_known_location"]


def _phone_number(user: User) -> JsonValue:
    number = phone_number_from(user.phone_number_encrypted, user_id=user.id)
    if number is None:
        raise ValueError("unreadable phone number")
    return number


#: How each OPENED column is read: its domain's one reader.
USER_COLUMN_OPENERS: Final[dict[str, Callable[[User], JsonValue]]] = {
    "home_location_encrypted": _home_location,
    "last_known_location_encrypted": _last_known_location,
    "phone_number_encrypted": _phone_number,
}


def _opened(name: str, user: User) -> JsonValue:
    try:
        return USER_COLUMN_OPENERS[name](user)
    except ValueError:
        return UNREADABLE


def profile_values(user: User) -> dict[str, Any]:
    """The users row for the archive: withheld columns out, sealed ones opened.

    Args:
        user: The account, loaded.

    Returns:
        Every column but the withheld ones, by name; a sealed value opened, or
        ``UNREADABLE`` when it no longer opens; an absent one ``None``.
    """
    exported: dict[str, Any] = {}
    for name in USER_COLUMNS:
        export = column_export(name)
        if export is ColumnExport.WITHHELD:
            continue
        value = getattr(user, name)
        if export is ColumnExport.OPENED and value is not None:
            value = _opened(name, user)
        exported[name] = value
    return exported
