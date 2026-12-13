"""An authenticator key read as a site shows it, and its codes (ADR-419, A3)."""

from __future__ import annotations

import pytest

from src.core.constants import (
    VAULT_AUTHENTICATOR_FRESH_SECONDS,
    VAULT_AUTHENTICATOR_INTERVAL_SECONDS,
    VAULT_AUTHENTICATOR_KEY_MAX_LENGTH,
)
from src.domains.vault.authenticator import code_at, fresh_code, normalize_authenticator_key

pytestmark = pytest.mark.unit

#: RFC 6238's test key (ASCII « 12345678901234567890 »), as base32.
RFC_KEY = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # gitleaks:allow — the RFC 6238 test seed


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("JBSWY3DPEHPK3PXP", "JBSWY3DPEHPK3PXP"),
        ("jbsw y3dp ehpk 3pxp", "JBSWY3DPEHPK3PXP"),  # grouped and lower-case, as shown
        ("JBSW-Y3DP-EHPK-3PXP", "JBSWY3DPEHPK3PXP"),
        (" JBSWY3DPEHPK3PXP\n", "JBSWY3DPEHPK3PXP"),
        ("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", RFC_KEY),
        ("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ====", RFC_KEY),  # padded
    ],
    ids=["plain", "grouped-lower", "hyphens", "spaces-around", "rfc", "padded"],
)
def test_a_key_as_a_site_shows_it_is_kept_bare(typed: str, kept: str) -> None:
    assert normalize_authenticator_key(typed) == kept


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "   ",
        "JBSWY3DPEHPK3PX1",  # 1 is no base32 letter
        "JBSWY3DP",  # 5 bytes: too short to be a key
        "JBSWY3DPEHPK3PXPA",  # a length base32 cannot end on
        "JBSWY3DP_EHPK3PXP",
        "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP",  # a URI is not the key
        "A" * (VAULT_AUTHENTICATOR_KEY_MAX_LENGTH + 8),
    ],
    ids=["empty", "blank", "digit-one", "too-short", "bad-length", "underscore", "uri", "long"],
)
def test_anything_else_is_no_key(typed: str) -> None:
    assert normalize_authenticator_key(typed) is None


def test_the_code_is_rfc_6238_s() -> None:
    """RFC 6238, appendix B, at T = 59 s: 94287082 on eight digits, its last six here."""
    assert code_at(RFC_KEY, 59) == "287082"
    assert code_at(RFC_KEY, 1111111109) == "081804"


async def test_a_fresh_code_is_typed_with_time_left() -> None:
    step = VAULT_AUTHENTICATOR_INTERVAL_SECONDS
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    early = await fresh_code(RFC_KEY, clock=lambda: 10 * step + 1, sleep=sleep)

    assert early == code_at(RFC_KEY, 10 * step + 1) and slept == []


async def test_a_code_about_to_expire_waits_for_the_next() -> None:
    step = VAULT_AUTHENTICATOR_INTERVAL_SECONDS
    times = iter([11 * step - (VAULT_AUTHENTICATOR_FRESH_SECONDS - 1), 11 * step + 0.5])
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    late = await fresh_code(RFC_KEY, clock=lambda: next(times), sleep=sleep)

    assert slept == [VAULT_AUTHENTICATOR_FRESH_SECONDS - 1]
    assert late == code_at(RFC_KEY, 11 * step + 0.5) != code_at(RFC_KEY, 11 * step - 1)
