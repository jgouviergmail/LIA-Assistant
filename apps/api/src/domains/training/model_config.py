"""Publish the complete slot wait and refuse HTTP paths that cannot carry it."""

from src.core.constants import TRAINING_HTTP_ALLOWANCE_SECONDS, TRAINING_HTTP_CEILING_SECONDS
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.training.errors import refuse
from src.domains.training.research_policy import research_network_seconds
from src.domains.training.types import TrainingSlot


def http_wait_seconds(slot: TrainingSlot, snapshot: LLMAgentConfig) -> float:
    """The client allows the entire slot plus settlement; no shorter server model timeout."""
    network = research_network_seconds() if slot == "theatre_research" else 0.0
    return (
        llm_call_timeout_seconds(slot, snapshot=snapshot)
        + network
        + TRAINING_HTTP_ALLOWANCE_SECONDS
    )


def require_http_contract(
    slot: TrainingSlot, snapshot: LLMAgentConfig, requested: float | None
) -> None:
    """A changed administrative timeout requires an explicit refreshed request before admission."""
    wait = http_wait_seconds(slot, snapshot)
    if wait > TRAINING_HTTP_CEILING_SECONDS or wait != requested:
        refuse("training_configuration_changed")
