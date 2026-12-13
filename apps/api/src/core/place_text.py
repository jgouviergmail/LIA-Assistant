"""One text naming a place, the same for every entity that has one (ADR-335 amendment).

An entity's place is written once: the name a person gave it, when its address does not
already hold that name, then its address — « Musée des Confluences, 86 Quai Perrache,
69002 Lyon ». The address alone when there is no distinct name, the name alone when there
is no address. A text holding a link names a meeting, never a place. Nothing here
geocodes: the consumer resolves the text, or says it cannot (measured on the real
geocoder: a name before an address moved no result).
"""

_LINK = "://"
_NUL = "\x00"


def names_no_place(text: str) -> bool:
    """Whether a text cannot name a place: it holds a link or a NUL character.

    Args:
        text: A place's name, label or address as a provider gave it.

    Returns:
        True when the text names no place.
    """
    return _LINK in text or _NUL in text


def _one_line(value: object) -> str:
    """A text naming a place on one line, or "" when the value names none."""
    if not isinstance(value, str) or names_no_place(value):
        return ""
    return ", ".join(line.strip() for line in value.splitlines() if line.strip())


def _folded(text: str) -> str:
    return " ".join(text.casefold().split())


def place_text(name: object, address: object) -> str | None:
    """The one text naming a place: its name, then its address, each said once.

    Args:
        name: What the place is called — a venue, a room, a label as written.
        address: Its address, when one is known.

    Returns:
        The place, or None when neither names one.
    """
    named, addressed = _one_line(name), _one_line(address)
    if named and addressed:
        if _folded(named) in _folded(addressed):
            return addressed
        if _folded(addressed) in _folded(named):
            return named
        return f"{named}, {addressed}"
    return named or addressed or None
