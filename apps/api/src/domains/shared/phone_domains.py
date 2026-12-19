"""The domains the voice may READ for the person (lot 8, ADR-290).

During a call with the account holder — and in a direct live session, the phone's own
line in the browser — the voice agent may look things up in LIA through its lookup
tools. Which tools? Every read-only tool of the catalogue whose domain is offered HERE —
the rule is derived in ``domains/agents/telephony/live_tools.py`` — and the person may
switch any of these domains off for their own voice (``users.phone_disabled_domains``).

Which domains are offered is no list of this module's: it is the ``voice`` column of
``domain_surfaces.DOMAIN_SURFACES``, where every registered domain is offered or
withheld with its reason, and where a domain created without a decision refuses the
boot. A domain the registry does not hold (``skill``, ``python_sandbox``) is offered
nowhere.

This module lives in ``shared`` because two halves read the same vocabulary and neither
may import the other: the identity service (``telephony``) validates the person's
switches against it, the live-tools rule (``agents``) derives the tool set from it.

What the voice MAY read is not what an instance SERVES: a family the deployment does not
mount (a feature flag) registers no tool, and its domain reads nothing here. The rule's
half publishes the domains its lookups read once the boot has derived them
(:func:`publish_served_phone_domains`), and the settings offer the person a switch for
those alone (:func:`served_phone_domains`) — a switch that controls nothing is a promise
the instance cannot keep. The boot test with every family mounted checks that each domain
offered here is served by at least one lookup.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from src.domains.shared.domain_surfaces import voice_domains

#: The domains the voice may read, in the register's own vocabulary
#: (``DOMAIN_REGISTRY`` / ``TREATMENT_DOMAIN_LABELS`` keys).
PHONE_DOMAINS: Final[tuple[str, ...]] = voice_domains()

_PHONE_DOMAIN_SET: Final = frozenset(PHONE_DOMAINS)

#: The domains this instance's lookups read, published by the boot; None before it.
_served: frozenset[str] | None = None


def publish_served_phone_domains(domains: Iterable[str]) -> None:
    """Record which domains this instance's voice lookups read.

    Called by the half that derives the lookups, once per boot.

    Args:
        domains: The domain of each derived lookup.
    """
    global _served  # noqa: PLW0603 — one fact, published once, by its owner
    _served = frozenset(domains)


def served_phone_domains() -> tuple[str, ...]:
    """The voice domains this instance serves with at least one lookup.

    Returns:
        The served domains, in the allowlist's order. Before the boot has derived the
        lookups (a script, a narrow test) nothing is claimed missing: the allowlist.
    """
    if _served is None:
        return PHONE_DOMAINS
    return tuple(domain for domain in PHONE_DOMAINS if domain in _served)


def is_phone_domain(domain: str) -> bool:
    """Whether a domain key is one the voice offers.

    Args:
        domain: A domain key.

    Returns:
        True when the voice may read it.
    """
    return domain in _PHONE_DOMAIN_SET


def unknown_phone_domains(domains: object) -> list[str]:
    """The entries of a switch list that name no phone domain.

    Args:
        domains: What a client sent — anything; only a list of strings passes.

    Returns:
        The offending entries (every entry when the shape is wrong).
    """
    if not isinstance(domains, list | tuple):
        return [str(domains)]
    return [str(d) for d in domains if not isinstance(d, str) or not is_phone_domain(d)]


__all__ = [
    "PHONE_DOMAINS",
    "is_phone_domain",
    "publish_served_phone_domains",
    "served_phone_domains",
    "unknown_phone_domains",
]
