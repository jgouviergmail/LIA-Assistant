"""The SMS recipient field's suggestions (spec 2026-11-18, § 5.6).

Mobile lines only, from the same book and the same match as « Send by e-mail »; a typed number
is read as what it is, so the chip shows it before anything is sent; the person's own hand files
no consultation (owner decision 2026-10-30).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from src.core.config import get_settings
from src.domains.email_share.recipient_match import project_mobile_lines
from src.domains.sms import recipients
from src.infrastructure.observability.metrics_sms_sending import (
    sms_recipient_directory_reads_total,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def in_france(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "telephony_default_country_code", "+33", raising=False)


def _book(monkeypatch: pytest.MonkeyPatch, persons: list[dict[str, Any]] | None) -> list[Any]:
    """The person's book as the shared reading would project it, and what it was asked."""
    asked: list[Any] = []

    async def projected(user_id: object, memo: object, project: Any, **kwargs: Any) -> Any:
        asked.append((memo, project, kwargs))
        return None if persons is None else (project(persons), False)

    monkeypatch.setattr(recipients, "projected_directory", projected)
    return asked


def _person(name: str, *numbers: str) -> dict[str, Any]:
    return {
        "names": [{"displayName": name}],
        "phoneNumbers": [{"value": number} for number in numbers],
    }


async def test_a_name_finds_the_mobile_lines_and_files_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _book(monkeypatch, [_person("Alice", "06 12 34 56 78", "01 42 68 53 00")])

    found = await recipients.suggest_lines(uuid4(), "ali")

    assert [(item.name, item.line) for item in found.suggestions] == [("Alice", "+33612345678")]
    assert found.typed is None
    [(memo, project, kwargs)] = asked
    assert memo is recipients._LINES and project is project_mobile_lines
    assert kwargs == {"reads": sms_recipient_directory_reads_total, "recorded": False}


@pytest.mark.parametrize(
    ("typed", "line", "kind"),
    [
        ("06 12 34 56 78", "+33612345678", "mobile"),
        ("+33 6 12 34 56 78", "+33612345678", "mobile"),
        ("01 42 68 53 00", None, "fixed"),
        ("08 99 23 45 67", None, "premium_rate"),
    ],
    ids=["national-mobile", "international-mobile", "landline", "premium"],
)
async def test_a_typed_number_is_read_as_what_it_is(
    monkeypatch: pytest.MonkeyPatch, typed: str, line: str | None, kind: str
) -> None:
    _book(monkeypatch, None)

    found = await recipients.suggest_lines(uuid4(), typed)

    assert found.typed is not None
    assert (found.typed.line, found.typed.kind, found.typed.region) == (line, kind, "FR")
    assert found.suggestions == []


async def test_a_query_too_short_reads_no_book(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _book(monkeypatch, [])

    found = await recipients.suggest_lines(uuid4(), "a")

    assert found.suggestions == [] and asked == []
