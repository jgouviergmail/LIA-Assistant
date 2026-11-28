"""The Gemini image client against a mocked Interactions API (ADR-305).

The answers are the shapes MEASURED on 2026-11-18 against gemini-nano-banana-2.1:
a ``thought`` step, then a ``model_output`` step holding the base64 JPEG, and a
usage that reports the image tokens beside the input and the thinking.
"""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from PIL import Image
from structlog.testing import capture_logs

from src.core.constants import GEMINI_INTERACTIONS_API_REVISION
from src.domains.image_generation.providers.base import (
    ImageDeliveryError,
    ImageGenerationError,
    ImageProviderNotConfiguredError,
    ImageTokenUsage,
    SourceImage,
)
from src.domains.image_generation.providers.gemini_images import GeminiImageClient

pytestmark = pytest.mark.unit

_KEY = "src.domains.image_generation.providers.keys._require_api_key"
_MODEL = "gemini-nano-banana-2.1"


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 40, 40)).save(buffer, format="JPEG")
    return buffer.getvalue()


_JPEG = _jpeg()

#: The 1K generation measured on 2026-11-18: 17 tokens in, 1,382 out of which the
#: image is 1,120, and 756 of thinking — 262 + 756 billed as text.
_USAGE: dict[str, Any] = {
    "total_tokens": 2155,
    "total_input_tokens": 17,
    "input_tokens_by_modality": [{"modality": "text", "tokens": 17}],
    "total_cached_tokens": 0,
    "total_output_tokens": 1382,
    "output_tokens_by_modality": [{"modality": "image", "tokens": 1120}],
    "total_tool_use_tokens": 0,
    "total_thought_tokens": 756,
}
_TOKENS = ImageTokenUsage(input_tokens=17, output_tokens=262 + 756)


def _image_block(data: bytes = _JPEG, mime_type: str = "image/jpeg") -> dict[str, str]:
    return {"type": "image", "mime_type": mime_type, "data": base64.b64encode(data).decode()}


def _answer(
    *blocks: dict[str, str], status: str = "completed", usage: Any = None
) -> dict[str, Any]:
    return {
        "status": status,
        "usage": _USAGE if usage is None else usage,
        "steps": [
            {"type": "thought", "signature": "c2lnbmF0dXJl"},
            {"type": "model_output", "content": list(blocks or (_image_block(),))},
        ],
        "object": "interaction",
        "model": _MODEL,
    }


class _Vendor:
    """A mocked Interactions endpoint that records each request."""

    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)

    def body(self, index: int = 0) -> dict[str, Any]:
        loaded = json.loads(self.requests[index].content)
        assert isinstance(loaded, dict)
        return loaded


def _answering(payload: Any, status_code: int = 200) -> _Vendor:
    return _Vendor(lambda _request: httpx.Response(status_code, json=payload))


def _client(vendor: _Vendor | Callable[[httpx.Request], httpx.Response]) -> GeminiImageClient:
    with patch(_KEY, return_value="gm-test"):
        return GeminiImageClient(transport=httpx.MockTransport(vendor))


async def _generate(vendor: _Vendor, size: str = "1264x848") -> Any:
    async with _client(vendor) as client:
        return await client.generate(prompt="a teapot", model=_MODEL, quality="standard", size=size)


class TestTheRequest:
    async def test_a_generation_asks_the_table_s_ratio_and_resolution_and_keeps_nothing(
        self,
    ) -> None:
        vendor = _answering(_answer())

        await _generate(vendor, size="1264x848")

        (request,) = vendor.requests
        assert request.method == "POST"
        assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/interactions"
        assert request.headers["x-goog-api-key"] == "gm-test"
        assert request.headers["api-revision"] == GEMINI_INTERACTIONS_API_REVISION
        assert request.headers["content-type"] == "application/json"
        # ``store`` false: by default the API keeps an interaction 55 days.
        assert vendor.body() == {
            "model": _MODEL,
            "store": False,
            "input": [{"type": "text", "text": "a teapot"}],
            "response_format": {"type": "image", "aspect_ratio": "3:2", "image_size": "1K"},
        }

    @pytest.mark.parametrize(
        ("size", "ratio", "resolution"),
        [("2048x2048", "1:1", "2K"), ("3392x5056", "2:3", "4K"), ("6336x2688", "21:9", "4K")],
    )
    async def test_every_size_travels_as_its_table_row(
        self, size: str, ratio: str, resolution: str
    ) -> None:
        vendor = _answering(_answer())

        await _generate(vendor, size=size)

        assert vendor.body()["response_format"] == {
            "type": "image",
            "aspect_ratio": ratio,
            "image_size": resolution,
        }

    async def test_an_edit_sends_its_reference_image_after_the_instruction(self) -> None:
        vendor = _answering(_answer())
        source = SourceImage(data=b"\x89PNG\r\n\x1a\nsource", mime_type="image/png")

        async with _client(vendor) as client:
            await client.edit(
                prompt="make it blue",
                source=source,
                model=_MODEL,
                quality="standard",
                size="1024x1024",
            )

        assert vendor.body()["input"] == [
            {"type": "text", "text": "make it blue"},
            {
                "type": "image",
                "mime_type": "image/png",
                "data": base64.b64encode(source.data).decode(),
            },
        ]

    async def test_a_size_the_vendor_does_not_draw_is_refused_before_any_request(self) -> None:
        vendor = _answering(_answer())

        with pytest.raises(ImageGenerationError, match="1536x1024"):
            await _generate(vendor, size="1536x1024")

        assert vendor.requests == []

    def test_a_missing_key_opens_nothing(self) -> None:
        with patch(_KEY, return_value="NOT_CONFIGURED"):
            with pytest.raises(ImageProviderNotConfiguredError):
                GeminiImageClient()


class TestTheAnswer:
    async def test_the_vendor_jpeg_comes_back_with_the_tokens_it_billed(self) -> None:
        result = await _generate(_answering(_answer()))

        assert (result.data, result.mime_type) == (_JPEG, "image/jpeg")
        assert (result.model, result.provider) == (_MODEL, "gemini")
        assert result.token_usage == _TOKENS

    async def test_the_last_image_of_the_answer_is_the_one_kept(self) -> None:
        first = _image_block(_jpeg())
        last = _image_block(b"\x89PNG\r\n\x1a\nlast", "image/png")

        result = await _generate(_answering(_answer(first, last)))

        assert (result.data, result.mime_type) == (b"\x89PNG\r\n\x1a\nlast", "image/png")

    async def test_an_answer_without_the_image_breakdown_bills_no_image_token_as_text(
        self,
    ) -> None:
        """Without the breakdown the output cannot be split: the image is billed per
        image, and only the thinking as tokens — never the image twice."""
        usage = {key: value for key, value in _USAGE.items() if key != "output_tokens_by_modality"}

        with capture_logs() as logs:
            result = await _generate(_answering(_answer(usage=usage)))

        assert result.token_usage == ImageTokenUsage(input_tokens=17, output_tokens=756)
        assert "gemini_image_usage_unbroken" in [entry["event"] for entry in logs]

    async def test_an_answer_without_usage_bills_no_tokens_and_says_so(self) -> None:
        payload = _answer()
        del payload["usage"]

        with capture_logs() as logs:
            result = await _generate(_answering(payload))

        assert result.token_usage is None
        assert "gemini_image_usage_missing" in [entry["event"] for entry in logs]


class TestTheFailures:
    @pytest.mark.parametrize(
        ("status_code", "error", "vendor_code"),
        [
            (400, {"code": "invalid_request", "message": "bad field"}, "invalid_request"),
            (429, {"status": "RESOURCE_EXHAUSTED", "message": "quota"}, "RESOURCE_EXHAUSTED"),
            (503, {"code": "Some prose, not a code", "message": "down"}, None),
        ],
    )
    async def test_a_refusal_carries_its_status_and_a_bounded_code(
        self, status_code: int, error: dict[str, str], vendor_code: str | None
    ) -> None:
        with pytest.raises(ImageGenerationError) as raised:
            await _generate(_answering({"error": error}, status_code))

        assert not isinstance(raised.value, ImageDeliveryError)
        assert (raised.value.status_code, raised.value.vendor_code) == (status_code, vendor_code)
        assert raised.value.token_usage is None

    async def test_a_timeout_is_said_and_never_sent_again(self) -> None:
        def slow(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("slow", request=request)

        vendor = _Vendor(slow)
        with pytest.raises(ImageGenerationError) as raised:
            await _generate(vendor)

        assert raised.value.timed_out is True
        assert len(vendor.requests) == 1

    async def test_an_unreachable_vendor_is_said(self) -> None:
        def unreachable(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        with pytest.raises(ImageGenerationError) as raised:
            await _generate(_Vendor(unreachable))

        assert raised.value.timed_out is False and raised.value.status_code is None

    async def test_an_answer_that_thought_but_drew_nothing_reports_its_tokens(self) -> None:
        """Not a delivery failure: no image was produced, but the thinking was billed."""
        payload = _answer(status="failed")
        payload["steps"] = [{"type": "thought", "signature": "c2ln"}]

        with pytest.raises(ImageGenerationError) as raised:
            await _generate(_answering(payload))

        assert not isinstance(raised.value, ImageDeliveryError)
        assert raised.value.vendor_code == "failed"
        assert raised.value.token_usage == _TOKENS

    async def test_an_image_outside_the_model_s_output_is_never_its_result(self) -> None:
        """An edit whose model drew nothing must not hand the person back their own
        image: only a ``model_output`` step is the model's — never an echoed input."""
        payload = _answer(status="failed")
        payload["steps"] = [
            {"type": "user_input", "content": [{"type": "text", "text": "x"}, _image_block()]},
            {"type": "thought", "signature": "c2ln", "content": [_image_block()]},
        ]
        source = SourceImage(data=_JPEG, mime_type="image/jpeg")

        with pytest.raises(ImageGenerationError) as raised:
            async with _client(_answering(payload)) as client:
                await client.edit(
                    prompt="x", source=source, model=_MODEL, quality="standard", size="1024x1024"
                )

        assert not isinstance(raised.value, ImageDeliveryError)
        assert raised.value.token_usage == _TOKENS

    @pytest.mark.parametrize(
        "block",
        [
            {"type": "image", "mime_type": "image/jpeg", "data": "not base64 !!"},
            _image_block(b"not a jpeg at all"),
            _image_block(_JPEG, "image/webp"),
        ],
    )
    async def test_an_image_that_cannot_be_used_is_a_billed_delivery_failure(
        self, block: dict[str, str]
    ) -> None:
        with pytest.raises(ImageDeliveryError) as raised:
            await _generate(_answering(_answer(block)))

        assert raised.value.token_usage == _TOKENS

    async def test_an_answer_that_is_not_json_is_a_plain_failure(self) -> None:
        vendor = _Vendor(lambda _request: httpx.Response(200, content=b"<html>proxy</html>"))

        with pytest.raises(ImageGenerationError) as raised:
            await _generate(vendor)

        assert not isinstance(raised.value, ImageDeliveryError)
        assert raised.value.token_usage is None


class TestTheTransport:
    async def test_the_client_closes_its_transport(self) -> None:
        closed: list[bool] = []

        class _Transport(httpx.MockTransport):
            async def aclose(self) -> None:
                closed.append(True)

        with patch(_KEY, return_value="gm-test"):
            client = GeminiImageClient(transport=_Transport(_answering(_answer())))
        await client.aclose()

        assert closed == [True]
