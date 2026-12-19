"""Portable result and accounting values for a native decision call."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from src.infrastructure.llm.jev_debug_models import JevCallTrace
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, NoulAnswer, ScoreAnswer


class DecisionCharge(BaseModel):
    """A billed attempt, independent of any subsequent generative fallback."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    model: str = Field(description="Reported model.")
    input_tokens: int = Field(ge=0, description="Actual input counter.")
    output_tokens: int = Field(ge=0, description="Actual output counter.")
    cost_usd: float = Field(
        ge=0, allow_inf_nan=False, description="Cost at the snapshotted tariff."
    )
    cost_eur: float = Field(ge=0, allow_inf_nan=False, description="Converted cost.")


@dataclass(frozen=True)
class DecisionAttempt:
    """A usable answer or a fallback code, keeping even unsuccessful paid usage.

    ``answer``/``answers`` hold Choice answers; ``nouls`` holds Noul answers by
    question key (``"selection"`` for a single question). ``thresholds`` are the ones
    the operation's snapshot froze (ADR-374); a consumer decides through
    ``jev_gates.gate_passes``, which reads the declared default when none travelled.
    """

    answer: ChoiceAnswer | None = None
    charge: DecisionCharge | None = None
    outcome: str = "disabled"
    diagnostic: JevCallTrace | None = None
    answers: dict[str, ChoiceAnswer] = field(default_factory=dict)
    nouls: dict[str, NoulAnswer] = field(default_factory=dict)
    thresholds: Mapping[str, Decimal] = field(default_factory=dict)
    scores: dict[str, ScoreAnswer] = field(default_factory=dict)
