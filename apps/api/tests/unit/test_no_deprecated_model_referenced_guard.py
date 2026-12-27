"""Systemic guard: no code default may point at a retiring model.

Measured 2026-08-24: 23 of the 114 active catalogue rows were retiring, and two
constants were two months from their date — ``SUMMARIZATION_MODEL_DEFAULT =
gpt-4.1-nano`` and ``LLM_DEFAULTS["image_generation"] = gpt-image-1``, both
2026-10-23. A third, ``FALLBACK_MODELS_DEFAULT``, named one model absent from
the catalogue entirely and one that was deactivated, so the failover chain had
no reachable target at all.

This guard turns that class of outage into a build failure with a month of
notice. It reads both retirement signals through the single ``is_retiring``
policy, so it cannot disagree with the sync report or the correction migration
about what "retiring" means. One addition, for a model no registry copies:
``registry_facts`` answers nothing for it even when the vendor's own page dates
its shutdown (eleven ``VENDOR_SHUTDOWNS`` entries on 2026-10-18, the 3.8 speech
and live models among them), so the vendor's date is handed to the same policy —
read alone, the guard would pass on every such model by construction.

It also covers the model defaults a provider path calls DIRECTLY, with no
``LLM_DEFAULTS`` slot (measured 2026-10-18: the live voice sample's default was
``gemini-2.5-flash-preview-tts``, which Google retires on 2026-11-17, and no
test read it).

**What it deliberately cannot see: the deployed environment.**
``tests/conftest.py`` scrubs every key declared in the repository-root ``.env``
before any import, so that the test environment is identical whatever the
launcher (an incident is recorded there: a developer's
``SEMANTIC_EXPANSION_EVIDENCE_DRIVEN_ENABLED`` and ``DEFAULT_CURRENCY`` once
flipped twelve tests). A model named by a setting therefore always resolves
to its code default here. A deployment whose environment still names a
retiring model is real drift — measured on the dev instance on 2026-08-24 for
the summarizer's model, where the constant had moved and the environment had
not — but it belongs to a boot-time assertion on the running configuration,
not to a unit suite that is designed to be blind to it. (That setting is gone
since 2026-11-11: the summarizer writes with the ``compaction`` slot, which
``test_no_llm_default_is_retiring`` covers like every other.)
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from src.core import constants
from src.core.constants import (
    DEFAULT_ELEVENLABS_STT_MODEL,
    DEVOPS_CLAUDE_MODEL_DEFAULT,
    DEVOPS_SELFTEST_MODEL_DEFAULT,
    FALLBACK_MODELS_DEFAULT,
    FISHAUDIO_AGENT_REALTIME_MODEL,
    FISHAUDIO_DESIGN_MODEL,
    FISHAUDIO_REALTIME_SAMPLE_TTS_MODEL,
    FISHAUDIO_STT_MODEL_DEFAULT,
    GEMINI_LIVE_DEFAULT_MODEL,
    GEMINI_TTS_SAMPLE_MODEL_DEFAULT,
    INTEREST_EMBEDDING_MODEL_DEFAULT,
    JOURNAL_EMBEDDING_MODEL_DEFAULT,
    MEMORY_EMBEDDING_MODEL_DEFAULT,
    OPENAI_LIVE_DEFAULT_MODEL,
    OPENAI_STT_MODEL_DEFAULT,
    RAG_SPACES_EMBEDDING_MODEL_DEFAULT,
)
from src.domains.llm.models import LLMProviderEnum
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.infrastructure.llm.catalogue import vendor_announcements
from src.infrastructure.llm.catalogue.field_mapping import (
    RegistryFacts,
    is_retiring,
    registry_facts,
)
from src.infrastructure.llm.catalogue.references import models_named_under
from src.infrastructure.llm.catalogue.vendor_announcements import announced_shutdown
from tests.unit.infrastructure.llm.reasoning.test_family_coverage import _catalogue_rows

pytestmark = pytest.mark.unit

_SEED = (
    Path(__file__).resolve().parents[4] / "infrastructure" / "database" / "seeds"
) / "llm_pricing_seed.sql"
_SEED_ACTIVE_TARIFF = re.compile(
    r"^\s*\('(?P<model>[^']+)',\s*[0-9.]+,\s*(?:NULL|[0-9.]+),\s*[0-9.]+,\s*'[a-z_0-9]+',"
    r"\s*'[^']+',\s*true\)",
    re.M,
)

#: The model defaults a provider path calls directly — no ``LLM_DEFAULTS`` slot —
#: with the provider that serves each. The Perplexity search is no longer among them: it
#: names no model since 2026-12-24, the vendor's Agent API runs it at an effort level
#: (ADR-108 amendment), after this guard had caught its Sonar default on the day the
#: registries flagged it.
DIRECT_MODEL_DEFAULTS: dict[str, tuple[str, str]] = {
    "GEMINI_TTS_SAMPLE_MODEL_DEFAULT": ("gemini", GEMINI_TTS_SAMPLE_MODEL_DEFAULT),
    "GEMINI_LIVE_DEFAULT_MODEL": ("gemini", GEMINI_LIVE_DEFAULT_MODEL),
    "OPENAI_LIVE_DEFAULT_MODEL": ("openai", OPENAI_LIVE_DEFAULT_MODEL),
    "MEMORY_EMBEDDING_MODEL_DEFAULT": ("gemini", MEMORY_EMBEDDING_MODEL_DEFAULT),
    "INTEREST_EMBEDDING_MODEL_DEFAULT": ("gemini", INTEREST_EMBEDDING_MODEL_DEFAULT),
    "JOURNAL_EMBEDDING_MODEL_DEFAULT": ("gemini", JOURNAL_EMBEDDING_MODEL_DEFAULT),
    "RAG_SPACES_EMBEDDING_MODEL_DEFAULT": ("gemini", RAG_SPACES_EMBEDDING_MODEL_DEFAULT),
    "OPENAI_STT_MODEL_DEFAULT": ("openai", OPENAI_STT_MODEL_DEFAULT),
    "DEFAULT_ELEVENLABS_STT_MODEL": ("elevenlabs", DEFAULT_ELEVENLABS_STT_MODEL),
    "DEVOPS_CLAUDE_MODEL_DEFAULT": ("anthropic", DEVOPS_CLAUDE_MODEL_DEFAULT),
}

#: The defaults nothing can judge: no registry and no vendor page LIA reads names them. The
#: reason is CHECKED (``test_a_default_left_unjudged_is_one_nothing_can_judge``): written as a
#: comment, it had gone stale for three of them when the registries were refreshed on
#: 2026-12-24, the default live model among them, whose vendor had dated its end.
UNJUDGED_MODEL_DEFAULTS: dict[str, tuple[str, str]] = {
    "FISHAUDIO_STT_MODEL_DEFAULT": ("fishaudio", FISHAUDIO_STT_MODEL_DEFAULT),
    "FISHAUDIO_DESIGN_MODEL": ("fishaudio", FISHAUDIO_DESIGN_MODEL),
    "FISHAUDIO_AGENT_REALTIME_MODEL": ("fishaudio", FISHAUDIO_AGENT_REALTIME_MODEL),
    "FISHAUDIO_REALTIME_SAMPLE_TTS_MODEL": ("fishaudio", FISHAUDIO_REALTIME_SAMPLE_TTS_MODEL),
    # An alias of the vendor's own command line, not a model id.
    "DEVOPS_SELFTEST_MODEL_DEFAULT": ("anthropic", DEVOPS_SELFTEST_MODEL_DEFAULT),
}


def _today() -> date:
    return datetime.now(UTC).date()


def _facts(provider: str, model: str) -> RegistryFacts | None:
    """The registries' facts — or, for a model none of them copies, the vendor's page."""
    facts = registry_facts(provider, model)
    if facts is not None:
        return facts
    announced, shutdown = announced_shutdown(provider, model)
    if not announced:
        return None
    return RegistryFacts(deprecation_date=shutdown, matched_registries=frozenset({"vendor"}))


def _retiring(provider: str, model: str) -> bool:
    facts = _facts(provider, model)
    return facts is not None and is_retiring(facts, today=_today())


def _providers_knowing(model: str) -> list[str]:
    """Every LIA provider whose canonical registry entry covers this model.

    All of them, not the first: a name can exist under two providers with
    different retirement dates, and taking the first hit would let the healthy
    one mask the retiring one.
    """
    return [
        provider.value
        for provider in LLMProviderEnum
        if registry_facts(provider.value, model) is not None
    ]


def test_no_llm_default_is_retiring() -> None:
    offenders = sorted(
        f"{slot}:{config.model}"
        for slot, config in LLM_DEFAULTS.items()
        if config.model and _retiring(config.provider, config.model)
    )
    assert offenders == [], f"LLM_DEFAULTS point at retiring models: {offenders}"


def test_fallback_models_are_known_and_not_retiring() -> None:
    """A failover chain naming an unknown model has no reachable target."""
    for name in (part.strip() for part in FALLBACK_MODELS_DEFAULT.split(",") if part.strip()):
        providers = _providers_knowing(name)
        assert providers, f"FALLBACK_MODELS_DEFAULT entry {name!r} is unknown to every registry"
        retiring = sorted(p for p in providers if _retiring(p, name))
        assert not retiring, f"FALLBACK_MODELS_DEFAULT entry {name!r} is retiring under {retiring}"


@pytest.mark.parametrize(
    ("constant", "provider", "model"),
    [(name, provider, model) for name, (provider, model) in DIRECT_MODEL_DEFAULTS.items()],
    ids=list(DIRECT_MODEL_DEFAULTS),
)
def test_direct_model_defaults_are_known_and_not_retiring(
    constant: str, provider: str, model: str
) -> None:
    """A default a provider path calls directly is judged like a slot's default."""
    bare = model.removeprefix("models/")  # the Gemini SDK's resource spelling
    assert (
        _facts(provider, bare) is not None
    ), f"{constant}={model!r} is known to no registry and to no vendor page LIA reads"
    assert not _retiring(provider, bare), f"{constant}={model!r} is retiring"


@pytest.mark.parametrize(
    ("constant", "provider", "model"),
    [(name, provider, model) for name, (provider, model) in UNJUDGED_MODEL_DEFAULTS.items()],
    ids=list(UNJUDGED_MODEL_DEFAULTS),
)
def test_a_default_left_unjudged_is_one_nothing_can_judge(
    constant: str, provider: str, model: str
) -> None:
    """The day a registry or a vendor page names it, its place is among the judged ones."""
    assert (
        _facts(provider, model) is None
    ), f"{constant}={model!r} can be judged now: move it to DIRECT_MODEL_DEFAULTS"


def test_every_constant_that_names_one_model_is_judged_or_says_it_cannot_be() -> None:
    """A default added tomorrow is found by its name, never remembered.

    Read as the catalogue's door reads them (``catalogue/references.py``); a chain
    (``FALLBACK_MODELS_DEFAULT``) is judged entry by entry above, a tuple is a list of what
    a vendor serves.
    """
    named = {
        name
        for name, value in vars(constants).items()
        if isinstance(value, str) and models_named_under({name: value}) and "," not in value
    }

    assert named == set(DIRECT_MODEL_DEFAULTS) | set(UNJUDGED_MODEL_DEFAULTS)


#: Every model a code path names by a constant, the transcription engines included,
#: each of which a fresh install runs from the bundle alone. Measured 2026-12-17: the
#: meetings' OpenAI fallback named two rows the operator had retired in production
#: and the bundle then held inactive -- a transcription no tariff priced.
_BUNDLED_DEFAULTS: dict[str, str] = {
    **{name: model for name, (_provider, model) in DIRECT_MODEL_DEFAULTS.items()},
    "FISHAUDIO_STT_MODEL_DEFAULT": FISHAUDIO_STT_MODEL_DEFAULT,
    "DEFAULT_ELEVENLABS_STT_MODEL": DEFAULT_ELEVENLABS_STT_MODEL,
    **{
        f"FALLBACK_MODELS_DEFAULT[{index}]": name.strip()
        for index, name in enumerate(FALLBACK_MODELS_DEFAULT.split(","))
        if name.strip()
    },
}


def _why_not_bundled(model: str) -> str | None:
    """Why a fresh install could not run ``model`` priced: absent, retired or unpriced."""
    bare = model.removeprefix("models/")  # the Gemini SDK's resource spelling
    rows = {row["model_name"]: row for row in _catalogue_rows()}
    if bare not in rows:
        return "absent"
    if rows[bare]["is_active"] != "true":
        return "retired"
    priced = {m["model"] for m in _SEED_ACTIVE_TARIFF.finditer(_SEED.read_text(encoding="utf-8"))}
    return None if bare in priced else "unpriced"


@pytest.mark.parametrize(
    ("constant", "model"), sorted(_BUNDLED_DEFAULTS.items()), ids=sorted(_BUNDLED_DEFAULTS)
)
def test_every_code_default_is_an_active_priced_row_of_the_bundle(
    constant: str, model: str
) -> None:
    """A default the bundle retired or prices nowhere runs unpriced on a fresh install:
    every euro it spends is counted at zero (the owner rule « every cost traced »)."""
    assert _why_not_bundled(model) is None, f"{constant}={model!r}: {_why_not_bundled(model)}"


def test_the_bundle_check_refuses_what_it_exists_to_refuse() -> None:
    """Proven on the two cases it was written for: the default it replaced, retired by
    the operator on 2026-12-11, and a name the bundle never held."""
    assert _why_not_bundled("gpt-4o-transcribe-diarize") == "retired"
    assert _why_not_bundled("gpt-no-such-model") == "absent"


def test_a_vendor_dated_shutdown_is_seen_without_any_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A model no registry copies is judged on the vendor's own date, by the same policy."""
    model = "gemini-vendor-only-guard-probe"
    assert registry_facts("gemini", model) is None
    assert _facts("gemini", model) is None  # unlisted anywhere: unknown, never « healthy »

    monkeypatch.setitem(
        vendor_announcements.VENDOR_SHUTDOWNS, ("gemini", model), _today() + timedelta(days=10)
    )
    assert _retiring("gemini", model)

    monkeypatch.setitem(vendor_announcements.VENDOR_SHUTDOWNS, ("gemini", model), None)
    assert _facts("gemini", model) is not None and not _retiring("gemini", model)
