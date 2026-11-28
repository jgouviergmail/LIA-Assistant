"""The telephony providers are the same list on both sides of the wire (ADR-393).

The wizard names a provider by its connector type and decides, from its own
table, whether to ask the person for a webhook secret. The API finds the vendor
by that same connector type and decides, from the vendor's own declaration,
whether the secret is the person's or drawn. TypeScript cannot see the API's
registry: a provider the browser offers and the API has no vendor for is a
refused activation, and a browser that asks for a secret the API ignores (or
asks for none where the API requires one) is a form nobody can complete.

The web guards its own list (``lib/telephony/__tests__/providers.test.ts``);
this one guards that the two are the same — the shape of
``live/test_vocabulary_crosses_the_stack.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.constants import FISHAUDIO_TELEPHONY_WEBHOOK_PATH
from src.domains.telephony.vendors import TELEPHONY_VENDORS

pytestmark = pytest.mark.unit

_WEB = Path(__file__).resolve().parents[5] / "web" / "src"
_PROVIDERS_FILE = _WEB / "lib" / "telephony" / "providers.ts"
_HOOK_FILE = _WEB / "components" / "settings" / "connectors" / "hooks" / "useTelephony.ts"

_ROW = re.compile(
    r"\{\s*connectorType:\s*'(?P<type>[a-z_]+)',\s*"
    r"label:\s*'(?P<label>[^']+)',\s*"
    r"webhookSetByPerson:\s*(?P<by_person>true|false),\s*"
    r"publishesVersions:\s*(?P<publishes>true|false),?\s*\}"
)


def _web_providers() -> dict[str, dict[str, object]]:
    """The rows of the browser's provider table, by connector type."""
    source = _PROVIDERS_FILE.read_text(encoding="utf-8")
    table = source.split("export const TELEPHONY_PROVIDERS", 1)
    assert len(table) == 2, (
        "TELEPHONY_PROVIDERS not found in providers.ts — if the declaration moved, "
        "move this guard with it rather than deleting it"
    )
    rows = {
        match["type"]: {
            "label": match["label"],
            "webhook_by_person": match["by_person"] == "true",
            "publishes_versions": match["publishes"] == "true",
        }
        for match in _ROW.finditer(table[1].split("];", 1)[0])
    }
    assert rows, "no provider row could be read: the table's shape changed"
    return rows


def test_the_browser_offers_exactly_the_providers_the_api_has_a_vendor_for() -> None:
    assert set(_web_providers()) == {connector_type.value for connector_type in TELEPHONY_VENDORS}


def test_a_provider_is_named_the_same_on_both_sides() -> None:
    web = _web_providers()

    for connector_type, vendor in TELEPHONY_VENDORS.items():
        assert web[connector_type.value]["label"] == vendor.display_name


def test_the_form_asks_for_a_webhook_secret_exactly_where_the_api_takes_the_persons() -> None:
    web = _web_providers()

    for connector_type, vendor in TELEPHONY_VENDORS.items():
        assert web[connector_type.value]["webhook_by_person"] is vendor.webhook_secret_from_person


def test_the_form_warns_about_publishing_exactly_where_lia_writes_the_webhook_on_the_agent() -> (
    None
):
    """The browser's ``publishesVersions`` says a vendor's agent runs a published
    version. The API has no flag of that name; what it has is the fact itself:
    such a vendor draws its own webhook secret, because it WRITES the webhook on
    an agent it then publishes. The two must move together."""
    web = _web_providers()

    for connector_type, vendor in TELEPHONY_VENDORS.items():
        row = web[connector_type.value]
        assert row["publishes_versions"] is (not vendor.webhook_secret_from_person)


def test_the_address_the_form_shows_is_the_route_of_the_vendor_whose_webhook_is_set_by_hand() -> (
    None
):
    """A person pastes the address the form shows into ONE vendor's portal: the
    first vendor's route. The second vendor's route is written by LIA on the
    agent, and never shown."""
    hook = _HOOK_FILE.read_text(encoding="utf-8")

    assert "`${apiBaseUrl}/api/v1/telephony/webhook`" in hook
    assert FISHAUDIO_TELEPHONY_WEBHOOK_PATH not in hook
    assert FISHAUDIO_TELEPHONY_WEBHOOK_PATH.startswith("/telephony/webhook/")
