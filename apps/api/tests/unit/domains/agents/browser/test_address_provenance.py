"""Which of a browser task's addresses came from the person's own records (ADR-059 (k)).

A link read in their mail may carry their authority: the browser acts under their account
where it leads. An address they wrote themselves, one the public web showed, one the model
composed: none of those is a key.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.domains.agents.browser.address_provenance import private_addresses, records_in_reach
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.infrastructure.browser.stakes import address_key

pytestmark = pytest.mark.unit

_CONFIRM = "https://lists.example.org/confirm?token=9f2c"
_SHOP = "https://shop.example.com/promo"


def _item(kind: RegistryItemType, payload: dict[str, object]) -> RegistryItem:
    meta = RegistryItemMeta(source="test", domain="test", timestamp=datetime.now(UTC))
    return RegistryItem(id=f"{kind.value}_1", type=kind, payload=payload, meta=meta)


_MAIL = _item(
    RegistryItemType.EMAIL,
    {"subject": "Confirm", "body": f"Click here: <{_CONFIRM}>. Or visit {_SHOP}."},
)
_SEARCH = _item(
    RegistryItemType.WEB_SEARCH, {"results": [{"url": "https://club.example.net/slots"}]}
)


def test_a_link_from_the_persons_mail_is_a_private_address_whatever_its_query() -> None:
    task = f"Open {_CONFIRM}&utm_source=mail and confirm the subscription."

    with records_in_reach({"mail": _MAIL}):
        found = private_addresses(task, "Confirm my subscription to the list.")

    assert found == {address_key(_CONFIRM)}


def test_an_address_the_person_wrote_themselves_is_theirs_to_open() -> None:
    with records_in_reach({"mail": _MAIL}):
        found = private_addresses(f"Open {_CONFIRM}.", f"Open {_CONFIRM} for me")

    assert found == frozenset()


def test_an_address_the_public_web_showed_or_the_model_composed_is_no_key() -> None:
    task = "Go to https://club.example.net/slots then https://www.example.org/about."

    with records_in_reach({"search": _SEARCH, "mail": _MAIL}):
        found = private_addresses(task, "Find a free court on Sunday.")

    assert found == frozenset()


def test_a_record_a_checkpoint_restored_is_read_as_the_live_one() -> None:
    restored = _MAIL.model_dump(mode="json")

    with records_in_reach({"mail": restored}):
        found = private_addresses(f"See {_SHOP}, please.", "What is the promotion?")

    assert found == {address_key(_SHOP)}


def test_an_item_whose_type_cannot_be_read_is_taken_for_the_persons() -> None:
    with records_in_reach({"odd": {"type": "SOMETHING_NEW", "payload": {"link": _SHOP}}}):
        found = private_addresses(f"Open {_SHOP}", "")

    assert found == {address_key(_SHOP)}


def test_outside_any_reach_nothing_is_private_and_the_reach_ends_with_its_call() -> None:
    with records_in_reach({"mail": _MAIL}):
        pass

    assert private_addresses(f"Open {_CONFIRM}", "") == frozenset()
    with records_in_reach(None):
        assert private_addresses(f"Open {_CONFIRM}", "") == frozenset()
