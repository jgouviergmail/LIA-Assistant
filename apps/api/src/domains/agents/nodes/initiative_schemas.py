"""Structured-output schemas of the Initiative node (ADR-062, Lot 1-A3).

Extracted from ``initiative_node.py`` (file-size ratchet — a logical file
never grows: extract instead). One-way dependency: the node imports these
schemas, never the reverse. ``initiative_node`` re-exports them so every
historical import path keeps working.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domains.agents.orchestration.plan_schemas import ParameterItem
from src.infrastructure.llm.output_schema import OutputSchema


class InitiativeAction(BaseModel):
    """A single read-only complementary action.

    Uses ``list[ParameterItem]`` for parameters to ensure OpenAI strict mode
    compatibility.
    ``dict[str, Any]`` is not allowed in strict JSON schema.
    """

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(description="Exact tool name from available tools")
    parameters: list[ParameterItem] = Field(
        default_factory=list,
        description="Tool parameters as name/value pairs",
    )
    rationale: str = Field(description="Why this adds concrete value (one sentence)")

    @model_validator(mode="before")
    @classmethod
    def _tool_named_in_name(cls, data: object) -> object:
        """Read ``name`` as ``tool_name`` when the action names its tool nowhere else.

        Measured 2026-11-08: the evaluator sometimes keys an action's tool with the
        parameters' own field name, and the strict schema then discarded the whole
        decision. An action can only name its tool, so the slip is mechanically
        repaired before validation; an action carrying both keys stays an error.

        Args:
            data: The raw action as the model wrote it.

        Returns:
            The action with its tool under ``tool_name``, otherwise unchanged.
        """
        if isinstance(data, dict) and "name" in data and "tool_name" not in data:
            return {"tool_name": data["name"], **{k: v for k, v in data.items() if k != "name"}}
        return data


class InitiativeDecision(OutputSchema):
    """LLM decision for the initiative phase: what must precede the answer.

    The follow-up chips and their motivation are written by a call beside the answer
    (``services/streaming/followup_call``, ADR-062 amendment 2026-12-26): nothing the
    answer writes reads them, so they no longer lengthen this call.
    """

    model_config = ConfigDict(extra="forbid")

    analysis: str = Field(description="Actionable signals found (one sentence)")
    should_act: bool = Field(
        description="True when a read-only cross-domain check would plausibly enrich the answer"
    )
    reasoning: str = Field(description="Why acting or not (one sentence)")
    actions: list[InitiativeAction] = Field(
        default_factory=list,
        description="Read-only actions (empty if should_act=false)",
    )
    suggestion: str | None = Field(
        default=None,
        description="Question for user when a write action would help but is not allowed here",
    )


class InitiativeDecisionWithCategory(InitiativeDecision):
    """The decision of a turn in which some provider category is unserved.

    Its suggestion names the provider category its act needs; the node withholds one whose
    category the turn does not serve (« shall I add it to your agenda? » with no calendar
    connected). The model is never told which category is unserved: told, it named another
    one to keep its suggestion (ADR-062 amendment 2026-12-26 (b)). A turn with every provider
    served keeps :class:`InitiativeDecision`, whose call this field would slow down.
    """

    suggestion_category: str | None = Field(
        default=None,
        description="The provider category the suggested act needs; null when it needs none of them",
    )
