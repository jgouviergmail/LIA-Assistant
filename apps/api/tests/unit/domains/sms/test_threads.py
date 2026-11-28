"""A thread is a person: the rule that puts a person's spellings and sent SMS together.

The key is decided at read time from the identity the archive already resolves: the person a
sender resolves to; else the line a number reads as, whatever its spelling; else the spelling
itself (spec 2026-11-18, § 5.3).
"""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.domains.sms.identity import SenderIdentity
from src.domains.sms.threads import ThreadMap, group_key

pytestmark = pytest.mark.unit

_ALICE = SenderIdentity("Alice", "contact", "resolved", "alice")
_RAW = SenderIdentity("raw", "raw", "unresolved")


@pytest.fixture(autouse=True)
def in_france(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "telephony_default_country_code", "+33", raising=False)


def test_a_resolved_sender_is_its_person() -> None:
    assert group_key("Alice", "d1", _ALICE) == "person:alice"
    assert group_key("+33 6 12 34 56 78", "d2", _ALICE) == "person:alice"


def test_an_unresolved_number_is_its_line_whatever_its_spelling() -> None:
    national = group_key("06 12 34 56 78", "d1", _RAW)
    international = group_key("+33 6 12 34 56 78", "d2", _RAW)
    assert national == international == "line:+33612345678"


def test_a_name_nobody_resolved_and_a_short_code_stay_their_spelling() -> None:
    assert group_key("AMAZON", "d1", _RAW) == "raw:d1"
    assert group_key("36179", "d2", _RAW) == "raw:d2"


def test_a_resolution_that_is_not_certain_never_merges() -> None:
    ambiguous = SenderIdentity("Marie", "raw", "ambiguous")
    assert group_key("Marie", "d1", ambiguous) == "raw:d1"


def test_members_are_every_digest_of_the_same_person() -> None:
    threads = ThreadMap(
        fingerprint="f",
        keys={"d1": "person:alice", "d2": "person:alice", "d3": "raw:d3"},
    )
    assert threads.members("d1") == ("d1", "d2")
    assert threads.members("d3") == ("d3",)
    assert threads.members("unknown") == ("unknown",)


def test_each_group_has_one_ordinal_for_sql() -> None:
    threads = ThreadMap(
        fingerprint="f",
        keys={"d1": "person:alice", "d2": "person:alice", "d3": "raw:d3"},
    )
    ordinals = threads.ordinal_by_digest()
    assert ordinals["d1"] == ordinals["d2"] != ordinals["d3"]
