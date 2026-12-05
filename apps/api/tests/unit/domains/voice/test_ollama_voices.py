"""The voices of an Ollama speech model, as its own server lists them (ADR-267 amendment).

``/api/show`` answers ``capabilities`` and ``voices`` (a list of names) — both
read in the server's public source; the route and its error envelope were
measured on a 0.40.16 server. What must hold:

- a voice list is the MODEL's: the checkpoint's own voice first, then the names
  the server gives, and another model is another cache entry;
- a model that cannot speak is SAID, never listed as a speech model with one
  voice; a model never pulled is its status and cause, never the server's words;
- where LIA's voices are offered or checked, the address read is the one the
  credential fence compares — the administrator's value, else the environment's.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.voice import engine_voices
from src.domains.voice.factory import TTSConfig
from src.domains.voice.voices_catalog import (
    OllamaVoicesError,
    VoiceOption,
    get_cached_ollama_voices,
    get_ollama_voices,
    peek_ollama_voices,
)
from tests.unit.domains.voice.test_voices_catalog import _Redis, _redis, _route

pytestmark = pytest.mark.unit

ROOT = "http://ollama.test:11434"


def _show(*voices: str, capabilities: tuple[str, ...] = ("speech",)) -> dict[str, Any]:
    return {"capabilities": list(capabilities), "voices": list(voices), "model_info": {}}


async def test_the_checkpoints_own_voice_comes_first_then_the_names_the_server_gives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[str, dict[str, Any]]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append((str(request.url), json.loads(request.content)))
        # The server may list its default too, and a name twice: each is offered once.
        return httpx.Response(200, json=_show("Zoey", "default", "Easton", "Zoey", " "))

    _route(monkeypatch, answer)

    voices = await get_ollama_voices(ROOT, "phonon", timeout_seconds=5)

    assert asked == [(f"{ROOT}/api/show", {"model": "phonon"})]
    assert [voice.voice_id for voice in voices] == ["default", "Zoey", "Easton"]
    # The server says neither a gender nor a language: none is invented.
    assert all(voice.gender is None and voice.language is None for voice in voices)


async def test_a_model_that_cannot_speak_is_said_never_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chat = _show(capabilities=("completion", "tools"))
    _route(monkeypatch, lambda _: httpx.Response(200, json=chat))
    with pytest.raises(OllamaVoicesError) as caught:
        await get_ollama_voices(ROOT, "qwen", timeout_seconds=5)
    assert caught.value.details == {"reason": "not_a_speech_model"}


async def test_a_model_never_pulled_is_its_status_and_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quoted = 'model "phonon" not found, try pulling it first'
    body = {"error": {"message": quoted, "type": "not_found_error", "param": None, "code": None}}
    _route(monkeypatch, lambda _: httpx.Response(404, json=body))
    with pytest.raises(OllamaVoicesError) as caught:
        await get_ollama_voices(ROOT, "phonon", timeout_seconds=5)
    assert caught.value.details == {"status_code": 404, "vendor_code": "not_found_error"}
    assert quoted not in str(caught.value)


async def test_a_server_that_does_not_answer_is_named_by_its_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    _route(monkeypatch, unreachable)
    with pytest.raises(OllamaVoicesError) as caught:
        await get_ollama_voices(ROOT, "phonon", timeout_seconds=5)
    assert caught.value.details == {"exception_type": "ConnectError"}


async def test_a_voice_list_is_cached_per_model(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        calls.append(model)
        return httpx.Response(200, json=_show(f"voice-of-{model}"))

    _route(monkeypatch, answer)
    cache = _Redis()
    _redis(monkeypatch, cache)

    first = await get_cached_ollama_voices(ROOT, "phonon", timeout_seconds=5)
    again = await get_cached_ollama_voices(ROOT, "phonon", timeout_seconds=5)
    other = await get_cached_ollama_voices(ROOT, "other-speech", timeout_seconds=5)

    assert first == again and calls == ["phonon", "other-speech"]
    # Another model names other voices: never served from the first one's entry.
    assert [voice.voice_id for voice in other] == ["default", "voice-of-other-speech"]
    assert await peek_ollama_voices(ROOT, "phonon") == first
    assert await peek_ollama_voices(ROOT, "never-read") is None
    assert all(ROOT not in key for key in cache.store)


def _slot(model: str = "phonon") -> TTSConfig:
    return TTSConfig(provider="ollama", model=model, voice_male="default", voice_female="default")


@pytest.mark.parametrize(
    ("stored", "environment", "read"),
    [
        # The administrator's value, exactly as stored: what the fence compares.
        ("http://admin:11434/v1 ", "http://env:11434", "http://admin:11434/v1 "),
        # None set (or a blank one): the environment's.
        (None, "http://env:11434", "http://env:11434"),
        ("  ", "http://env:11434", "http://env:11434"),
        (None, None, ""),
    ],
)
def test_the_address_a_catalogue_is_bound_to_is_the_one_every_reader_resolves(
    monkeypatch: pytest.MonkeyPatch, stored: str | None, environment: str | None, read: str
) -> None:
    monkeypatch.setattr(
        LLMConfigOverrideCache,
        "get_api_key",
        classmethod(lambda cls, provider: stored if provider == "ollama" else "key"),
    )
    monkeypatch.setattr(engine_voices, "environment_ollama_url", lambda: environment)

    assert engine_voices.live_credential("ollama") == read
    # Every other provider keeps its key, untouched.
    assert engine_voices.live_credential("elevenlabs") == "key"


async def test_the_slots_engine_offers_its_models_voices_and_none_when_the_server_is_silent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, str]] = []

    async def cached(root: str, model: str, *, timeout_seconds: float) -> list[VoiceOption]:
        seen.append((root, model))
        if model == "gone":
            raise OllamaVoicesError("unreachable", details={"exception_type": "ConnectError"})
        return [VoiceOption("default", "default"), VoiceOption("Zoey", "Zoey")]

    monkeypatch.setattr(engine_voices, "get_cached_ollama_voices", cached)

    offered = await engine_voices.engine_voices(_slot(), api_key="http://admin:11434/v1")
    silent = await engine_voices.engine_voices(_slot("gone"), api_key="http://admin:11434/v1")
    unset = await engine_voices.engine_voices(_slot(), api_key="")

    # The root the server answers at, whatever suffix the operator typed.
    assert seen == [("http://admin:11434", "phonon"), ("http://admin:11434", "gone")]
    assert [voice.voice_id for voice in offered] == ["default", "Zoey"]
    # A list that could not be read offers no voice rather than raising.
    assert silent == [] and unset == []
