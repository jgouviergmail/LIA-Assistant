"""The ``operation`` label of the connector metrics: a route, never a resource or a person.

``connector_api_requests_total`` and ``connector_api_duration_seconds`` name each call by
its method and path. Every resource segment is replaced by a placeholder, so a series
counts a route (label cardinality stays bounded) and no label carries what a person owns:
a Google Calendar id IS an address, percent-encoded in the path, and a label is kept by
Prometheus for its whole retention and shown by Grafana (ADR-317).

What stays is decided by the SHAPE of a segment, never by a list of the ids to hide: a
route word is letters alone — a collection, an action or a well-known resource the API
names itself (``labels``, ``batchModify``, ``INBOX``, ``$value``) —, and anything else is
a resource. Until 2026-12-09 a short id with no other sign passed (a Gmail label's
``Label_102``, a 19-character Drive id: one series per label and per account), and so did
the forms that glue a resource to its route: ``c123:updateContact``, a sheet's range, the
words of a OneDrive ``search(q='…')`` and the names its path addressing (``:/a/b:``) carries.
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
#: What an API names itself: letters alone (Graph's ``$value`` and ``$batch`` included).
_ROUTE_WORD = re.compile(r"\$?[A-Za-z]+")
#: The API's own names that hold a sign all the same: Google Tasks' « the person » and
#: « their default list ». Neither is an address, and neither names a resource.
_ROUTE_LITERALS: Final = frozenset({"@me", "@default"})
#: Collections whose next segment is a name the person gave, whatever its letters.
_NAMED_AFTER: Final = frozenset({"values"})
#: OneDrive's path addressing (``root:/a/b:/content``): the names between ``:/`` and ``:``.
_PATH_ADDRESS = re.compile(r":/[^:]*(:|$)")
#: A segment that calls (``search(q='…')``): the call stays, its arguments never.
_CALL = re.compile(r"([A-Za-z]+)\(.*\)")


def _segment(part: str, *, named: bool = False) -> str:
    """One path segment as the label shows it.

    Args:
        part: The segment.
        named: The segment follows a collection of names the person gave.
    """
    if not part or part.startswith("{") or part in _ROUTE_LITERALS:
        return part
    if any(mark in part for mark in _ADDRESS_MARKS):
        return "{address}"
    if call := _CALL.fullmatch(part):
        return f"{call.group(1)}({{args}})"
    resource, colon, action = part.partition(":")
    if colon:
        head = _segment(resource, named=named) if resource else ""
        tail = action if not action or _ROUTE_WORD.fullmatch(action) else "{id}"
        return f"{head}:{tail}"
    return _resource(part, named=named)


def _resource(part: str, *, named: bool) -> str:
    """A segment with no sign of its own: kept only when it is a route word."""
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
    if named or not _ROUTE_WORD.fullmatch(part):
        return "{id}"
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
    path = _PATH_ADDRESS.sub(r":/{path}\1", endpoint.split("?", 1)[0].rstrip("/"))
    parts = path.split("/")
    route = "/".join(
        _segment(part, named=index > 0 and parts[index - 1] in _NAMED_AFTER)
        for index, part in enumerate(parts)
    )
    return f"{method.upper()} {route}"[:OPERATION_LABEL_MAX_CHARS]
