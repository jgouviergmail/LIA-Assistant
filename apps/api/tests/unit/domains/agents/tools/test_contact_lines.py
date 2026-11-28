"""Who a person names, as a MOBILE line an SMS may go to (spec 2026-11-18, § 5.8).

The contacts search the outbound call and the SMS share; the SMS's own rule: a mobile line
read by the numbering plan, never a contact's label, never « the first number » — a landline
listed first is passed over, a person with no mobile says so, several candidates ask.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from src.domains.agents.tools import contact_lines
from src.domains.agents.tools.contact_lines import MobileLines, resolve_mobile_line

pytestmark = pytest.mark.unit

_OWNER = uuid4()
_LANDLINE = "+33 1 23 45 67 89"
_MOBILE = "+33 6 12 34 56 78"
_OTHER_MOBILE = "+33 7 98 76 54 32"


def _person(name: str, *numbers: str) -> dict[str, Any]:
    return {
        "person": {
            "names": [{"displayName": name}],
            "phoneNumbers": [{"value": number} for number in numbers],
        }
    }


@pytest.fixture
def directory(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[dict[str, Any]]]:
    """The address book, by the exact query the provider is asked."""
    book: dict[str, list[dict[str, Any]]] = {}

    async def search(
        user_id: UUID, query: str, max_results: int = 5, fields: list[str] | None = None
    ) -> dict[str, Any]:
        assert user_id == _OWNER
        return {"results": book.get(query, [])}

    monkeypatch.setattr(contact_lines, "search_contacts_raw", search)
    return book


async def test_a_typed_mobile_is_its_own_line(directory: dict[str, Any]) -> None:
    assert await resolve_mobile_line(_OWNER, _MOBILE) == MobileLines(
        "resolved", name="+33612345678", line="+33612345678"
    )


async def test_a_typed_landline_says_what_it_is(directory: dict[str, Any]) -> None:
    assert await resolve_mobile_line(_OWNER, _LANDLINE) == MobileLines(
        "not_mobile", line_kind="fixed"
    )


async def test_a_name_reaches_the_mobile_even_when_a_landline_is_listed_first(
    directory: dict[str, list[dict[str, Any]]],
) -> None:
    directory["Alice"] = [_person("Alice Martin", _LANDLINE, _MOBILE)]
    assert await resolve_mobile_line(_OWNER, "Alice") == MobileLines(
        "resolved", name="Alice Martin", line="+33612345678"
    )


async def test_a_person_with_no_mobile_says_so(directory: dict[str, list[dict[str, Any]]]) -> None:
    directory["Plombier"] = [_person("Plombier Dupont", _LANDLINE)]
    assert await resolve_mobile_line(_OWNER, "Plombier") == MobileLines(
        "no_mobile", name="Plombier Dupont"
    )


async def test_several_mobiles_ask_whoever_carries_them(
    directory: dict[str, list[dict[str, Any]]],
) -> None:
    directory["Martin"] = [
        _person("Alice Martin", _MOBILE),
        _person("Paul Martin", _OTHER_MOBILE),
    ]
    directory["Léa"] = [_person("Léa", _MOBILE, _OTHER_MOBILE)]
    assert await resolve_mobile_line(_OWNER, "Martin") == MobileLines(
        "ambiguous",
        candidates=(("Alice Martin", "+33612345678"), ("Paul Martin", "+33798765432")),
    )
    assert await resolve_mobile_line(_OWNER, "Léa") == MobileLines(
        "ambiguous", candidates=(("Léa", "+33612345678"), ("Léa", "+33798765432"))
    )


async def test_one_line_spelt_twice_is_one_candidate(
    directory: dict[str, list[dict[str, Any]]],
) -> None:
    directory["Alice"] = [_person("Alice", _MOBILE, "06.12.34.56.78")]
    assert await resolve_mobile_line(_OWNER, "Alice") == MobileLines(
        "resolved", name="Alice", line="+33612345678"
    )


async def test_an_annotated_name_is_searched_again_without_its_annotation(
    directory: dict[str, list[dict[str, Any]]],
) -> None:
    directory["Léa Lemoine"] = [_person("Léa Lemoine", _MOBILE)]
    assert await resolve_mobile_line(_OWNER, "Léa Lemoine (ma sœur)") == MobileLines(
        "resolved", name="Léa Lemoine", line="+33612345678"
    )


async def test_nobody_by_that_name_is_said(directory: dict[str, Any]) -> None:
    assert await resolve_mobile_line(_OWNER, "Personne") == MobileLines("not_found")
