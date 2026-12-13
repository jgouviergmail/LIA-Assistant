"""Whose records a registry type comes from (ADR-059 amendment (k)).

An address read in the person's own records may carry their authority: the browser then acts
under their account where it leads. Two properties are pinned: every type declares its
reach (a new one would otherwise default silently), and what cannot be read resolves to the
person's — a wrong « personal » costs one question, a wrong « public » lets a link from their
mailbox be acted on without one.

The expectations are written out, not derived from the table they check.
"""

from __future__ import annotations

import pytest

from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.data_registry.record_reach import (
    REACH_BY_REGISTRY_TYPE,
    RecordReach,
    assert_record_reach_completeness,
    is_personal,
)

pytestmark = pytest.mark.unit

#: What anyone could have read. Every other type is the person's own, or may relay it.
EXPECTED_PUBLIC = {
    RegistryItemType.PLACE,
    RegistryItemType.WIKIPEDIA_ARTICLE,
    RegistryItemType.SEARCH_RESULT,
    RegistryItemType.WEB_SEARCH,
    RegistryItemType.WEB_PAGE,
    RegistryItemType.BROWSER_PAGE,
    RegistryItemType.WEATHER,
    RegistryItemType.BROADCAST,
    RegistryItemType.NEWS_ARTICLE,
    RegistryItemType.FILM,
    RegistryItemType.SERIES,
}


def test_every_registry_type_declares_whose_records_it_comes_from() -> None:
    assert_record_reach_completeness()
    assert set(REACH_BY_REGISTRY_TYPE) == set(RegistryItemType)


def test_only_the_public_web_and_public_catalogues_are_public() -> None:
    public = {kind for kind, reach in REACH_BY_REGISTRY_TYPE.items() if reach is RecordReach.PUBLIC}

    assert public == EXPECTED_PUBLIC


@pytest.mark.parametrize("item_type", [RegistryItemType.EMAIL, "EMAIL", "FILE", "MCP_RESULT"])
def test_the_persons_mailbox_files_and_tools_are_personal(item_type: object) -> None:
    assert is_personal(item_type)  # type: ignore[arg-type]


@pytest.mark.parametrize("item_type", [None, "", "NOT_A_TYPE", 42])
def test_what_cannot_be_read_is_taken_for_the_persons(item_type: object) -> None:
    assert is_personal(item_type)  # type: ignore[arg-type]


def test_a_public_page_is_not() -> None:
    assert not is_personal(RegistryItemType.WEB_PAGE)
    assert not is_personal("WEB_SEARCH")


def test_a_type_left_out_refuses_the_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    without_mail = {
        kind: reach
        for kind, reach in REACH_BY_REGISTRY_TYPE.items()
        if kind is not RegistryItemType.EMAIL
    }
    monkeypatch.setattr(
        "src.domains.agents.data_registry.record_reach.REACH_BY_REGISTRY_TYPE", without_mail
    )

    with pytest.raises(AssertionError, match="EMAIL"):
        assert_record_reach_completeness()
