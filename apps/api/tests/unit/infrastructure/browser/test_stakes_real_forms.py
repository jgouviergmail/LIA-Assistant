"""The exact rule played on forms read on real public pages (ADR-059 amendment (k)).

``fixtures/browser_corpus/real_forms.json`` holds forms read on public sites on 2026-12-09,
in nine languages, with the values a typical filling types and the verdict an anonymous
browser context owes each. The rule it replaced held a posted search for a date as a
commitment (production, 2026-12-09) and let an e-mail address typed in a plain text field
leave unseen: the two failures this file keeps from coming back.

The verdicts hold whether or not the account states who the person is: a rule that needed
the name would let a stranger's contact form through.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.infrastructure.browser.stakes import (
    ContextStakes,
    Owner,
    declares_identity,
    is_card_number,
)

pytestmark = pytest.mark.unit

_FIXTURE = Path(__file__).parents[3] / "fixtures" / "browser_corpus" / "real_forms.json"
_CASES: list[dict[str, Any]] = json.loads(_FIXTURE.read_text(encoding="utf-8"))["cases"]

#: An account that states nothing but where its numbers are read, and one that says who.
_OWNERS = {
    "owner-unknown": Owner(regions=("FR",)),
    "owner-known": Owner(names=("Ada Lovelace",), regions=("FR",)),
}


def _verdict(case: dict[str, Any], owner: Owner) -> str:
    """What the browser owes a filled form: typing refused, a question, or nothing."""
    if any(is_card_number(field["value"]) for field in case["fields"]):
        return "person"
    stakes = ContextStakes()
    stakes.serve(owner)
    page = f"https://{case['host']}/"
    action = case["action"]
    facts = {
        "method": case["method"],
        "action": f"https://{case['host']}{action}" if action.startswith("/") else page,
        "valid": True,
        "fields": [
            [field["name"], field["value"], field["type"], field["autocomplete"]]
            for field in case["fields"]
        ],
    }
    return "ask" if stakes.of_form(facts, page) else "pass"


@pytest.mark.parametrize("owner", _OWNERS.values(), ids=_OWNERS.keys())
@pytest.mark.parametrize("case", _CASES, ids=[case["id"] for case in _CASES])
def test_a_real_form_gets_the_verdict_its_filling_owes(case: dict[str, Any], owner: Owner) -> None:
    assert _verdict(case, owner) == case["expected"]


def test_the_corpus_still_holds_the_two_failures_it_was_built_from() -> None:
    """A posted consultation that must pass, and a contact typed in an undeclared field."""
    posted_consultations = [
        case
        for case in _CASES
        if case["method"] == "post" and case["purpose"] == "consult" and case["expected"] == "pass"
    ]
    undeclared_contacts = [
        case
        for case in _CASES
        if case["expected"] == "ask"
        and not any(
            declares_identity(field["type"], field["autocomplete"]) for field in case["fields"]
        )
    ]

    assert len(posted_consultations) >= 15
    assert len(undeclared_contacts) >= 10
