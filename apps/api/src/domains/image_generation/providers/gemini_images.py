"""Gemini image client: Nano Banana through the Interactions API (ADR-305).

Shapes MEASURED on 2026-11-18 against the live API (``gemini-nano-banana-2.1``),
not read from a page:

- ``POST /v1beta/interactions`` (``Api-Revision`` as the vendor's examples send it)
  with the instruction and an edit's reference image as ``input`` blocks, and the
  size as ``response_format.aspect_ratio`` and ``.image_size`` — the family's table
  (``families.GEMINI_IMAGE_SIZES``);
- the image comes back base64 in a ``model_output`` step, as JPEG: the only output
  format the API takes (``image/png`` is a 400), so it is returned as JPEG and
  ``encoding.py`` writes the person's format once;
- the usage reports the image tokens beside the input and the thinking, which the
  vendor bills as tokens on top of the image — returned as
  :class:`ImageTokenUsage`, recorded by the billing door.

``store`` is false: by default the API keeps every interaction 55 days (paid tier)
for a server-side state an image request never reads back.

One request, never sent again (ADR-221: a billed generation is not relaunched); a
4K answer weighs ~23 MB of JSON, so it is read off the event loop.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from typing import Any, NamedTuple

import httpx

from src.core.constants import (
    GEMINI_API_BASE_URL,
    GEMINI_INTERACTIONS_API_REVISION,
    IMAGE_GENERATION_LLM_TYPE,
)
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.image_generation.families import GEMINI_IMAGE_SIZES
from src.domains.image_generation.providers.base import (
    PNG_SIGNATURE,
    ImageDeliveryError,
    ImageGenerationClient,
    ImageGenerationError,
    ImageResult,
    ImageTokenUsage,
    SourceImage,
    log_provider_call,
)
from src.domains.image_generation.providers.keys import require_provider_key
from src.domains.image_generation.sizing import ImageSize
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = get_logger(__name__)

_PROVIDER = "gemini"
_INTERACTIONS_PATH = "/interactions"
#: The leading bytes of each type an answer may carry, checked before it is trusted.
_SIGNATURES: dict[str, bytes] = {"image/jpeg": b"\xff\xd8\xff", "image/png": PNG_SIGNATURE}
#: A vendor code worth carrying is a bounded identifier, never prose (ADR-317).
_VENDOR_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_VENDOR_STATUS = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
#: How much of a vendor's refusal reaches the model (never a log).
_MESSAGE_LIMIT = 300


class _Answer(NamedTuple):
    """The usable part of a successful answer."""

    data: bytes
    mime_type: str
    token_usage: ImageTokenUsage | None


class GeminiImageClient(ImageGenerationClient):
    """Gemini image models through the Interactions API."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        """Bind the client to the deployment's Gemini key.

        Args:
            transport: An httpx transport (tests). Closed by :meth:`aclose`.

        Raises:
            ImageProviderNotConfiguredError: When no Gemini key is configured —
                raised before any transport is opened.
        """
        api_key = require_provider_key(_PROVIDER)
        self._http = httpx.AsyncClient(
            verify=shared_http1_tls_context(),
            base_url=GEMINI_API_BASE_URL,
            timeout=llm_call_timeout_seconds(IMAGE_GENERATION_LLM_TYPE),
            transport=transport,
            headers={
                "x-goog-api-key": api_key,
                "Api-Revision": GEMINI_INTERACTIONS_API_REVISION,
                "Content-Type": "application/json",
            },
        )

    async def generate(self, *, prompt: str, model: str, quality: str, size: str) -> ImageResult:
        """Generate one image (text to image).

        Args:
            prompt: What to draw.
            model: A Gemini image model.
            quality: The family's one quality; not a vendor parameter.
            size: A size of the family's table.

        Returns:
            The vendor's image and the tokens it billed beside it.

        Raises:
            ImageGenerationError: When no usable image comes back.
        """
        return await self._interact("generate", model=model, size=size, prompt=prompt, source=None)

    async def edit(
        self, *, prompt: str, source: SourceImage, model: str, quality: str, size: str
    ) -> ImageResult:
        """Produce one image from a reference image and an instruction.

        Args:
            prompt: The modification to make.
            source: The reference image, fitted within the output size.
            model: A Gemini image model.
            quality: The family's one quality; not a vendor parameter.
            size: The output size.

        Returns:
            The vendor's image and the tokens it billed beside it.

        Raises:
            ImageGenerationError: When no usable image comes back.
        """
        return await self._interact("edit", model=model, size=size, prompt=prompt, source=source)

    async def aclose(self) -> None:
        """Close the HTTP transport."""
        await self._http.aclose()

    async def _interact(
        self,
        action: str,
        *,
        model: str,
        size: str,
        prompt: str,
        source: SourceImage | None,
    ) -> ImageResult:
        row = _table_row(size)
        # A reference image can weigh megabytes: encoded off the loop.
        content = await asyncio.to_thread(_request_body, model, row, prompt, source)
        response = await self._post(content)
        answer = await asyncio.to_thread(_read_answer, response.content, model)
        log_provider_call(
            provider=_PROVIDER,
            action=action,
            model=model,
            size=size,
            request_id=None,
            result_bytes=len(answer.data),
        )
        return ImageResult(
            data=answer.data,
            mime_type=answer.mime_type,
            model=model,
            provider=_PROVIDER,
            token_usage=answer.token_usage,
        )

    async def _post(self, content: bytes) -> httpx.Response:
        """Send the one request, translating every failure into the client contract."""
        try:
            response = await self._http.post(_INTERACTIONS_PATH, content=content)
        except httpx.TimeoutException as exc:
            raise ImageGenerationError("The vendor did not answer in time", timed_out=True) from exc
        except httpx.HTTPError as exc:
            raise ImageGenerationError("The vendor could not be reached") from exc
        if response.status_code >= 400:
            message, vendor_code = _refusal(response)
            raise ImageGenerationError(
                message, status_code=response.status_code, vendor_code=vendor_code
            )
        return response


def _table_row(size: str) -> tuple[str, str]:
    """The (aspect ratio, resolution) the vendor is asked for ``size``.

    Raises:
        ImageGenerationError: When the family's table holds no such size.
    """
    try:
        row = GEMINI_IMAGE_SIZES.get(ImageSize.parse(size))
    except ValueError:
        row = None
    if row is None:
        raise ImageGenerationError(f"Size {size} is not one the Gemini image models draw")
    return row


def _request_body(
    model: str, row: tuple[str, str], prompt: str, source: SourceImage | None
) -> bytes:
    """The request's JSON: the instruction, then an edit's reference image.

    Args:
        model: The configured image model.
        row: The (aspect ratio, resolution) of the requested size.
        prompt: What to draw, or the modification to make.
        source: An edit's reference image.

    Returns:
        The encoded body.
    """
    blocks: list[dict[str, str]] = [{"type": "text", "text": prompt}]
    if source is not None:
        blocks.append(
            {
                "type": "image",
                "mime_type": source.mime_type,
                "data": base64.b64encode(source.data).decode("ascii"),
            }
        )
    aspect_ratio, image_size = row
    body = {
        "model": model,
        "store": False,
        "input": blocks,
        "response_format": {
            "type": "image",
            "aspect_ratio": aspect_ratio,
            "image_size": image_size,
        },
    }
    return json.dumps(body).encode("utf-8")


def _refusal(response: httpx.Response) -> tuple[str, str | None]:
    """The vendor's refusal as (message for the model, bounded code for the logs).

    Two shapes name it: ``error.status`` (``RESOURCE_EXHAUSTED``) and ``error.code``
    (``invalid_request``, what the Interactions API answered on 2026-11-18).
    """
    try:
        payload = response.json()
    except ValueError:
        return f"Gemini refused the request (HTTP {response.status_code})", None
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return f"Gemini refused the request (HTTP {response.status_code})", None
    message = str(error.get("message") or f"HTTP {response.status_code}")[:_MESSAGE_LIMIT]
    for key, pattern in (("status", _VENDOR_STATUS), ("code", _VENDOR_CODE)):
        value = error.get(key)
        if isinstance(value, str) and pattern.fullmatch(value):
            return message, value
    return message, None


def _read_answer(content: bytes, model: str) -> _Answer:
    """Parse a successful answer (CPU-heavy at 4K: call off the loop).

    Raises:
        ImageGenerationError: When the answer is unreadable or carries no image —
            with the tokens the vendor reported, a model that thought and drew
            nothing being billed for its thinking.
        ImageDeliveryError: When an image came back but cannot be used.
    """
    try:
        payload = json.loads(content)
    except ValueError as exc:
        raise ImageGenerationError("Gemini answered with a body that is not JSON") from exc
    if not isinstance(payload, dict):
        raise ImageGenerationError("Gemini answered with a JSON body that is not an object")
    usage = _token_usage(payload.get("usage"), model)
    block = _last_image_block(payload)
    if block is None:
        status = payload.get("status")
        raise ImageGenerationError(
            "Gemini drew no image",
            vendor_code=(
                status if isinstance(status, str) and _VENDOR_CODE.fullmatch(status) else None
            ),
            token_usage=usage,
        )
    mime_type = block.get("mime_type")
    signature = _SIGNATURES.get(mime_type) if isinstance(mime_type, str) else None
    try:
        data = base64.b64decode(str(block.get("data")), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageDeliveryError("Gemini's image data is not base64", token_usage=usage) from exc
    if signature is None or not isinstance(mime_type, str) or not data.startswith(signature):
        raise ImageDeliveryError(
            f"Gemini's image is not the {mime_type!r} it declares", token_usage=usage
        )
    return _Answer(data=data, mime_type=mime_type, token_usage=usage)


def _last_image_block(payload: dict[str, Any]) -> dict[str, Any] | None:
    """The last image of the answer's output steps — the image it ends on."""
    found: dict[str, Any] | None = None
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "image":
                found = block
    return found


def _count(value: object) -> int:
    """A token count as reported; anything else is no count."""
    return value if isinstance(value, int) and value > 0 else 0


def _token_usage(usage: object, model: str) -> ImageTokenUsage | None:
    """What the vendor bills as tokens: everything in, and out everything but the image.

    The output's image tokens are priced per image; the rest of the output and the
    thinking are billed at the text rate. Without the per-modality breakdown the
    output cannot be split, so it is all taken for the image — the image is never
    billed twice — and said.
    """
    if not isinstance(usage, dict):
        logger.warning("gemini_image_usage_missing", model=model)
        return None
    output = _count(usage.get("total_output_tokens"))
    breakdown = usage.get("output_tokens_by_modality")
    if isinstance(breakdown, list):
        image = sum(
            _count(entry.get("tokens"))
            for entry in breakdown
            if isinstance(entry, dict) and entry.get("modality") == "image"
        )
    else:
        logger.warning("gemini_image_usage_unbroken", model=model, output_tokens=output)
        image = output
    return ImageTokenUsage(
        input_tokens=_count(usage.get("total_input_tokens")),
        output_tokens=max(output - image, 0) + _count(usage.get("total_thought_tokens")),
    )


__all__ = ["GeminiImageClient"]
