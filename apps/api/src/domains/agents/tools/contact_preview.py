"""The scalar contact fields shared by update and deletion previews."""

from collections.abc import Mapping


def _first_text(contact: Mapping[str, object], collection: str, field: str) -> str | None:
    """Read the first normalized provider value without inventing missing text."""
    values = contact.get(collection)
    if not isinstance(values, list) or not values or not isinstance(values[0], dict):
        return None
    value = values[0].get(field)
    return value if isinstance(value, str) else None


def contact_preview_values(contact: Mapping[str, object]) -> dict[str, str | None]:
    """Project the current contact into the shared draft's scalar vocabulary.

    Args:
        contact: A normalized provider record whose identity was already verified.

    Returns:
        The existing values, with absent or malformed optional text kept absent.
    """
    return {
        "name": _first_text(contact, "names", "displayName"),
        "email": _first_text(contact, "emailAddresses", "value"),
        "phone": _first_text(contact, "phoneNumbers", "value"),
        "organization": _first_text(contact, "organizations", "name"),
        "notes": _first_text(contact, "biographies", "value"),
        "address": _first_text(contact, "addresses", "formattedValue"),
    }
