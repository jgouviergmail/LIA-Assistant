"""Whether two addresses name ONE mailbox.

Gmail delivers ``a.b+x@googlemail.com`` and ``ab@gmail.com`` to the same person; nobody
else's server makes that promise. An account registered with one spelling must be
recognised when its mail arrives under another, and two different mailboxes must never
be taken for one.
"""

from __future__ import annotations

import pytest

from src.infrastructure.email.mailbox_identity import (
    canonical_domain,
    canonical_mailbox,
    fold_ascii_case,
    same_mailbox,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("ab@gmail.com", "ab@gmail.com"),
        ("AB@Gmail.com", "ab@gmail.com"),
        ("a.b@gmail.com", "ab@gmail.com"),
        ("ab+lia@gmail.com", "ab@gmail.com"),
        ("a.b+lia@googlemail.com", "ab@gmail.com"),
        ("Paul@Example.COM", "paul@example.com"),
        ("  paul@example.com ", "paul@example.com"),
    ],
)
def test_one_mailbox_under_two_spellings(left: str, right: str) -> None:
    assert same_mailbox(left, right)
    assert same_mailbox(right, left)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("ab@gmail.com", "abc@gmail.com"),
        ("ab@gmail.com", "ab@example.com"),
        # Only Gmail ignores dots and suffixes: elsewhere they name another mailbox.
        ("a.b@example.com", "ab@example.com"),
        ("ab+lia@example.com", "ab@example.com"),
        ("paul@example.com", "paul@sub.example.com"),
    ],
)
def test_two_mailboxes_are_never_one(left: str, right: str) -> None:
    assert not same_mailbox(left, right)


@pytest.mark.parametrize("unreadable", ["", "   ", "paul", "@gmail.com", "paul@", "a@b@c", None])
def test_what_names_no_mailbox_is_the_same_as_nothing(unreadable: str | None) -> None:
    assert not same_mailbox(unreadable, "paul@example.com")
    assert not same_mailbox("paul@example.com", unreadable)
    assert not same_mailbox(unreadable, unreadable)


# --- beyond ASCII: one spelling, and never two mailboxes read as one --------------------


@pytest.mark.parametrize(
    ("left", "right"),
    [
        # One accented letter, written as itself or as a letter then its accent.
        ("ren\u00e9@example.com", "rene\u0301@example.com"),
        # The Kelvin sign IS the letter « K »: Unicode declares the two one text.
        ("\u212aarl@example.com", "karl@example.com"),
        ("paul@\u212aiwi.example", "paul@kiwi.example"),
        # A domain as a person types it, and the ASCII form a mail header carries.
        ("paul@b\u00fccher.example", "paul@xn--bcher-kva.example"),
        ("Paul@B\u00dcCHER.Example", "paul@xn--bcher-kva.example"),
    ],
)
def test_one_mailbox_under_two_unicode_spellings(left: str, right: str) -> None:
    assert same_mailbox(left, right)
    assert same_mailbox(right, left)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        # Letters a wide case folding would merge name two mailboxes at one provider.
        ("ma\u00dfe@example.com", "masse@example.com"),
        ("\ufb01ona@example.com", "fiona@example.com"),
        ("pa\u017fcal@example.com", "pascal@example.com"),
        # Case is folded on ASCII letters only: beyond them a provider's rule is unknown.
        ("\u00c9lodie@example.com", "\u00e9lodie@example.com"),
    ],
)
def test_letters_a_wide_folding_would_merge_are_two_mailboxes(left: str, right: str) -> None:
    assert not same_mailbox(left, right)
    assert not same_mailbox(right, left)


@pytest.mark.parametrize(
    "address",
    [
        # Its ASCII form reads back as « strasse »: another domain, never this one.
        "paul@stra\u00dfe.example",
        # Full-width letters that an encoding would turn into « gmail.com ».
        "paul@\uff47\uff4d\uff41\uff49\uff4c.com",
        # A zero-width joiner the encoding drops.
        "paul@exa\u200dmple.com",
        # A label the encoding refuses.
        "paul@b\u00fccher..example",
    ],
)
def test_a_domain_its_encoding_would_rewrite_names_no_mailbox(address: str) -> None:
    assert canonical_mailbox(address) is None
    assert not same_mailbox(address, address)
    assert not same_mailbox(address, "paul@gmail.com")
    assert not same_mailbox(address, "paul@strasse.example")
    assert not same_mailbox(address, "paul@example.com")


def test_a_domain_has_one_ascii_form() -> None:
    assert canonical_domain("Example.COM") == "example.com"
    assert canonical_domain("b\u00fccher.example") == "xn--bcher-kva.example"
    assert canonical_domain("xn--bcher-kva.example") == "xn--bcher-kva.example"
    assert canonical_domain("XN--BCHER-KVA.example") == "xn--bcher-kva.example"
    # The same letter as a letter then its accent, in either case.
    assert canonical_domain("bu\u0308cher.example") == "xn--bcher-kva.example"
    assert canonical_domain("BU\u0308CHER.example") == "xn--bcher-kva.example"
    assert canonical_domain("") is None
    assert canonical_domain(None) is None


def test_only_ascii_letters_lose_their_case() -> None:
    assert fold_ascii_case("DKIM=Pass") == "dkim=pass"
    # A look-alike is never read as the letter it resembles.
    assert fold_ascii_case("d\u212aim=pa\u017fs") == "d\u212aim=pa\u017fs"
    assert fold_ascii_case("\u00c9") == "\u00c9"
