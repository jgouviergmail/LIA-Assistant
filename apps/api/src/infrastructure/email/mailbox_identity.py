"""Whether two addresses name ONE mailbox.

An address is compared as the mailbox it reaches, never as its spelling: the domain has
no case, and the local part is compared without the case of its ASCII letters — no
provider LIA meets tells two mailboxes apart by that alone. Gmail goes further, on its
two domains only: it ignores the dots of a local part and everything after a ``+``, and
``googlemail.com`` is ``gmail.com``. Elsewhere a dot or a suffix names another mailbox,
so nothing else is folded.

Beyond ASCII, one rule: **two spellings are one only when no reading could tell them
apart, and two letters are never read as one.**

- What Unicode itself declares one text is one (NFC): a letter written composed or as a
  letter then its accent, the Kelvin sign and « K ».
- Case is folded on ASCII letters ONLY. A wide case folding reads « ß » as « ss », a
  ligature as its letters, a long « s » as « s »: the mailbox next door, or another
  registrable domain, would pass for this one.
- A domain is compared in its ASCII form, the one mail headers carry (« bücher » and
  ``xn--bcher-kva``). A Unicode spelling that form does NOT read back as — « ß »,
  full-width letters, an invisible character — names no domain here.

What names no mailbox (empty, no ``@``, two of them, a part missing) is the same as
nothing, itself included: an unreadable address must never pass for the person's.
"""

from __future__ import annotations

import re
import string
import unicodedata
from typing import Final

__all__ = [
    "PLAIN_ADDRESS",
    "canonical_domain",
    "canonical_mailbox",
    "fold_ascii_case",
    "is_plain_address",
    "same_mailbox",
]

#: An address with nothing to interpret, as a pattern: no blank, no quote, no comment, no
#: route, one « @ ». Its domain is letters, digits, dots and hyphens, or the characters of
#: a Unicode spelling — which :func:`canonical_domain` then reads, or refuses.
PLAIN_ADDRESS: Final = r"[^\s<>()\[\]\\,;:\"@]+@(?:[A-Za-z0-9.-]|[^\x00-\x7f])+"
_PLAIN_ADDRESS: Final = re.compile(PLAIN_ADDRESS)

#: Gmail's own domains, where dots and a ``+suffix`` do not change the mailbox.
_GMAIL_DOMAINS: Final = frozenset({"gmail.com", "googlemail.com"})
_GMAIL: Final = "gmail.com"
_ASCII_LOWER: Final = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
#: The standard library's domain encoding (it also MAPS some letters: see the round trip).
_IDNA: Final = "idna"


def fold_ascii_case(text: str) -> str:
    """``text`` with its ASCII letters in lower case, and nothing else touched.

    What a mail header's name, a verdict's token or an address is compared in: a
    look-alike letter is never read as the letter it resembles.

    Args:
        text: Any text.

    Returns:
        The same text, « A » to « Z » lowered.
    """
    return text.translate(_ASCII_LOWER)


def canonical_domain(domain: str | None) -> str | None:
    """A mail domain in the one form its spellings share: ASCII, lower case.

    Args:
        domain: A domain, in its Unicode spelling or its ASCII (``xn--``) form.

    Returns:
        The ASCII form; None for no domain, and for a Unicode spelling its encoding
        would rewrite — one that does not read back as itself is another domain's, or
        nobody's.
    """
    if not domain:
        return None
    # A domain has no case at all: its letters are lowered whatever their script.
    spelled = unicodedata.normalize("NFC", domain).lower()
    if spelled.isascii():
        return spelled
    try:
        encoded = spelled.encode(_IDNA).decode("ascii")
        if encoded.encode("ascii").decode(_IDNA) != spelled:
            return None
    except UnicodeError:
        return None
    return encoded


def canonical_mailbox(address: str | None) -> str | None:
    """The mailbox an address reaches, in one spelling.

    Args:
        address: A bare address (no display name), in any case.

    Returns:
        ``local@domain`` folded as its provider reads it, or None when the text names
        no mailbox.
    """
    if address is None:
        return None
    spelled = fold_ascii_case(unicodedata.normalize("NFC", address.strip()))
    local, separator, named_domain = spelled.partition("@")
    if not separator or not local or "@" in named_domain:
        return None
    domain = canonical_domain(named_domain)
    if domain is None:
        return None
    if domain in _GMAIL_DOMAINS:
        local = local.partition("+")[0].replace(".", "")
        if not local:
            return None
        domain = _GMAIL
    return f"{local}@{domain}"


def is_plain_address(text: str) -> bool:
    """Whether a text is ONE bare address a message can be written to.

    Args:
        text: What should be an address.

    Returns:
        True for an address with nothing to interpret — no name, no list, no blank, no
        character a header could not carry — that names a mailbox.
    """
    return (
        _PLAIN_ADDRESS.fullmatch(text) is not None
        and text.isprintable()
        and canonical_mailbox(text) is not None
    )


def same_mailbox(left: str | None, right: str | None) -> bool:
    """Whether two addresses reach the same mailbox.

    Args:
        left: A bare address, or None.
        right: Another one, or None.

    Returns:
        True when both name a mailbox and it is the same one.
    """
    canonical = canonical_mailbox(left)
    return canonical is not None and canonical == canonical_mailbox(right)
