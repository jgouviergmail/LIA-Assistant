"""What a toolkit's exposed tools declare of their answers (ADR-390 amendment 2026-12-12).

Composio's catalogue lists each tool's output (``output_parameters``), which its MCP
session never sends: the answer itself for some toolkits (AllTrails' trail search), the
envelope around it for others, the answer referenced in the declaration's definitions
(YouTube, Hacker News, LinkedIn) — both measured equal to the real answers once their
envelope is opened (2026-12-12). What names a field is kept with the server, read from the
listing each flow already makes — no call of its own — and read back through
``platforms.declared_output_schema`` when the server's tools are registered: a plan can then
pass a field of these answers, and the automatic mode keeps them in the pipeline.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from src.domains.connectors.clients.composio_models import ComposioTool
from src.domains.user_mcp.platforms import PLATFORMS, ManagedPlatform
from src.infrastructure.mcp.result_envelope import answer_schema


def declared_answers(tools: Sequence[ComposioTool], exposed: Sequence[str]) -> dict[str, Any]:
    """The answers the exposed tools' declarations describe, by tool.

    Args:
        tools: The toolkit's tools, as the vendor lists them.
        exposed: The slugs the server's session exposes.

    Returns:
        Each exposed tool's answer schema, for the tools whose declaration names a field.
    """
    envelope = PLATFORMS[ManagedPlatform.COMPOSIO].result_envelope
    chosen = set(exposed)
    answers: dict[str, Any] = {}
    for tool in tools:
        schema = answer_schema(tool.output_schema, envelope) if tool.slug in chosen else None
        if schema is not None:
            answers[tool.slug] = schema
    return answers
