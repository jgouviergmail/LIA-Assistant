"""The instance's Ollama server, read aloud (ADR-267 amendment 2026-12-04).

The server is replaced by a transport answering as a 0.40.16 one does — its
routes, its fields and its error envelope were measured on a real server, and
its response shapes read in its public source: a speech model itself could not
be run where this was written (it needs a runtime the platform lacks).

What must hold:

- the request is Ollama's own: its speech door, raw PCM asked for, a voice only
  when one is named, no control of another engine;
- a voice is the MODEL's: a name the model does not list is never sent (the
  server would refuse it and every line would go silent) — the checkpoint's own
  voice speaks instead;
- a text longer than one request takes is spoken piece by piece, cut where a
  reader breathes, and the samples join end to end;
- a refusal leaves the client as its facts — a model never pulled, a model that
  cannot speak — never as the server's words;
- no address, no client; a mistyped one is a server that cannot be reached.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.constants import OLLAMA_TTS_MAX_INPUT_CHARS, OLLAMA_TTS_SAMPLE_RATE
from src.domains.voice import ollama_tts_client
from src.domains.voice.audio_output import audio_for_mix, mix_audio_format
from src.domains.voice.exceptions import TTSProviderError
from src.domains.voice.ollama_tts_client import OllamaTTSClient, spoken_pieces
from src.domains.voice.voices_catalog import OllamaVoicesError, VoiceOption

pytestmark = pytest.mark.unit

ROOT = "http://ollama.test:11434"
#: Four samples of silence, as the server returns raw PCM.
SAMPLES = b"\x00\x00" * 4
#: What the server lists for the model: the checkpoint's own voice, then its names.
MODEL_VOICES = ("default", "Zoey", "Easton")


def _client(
    monkeypatch: pytest.MonkeyPatch,
    answer: Callable[[httpx.Request], httpx.Response],
    *,
    voices: tuple[str, ...] | None = MODEL_VOICES,
    address: str = f"{ROOT}/v1/",
    listings: list[tuple[str, str]] | None = None,
) -> OllamaTTSClient:
    """A client on a transport double; ``voices=None`` is a list nobody could read."""

    async def model_voices(root: str, model: str, *, timeout_seconds: float) -> list[VoiceOption]:
        if listings is not None:
            listings.append((root, model))
        if voices is None:
            raise OllamaVoicesError("unreachable")
        return [VoiceOption(name, name) for name in voices]

    # The operator typed the OpenAI-compatible suffix: it is tolerated, once.
    monkeypatch.setattr(ollama_tts_client, "resolve_ollama_url", lambda: address)
    monkeypatch.setattr(ollama_tts_client, "get_cached_ollama_voices", model_voices)
    client = OllamaTTSClient(model="phonon", timeout_seconds=5)
    client._http_client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return client


async def test_the_request_is_the_servers_own_and_names_a_voice_only_when_one_is_chosen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[str, dict[str, object]]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, content=SAMPLES)

    client = _client(monkeypatch, answer)
    try:
        # A control of another engine is never sent: the server refuses what it
        # does not support instead of ignoring it.
        named = await client.synthesize("Hello.", "Zoey", speed=1.4, voice_settings={"style": 1})
        own = await client.synthesize("Hello.", "default")
        unnamed = await client.synthesize("Hello.")
    finally:
        await client.close()

    assert named == own == unnamed == SAMPLES
    assert [url for url, _ in sent] == [f"{ROOT}/v1/audio/speech"] * 3
    assert sent[0][1] == {
        "model": "phonon",
        "input": "Hello.",
        "response_format": "pcm",
        "voice": "Zoey",
    }
    # The checkpoint's own voice is the absence of one.
    assert "voice" not in sent[1][1] and "voice" not in sent[2][1]


async def test_a_voice_of_another_model_is_never_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The slot's model changed and a person kept « Freya »: the server would answer 400."""
    named: list[object] = []
    listings: list[tuple[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        named.append(json.loads(request.content).get("voice"))
        return httpx.Response(200, content=SAMPLES)

    client = _client(monkeypatch, answer, listings=listings)
    try:
        with capture_logs() as logs:
            for voice in ("Freya", "Freya", "Easton"):
                assert await client.synthesize("Hello.", voice) == SAMPLES
    finally:
        await client.close()

    # The checkpoint's own voice speaks for the name the model does not list.
    assert named == [None, None, "Easton"]
    # The model's list is read once for the client's life, for ITS server and model.
    assert listings == [(ROOT, "phonon")]
    # Said once per name, by facts: which model, how many voices it names.
    [line] = [entry for entry in logs if entry["event"] == "ollama_tts_voice_not_of_model"]
    assert (line["model"], line["model_voices"]) == ("phonon", len(MODEL_VOICES))
    assert "Freya" not in repr(line)


async def test_a_list_nobody_could_read_leaves_the_name_to_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    named: list[object] = []
    listings: list[tuple[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        named.append(json.loads(request.content).get("voice"))
        return httpx.Response(200, content=SAMPLES)

    client = _client(monkeypatch, answer, voices=None, listings=listings)
    try:
        await client.synthesize("Hello.", "Freya")
        await client.synthesize("Hello.", "Freya")
    finally:
        await client.close()

    # Nothing proves the name wrong: it is sent, and the server decides.
    assert named == ["Freya", "Freya"]
    # A server that cannot say is not asked again before every line.
    assert len(listings) == 1


async def test_raw_samples_become_a_container_a_browser_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch, lambda _: httpx.Response(200, content=SAMPLES))
    try:
        audio = await client.synthesize("Hello.")
        wav = audio_for_mix(client, audio)
    finally:
        await client.close()

    assert mix_audio_format(client) == "wav"
    # A header LIA writes once the samples are all there: sizes it can state.
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    assert int.from_bytes(wav[24:28], "little") == OLLAMA_TTS_SAMPLE_RATE
    assert wav.endswith(SAMPLES)


async def test_a_long_text_is_spoken_piece_by_piece(monkeypatch: pytest.MonkeyPatch) -> None:
    inputs: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        inputs.append(json.loads(request.content)["input"])
        return httpx.Response(200, content=SAMPLES)

    sentence = "The quick brown fox jumps over the lazy dog. "
    text = sentence * 200
    client = _client(monkeypatch, answer)
    try:
        audio = await client.synthesize(text)
    finally:
        await client.close()

    assert len(inputs) > 1
    assert all(len(piece) <= OLLAMA_TTS_MAX_INPUT_CHARS for piece in inputs)
    # Cut at sentence ends, nothing lost, nothing said twice.
    assert all(piece.endswith(".") for piece in inputs)
    assert " ".join(inputs) == text.strip()
    assert audio == SAMPLES * len(inputs)


async def test_a_stray_byte_never_shifts_the_samples_that_follow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pieces join end to end: half a sample would turn every later one into noise."""
    text = "The quick brown fox jumps over the lazy dog. " * 200
    client = _client(monkeypatch, lambda _: httpx.Response(200, content=SAMPLES + b"\x7f"))
    try:
        audio = await client.synthesize(text)
    finally:
        await client.close()

    assert len(audio) > len(SAMPLES) and audio == SAMPLES * (len(audio) // len(SAMPLES))


def test_a_text_with_no_place_to_breathe_is_still_cut_under_the_bound() -> None:
    unbroken = "x" * 10_000
    pieces = spoken_pieces(unbroken, limit=4096)
    assert [len(piece) for piece in pieces] == [4096, 4096, 1808]
    assert "".join(pieces) == unbroken
    # A blank is preferred to the middle of a word; a short text is left whole.
    assert spoken_pieces("alpha beta gamma", limit=11) == ["alpha beta", "gamma"]
    assert spoken_pieces("  short  ") == ["short"]
    assert spoken_pieces("   ") == []


@pytest.mark.parametrize(
    ("status", "kind", "message"),
    [
        # Measured on 0.40.16: a model never pulled, then a model that cannot speak.
        (404, "not_found_error", 'model "phonon" not found, try pulling it first'),
        (400, "invalid_request_error", '"qwen" does not support speech'),
    ],
)
async def test_a_refusal_is_its_status_and_its_cause_never_the_servers_words(
    monkeypatch: pytest.MonkeyPatch, status: int, kind: str, message: str
) -> None:
    body = {"error": {"message": message, "type": kind, "param": None, "code": None}}
    client = _client(monkeypatch, lambda _: httpx.Response(status, json=body))
    try:
        with capture_logs() as logs, pytest.raises(TTSProviderError) as caught:
            await client.synthesize("Hello.")
    finally:
        await client.close()

    error = caught.value
    assert error.code == "provider_http_error"
    assert error.details == {"status_code": status, "vendor_code": kind}
    assert message not in str(error)
    [line] = [entry for entry in logs if entry["event"] == "ollama_tts_http_error"]
    assert (line["status_code"], line["vendor_code"]) == (status, kind)
    assert message not in repr(line)


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (httpx.ConnectError("refused"), "provider_network_error"),
        (httpx.ReadTimeout("slow"), "provider_timeout"),
    ],
)
async def test_a_server_that_does_not_answer_is_said_by_its_kind(
    monkeypatch: pytest.MonkeyPatch, failure: Exception, code: str
) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        raise failure

    client = _client(monkeypatch, answer)
    try:
        with pytest.raises(TTSProviderError) as caught:
            await client.synthesize("Hello.")
    finally:
        await client.close()
    assert caught.value.code == code


async def test_a_mistyped_address_is_a_server_that_cannot_be_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A port that is no number raises outside httpx's own error family."""
    client = _client(
        monkeypatch,
        lambda _: httpx.Response(200, content=SAMPLES),
        address="http://ollama.test:port",
    )
    try:
        with pytest.raises(TTSProviderError) as caught:
            await client.synthesize("Hello.")
    finally:
        await client.close()
    assert caught.value.code == "provider_network_error"
    assert caught.value.details == {"exception_type": "InvalidURL"}


async def test_an_answer_with_no_sample_is_no_speech(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, lambda _: httpx.Response(200, content=b""))
    try:
        with pytest.raises(TTSProviderError) as caught:
            await client.synthesize("Hello.")
    finally:
        await client.close()
    assert caught.value.code == "provider_invalid_response"


def test_no_address_no_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama_tts_client, "resolve_ollama_url", lambda: None)
    with pytest.raises(TTSProviderError) as caught:
        OllamaTTSClient(model="phonon")
    assert caught.value.code == "address_missing"
