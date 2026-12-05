"""Browser inputs must be actual callback/accountant outputs, not richer inventions."""

import json
from pathlib import Path

import pytest

from tests.helpers.debug_execution import captured_execution, normalized

pytestmark = pytest.mark.unit


async def test_real_graph_matches_the_browser_execution_fixture() -> None:
    fixture = Path(__file__).parents[3] / "fixtures" / "debug_execution.json"
    assert normalized(await captured_execution()) == json.loads(fixture.read_text(encoding="utf-8"))
