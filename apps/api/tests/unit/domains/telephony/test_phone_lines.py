"""What a phone LINE is: the number decides, never a contact's label (spec 2026-11-18, § 5.6).

The table is the measurement of 2026-11-18 on libphonenumber's lite edition: every spelling
a person types for one French mobile reads as that mobile, every other kind of line is named
for what it is, and a number the plan does not know is invalid. ``mobile_line`` decides what
LIA offers and accepts for a new SMS; ``reply_line`` answers a number that already texted.
"""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.domains.telephony.phone_numbers import (
    LineKind,
    deployment_region,
    mobile_line,
    read_line,
    reply_line,
)

pytestmark = pytest.mark.unit

_MOBILE_FR = "+33612345678"

#: (typed, expected E.164, expected kind) — the deployment region is France.
_SPELLINGS: list[tuple[str, str | None, LineKind]] = [
    ("+33612345678", _MOBILE_FR, "mobile"),
    ("+33 6 12 34 56 78", _MOBILE_FR, "mobile"),
    ("06 12 34 56 78", _MOBILE_FR, "mobile"),
    ("06.12.34.56.78", _MOBILE_FR, "mobile"),
    ("0612345678", _MOBILE_FR, "mobile"),
    ("0033612345678", _MOBILE_FR, "mobile"),
    ("+33 (0)6 12 34 56 78", _MOBILE_FR, "mobile"),
    ("6 12 34 56 78", _MOBILE_FR, "mobile"),
    ("07 81 23 45 67", "+33781234567", "mobile"),
    ("01 42 68 53 00", "+33142685300", "fixed"),
    ("09 70 12 34 56", "+33970123456", "voip"),
    ("08 99 23 45 67", "+33899234567", "premium_rate"),
    ("0800 123 456", "+33800123456", "toll_free"),
    ("36179", None, "invalid"),
    ("112", None, "invalid"),
    ("+33 6 12 34 56", None, "invalid"),
    ("+33 7 00 00 00 00", None, "invalid"),
    ("+44 7700 900123", None, "invalid"),
    ("Alice", None, "invalid"),
    ("", None, "invalid"),
    ("+44 20 7946 0958", "+442079460958", "fixed"),
    ("+1 415 555 0100", "+14155550100", "mobile_or_fixed"),
    ("+49 151 23456789", "+4915123456789", "mobile"),
    ("+32 470 12 34 56", "+32470123456", "mobile"),
    ("+41 79 123 45 67", "+41791234567", "mobile"),
]


@pytest.fixture
def in_france(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "telephony_default_country_code", "+33", raising=False)


@pytest.mark.usefixtures("in_france")
@pytest.mark.parametrize(
    ("typed", "e164", "kind"), _SPELLINGS, ids=[f"{i:02d}" for i in range(len(_SPELLINGS))]
)
def test_read_line_names_each_spelling(typed: str, e164: str | None, kind: LineKind) -> None:
    reading = read_line(typed)
    assert (reading.e164, reading.kind) == (e164, kind)


@pytest.mark.usefixtures("in_france")
@pytest.mark.parametrize(
    ("typed", "e164", "kind"), _SPELLINGS, ids=[f"{i:02d}" for i in range(len(_SPELLINGS))]
)
def test_mobile_line_accepts_only_what_a_mobile_reads_as(
    typed: str, e164: str | None, kind: LineKind
) -> None:
    expected = e164 if kind in ("mobile", "mobile_or_fixed") else None
    assert mobile_line(typed) == expected


@pytest.mark.usefixtures("in_france")
@pytest.mark.parametrize(
    ("typed", "e164", "kind"), _SPELLINGS, ids=[f"{i:02d}" for i in range(len(_SPELLINGS))]
)
def test_reply_line_refuses_only_paying_and_unknown_lines(
    typed: str, e164: str | None, kind: LineKind
) -> None:
    expected = None if kind in ("premium_rate", "shared_cost", "invalid") else e164
    assert reply_line(typed) == expected


def test_without_a_region_only_international_spellings_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "telephony_default_country_code", "", raising=False)
    assert deployment_region() is None
    assert read_line("06 12 34 56 78").kind == "invalid"
    assert mobile_line("+33 6 12 34 56 78") == _MOBILE_FR


@pytest.mark.usefixtures("in_france")
def test_the_region_follows_the_country_calling_code() -> None:
    assert deployment_region() == "FR"
