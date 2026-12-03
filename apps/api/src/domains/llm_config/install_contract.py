"""Current-core provider contract for the self-host installer (B10/B10-bis).

Owner arbitration (2026-08-06): the reference ``llm_config_seed.sql`` is the
proven production configuration and is applied VERBATIM — so the provider
baseline is derived from the POST-SEED effective configuration (seed
override when its provider is non-NULL, else the code default), never from
code defaults alone. The anti-drift test recomputes the derivation from the
live constants plus the parsed seed file: moving one core slot to a new
provider turns CI red until the questionnaire contract is updated.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from src.domains.llm_config.constants import LLM_DEFAULTS

#: The pipeline-core LLM slots a fresh install must be able to serve
#: (chat pipeline + the user-toggleable ReAct entry).
CURRENT_CORE_LLM_TYPES: tuple[str, ...] = (
    "planner",
    "query_analyzer",
    "query_agent",
    "semantic_validator",
    "response",
    "hitl_classifier",
    "react_agent",
)

#: Audited derivation result — the questionnaire collects one key for each.
#: The seed is the production configuration as extracted on 2026-11-11: five
#: of the seven core slots answer on anthropic, the response and the ReAct
#: loop on deepseek. The guard derives this contract from effective seeded
#: slots, so a provider change requires an explicit review.
CURRENT_CORE_PROVIDER_IDS: tuple[str, ...] = ("anthropic", "deepseek")

#: Slots that stay degraded without their (optional) provider key — every
#: slot outside the core whose effective provider needs a key the installer
#: does not require, held equal to the post-seed derivation by the anti-drift
#: test.
OPTIONAL_SEEDED_CAPABILITIES: dict[str, str] = {
    "news_translation": "openai",
    "news_article": "openai",
    "news_curator": "openai",
    "evaluator": "openai",
    "image_generation": "openai",
    "voice_transcription": "elevenlabs",
    "voice_tts": "fishaudio",
    "radio_voice": "fishaudio",
    # Focus and Theatre (2026-11-17): their coach, actor, feedback and research slots are
    # seeded on a provider outside the core, so they stay degraded without its key.
    "focus_coach": "openai",
    "writing_assist": "openai",
    "language_partner": "openai",
    "language_coach": "openai",
    "theatre_actor": "openai",
    "theatre_feedback": "openai",
    "theatre_research": "openai",
}

#: What else stays degraded without a key: the embeddings behind memory
#: recall and the search in documents, journals and interests read the Gemini
#: key (``resolve_gemini_embedding_key``) — no LLM slot names them.
OPTIONAL_PLATFORM_CAPABILITIES: dict[str, str] = {
    "semantic_search": "gemini",
}

#: Providers of seeded slots that need no install key, each with its reason.
KEYLESS_SEEDED_PROVIDERS: dict[str, str] = {
    "typesafe": "JEV runs only once an administrator switches it on, and falls back",
}

#: The optional provider keys the questionnaire asks and the bootstrap accepts:
#: the one whose absence degrades features every account uses.
OPTIONAL_INSTALL_PROVIDER_IDS: tuple[str, ...] = ("gemini",)


def unkeyed_capabilities(keyed_providers: frozenset[str]) -> dict[str, str]:
    """What an installation leaves degraded, given the provider keys it holds.

    Args:
        keyed_providers: The providers a key was given for.

    Returns:
        Capability → the provider whose key it waits for.
    """
    degraded = {**OPTIONAL_SEEDED_CAPABILITIES, **OPTIONAL_PLATFORM_CAPABILITIES}
    return {
        capability: provider
        for capability, provider in degraded.items()
        if provider not in keyed_providers
    }


def _find_seed_file() -> Path:
    """Locate the reference seed in both layouts (host repo and container).

    Host: <repo>/apps/api/src/... with seeds at <repo>/infrastructure/...
    Container: /app/src/... with seeds bind-mounted at /app/infrastructure/...
    """
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "infrastructure" / "database" / "seeds" / "llm_config_seed.sql"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "llm_config_seed.sql not found in any parent tree — the provider "
        "baseline cannot be derived without the reference seed"
    )


_OVERRIDE_ROW = re.compile(
    r"\(gen_random_uuid\(\),\s*'(?P<llm_type>[^']+)',\s*" r"(?:'(?P<provider>[^']+)'|NULL)\s*,"
)


@lru_cache(maxsize=1)
def seeded_provider_overrides() -> dict[str, str | None]:
    """Parse the reference seed: llm_type → seeded provider (None = NULL)."""
    body = _find_seed_file().read_text(encoding="utf-8")
    return {
        match.group("llm_type"): match.group("provider") for match in _OVERRIDE_ROW.finditer(body)
    }


def effective_core_provider(llm_type: str) -> str:
    """Resolve one core slot on the post-seed effective configuration.

    Args:
        llm_type: A ``CURRENT_CORE_LLM_TYPES`` member.

    Returns:
        The provider id that slot resolves to after seeding.
    """
    seeded = seeded_provider_overrides().get(llm_type)
    if seeded is not None:
        return seeded
    return LLM_DEFAULTS[llm_type].provider


def required_current_core_provider_ids() -> tuple[str, ...]:
    """Derive the required provider set from the effective configuration."""
    return tuple(sorted({effective_core_provider(t) for t in CURRENT_CORE_LLM_TYPES}))
