"""The ``operation`` label of the connector metrics: a route, never a resource or a person.

``connector_api_requests_total`` and ``connector_api_duration_seconds`` name each call by
its method and path. Every resource segment is replaced by a placeholder, so a series
counts a route (label cardinality stays bounded) and no label carries what a person owns:
a Google Calendar id IS an address, percent-encoded in the path, and a label is kept by
Prometheus for its whole retention and shown by Grafana (ADR-317).
"""

from __future__ import annotations

import re
from typing import Final

#: Longest label kept (Prometheus label values are not meant to be documents).
OPERATION_LABEL_MAX_CHARS: Final = 64

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_NUMERIC = re.compile(r"\d{2,}")
_HEX = re.compile(r"[0-9a-fA-F]{12,}")
_TOKEN_CHARS = re.compile(r"[A-Za-z0-9_-]+")
_DIGIT = re.compile(r"[0-9]")
_LETTER = re.compile(r"[A-Za-z]")
_TOKEN_MIN_CHARS: Final = 20
# An address, raw or percent-encoded: decided by the VALUE, whatever API carries it.
_ADDRESS_MARKS: Final = ("@", "%40")


def _segment(part: str) -> str:
    """One path segment as the label shows it."""
    if not part:
        return part
    if any(mark in part for mark in _ADDRESS_MARKS):
        return "{address}"
    if _UUID.fullmatch(part):
        return "{uuid}"
    if _NUMERIC.fullmatch(part):
        return "{id}"
    if _HEX.fullmatch(part):
        return "{hex_id}"
    if (
        len(part) >= _TOKEN_MIN_CHARS
        and _TOKEN_CHARS.fullmatch(part)
        and _DIGIT.search(part)
        and _LETTER.search(part)
    ):
        return "{token}"
    return part


def operation_label(method: str, endpoint: str) -> str:
    """Name a connector call by its route.

    Args:
        method: The HTTP method, in any case.
        endpoint: The request path; a query string and a trailing slash are ignored.

    Returns:
        ``"<METHOD> <path>"`` with every resource segment replaced by a placeholder,
        at most ``OPERATION_LABEL_MAX_CHARS`` characters.
    """
    path = endpoint.split("?", 1)[0].rstrip("/")
    route = "/".join(_segment(part) for part in path.split("/"))
    return f"{method.upper()} {route}"[:OPERATION_LABEL_MAX_CHARS]
