"""Every domain the voice may offer has a name on the settings screen, in six languages.

The screen draws one switch per domain the server lists and names it
``t('treatments.domains.<domain>')`` — or by a name of its own for the two domains a
person would both call « memory ». i18next falls back to the key itself, so a domain
offered to the voice on the backend alone would put a raw key in front of a reader, in
every language at once, with every gate green (the heartbeat's guard, for the voice).

The assistant's cards word the same switches from a generated projection of those
labels (``scripts/application_setting_choices.py``): the screen's own names are held
equal to the projection's, or a card would call a domain something the screen does not.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

import pytest

from src.domains.shared.phone_domains import PHONE_DOMAINS, is_phone_domain

pytestmark = pytest.mark.unit

LOCALES = ("en", "fr", "de", "es", "it", "zh")
ROOT = Path(__file__).resolve().parents[6]
WEB = ROOT / "apps" / "web"
SCREEN = WEB / "src" / "components" / "settings" / "TelephonyIdentitySection.tsx"


def _screen_names() -> dict[str, str]:
    """The domains the screen names by a key of its own (``DOMAIN_LABEL_KEYS``)."""
    block = re.search(
        r"const DOMAIN_LABEL_KEYS[^=]*=\s*\{(.*?)\};", SCREEN.read_text(encoding="utf-8"), re.S
    )
    assert block is not None, "the guard reads nothing: the screen's own names were renamed"
    return dict(re.findall(r"(\w+):\s*'([^']+)'", block.group(1)))


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "setting_choice_generator", ROOT / "scripts" / "application_setting_choices.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _label(language: str, key: str) -> object:
    node: object = json.loads(
        (WEB / "locales" / language / "translation.json").read_text(encoding="utf-8")
    )
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def test_the_screen_s_own_names_are_read() -> None:
    """A guard reading nothing passes for the wrong reason."""
    assert _screen_names(), "the screen names no domain by a key of its own any more"


@pytest.mark.parametrize("language", LOCALES)
def test_every_domain_the_voice_may_offer_has_a_name(language: str) -> None:
    own = _screen_names()
    missing = sorted(
        domain
        for domain in PHONE_DOMAINS
        if not str(_label(language, own.get(domain, f"treatments.domains.{domain}")) or "").strip()
    )
    assert not missing, f"{language}: switches the screen would name by a raw key: {missing}"


def test_the_screen_names_only_domains_the_voice_may_offer() -> None:
    """A name kept for a domain the voice lost is a string nobody can ever read."""
    stale = sorted(domain for domain in _screen_names() if not is_phone_domain(domain))
    assert not stale, f"named on the screen, offered to no voice: {stale}"


def test_the_assistant_s_cards_name_a_domain_as_the_screen_does() -> None:
    _table, beside, _leaf = _generator().INTERFACE_TABLES["phone.domain"]
    assert beside == _screen_names()
