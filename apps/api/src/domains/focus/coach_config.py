"""Freeze a native slot and publish the HTTP budget its sole caller must allow."""

from src.core.config import settings
from src.core.constants import FOCUS_COACH_HTTP_ALLOWANCE_SECONDS, FOCUS_COACH_SLOT
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent, llm_call_timeout_seconds


def coach_config() -> LLMAgentConfig:
    """Copy effective administrative values once for the initiating request."""
    return get_llm_config_for_agent(settings, FOCUS_COACH_SLOT).model_copy(deep=True)


def http_wait_seconds(snapshot: LLMAgentConfig) -> float:
    """Leave room after the slot's entire timeout for finalization and transport."""
    return (
        llm_call_timeout_seconds(FOCUS_COACH_SLOT, snapshot=snapshot)
        + FOCUS_COACH_HTTP_ALLOWANCE_SECONDS
    )
