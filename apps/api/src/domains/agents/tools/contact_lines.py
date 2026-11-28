"""Who a person names, as a line to reach (spec 2026-11-18, § 5.8).

The contacts search the outbound phone call and the SMS share: ONE search of the active
contacts provider (names and numbers only, through the shared door: no session held while it
answers, the client always closed), one reading of a person, one stripping of the annotations a
planner appends to a name. Each tool keeps its own rule for WHICH number: the call dials a
person's first number (``telephony_tools``); an SMS goes to a MOBILE line only, read by the
numbering plan (``mobile_line``) among all the person's numbers — never by a contact's label,
never « the first one » — and several candidates are asked, never chosen.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from src.domains.telephony.phone_numbers import (
    LineKind,
    looks_like_phone,
    mobile_line,
    normalize_phone,
    read_line,
)

#: How far the provider is asked: enough to see an ambiguity, never the whole book.
_SEARCH_LIMIT = 5


def strip_trailing_annotations(contact: str) -> str:
    """Drop trailing parenthetical annotations an LLM may append to a name.

    ``"Léa Lemoine (my wife)"`` -> ``"Léa Lemoine"``. Only TRAILING groups are stripped, and
    only as a retry fallback — contacts legitimately named with a parenthetical (e.g.
    ``"Jean Dupont (plombier)"``) still match exact-first.
    """
    return re.sub(r"(?:\s*\([^)]*\))+\s*$", "", contact).strip()


def person_display_name(person: Mapping[str, Any]) -> str:
    """First display name of a person, or '?' when absent."""
    names = person.get("names") or []
    return str(names[0].get("displayName", "?")) if names else "?"


def person_first_phone(person: Mapping[str, Any]) -> str:
    """First dialable phone of a person, or '' when absent.

    Prefers ``canonicalForm`` (E.164) over ``value`` (display formatting); the value fallback
    is normalized so a dial never receives spaces or dots.
    """
    phones = person.get("phoneNumbers") or []
    if not phones:
        return ""
    canonical = str(phones[0].get("canonicalForm", "") or "")
    if canonical:
        return canonical
    value = str(phones[0].get("value", "") or "")
    return normalize_phone(value) if value else ""


def person_all_phones(person: Mapping[str, Any]) -> list[str]:
    """EVERY dialable number of a person, normalized — not just the first.

    A reverse lookup checks a number against all of them (a matching number may sit second),
    and an SMS looks for a mobile line among all of them (a landline may sit first).
    """
    numbers: list[str] = []
    for entry in person.get("phoneNumbers") or []:
        canonical = str(entry.get("canonicalForm") or "")
        value = canonical or normalize_phone(str(entry.get("value", "") or ""))
        if value:
            numbers.append(value)
    return numbers


async def search_contacts_raw(
    user_id: UUID, query: str, max_results: int = _SEARCH_LIMIT, fields: list[str] | None = None
) -> dict[str, Any]:
    """One search against the active contacts provider, payload untouched.

    Args:
        user_id: Owner of the address book.
        query: What the provider is asked for (a name, or a number).
        max_results: Provider-side cap.
        fields: Field projection; names and phone numbers by default — no other contact
            detail is requested.

    Returns:
        The provider payload, or an empty result when no contacts connector is usable.
    """
    from src.domains.connectors.active_client import ActiveClient, open_active_client

    async with open_active_client("contacts", user_id) as opened:
        if not isinstance(opened, ActiveClient):
            return {"results": []}
        result: dict[str, Any] = await opened.client.search_contacts(
            query, max_results=max_results, fields=fields or ["names", "phoneNumbers"]
        )
        return result


def persons_of(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The persons a search payload wraps (``{"person": {...}}`` on every provider)."""
    return [
        (hit.get("person") or hit)
        for hit in (payload.get("results") or [])
        if isinstance(hit, dict)
    ]


@dataclass(frozen=True, slots=True)
class MobileLines:
    """What a name or a number reads as, for an SMS.

    Attributes:
        kind: ``resolved``; ``not_found`` (nobody by that name); ``no_mobile`` (found, no
            mobile line); ``ambiguous`` (several candidate lines, asked); ``not_mobile`` (a
            typed number that cannot receive an SMS).
        name: Who it is, or the line itself for a typed number.
        line: The E.164 mobile line, when resolved.
        candidates: ``(name, line)`` pairs, when ambiguous.
        line_kind: What a typed number is, when it is not a mobile line.
    """

    kind: Literal["resolved", "not_found", "no_mobile", "ambiguous", "not_mobile"]
    name: str = ""
    line: str = ""
    candidates: tuple[tuple[str, str], ...] = ()
    line_kind: LineKind | None = None


async def resolve_mobile_line(user_id: UUID, reference: str) -> MobileLines:
    """Resolve a name or a number to the ONE mobile line an SMS may go to.

    Args:
        user_id: Owner of the address book.
        reference: A typed number, or a contact's name (an annotation is retried without).

    Returns:
        The resolution; several candidates are listed, never one chosen by guess.
    """
    if looks_like_phone(reference):
        line = mobile_line(reference)
        if line is None:
            return MobileLines("not_mobile", line_kind=read_line(reference).kind)
        return MobileLines("resolved", name=line, line=line)
    persons = persons_of(await search_contacts_raw(user_id, reference))
    if not persons:
        cleaned = strip_trailing_annotations(reference)
        if cleaned and cleaned != reference:
            persons = persons_of(await search_contacts_raw(user_id, cleaned))
    if not persons:
        return MobileLines("not_found")
    candidates: dict[str, str] = {}
    for person in persons:
        for raw in person_all_phones(person):
            line = mobile_line(raw)
            if line is not None and line not in candidates:
                candidates[line] = person_display_name(person)
    if not candidates:
        return MobileLines("no_mobile", name=person_display_name(persons[0]))
    if len(candidates) > 1:
        return MobileLines(
            "ambiguous", candidates=tuple((name, line) for line, name in candidates.items())
        )
    ((line, name),) = candidates.items()
    return MobileLines("resolved", name=name, line=line)


__all__ = [
    "MobileLines",
    "person_all_phones",
    "person_display_name",
    "person_first_phone",
    "persons_of",
    "resolve_mobile_line",
    "search_contacts_raw",
    "strip_trailing_annotations",
]
