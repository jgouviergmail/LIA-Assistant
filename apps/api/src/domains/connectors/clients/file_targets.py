"""Concrete file identity from a Drive response, including the documented root alias."""

from collections.abc import Mapping
from typing import Final

_ROOT_ALIAS: Final = "root"


def concrete_file_id(record: Mapping[str, object], requested: str) -> str | None:
    """Read the exact record identity, resolving root without retaining a mutable alias.

    Args:
        record: Metadata returned by the actual provider client.
        requested: The concrete ID or documented root alias that was requested.

    Returns:
        Its concrete ID, or None when the response cannot prove the requested record.
    """
    item_id = record.get("id") if requested == _ROOT_ALIAS else requested
    if not isinstance(item_id, str) or not item_id or item_id == _ROOT_ALIAS:
        return None
    return item_id if record.get("id") == item_id else None
