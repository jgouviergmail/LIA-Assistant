"""Which voice domains an instance SERVES — what the person's settings may offer.

The allowlist says what the voice MAY read; a deployment that mounts no tool of a
domain serves nothing of it. The settings listed the whole allowlist: with the Media
and News domains, whose flags are off by default, an instance without them would
have shown four switches that control nothing.
"""

from __future__ import annotations

import pytest

from src.domains.shared import phone_domains
from src.domains.shared.phone_domains import (
    PHONE_DOMAINS,
    publish_served_phone_domains,
    served_phone_domains,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _unpublished(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts as a process whose boot has not derived the lookups."""
    monkeypatch.setattr(phone_domains, "_served", None)


def test_the_served_domains_are_the_published_ones_in_the_allowlist_s_order() -> None:
    publish_served_phone_domains(["weather", "email", "event"])
    assert served_phone_domains() == ("email", "event", "weather")


def test_a_domain_the_voice_may_not_read_is_never_served() -> None:
    """The boot publishes what the lookups read; the allowlist still decides."""
    publish_served_phone_domains(["email", "setting", "not_a_domain"])
    assert served_phone_domains() == ("email",)


def test_before_the_boot_derived_the_lookups_nothing_is_claimed_missing() -> None:
    """A script or a narrow test has no catalogue: the allowlist stands, as it always did."""
    assert served_phone_domains() == PHONE_DOMAINS
