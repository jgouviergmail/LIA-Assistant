"""One short structured call of the Media section's AI (lot H).

The slot's own budget and no reasoning where the model can do without (ADR-285): someone is
waiting on the page. The static rules travel as the system message, the data below the
prompt's marker (ADR-309). The call hands the client the run's config, whose callback bills
the click (ADR-272), and the structured door answers to both ceilings. A cut output is a
refusal there: nothing partial ever reaches the page (ADR-275).

Before a paid client is built, the whole request — the prompt, the schema as sent and the
slot's output budget — must fit the slot's window: a request that cannot is refused, never
cut, and never paid for (the Tools' assists' check, ADR-372).
"""

from __future__ import annotations

import json

from src.core.config import settings
from src.core.constants import MEDIA_AI_PROMPT_OVERHEAD_TOKENS
from src.core.llm_config_helper import (
    get_effective_context_window_for_slot,
    get_llm_config_for_agent,
    short_answer_config,
)
from src.core.prompt_layout import single_call_messages
from src.core.token_budget import count_external_tokens
from src.domains.feature_switches.guard import require_capability
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.ai.door import MediaAIRun
from src.domains.media.ai.errors import MEDIA_AI_REQUEST_CONFLICT, MEDIA_AI_TOO_LARGE, refuse
from src.domains.media.ai.request_context import current_request
from src.domains.media.ai.requests import stamp_request_facts
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output

_MEDIA = require_capability(PlatformCapability.MEDIA)
_AI = require_capability(PlatformCapability.MEDIA_AI)


def fits_the_slot(slot: str, rendered_prompt: str, schema: type[OutputSchema]) -> bool:
    """Whether the request and its whole answer fit the slot's window.

    Args:
        slot: The slot asked.
        rendered_prompt: The prompt, filled.
        schema: What the answer must be (counted as the door sends it).

    Returns:
        Whether it fits.
    """
    schema_text = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    needed = count_external_tokens(rendered_prompt) + count_external_tokens(schema_text)
    execution = current_request()
    config = execution.owner.config.llm if execution else get_llm_config_for_agent(settings, slot)
    window = (
        execution.owner.config.window if execution else get_effective_context_window_for_slot(slot)
    )
    needed += config.max_tokens + MEDIA_AI_PROMPT_OVERHEAD_TOKENS
    return needed <= window


async def ask_media_slot[T: OutputSchema](
    run: MediaAIRun, rendered_prompt: str, schema: type[T]
) -> T:
    """Ask the run's slot once.

    Args:
        run: The click's run: its config bills the call.
        rendered_prompt: The versioned prompt, its placeholders filled by its caller.
        schema: What the answer must be.

    Returns:
        The validated answer.

    Raises:
        BaseAPIException: ``media_ai_too_large`` before any client is built.
        StructuredOutputError: No usable answer came; the door tells it.
        UsageLimitExceededError: A ceiling closed; the door tells it.
    """
    execution = current_request()
    if execution and (
        execution.owner.user_id != run.user_id or execution.owner.config.slot != run.slot
    ):
        refuse(MEDIA_AI_REQUEST_CONFLICT)
    if not fits_the_slot(run.slot, rendered_prompt, schema):
        refuse(MEDIA_AI_TOO_LARGE)
    await _MEDIA()
    await _AI()
    configuration = execution.owner.config.llm if execution else short_answer_config(run.slot)
    llm = get_llm(run.slot, config_override=configuration)
    provider = configuration.provider
    if execution:
        await stamp_request_facts(
            execution.owner,
            rendered_prompt,
            json.dumps(schema.model_json_schema(), ensure_ascii=False, sort_keys=True),
        )
        execution.sent = True
    return await get_structured_output(
        llm,
        single_call_messages(rendered_prompt),
        schema,
        provider,
        node_name=run.slot,
        user_id=str(run.user_id),
        config=run.config,
    )


__all__ = ["ask_media_slot", "fits_the_slot"]
