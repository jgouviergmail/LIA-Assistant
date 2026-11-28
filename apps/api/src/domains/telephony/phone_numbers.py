"""What a phone number is, decided once for the whole telephony domain.

Two readers need the same rules: the third-party call tool (is this callee a
number or a name? does the address book carry this line?) and the identity
service (is the number the person declared a dialable E.164 line?). They used
to be private helpers of the tool; a second copy in the identity service would
have let a national number be accepted by one and refused by the other.

A third reader outside telephony uses the same rules rather than a copy: the
recipient suggestions of « Send by e-mail » (``email_share/recipient_match``)
find a contact by a number typed however it is spaced.

What a LINE is — a mobile, a landline, a premium-rate number — is decided by the number
itself, through libphonenumber (``read_line``), never by the label a contact carries: a
label is typed by hand and often wrong (SMS sending, 2026-11-18). ``mobile_line`` says which
number a new SMS may go to, ``reply_line`` which number that texted may be answered.

No domain import: the only dependency is the deployment's country code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache, lru_cache
from typing import Final, Literal

from src.core.config import get_settings

#: A callee looks like a phone number when it is a '+'-prefixed / digit run with
#: only phone punctuation — a contact name never matches this.
_PHONE_RE = re.compile(r"^\+?\d[\d\s().\-]{6,}$")

#: E.164: a '+', a non-zero first digit, 7 to 15 digits in total.
_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")

#: A national number keeps enough digits to identify a line on its own; below
#: that, a suffix match would be a coincidence.
_MIN_SIGNIFICANT_DIGITS = 8

#: Longest country calling code (3 digits) plus the leading '+'.
_MAX_COUNTRY_PREFIX = 4


def looks_like_phone(value: str) -> bool:
    """Whether a raw callee is already a dialable number (skip name resolution).

    Args:
        value: What the planner passed as the callee.

    Returns:
        True for a digit run with phone punctuation only.
    """
    return bool(_PHONE_RE.match(value.strip()))


def normalize_phone(value: str, *, infer_country: bool = True) -> str:
    """Collapse a raw number to a compact E.164-ish form (keep a leading '+').

    When ``TELEPHONY_DEFAULT_COUNTRY_CODE`` is configured, a national number
    (single leading 0, e.g. ``0682511639``) is converted to E.164 by replacing
    the trunk 0 (``+33682511639``). ``00``-prefixed international numbers and
    numbers already carrying ``+`` are left untouched. SMS archive equality
    explicitly sets ``infer_country=False``: received identifiers never adopt
    the deployment's default country.

    Args:
        value: The raw number, with any display punctuation.

    Returns:
        Digits only, with the leading '+' when there was one or one was added.
    """
    stripped = value.strip()
    if stripped.startswith("+"):
        return f"+{re.sub(r'[^0-9]', '', stripped)}"
    digits = re.sub(r"[^0-9]", "", stripped)
    country_code = get_settings().telephony_default_country_code if infer_country else None
    if country_code and len(digits) >= 6 and digits.startswith("0") and not digits.startswith("00"):
        return f"{country_code}{digits[1:]}"
    return digits


def to_e164(value: str) -> str | None:
    """The E.164 form of a number the person typed, or None when it has none.

    The identity service stores this or nothing: a number that cannot be
    dialled as typed is not an identity, and a national number under no
    configured country code cannot be promoted without guessing a country.

    Args:
        value: The raw number, with any display punctuation.

    Returns:
        ``+<digits>`` when the normalised number is E.164, else None.
    """
    normalized = normalize_phone(value)
    return normalized if _E164_RE.match(normalized) else None


def same_line(a: str, b: str, *, infer_country: bool = True) -> bool:
    """Whether two raw numbers designate the same line.

    Equality after normalization is the nominal case. The national/E.164 pair
    is handled ONLY when one side could not be promoted — i.e. when no
    ``TELEPHONY_DEFAULT_COUNTRY_CODE`` is configured: the international form
    must then END with the whole national number minus its trunk zero, and
    differ by a country prefix at most. A loose suffix comparison would merge
    two lines in different countries.

    Args:
        a: One raw number.
        b: The other raw number.

    Returns:
        True when both name one line.
    """
    na, nb = (
        normalize_phone(a, infer_country=infer_country),
        normalize_phone(b, infer_country=infer_country),
    )
    if not na or not nb:
        return False
    if na == nb:
        return True
    if na.startswith("+") == nb.startswith("+"):
        return False
    intl, local = (na, nb) if na.startswith("+") else (nb, na)
    significant = local.lstrip("0")
    if len(significant) < _MIN_SIGNIFICANT_DIGITS or not intl.endswith(significant):
        return False
    return len(intl) - len(significant) <= _MAX_COUNTRY_PREFIX


def number_search_variants(number: str) -> list[str]:
    """The spellings to search a number under, most canonical first.

    Providers index the string AS STORED: a contact saved ``06 12 34 56 78`` is
    invisible to a ``+33612345678`` search. Without the national variant the
    reverse lookup would miss the most common case and fail silently.

    Args:
        number: The raw number.

    Returns:
        Deduplicated spellings, the normalised form first.
    """
    normalized = normalize_phone(number)
    variants = [normalized]
    country_code = get_settings().telephony_default_country_code
    if normalized.startswith("+") and country_code and normalized.startswith(country_code):
        variants.append("0" + normalized[len(country_code) :])
    if not normalized.startswith("+") and normalized.startswith("0"):
        variants.append(normalized.lstrip("0"))
    return list(dict.fromkeys(variant for variant in variants if variant))


#: What a number reads as, in the words the SMS rules speak.
LineKind = Literal[
    "mobile",
    "mobile_or_fixed",
    "fixed",
    "voip",
    "premium_rate",
    "shared_cost",
    "toll_free",
    "other",
    "invalid",
]

#: Lines a new SMS may go to: a mobile, or a line the numbering plan cannot tell from one
#: (North America).
_MOBILE_KINDS: Final[frozenset[LineKind]] = frozenset({"mobile", "mobile_or_fixed"})
#: Lines an answer never goes to: a number that charges whoever writes to it.
_PAYING_KINDS: Final[frozenset[LineKind]] = frozenset({"premium_rate", "shared_cost"})


@dataclass(frozen=True, slots=True)
class LineReading:
    """What a typed number is.

    Attributes:
        e164: The line in E.164, or None when the number is not a valid one.
        kind: What the line is; ``invalid`` when it is no number the plan knows.
    """

    e164: str | None
    kind: LineKind


@cache
def _kinds() -> dict[int, LineKind]:
    """libphonenumber's types in the SMS rules' words (built once, at first use)."""
    from phonenumbers import PhoneNumberType  # LAZY_ONLY: measured in its guard

    return {
        PhoneNumberType.MOBILE: "mobile",
        PhoneNumberType.FIXED_LINE_OR_MOBILE: "mobile_or_fixed",
        PhoneNumberType.FIXED_LINE: "fixed",
        PhoneNumberType.VOIP: "voip",
        PhoneNumberType.PREMIUM_RATE: "premium_rate",
        PhoneNumberType.SHARED_COST: "shared_cost",
        PhoneNumberType.TOLL_FREE: "toll_free",
    }


@lru_cache(maxsize=8)
def _region_of(country_code: str) -> str | None:
    """The region a country calling code (``+33``) names, or None for an unknown one."""
    import phonenumbers  # LAZY_ONLY: measured in its guard

    region = phonenumbers.region_code_for_country_code(int(country_code[1:]))
    return None if region == phonenumbers.UNKNOWN_REGION else region


def deployment_region() -> str | None:
    """The region national spellings are read in, from ``TELEPHONY_DEFAULT_COUNTRY_CODE``.

    Returns:
        A region code (``FR``), or None when no country calling code is configured: only
        international spellings can then be read.
    """
    country_code = get_settings().telephony_default_country_code
    return _region_of(country_code) if country_code else None


def read_line(raw: str) -> LineReading:
    """Read what a typed number is, whatever its spelling.

    Args:
        raw: The number as typed or received (``06 12…``, ``+33 (0)6…``, ``0033…``).

    Returns:
        The line in E.164 and its kind; ``invalid`` (no E.164) for anything the numbering
        plan does not know — a name, a short code, an emergency or truncated number.
    """
    import phonenumbers  # LAZY_ONLY: measured in its guard

    text = raw.strip()
    if not text:
        return LineReading(None, "invalid")
    try:
        number = phonenumbers.parse(text, deployment_region())
    except phonenumbers.NumberParseException:
        return LineReading(None, "invalid")
    if not phonenumbers.is_valid_number(number):
        return LineReading(None, "invalid")
    e164 = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
    return LineReading(e164, _kinds().get(phonenumbers.number_type(number), "other"))


def mobile_line(raw: str) -> str | None:
    """The E.164 line a NEW SMS may go to: a mobile, never a guess from a contact's label.

    Args:
        raw: The number as typed.

    Returns:
        The E.164 line, or None for a landline, a paying, toll-free or VoIP number, or an
        invalid one.
    """
    reading = read_line(raw)
    return reading.e164 if reading.kind in _MOBILE_KINDS else None


def reply_line(raw: str) -> str | None:
    """The E.164 line an ANSWER may go to: the number texted, so it can be texted back.

    Args:
        raw: The sender as received.

    Returns:
        The E.164 line, or None for an invalid number or one that charges its writer.
    """
    reading = read_line(raw)
    return reading.e164 if reading.kind not in _PAYING_KINDS else None


__all__ = [
    "LineKind",
    "LineReading",
    "deployment_region",
    "looks_like_phone",
    "mobile_line",
    "normalize_phone",
    "number_search_variants",
    "read_line",
    "reply_line",
    "same_line",
    "to_e164",
]
