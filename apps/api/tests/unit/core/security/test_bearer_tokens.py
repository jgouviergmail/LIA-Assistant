"""The bearer primitives every door reads: one extraction, one digest."""

import pytest

from src.core.security.bearer_tokens import extract_token, hash_token

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("Basic lak_abc", None),
        ("Bearer lak_abc", "lak_abc"),
        ("bearer   lak_abc  ", "lak_abc"),
        ("BEARER lak_abc", "lak_abc"),
        ("lak_abc", "lak_abc"),
        ("Bearer hm_abc", None),
        ("Bearer", None),
    ],
)
def test_extract_reads_only_this_doors_credential(header: str | None, expected: str | None) -> None:
    assert extract_token(header, prefix="lak_") == expected


def test_ingestion_reexports_one_implementation() -> None:
    from src.domains.ingestion import token_auth

    assert token_auth.extract_token is extract_token
    assert token_auth.hash_token is hash_token


def test_digest_is_sha256_hex() -> None:
    digest = hash_token("lak_example")
    assert len(digest) == 64 and digest == hash_token("lak_example") != hash_token("lak_other")
