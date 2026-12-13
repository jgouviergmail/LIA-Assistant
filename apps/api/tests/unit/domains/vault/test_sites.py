"""The site a vault login belongs to: an https host, its « www. » twin the same (ADR-419)."""

from __future__ import annotations

import pytest

from src.domains.vault.sites import normalize_site

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("typed", "site"),
    [
        ("linkedin.com", "linkedin.com"),
        ("www.linkedin.com", "linkedin.com"),
        ("https://www.LinkedIn.com/login?next=/feed", "linkedin.com"),
        ("  https://example.org./  ", "example.org"),
        ("https://intranet.example.org:8443/", "intranet.example.org:8443"),
        ("https://example.org:443/", "example.org"),
        ("sign-in.example.co.uk", "sign-in.example.co.uk"),
        ("münchen.example", "xn--mnchen-3ya.example"),
        ("https://www.example.org:8443/", "example.org:8443"),
        # « www. » is taken off only when what is left is still a host: never a bare TLD.
        ("www.com", "www.com"),
    ],
)
def test_a_typed_address_names_its_site(typed: str, site: str) -> None:
    assert normalize_site(typed) == site


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "   ",
        "http://example.org",
        "ftp://example.org",
        "intranet",
        "localhost",
        "exa mple.org",
        "exa!mple.org",
        "-example.org",
        "a..example.org",
        "192.168.1.10",
        "https://[::1]/",
        "https://",
        "https://[::1",
        "https://example.org:99999",
        f"{'a' * 64}.example.org",
        ".".join(["a" * 63] * 4) + ".com",
        "example.org/a b",
    ],
)
def test_what_names_no_https_site_is_refused(typed: str) -> None:
    assert normalize_site(typed) is None


def test_two_words_are_never_joined_into_one_site() -> None:
    """The address parser drops a line break or a tab inside an address (WHATWG): taken
    as typed, « linked⏎in.com » would become linkedin.com — a guess, refused."""
    assert normalize_site("linked\nin.com") is None
    assert normalize_site("linked\tin.com") is None
