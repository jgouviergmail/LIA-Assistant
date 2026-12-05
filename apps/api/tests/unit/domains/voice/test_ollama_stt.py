"""The instance's Ollama server listens (ADR-267 amendment 2026-12-04).

The server is replaced by a transport answering as a 0.40.16 one does — its
route, its fields and its error envelope were measured on a real server, its
answers read in its public source (``{"text", "duration", "segments"}`` for
``verbose_json``): a model that takes audio could not be run where this was
written.

What must hold:

- the request is Ollama's own: a WAV, the slot's model, the answer that carries
  the audio's length — and no key, which the server has none of;
- a recording is sent in blocks, each a WAV, and what the server heard in a
  block is placed where that block starts;
- a refusal and an answer LIA cannot read travel by their facts: the words are
  the person's.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.constants import OLLAMA_STT_BLOCK_SECONDS
from src.domains.voice.stt import ollama_stt
from src.domains.voice.stt.exceptions import STTProviderError
from src.domains.voice.stt.ollama_stt import OllamaSttService
from src.infrastructure.media.ffmpeg import FfmpegError

pytestmark = pytest.mark.unit

ROOT = "http://ollama.test:11434"
#: One second of silence at 16 kHz, as the voice mode buffers it.
SECOND = b"\x00\x00" * 16000
SAID = "the words of the person, quoted back"


def _route(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[httpx.Request], httpx.Response]
) -> None:
    real_client = httpx.AsyncClient

    def _factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.setdefault("transport", httpx.MockTransport(answer))
        return real_client(*args, **kwargs)

    monkeypatch.setattr(ollama_stt.httpx, "AsyncClient", _factory)


def _fields(request: httpx.Request) -> dict[str, str]:
    """The text fields of a multipart request."""
    body = request.content.decode("latin-1")
    return dict(re.findall(r'name="(\w+)"\r\n\r\n([^\r]*)\r\n', body))


def _service() -> OllamaSttService:
    # The operator typed the OpenAI-compatible suffix: tolerated, once.
    return OllamaSttService(address=f"{ROOT}/v1", model="voxtral", timeout_seconds=5)


async def test_a_clip_is_sent_as_a_wav_to_the_servers_own_door_with_no_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200, json={"task": "transcribe", "text": "Bonjour", "duration": 1.0, "segments": []}
        )

    _route(monkeypatch, answer)

    result = await _service().transcribe_pcm_int16_async(SECOND, sample_rate=16000, language="fr")

    [request] = seen
    assert str(request.url) == f"{ROOT}/v1/audio/transcriptions"
    assert "authorization" not in request.headers
    assert _fields(request) == {
        "model": "voxtral",
        "response_format": "verbose_json",
        "language": "fr",
    }
    # The file part is a WAV: the server takes nothing else.
    assert b'filename="audio.wav"' in request.content and b"RIFF" in request.content
    assert (result.text, result.audio_duration_seconds, result.language_code) == (
        "Bonjour",
        1.0,
        "fr",
    )


async def test_a_language_the_product_does_not_speak_is_left_to_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(_fields(request))
        # No duration stated: the length is the clip's own.
        return httpx.Response(200, json={"text": "Olá", "language": "pt"})

    _route(monkeypatch, answer)

    result = await _service().transcribe_pcm_int16_async(SECOND * 2, language="pt-BR")

    assert "language" not in seen[0]
    assert (result.audio_duration_seconds, result.language_code) == (2.0, "pt")


@pytest.mark.parametrize(("stored", "hint"), [("zh-CN", "zh"), ("fr-FR", "fr"), ("EN", "en")])
async def test_a_stored_language_reaches_the_server_as_two_letters(
    monkeypatch: pytest.MonkeyPatch, stored: str, hint: str
) -> None:
    """An account's language is kept as ``zh-CN``: compared raw, it was never a hint."""
    seen: list[dict[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(_fields(request))
        return httpx.Response(200, json={"text": "ok", "duration": 1.0})

    _route(monkeypatch, answer)
    await _service().transcribe_pcm_int16_async(SECOND, language=stored)
    assert seen[0]["language"] == hint


async def test_nothing_recorded_asks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        raise AssertionError("an empty clip was sent")

    _route(monkeypatch, answer)
    result = await _service().transcribe_pcm_int16_async(b"")
    assert (result.text, result.audio_duration_seconds) == ("", 0.0)


async def test_a_recording_is_heard_block_by_block_each_placed_where_it_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoded: list[str] = []

    async def probe(path: Path, *, timeout_s: float) -> float:
        return OLLAMA_STT_BLOCK_SECONDS + 30.0  # a second block of thirty seconds

    async def ffmpeg(
        args: list[str], *, timeout_s: float, input_bytes: bytes | None = None
    ) -> bytes:
        offset = args[args.index("-ss") + 1]
        decoded.append(offset)
        return SECOND * (3 if offset == "0.000" else 1)

    answers = iter(
        [
            {
                "text": " First block. ",
                "duration": 3.0,
                "language": "fr",
                "segments": [{"id": 0, "start": 0.5, "end": 2.5, "text": " First block. "}],
            },
            {
                "text": "Second block.",
                "duration": 1.0,
                "segments": [{"id": 0, "start": 0.0, "end": 1.0, "text": "Second block."}, "junk"],
            },
        ]
    )
    monkeypatch.setattr(ollama_stt, "probe_duration", probe)
    monkeypatch.setattr(ollama_stt, "run_ffmpeg", ffmpeg)
    _route(monkeypatch, lambda _: httpx.Response(200, json=next(answers)))

    result = await _service().transcribe_file_async(
        "/meetings/a.opus", "audio/ogg", diarize=True, language=None, timeout_seconds=30
    )

    assert decoded == ["0.000", f"{OLLAMA_STT_BLOCK_SECONDS:.3f}"]
    assert result.text == "First block. Second block."
    # A piece of the second block starts where that block starts.
    assert [(word.text, word.start, word.end) for word in result.words] == [
        ("First block.", 0.5, 2.5),
        ("Second block.", float(OLLAMA_STT_BLOCK_SECONDS), OLLAMA_STT_BLOCK_SECONDS + 1.0),
    ]
    # The seconds heard, the language the model found, and never a speaker.
    assert (result.audio_duration_seconds, result.language_code) == (4.0, "fr")
    assert result.diarized is False and all(word.speaker is None for word in result.words)


@pytest.mark.parametrize("untimed", [None, [], 7, {"0": "x"}])
async def test_words_with_no_timed_piece_still_reach_the_timed_transcript(
    monkeypatch: pytest.MonkeyPatch, untimed: object
) -> None:
    """The turns are built from the timed entries as soon as one block carries any:
    a block answered as text alone would vanish from the minutes."""

    async def probe(path: Path, *, timeout_s: float) -> float:
        return OLLAMA_STT_BLOCK_SECONDS + 2.0

    async def ffmpeg(
        args: list[str], *, timeout_s: float, input_bytes: bytes | None = None
    ) -> bytes:
        return SECOND * 2

    answers = iter(
        [
            {
                "text": "First block.",
                "segments": [{"start": 0.0, "end": 2.0, "text": "First block."}],
            },
            {"text": " Second block. ", "segments": untimed},
        ]
    )
    monkeypatch.setattr(ollama_stt, "probe_duration", probe)
    monkeypatch.setattr(ollama_stt, "run_ffmpeg", ffmpeg)
    _route(monkeypatch, lambda _: httpx.Response(200, json=next(answers)))

    result = await _service().transcribe_file_async(
        "/meetings/a.opus", "audio/ogg", diarize=False, language="fr", timeout_seconds=30
    )

    # The whole block stands for its words: where it starts, as long as it lasts.
    start = float(OLLAMA_STT_BLOCK_SECONDS)
    assert [(word.text, word.start, word.end) for word in result.words] == [
        ("First block.", 0.0, 2.0),
        ("Second block.", start, start + 2.0),
    ]


async def test_a_recording_nothing_decodes_is_said_by_its_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def probe(path: Path, *, timeout_s: float) -> float:
        raise FfmpegError("moov atom not found: /meetings/secret-name.m4a", kind="failed")

    monkeypatch.setattr(ollama_stt, "probe_duration", probe)
    with pytest.raises(STTProviderError) as caught:
        await _service().transcribe_file_async(
            "/meetings/secret-name.m4a",
            "audio/mp4",
            diarize=False,
            language="fr",
            timeout_seconds=5,
        )
    assert caught.value.code == "provider_http_error"
    assert "secret-name" not in str(caught.value) and "(failed)" in str(caught.value)


@pytest.mark.parametrize(
    ("status", "kind", "code"),
    [
        (404, "not_found_error", "provider_http_error"),
        (400, "invalid_request_error", "provider_http_error"),
        (413, "invalid_request_error", "provider_file_too_large"),
    ],
)
async def test_a_refusal_is_its_status_and_its_cause_never_what_was_said(
    monkeypatch: pytest.MonkeyPatch, status: int, kind: str, code: str
) -> None:
    body = {"error": {"message": SAID, "type": kind, "param": None, "code": None}}
    _route(monkeypatch, lambda _: httpx.Response(status, json=body))

    with capture_logs() as logs, pytest.raises(STTProviderError) as caught:
        await _service().transcribe_pcm_int16_async(SECOND)

    assert caught.value.code == code
    assert caught.value.details == {"status_code": status, "vendor_code": kind}
    assert SAID not in str(caught.value) and SAID not in json.dumps(logs, default=str)


async def test_an_answer_with_no_text_travels_by_its_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _route(monkeypatch, lambda _: httpx.Response(200, json={"transcript": SAID}))
    with pytest.raises(STTProviderError) as caught:
        await _service().transcribe_pcm_int16_async(SECOND)
    assert caught.value.code == "provider_invalid_response"
    assert SAID not in str(caught.value) and SAID not in repr(caught.value.details)


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (httpx.ReadTimeout("slow"), "provider_timeout"),
        (httpx.ConnectError("refused"), "provider_http_error"),
        # A mistyped address (a port that is no number): outside httpx's own family.
        (httpx.InvalidURL("Invalid port: 'port'"), "provider_http_error"),
    ],
)
async def test_a_server_that_does_not_answer_is_classified(
    monkeypatch: pytest.MonkeyPatch, failure: Exception, code: str
) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        raise failure

    _route(monkeypatch, answer)
    with pytest.raises(STTProviderError) as caught:
        await _service().transcribe_pcm_int16_async(SECOND)
    assert caught.value.code == code


@pytest.mark.parametrize("address", ["", "   "])
def test_no_address_no_service(address: str) -> None:
    with pytest.raises(STTProviderError) as caught:
        OllamaSttService(address=address, model="voxtral")
    assert caught.value.code == "ollama_address_missing"
