"""What the writer of a browsing task is told (ADR-059 amendment (l), ADR-184).

Measured in production on 2026-12-11: asked to book a tennis court, the ReAct loop wrote the
browsing task « go to the final booking screen, but do NOT confirm the booking, type no
personal data and do not sign in ». The description it binds said nothing of what the browser
holds before an act, nor of the sign-in it does with the person's vault: guarding the person
on its own, the loop forbade the very acts the browser asks about, and no booking was tried.
"""

from __future__ import annotations

import pytest
from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from src.domains.agents.browser.catalogue_manifests import (
    BROWSER_TASK_DESCRIPTION,
    BROWSER_TASK_PARAMETER_DESCRIPTION,
    browser_task_catalogue_manifest,
)
from src.domains.agents.tools import browser_tools

pytestmark = pytest.mark.unit


def test_the_schema_the_loop_binds_says_what_the_manifest_says() -> None:
    """The loop binds the schema, the planner reads the manifest: one wording for both."""
    tool = browser_tools.browser_task_tool
    assert isinstance(tool, StructuredTool)
    assert tool.description == BROWSER_TASK_DESCRIPTION
    assert browser_task_catalogue_manifest.description == BROWSER_TASK_DESCRIPTION
    schema = tool.args_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    described = {name: field.description for name, field in schema.model_fields.items()}
    published = {
        parameter.name: parameter.description
        for parameter in browser_task_catalogue_manifest.parameters
    }
    assert published == {"task": BROWSER_TASK_PARAMETER_DESCRIPTION}
    assert described["task"] == BROWSER_TASK_PARAMETER_DESCRIPTION


class TestWhatTheTaskWriterIsTold:
    """What the browser enforces is published to whoever writes its task (ADR-184)."""

    def test_the_act_the_person_asked_for_goes_into_the_task(self) -> None:
        assert "the act included" in BROWSER_TASK_DESCRIPTION
        assert "the act included" in BROWSER_TASK_PARAMETER_DESCRIPTION
        assert "only the limits they set" in BROWSER_TASK_DESCRIPTION

    def test_the_browser_asks_before_an_act_that_carries_the_person(self) -> None:
        """What commits the person is what an act carries of them (``browser/stakes.py``)."""
        assert "carries something of the person" in BROWSER_TASK_DESCRIPTION
        assert "asks them before it happens" in BROWSER_TASK_DESCRIPTION
        assert "refuses it when nobody can be asked" in BROWSER_TASK_DESCRIPTION

    def test_the_example_act_passes_an_absolute_date(self) -> None:
        """ABSOLUTE DATES (``react_agent_prompt.txt``): a date reaches a tool as ISO 8601; the
        description's own example obeys the rule it sits beside."""
        examples = BROWSER_TASK_DESCRIPTION.rsplit("\n", 1)[1]
        assert examples.startswith("Examples:")
        assert "ISO 8601" in examples

    def test_the_sign_in_is_the_browser_s_with_the_person_s_vault(self) -> None:
        """ADR-419: LIA signs in with the login the person kept, once they allow it."""
        assert "kept in their vault" in BROWSER_TASK_DESCRIPTION

    def test_the_selector_still_embeds_the_summary_alone(self) -> None:
        """The semantic selector embeds a description's FIRST line
        (``SemanticToolSelector._extract_semantic_description``): what the writer must know
        starts on the next one, so choosing the browser is left as it was."""
        summary, rest = BROWSER_TASK_DESCRIPTION.split("\n", 1)
        assert summary.startswith("Execute a complete browsing task autonomously")
        assert "vault" not in summary
        assert "vault" in rest
