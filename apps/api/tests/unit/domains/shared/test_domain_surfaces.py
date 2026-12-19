"""What each surface does with each agent domain is DECIDED, never left to a list nobody revisits.

Measured 2026-12-15: four domains shipped after the voice, the radio, the heartbeat and the
proactive discussions were written (the TV guide, films, series, News) reached none of them —
each of those surfaces kept a hand list of what it reads, and creating a domain asked nobody to
look at them. The table gives every registered domain one row; the boot refuses a domain
without one, and a row naming a key its surface does not hold.
"""

from __future__ import annotations

import pytest

from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.shared.domain_surfaces import (
    DOMAIN_SURFACES,
    OFFERED,
    PREDATES_THE_TABLE,
    TELLING_SURFACES,
    DomainSurfaces,
    Voice,
    assert_domain_surfaces_complete,
    voice_domains,
    withheld,
)
from src.domains.shared.phone_domains import PHONE_DOMAINS, is_phone_domain
from src.infrastructure.startup.domain_surfaces import assert_domain_surfaces, surface_vocabularies

pytestmark = pytest.mark.unit

#: The domains that existed when the table was written and whose telling was never decided as a
#: whole. Frozen HERE: the module's set may lose a name (its row gets written), never gain one.
_BASELINE_AT_CREATION = frozenset(
    {
        "activity",
        "automation",
        "brave",
        "browser",
        "calculation",
        "contact",
        "context",
        "devops",
        "document",
        "document_generation",
        "email",
        "event",
        "file",
        "generated_file",
        "health",
        "hue",
        "image_generation",
        "interactive_page",
        "journal",
        "mcp",
        "memory",
        "peer",
        "perplexity",
        "place",
        "query",
        "reminder",
        "route",
        "setting",
        "sms",
        "sub_agent",
        "task",
        "telephony",
        "ticket",
        "weather",
        "web_fetch",
        "web_search",
        "wikipedia",
    }
)

_VOCABULARIES = {surface: frozenset({"here"}) for surface in TELLING_SURFACES}
_EVERYWHERE = dict.fromkeys(TELLING_SURFACES, ("here",))


def _refused(table: dict[str, DomainSurfaces], *, registered: set[str] | None = None) -> str:
    """What the guard says of a table it refuses."""
    with pytest.raises(AssertionError) as refusal:
        assert_domain_surfaces_complete(
            registered if registered is not None else set(table),
            _VOCABULARIES,
            table=table,
            predates=frozenset(),
        )
    return str(refusal.value)


def test_the_real_registry_is_decided_against_the_real_vocabularies() -> None:
    assert_domain_surfaces()


def test_every_telling_surface_publishes_a_vocabulary() -> None:
    """A surface with no vocabulary would accept any key: the guard would check nothing."""
    vocabularies = surface_vocabularies()
    assert set(vocabularies) == set(TELLING_SURFACES)
    assert all(vocabularies[surface] for surface in TELLING_SURFACES)


def test_a_domain_created_without_a_row_refuses_the_boot() -> None:
    said = _refused({"old": DomainSurfaces(OFFERED, _EVERYWHERE)}, registered={"old", "brand_new"})
    assert "brand_new" in said


def test_a_row_outliving_its_domain_is_refused() -> None:
    table = {
        "kept": DomainSurfaces(OFFERED, _EVERYWHERE),
        "gone": DomainSurfaces(OFFERED, _EVERYWHERE),
    }
    assert "gone" in _refused(table, registered={"kept"})


def test_a_key_its_surface_does_not_hold_is_refused() -> None:
    told = {**_EVERYWHERE, "radio": ("renamed_away",)}
    said = _refused({"film": DomainSurfaces(OFFERED, told)})
    assert "renamed_away" in said and "radio" in said


def test_a_surface_the_table_does_not_know_is_refused() -> None:
    told = {**_EVERYWHERE, "billboard": ("here",)}
    assert "billboard" in _refused({"film": DomainSurfaces(OFFERED, told)})


def test_a_domain_some_surface_does_not_tell_says_why() -> None:
    told = {"radio": ("here",)}
    assert "film" in _refused({"film": DomainSurfaces(OFFERED, told)})
    assert_domain_surfaces_complete(
        {"film"},
        _VOCABULARIES,
        table={"film": DomainSurfaces(OFFERED, told, untold="Nothing to tell unasked.")},
        predates=frozenset(),
    )


def test_a_new_domain_cannot_skip_its_telling() -> None:
    """Only a domain of the frozen baseline may leave its telling undecided."""
    assert "film" in _refused({"film": DomainSurfaces(OFFERED)})


def test_the_baseline_only_shrinks() -> None:
    grown = sorted(PREDATES_THE_TABLE - _BASELINE_AT_CREATION)
    assert not grown, f"domains added to the baseline instead of being decided: {grown}"


def test_a_baseline_name_with_a_written_row_is_stale() -> None:
    table = {"old": DomainSurfaces(OFFERED, _EVERYWHERE)}
    with pytest.raises(AssertionError, match="old"):
        assert_domain_surfaces_complete(
            {"old"}, _VOCABULARIES, table=table, predates=frozenset({"old"})
        )


def test_withholding_a_domain_from_the_voice_takes_a_reason() -> None:
    with pytest.raises(ValueError, match="reason"):
        withheld("  ")
    assert withheld("It acts.").offered is False


def test_a_row_withholding_the_voice_by_hand_meets_the_boot() -> None:
    """``withheld`` refuses a blank reason; a row written ``Voice(offered=False)`` bypasses
    it, and the boot names the domain."""
    said = _refused({"film": DomainSurfaces(Voice(offered=False), _EVERYWHERE)})
    assert "film: withheld from the voice without a reason" in said


def test_a_reason_left_once_every_surface_tells_the_domain_is_refused() -> None:
    """A surface added to ``told`` leaves the old reason explaining nothing: it is stale."""
    row = DomainSurfaces(OFFERED, _EVERYWHERE, untold="The radio does not tell it.")
    said = _refused({"film": row})
    assert "film: a reason is given, and every surface tells it" in said


def test_the_voice_offers_exactly_what_the_table_says() -> None:
    """The phone's and the direct live session's allowlist is read from the table, nowhere else."""
    assert PHONE_DOMAINS == voice_domains()
    assert set(PHONE_DOMAINS) == {
        name for name, row in DOMAIN_SURFACES.items() if row.voice.offered
    }
    assert is_phone_domain("event") and not is_phone_domain("devops")
    assert not is_phone_domain("skill"), "a domain the registry does not hold is offered nowhere"


def test_the_boot_itself_refuses_a_new_domain_left_undecided() -> None:
    """The baseline is NAMED: a row written without its telling is in no list."""
    table = {**DOMAIN_SURFACES, "brand_new": DomainSurfaces(OFFERED)}
    with pytest.raises(AssertionError, match="brand_new: its telling is not decided"):
        assert_domain_surfaces_complete(
            [*DOMAIN_REGISTRY, "brand_new"], surface_vocabularies(), table=table
        )
