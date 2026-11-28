"""What a rehearsal's voice reads at its start: the whole scene, the conversation as far back as fits.

A Live provider reads its instructions whole and caps them (OpenAI Realtime documents 16 384
tokens for instructions and tools; a Gemini project's window may be 32 000), so a scene the
person pasted at length, a resumed exchange or Theatre documents could make a start fail at the
vendor with no reason anyone can read. One budget holds for every provider
(``TRAINING_LIVE_INSTRUCTION_MAX_TOKENS``), counted through the one prompt-budget door: the
earliest turns of the conversation leave first and the voice is told so (``history_window``, the
mechanism the written calls share); a scene that alone exceeds the budget is refused before any
provider is asked, in words the person can act on. The rendering is deterministic: the offer
exchange renders the same text the start bound.

The budget stays one value for every provider until a vendor's limit is measured (owner
decision, 25 November 2026: no voice limit is lowered on an unproven figure). What a long
instruction does to a provider that compresses the exchange is documented, and corrected
(:func:`compression_window`).
"""

from collections.abc import Callable

from src.core.config import settings
from src.core.constants import TRAINING_LIVE_INSTRUCTION_MAX_TOKENS
from src.core.token_budget import count_external_tokens
from src.domains.training.errors import refuse
from src.domains.training.history_window import fit_history


def _fits(text: str) -> bool:
    return count_external_tokens(text) <= TRAINING_LIVE_INSTRUCTION_MAX_TOKENS


def fitted(render: Callable[[int], str], turns: int) -> str:
    """The instruction with the most recent turns the budget holds.

    A voice may start from the scene alone: every turn may be left out.

    Args:
        render: Renders the instruction with its ``n`` earliest turns left out (and said).
        turns: How many turns the conversation holds.

    Returns:
        The instruction to send.

    Raises:
        BaseAPIException: ``training_live_context_too_long`` when the scene alone, every turn
            left out, exceeds the budget.
    """
    found = fit_history(render, turns, _fits, keep=0)
    if found is None:
        refuse("training_live_context_too_long", 409)
    return found.rendered


def compression_window(instruction_tokens: int) -> tuple[int, int]:
    """The compression trigger and target a rehearsal's voice starts with.

    A provider that compresses a long exchange keeps the system instruction whole and drops the
    earliest turns down to the target (Gemini's Live API reference, ``SlidingWindow``: « System
    instructions [...] will always remain at the beginning of the result », read 25 November
    2026). An instruction at or past the configured target left the compression no turn to
    keep: each compression wiped the whole exchange. The target then sits halfway between the
    instruction and the trigger, the provider's own default ratio (a target of half the
    trigger) given to the conversation's share. The trigger never moves: no model's window is
    declared, and an instruction the trigger cannot hold is left to the operator's settings.

    Args:
        instruction_tokens: The instruction's tokens, counted as its budget counts them.

    Returns:
        ``(trigger, target)``, in tokens.
    """
    trigger = settings.live_context_trigger_tokens
    target = settings.live_context_target_tokens
    if target <= instruction_tokens < trigger:
        target = instruction_tokens + (trigger - instruction_tokens) // 2
    return trigger, target
