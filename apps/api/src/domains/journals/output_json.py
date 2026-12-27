"""Complete JSON decoding shared by journal mutation boundaries."""

import json
from typing import Any


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def load_complete_json(raw: str) -> Any:
    """Decode the entire payload, with no repair of what it holds.

    An answer wrapped in ONE Markdown fence — its first line the fence, bare or tagged
    ``json``, its last line the closing one — is the object that fence holds: the
    wrapping is taken off, nothing else. Words around the fence, a second fence, a
    duplicate key or anything after the object stay refused, for both journal doors.

    Args:
        raw: The model's finished answer.

    Returns:
        The decoded payload.

    Raises:
        ValueError: The payload is not one complete JSON value, or repeats a key.
    """
    lines = raw.strip().splitlines()
    if len(lines) >= 3 and lines[0].lower() in ("```", "```json") and lines[-1] == "```":
        raw = "\n".join(lines[1:-1])
    return json.loads(raw, object_pairs_hook=_unique_object)
