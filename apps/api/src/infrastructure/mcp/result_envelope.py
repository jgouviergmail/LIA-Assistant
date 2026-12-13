"""A platform's result envelope, declared once and read in one place (ADR-413 amendment).

A platform managing personal MCP servers may wrap every tool's answer in an envelope of
its own: Composio sends ``{"successful": …, "data": …, "error": …, "log_id": …}``. Read as
the answer, the envelope hid each server's list one level down — a loop over three trails
iterated ONE wrapper and the server refused its empty ``trail_id``; a reference into a
search missed every field (measured on dev, 2026-12-11). The platform DECLARES its
envelope (``domains/user_mcp/platforms``) and the adapter reads the answer out of it
before anything reads the result: its items, the step's result, the loop's data block,
its media. The same declaration says where a refusal keeps its facts (``refusal_facts``)
and which part of a declared output describes the answer (``answer_schema``).

A server no platform manages declares none, and its answer is read as sent: the person's
own servers and a platform's never interfere, and the treatment is one — only a
declaration differs. A shape that is not the declared envelope is read as sent too, never
guessed at.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from src.infrastructure.mcp.json_schema import MAX_RESOLUTION_DEPTH, referenced_schema
from src.infrastructure.mcp.rate_limit import MCPToolExecutionError
from src.infrastructure.mcp.utils import MCPResultText


@dataclass(frozen=True, slots=True)
class ResultEnvelope:
    """Where a platform puts a tool's answer, its verdict and its error.

    Attributes:
        payload_key: The key holding the answer.
        verdict_key: The key holding the platform's success flag (a boolean).
        error_key: The key holding the platform's words when it reports a failure.
        status_key: The key, inside the answer's part of a refusal, holding the provider's
            HTTP status — a fact a log may keep (ADR-345); None when none is declared.
        request_id_key: The key holding the platform's request id, for its support — a
            bounded identifier, no content; None when none is declared.
    """

    payload_key: str
    verdict_key: str
    error_key: str
    status_key: str | None = None
    request_id_key: str | None = None


def open_envelope(raw_result: str, envelope: ResultEnvelope | None) -> str:
    """The answer a server sent, read out of its platform's declared envelope.

    Args:
        raw_result: The call's words as the pool returned them (a ``str``, or an
            ``MCPResultText`` carrying the content blocks and ``_meta`` beside them).
        envelope: The server's platform's envelope; None for a server no platform manages.

    Returns:
        ``raw_result`` itself when no envelope is declared, or when the words are not
        the declared envelope (another shape, or one wrapping no answer); otherwise the
        answer — its JSON text, or its text as such — carrying what the transport carried
        beside the words.

    Raises:
        MCPToolExecutionError: The envelope declares a failure — the same failure a
            server's own error result raises.
    """
    if envelope is None:
        return raw_result
    try:
        decoded = json.loads(raw_result)
    except ValueError, TypeError:
        return raw_result
    if not isinstance(decoded, dict) or not isinstance(decoded.get(envelope.verdict_key), bool):
        return raw_result
    if decoded[envelope.verdict_key] is False:
        raise MCPToolExecutionError(
            f"MCP tool error: {decoded.get(envelope.error_key) or ''}", server_text=raw_result
        )
    answer = decoded.get(envelope.payload_key)
    if answer is None:
        return raw_result
    words = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    if isinstance(raw_result, MCPResultText):
        return MCPResultText(
            words,
            text_content=raw_result.text_content,
            blocks=raw_result.blocks,
            meta=raw_result.meta,
        )
    return words


#: A request id a log may keep: an identifier, never words (ADR-345).
_REQUEST_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
#: The range of an HTTP status.
_STATUS_MIN, _STATUS_MAX = 100, 599


def refusal_facts(error: BaseException, envelope: ResultEnvelope | None) -> dict[str, int | str]:
    """The facts a log keeps of a server's refusal: the provider's status, the request id.

    Read where the server's platform declares them in its envelope, from the server's own
    words carried by the error — never from the error's message, and never the words
    themselves, which quote what the call carried (ADR-317, ADR-345).

    Args:
        error: What the call raised.
        envelope: The server's platform's envelope; None for the person's own server.

    Returns:
        ``vendor_status`` and ``vendor_request_id`` where declared and bounded; nothing else.
    """
    words = getattr(error, "server_text", None)
    if envelope is None or not isinstance(words, str):
        return {}
    try:
        decoded = json.loads(words)
    except ValueError, TypeError:
        return {}
    if not isinstance(decoded, dict) or envelope.verdict_key not in decoded:
        return {}
    facts: dict[str, int | str] = {}
    part = decoded.get(envelope.payload_key)
    status = (
        part.get(envelope.status_key) if envelope.status_key and isinstance(part, dict) else None
    )
    if (
        isinstance(status, int)
        and not isinstance(status, bool)
        and _STATUS_MIN <= status <= _STATUS_MAX
    ):
        facts["vendor_status"] = status
    request_id = decoded.get(envelope.request_id_key) if envelope.request_id_key else None
    if isinstance(request_id, str) and _REQUEST_ID.fullmatch(request_id):
        facts["vendor_request_id"] = request_id
    return facts


#: Where a JSON Schema keeps what its same-document references point into.
_DEFINITIONS = ("$defs", "definitions")


def _shape_of(node: object, root: dict[str, Any]) -> dict[str, Any] | None:
    """A schema node with its same-document references followed, a bounded number of
    times by the resolver every MCP schema reader uses; None when none reaches a shape."""
    for _ in range(MAX_RESOLUTION_DEPTH):
        if not isinstance(node, dict) or "$ref" not in node:
            break
        node = referenced_schema(node["$ref"], root)
    return node if isinstance(node, dict) and "$ref" not in node else None


def _names_fields(shape: dict[str, Any]) -> bool:
    """Whether a JSON Schema describes any field: an object's properties, a list's items."""
    properties = shape.get("properties")
    if isinstance(properties, dict) and properties:
        return True
    return isinstance(shape.get("items"), dict)


def answer_schema(declared: object, envelope: ResultEnvelope | None) -> dict[str, Any] | None:
    """What a declaration of a tool's output says of its ANSWER (ADR-390 amendment).

    A platform may declare the answer itself (AllTrails' trail search, measured equal to
    the real answer once its envelope is opened) or the envelope around it, the answer's
    part inline or referenced in the declaration's definitions (YouTube's search, measured
    equal too): the same declared envelope tells them apart. The answer's part is kept only
    when it names a field, with the declaration's definitions, so every nested reference
    still resolves for whoever reads it.

    Args:
        declared: A declaration of a tool's output: the platform catalogue's, or the
            ``outputSchema`` of a platform's server.
        envelope: The platform's envelope; None when it sends answers as they are.

    Returns:
        The answer's JSON Schema, or None when the declaration names no field of it.
    """
    if not isinstance(declared, dict):
        return None
    answer: object = declared
    properties = declared.get("properties")
    if (
        envelope is not None
        and isinstance(properties, dict)
        and envelope.payload_key in properties
        and envelope.verdict_key in properties
    ):
        answer = properties[envelope.payload_key]
    shape = _shape_of(answer, declared)
    if shape is None or not _names_fields(shape):
        return None
    definitions = {
        key: declared[key] for key in _DEFINITIONS if isinstance(declared.get(key), dict)
    }
    return {**shape, **definitions}
