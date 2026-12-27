"""Guard: what a model reads of a tool gives a date's FORMAT, never a whole date.

A whole date in a parameter's words is copied. Measured 2026-12-25 on real plans: asked for a
reminder « tomorrow at 9 » about records of 2025, the planner wrote the year of the example
(``e.g., 2025-12-29T10:00:00``) nine times in ten, and three with the format alone. A manifest
is what the pipeline's planner reads, a tool's schema what the ReAct loop binds: both are held.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.tools.tool_registry import ensure_tools_loaded, get_all_tools
from tests.unit.domains.agents.registry.catalogue_flags import enable_every_catalogue_flag

pytestmark = pytest.mark.unit

#: A date and an hour, or a date shown as an example: what a call can take as it is.
_WHOLE_DATE = re.compile(r"(?:19|20)\d\d-\d\d-\d\d")
#: The day something was measured or decided is no example of a value.
_DATED_NOTE = re.compile(r"(?:measured|decision|decided|since)\W+(?:19|20)\d\d-\d\d-\d\d", re.I)


def _copiable(text: str) -> list[str]:
    return _WHOLE_DATE.findall(_DATED_NOTE.sub("", text))


def _manifest_words() -> Iterator[tuple[str, str]]:
    registry = AgentRegistry()
    initialize_catalogue(registry)
    for manifest in registry.list_tool_manifests():
        yield f"{manifest.name} (manifest)", manifest.description
        for parameter in manifest.parameters:
            yield f"{manifest.name}.{parameter.name} (manifest)", parameter.description


def _schema_words() -> Iterator[tuple[str, str]]:
    ensure_tools_loaded()
    for name, tool in get_all_tools().items():
        yield f"{name} (schema)", json.dumps(convert_to_openai_tool(tool), ensure_ascii=False)


def test_no_tool_shows_a_whole_date(monkeypatch: pytest.MonkeyPatch) -> None:
    enable_every_catalogue_flag(monkeypatch)
    words = [*_manifest_words(), *_schema_words()]
    assert len(words) > 700, "the catalogue or the tools were not read"

    shown = {where: dates for where, text in words if (dates := _copiable(text or ""))}

    assert (
        not shown
    ), f"A model copies a whole date it is shown. Write the format (YYYY-MM-DDTHH:MM:SS): {shown}"


@pytest.mark.parametrize(
    ("text", "copied"),
    [
        ("Start, local ISO, e.g. '2026-08-27T00:00:00'.", True),
        ("The day (2026-08-27).", True),
        ("Start, local ISO (YYYY-MM-DDTHH:MM:SS).", False),
        ("Measured 2026-09-06: without it, every interval drifts.", False),
    ],
)
def test_what_a_call_could_copy(text: str, copied: bool) -> None:
    assert bool(_copiable(text)) is copied
