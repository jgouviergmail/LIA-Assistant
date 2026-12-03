"""When a dispatched News call can no longer have an executor.

The executor bounds its one request by the slot's own time (ADR-221) and closes the call when
that clock ends, at the latest: a receipt, a proved refusal, or « unknown ». A call still
dispatched after that clock and the settlement around it has nobody left to close it: its
worker was killed, or its closing writes were lost. The dispatch mark declares that instant on
the call, so the sweep that says « unknown » in the executor's place reads one column and
never guesses a death from an age of its own choosing.
"""

from datetime import datetime, timedelta
from typing import Literal

from src.core.constants import LLM_RUN_BOUND_MARGIN_SECONDS, NEWS_TRANSLATION_SLOT
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.domains.news.ai.planning import assist_slot
from src.domains.news.job_state import NewsUnit


def unit_slot(unit: NewsUnit) -> Literal["news_article", "news_curator", "news_translation"]:
    """The slot a unit's one request runs on.

    Args:
        unit: A prepared unit of a News plan.

    Returns:
        Its act's slot for an assistance, the translation's otherwise.
    """
    return assist_slot(unit.assist.action) if unit.assist is not None else NEWS_TRANSLATION_SLOT


def dispatch_deadline(dispatched_at: datetime, unit: NewsUnit, config: LLMAgentConfig) -> datetime:
    """The instant past which a call dispatched now has no executor left.

    Args:
        dispatched_at: The aware instant of the dispatch mark.
        unit: The unit the call sends.
        config: The plan's frozen slot configuration, the one the executor's clock reads.

    Returns:
        The dispatch instant, plus the request's own time, plus the settlement margin.

    Raises:
        ValueError: The frozen configuration declares no time: such a call is never sent.
    """
    bound = llm_call_timeout_seconds(unit_slot(unit), snapshot=config)
    return dispatched_at + timedelta(seconds=bound + LLM_RUN_BOUND_MARGIN_SECONDS)
