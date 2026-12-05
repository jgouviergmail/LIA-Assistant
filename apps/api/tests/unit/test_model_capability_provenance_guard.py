"""Systemic guard: no configured slot may point at a model nobody can curate.

A ``declared`` provenance means the row still carries the column defaults
(``max_input_tokens=8192``). Measured 2026-08-23: 89 of 114 active rows were in
that state, which is why ``get_effective_context_window`` answered 8 192 for
``gpt-5.2`` against a real 272 000 — and why the compaction threshold on such a
model collapses by a factor of 33. Since ADR-244 the runtime refuses to believe
a ``declared`` row, so a configured model nobody curated silently falls back to
``MODEL_CONTEXT_WINDOWS``.

A model is curated two ways: a public registry knows it (the catalogue sync
imports its facts), or a migration ships its row ``verified`` — read on the
vendor's pages by a person (ADR-244). The second path is the only one for a model
newer than the vendored snapshot: production's configuration became the code
defaults on 2026-12-05 and names models the 2026-08-23 snapshot predates.

The harm is a capability column a runtime reader trusts, so the guard covers the
kinds whose columns are read (chat, decision). A speech or image row's window
and sampling columns are consulted by no reader (the image slot's model is held
by ``test_image_slot_model_catalogue_row_migration_guard.py``: row, family,
active price).

``ALLOWED_DECLARED_MODELS`` is **shrink-only**: entries come out as registries
start covering them, and none may be added. A model absent from both public
registries and from every curated migration belongs here with its reason, not in
the catalogue unmarked.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from src.domains.llm.models import LLMModelKindEnum
from src.domains.llm_config.constants import LLM_DEFAULTS, LLM_TYPES_REGISTRY
from src.infrastructure.llm.catalogue.field_mapping import registry_facts

pytestmark = pytest.mark.unit

#: Models neither registry nor a curated migration knows. Shrink-only: the two voice
#: entries left on 2026-12-05, when the guard stopped covering kinds whose columns no
#: reader consults.
ALLOWED_DECLARED_MODELS: frozenset[str] = frozenset()

#: The kinds whose capability columns a runtime reader trusts.
_READ_KINDS = frozenset({LLMModelKindEnum.chat, LLMModelKindEnum.decision})

_VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _shipped_verified() -> set[str]:
    """Catalogue rows a migration ships ``verified``: read on the vendor's pages by a person."""
    names: set[str] = set()
    for path in sorted(_VERSIONS.glob("*.py")):
        if 'PROVENANCE = "verified"' not in path.read_text(encoding="utf-8"):
            continue
        spec = importlib.util.spec_from_file_location(f"_curated_{path.stem}", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rows = [*getattr(module, "CATALOGUE_ROWS", ())]
        if hasattr(module, "CATALOGUE_ROW"):
            rows.append(module.CATALOGUE_ROW)
        names |= {row["model_name"] for row in rows}
    return names


def test_the_migration_reader_finds_curated_rows() -> None:
    """A reader that found nothing would make the guard vacuously strict, then lax."""
    assert len(_shipped_verified()) >= 5


def test_every_default_model_is_registry_known_or_allowlisted() -> None:
    shipped = _shipped_verified()
    unknown = sorted(
        {
            config.model
            for slot, config in LLM_DEFAULTS.items()
            if config.model
            and LLM_TYPES_REGISTRY[slot].required_kind in _READ_KINDS
            and config.model not in ALLOWED_DECLARED_MODELS
            and config.model not in shipped
            and registry_facts(config.provider, config.model) is None
        }
    )
    assert unknown == [], (
        "these LLM_DEFAULTS models are unknown to both registries, shipped verified "
        f"by no migration and not allowlisted: {unknown}. Curate the row or add it "
        "with its reason."
    )


def test_allowlist_is_shrink_only() -> None:
    """A self-check: the allowlist must not grow past its audited size.

    Measured 2026-08-24: ``LLM_DEFAULTS``' 58 slots name 10 distinct
    ``(provider, model)`` pairs and exactly two are unknown to both registries.
    Both were voice models, out of scope since 2026-12-05.
    """
    assert len(ALLOWED_DECLARED_MODELS) <= 2, (
        "ALLOWED_DECLARED_MODELS is shrink-only — curate the row instead of " "adding an entry"
    )


def test_no_allowlist_entry_has_become_registry_known() -> None:
    """When a registry starts covering an entry, it leaves the allowlist."""
    from src.domains.llm.models import LLMProviderEnum

    now_known = sorted(
        model
        for model in ALLOWED_DECLARED_MODELS
        if any(registry_facts(provider.value, model) is not None for provider in LLMProviderEnum)
    )
    assert now_known == [], (
        f"a registry now covers {now_known} — remove the allowlist entry and "
        "let the catalogue sync curate the row"
    )
