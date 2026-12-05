"""Current-core provider contract for the self-host installer (B10/B10-bis).

Owner arbitration (2026-08-06), amended 2026-12-05: a fresh install runs the
proven production configuration. Since the amendment that configuration IS the
code defaults (``LLM_DEFAULTS``, production's configuration read on 2026-12-05)
and the reference ``llm_config_seed.sql`` writes no slot row, so the provider
baseline is derived from the code defaults alone. The anti-drift test recomputes
the derivation from the live constants: moving one core slot to a new provider
turns CI red until the questionnaire contract is updated.
"""

from __future__ import annotations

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
#: The defaults are production's configuration of 2026-12-05: five of the seven
#: core slots answer on anthropic, the response and the ReAct loop on deepseek.
#: The guard derives this contract from the defaults, so a provider change
#: requires an explicit review.
CURRENT_CORE_PROVIDER_IDS: tuple[str, ...] = ("anthropic", "deepseek")

#: Slots that stay degraded without their (optional) provider key — every
#: slot outside the core whose default provider needs a key the installer does
#: not require, held equal to the derivation by the anti-drift test.
OPTIONAL_SEEDED_CAPABILITIES: dict[str, str] = {
    "image_generation": "openai",
    "voice_transcription": "elevenlabs",
    "voice_tts": "fishaudio",
    "radio_voice": "fishaudio",
}

#: What else stays degraded without a key: the embeddings behind memory
#: recall and the search in documents, journals and interests read the Gemini
#: key (``resolve_gemini_embedding_key``) — no LLM slot names them.
OPTIONAL_PLATFORM_CAPABILITIES: dict[str, str] = {
    "semantic_search": "gemini",
}

#: Providers of default slots that need no install key, each with its reason.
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


def effective_core_provider(llm_type: str) -> str:
    """Resolve one core slot on the configuration a fresh install runs.

    Args:
        llm_type: A ``CURRENT_CORE_LLM_TYPES`` member.

    Returns:
        The provider id of that slot's code default (no seed row overrides it).
    """
    return LLM_DEFAULTS[llm_type].provider


def required_current_core_provider_ids() -> tuple[str, ...]:
    """Derive the required provider set from the configuration a fresh install runs."""
    return tuple(sorted({effective_core_provider(t) for t in CURRENT_CORE_LLM_TYPES}))
