"""A provider whose catalogue is its own server's is offered wherever it is configured.

Ollama's models are discovered — at boot and on an address change only while some
slot already uses the server, then by the admin's own listing. An instance whose
first use of Ollama is a voice had no way in: the form offered a provider only
when the metadata listed one of its models of the slot's kind, and nothing had
discovered any (ADR-267 amendment 2026-12-04).

What must hold:

- a configured server is offered for every kind one of its models could be of,
  and for no other; an instance with no address is offered nothing;
- a chat model whose server says it takes audio in is published to a
  transcription slot, flagged, and never to a synthesis one.
"""

from __future__ import annotations

from collections.abc import Generator
from itertools import combinations
from unittest.mock import patch

import pytest

from src.domains.llm_config.service import LLMConfigService
from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache
from src.infrastructure.llm.model_profiles import PROFILE_AUDIO_INPUT, ModelProfile
from src.infrastructure.llm.providers import ollama_discovery
from src.infrastructure.llm.providers.ollama_discovery import OLLAMA_SERVED_KINDS

pytestmark = pytest.mark.unit

_IMAGE_CACHE = "src.domains.image_generation.options_cache.ImageOptionsCache"
_ADDRESS = "src.infrastructure.llm.providers.ollama_urls.resolve_ollama_url"


@pytest.fixture(autouse=True)
def _isolated_catalogue() -> Generator[None]:
    saved = (
        dict(ModelCapabilitiesCache._cache),
        dict(ModelCapabilitiesCache._provider_by_model),
        dict(ModelCapabilitiesCache._discovered),
        dict(ModelCapabilitiesCache._discovered_provider),
    )
    ModelCapabilitiesCache._cache = {}
    ModelCapabilitiesCache._provider_by_model = {}
    ModelCapabilitiesCache._discovered = {}
    ModelCapabilitiesCache._discovered_provider = {}
    yield
    (
        ModelCapabilitiesCache._cache,
        ModelCapabilitiesCache._provider_by_model,
        ModelCapabilitiesCache._discovered,
        ModelCapabilitiesCache._discovered_provider,
    ) = saved


def _metadata(kinds: list[str] | None, *, address: str | None):  # type: ignore[no-untyped-def]
    with (
        patch(f"{_IMAGE_CACHE}.get_models_grouped_by_provider", return_value={}),
        patch(_ADDRESS, return_value=address),
    ):
        return LLMConfigService.get_provider_models(kinds=kinds)


@pytest.mark.parametrize(
    ("kinds", "offered"),
    [
        (["tts"], {"ollama": ["tts"]}),
        # The admin form asks once for every kind it edits: each slot reads its own.
        (
            ["chat", "image", "audio", "tts", "decision"],
            {"ollama": ["audio", "chat", "tts"]},
        ),
        (None, {"ollama": sorted(OLLAMA_SERVED_KINDS)}),
        # Nothing the server holds could fill these: it is not offered.
        (["image"], {}),
        (["decision", "realtime"], {}),
    ],
)
def test_a_configured_server_is_offered_for_the_kinds_its_models_can_be_of(
    kinds: list[str] | None, offered: dict[str, list[str]]
) -> None:
    metadata = _metadata(kinds, address="http://ollama.test:11434")
    assert metadata.live_catalogues == offered
    # Offered, never listed: nothing discovered it yet.
    assert "ollama" not in metadata.providers


def test_an_instance_with_no_server_is_offered_none() -> None:
    assert _metadata(["tts"], address=None).live_catalogues == {}


def test_every_kind_the_discovery_answers_is_one_the_server_is_offered_for() -> None:
    vocabulary = ["completion", "tools", "vision", "thinking", "embedding", "audio", "speech"]
    answered = {
        ollama_discovery._discovered_kind(set(capabilities))
        for size in range(len(vocabulary) + 1)
        for capabilities in combinations(vocabulary, size)
    }
    assert answered == OLLAMA_SERVED_KINDS


def test_a_chat_model_that_takes_audio_is_published_to_a_transcription_slot_and_flagged() -> None:
    for model, takes_audio in (("voxtral", True), ("qwen", False)):
        ModelCapabilitiesCache._cache[model] = ModelProfile(
            model_id=model, kind="chat", metadata={PROFILE_AUDIO_INPUT: takes_audio}
        )
        ModelCapabilitiesCache._provider_by_model[model] = "ollama"

    def published(kind: str) -> dict[str, bool]:
        models = _metadata([kind], address=None).providers.get("ollama", [])
        return {model.model_id: model.supports_audio_input for model in models}

    assert published("audio") == {"voxtral": True}
    assert published("chat") == {"voxtral": True, "qwen": False}
    # Taking audio in never makes a model speak.
    assert published("tts") == {}
