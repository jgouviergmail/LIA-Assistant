"""The registry item vocabulary exists in two languages and must say the same thing.

Native semantics lot 7 (review 2026-11-25 §11): the stream sends every registry item
the API's ``RegistryItemType`` names, and the web declared fourteen of them in a
hand-written union, the rest (``BROADCAST``, ``FILM``, ``PLACE``, ``TICKET``...) merged
behind a type assertion. The web now declares the vocabulary once, in
``apps/web/src/lib/registry-items.ts``, and decodes what the stream and the history
hand it against that declaration.

The backend is the authority; this test holds the frontend copy to it. It reads the
TypeScript source rather than a generated artefact: a generator would be a third place
to keep in step (the model is ``test_execution_mode_frontend_sync.py``).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.domains.agents.data_registry.models import RegistryItemType
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _frontend_source() -> str:
    """The frontend module that declares the registry item vocabulary."""
    web = Path(repo_root_or_skip()) / "apps" / "web"
    if not web.is_dir():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    # The tree is here: a moved or deleted declaration fails, it never skips.
    return (web / "src" / "lib" / "registry-items.ts").read_text(encoding="utf-8")


def _declared_kinds(source: str) -> list[str]:
    """Read ``export const REGISTRY_ITEM_TYPES = [...] as const``, in order."""
    match = re.search(r"export const REGISTRY_ITEM_TYPES = \[(.*?)\] as const", source, re.S)
    assert match, "REGISTRY_ITEM_TYPES is not declared as an `as const` tuple"
    return re.findall(r"'([A-Z_]+)'", match.group(1))


def test_the_web_declares_exactly_the_api_item_kinds() -> None:
    """Every kind the stream can send is one the web decodes, and no other."""
    declared = _declared_kinds(_frontend_source())
    assert len(declared) == len(set(declared)), "a kind is declared twice"
    assert set(declared) == {member.value for member in RegistryItemType}


def test_the_guard_reads_a_real_declaration() -> None:
    """A regex that matched nothing would hold an empty set equal to nothing."""
    assert len(_declared_kinds(_frontend_source())) == len(RegistryItemType)
