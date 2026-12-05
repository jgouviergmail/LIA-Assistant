"""One typed model call that reads a selection for a chart, within the editor's envelope.

The writing slot reads the data; the renderer draws it (``figure_chart``). The call follows
the assistant's own road: the slot's frozen configuration and price, one attempt, the slot's
wall clock, the structured door with the account named, and no provider tracing of the
person's words.
"""

import asyncio
import json
from uuid import UUID

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langsmith import tracing_context

from src.core.constants import (
    WRITING_ASSIST_SLOT,
    WRITING_CHART_LABEL_MAX_CHARS,
    WRITING_CHART_MAX_POINTS,
    WRITING_CHART_TITLE_MAX_CHARS,
    WRITING_CHART_UNIT_MAX_CHARS,
)
from src.core.llm_config_helper import llm_call_timeout_seconds
from src.core.token_budget import count_external_tokens
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.document_generation.schemas import CHART_FORMS, CHART_INTENTS
from src.domains.document_generation.typography import CHART_MAX_SERIES
from src.domains.writing.assist_model import WritingModel
from src.domains.writing.errors import refuse
from src.domains.writing.figure_schemas import ChartSelection, ModelChartReading
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.single_attempt import single_async_attempt
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.observability.callbacks import TokenTrackingCallback


def _system_prompt() -> str:
    """The reading rules, every bound of the answer stated from the constant that enforces it."""
    return load_prompt("writing_chart_prompt").format(
        chart_series_max=CHART_MAX_SERIES,
        chart_points_max=WRITING_CHART_MAX_POINTS,
        chart_label_max_chars=WRITING_CHART_LABEL_MAX_CHARS,
        chart_title_max_chars=WRITING_CHART_TITLE_MAX_CHARS,
        chart_unit_max_chars=WRITING_CHART_UNIT_MAX_CHARS,
        chart_intents=", ".join(CHART_INTENTS),
        chart_forms=", ".join(CHART_FORMS),
    )


def messages_for_chart(
    selection: ChartSelection, request: str, language: str, model: WritingModel
) -> list[BaseMessage]:
    """The request the model reads: the rules, then the selection as data.

    Args:
        selection: What the person selected.
        request: What they added about the chart.
        language: Their interface language.
        model: The frozen slot configuration.

    Returns:
        The system message and the data message.

    Raises:
        BaseAPIException: 413 ``writing_selection_too_long`` when the selection does not fit
            the slot's input.
    """
    system = _system_prompt()
    data = json.dumps(
        {
            "request": request,
            "interface_language": language,
            **({"rows": selection.rows} if selection.rows else {"text": selection.text}),
        },
        ensure_ascii=False,
    )
    if count_external_tokens(system) + count_external_tokens(data) > model.input_limit:
        refuse("writing_selection_too_long", 413)
    return [SystemMessage(content=system), HumanMessage(content=data)]


async def read_chart_selection(
    selection: ChartSelection,
    request: str,
    language: str,
    model: WritingModel,
    callback: TokenTrackingCallback,
    *,
    owner: UUID,
) -> ModelChartReading:
    """Ask the writing slot what a selection holds.

    Args:
        selection: What the person selected.
        request: What they added about the chart.
        language: Their interface language.
        model: The frozen slot configuration and price.
        callback: Bills the call on the run's tracker.
        owner: The account, for the ceilings the structured door asks.

    Returns:
        The model's reading, not yet held to the selection.

    Raises:
        BaseAPIException: 413 ``writing_selection_too_long``; a ceiling's refusal.
        TimeoutError: Past the slot's wall clock.
    """
    messages = await asyncio.to_thread(messages_for_chart, selection, request, language, model)
    with tracing_context(enabled=False):
        async with single_async_attempt(
            get_llm(WRITING_ASSIST_SLOT, config_override=model.config)
        ) as llm:
            # The slot's own time, from this run's frozen configuration (ADR-221).
            async with asyncio.timeout(
                llm_call_timeout_seconds(WRITING_ASSIST_SLOT, snapshot=model.config)
            ):
                return await get_structured_output(
                    llm,
                    messages,
                    ModelChartReading,
                    str(model.config.provider),
                    node_name=WRITING_ASSIST_SLOT,
                    config={"callbacks": [callback], "metadata": {"llm_type": WRITING_ASSIST_SLOT}},
                    user_id=owner,
                )


__all__ = ["messages_for_chart", "read_chart_selection"]
