"""A preparation no call could read, even before any turn, is refused before it is stored.

A call leaves its earliest turns out when the conversation outgrows its window
(``history_window``); nothing shortens the scene itself: a pasted setting, an objective, the
documents. Each call a preparation alone renders (``TrainingPolicy.scene_purposes``) is
measured, every turn left out, against its slot's window less its output budget, with the
estimate the call itself is held to: a preparation stored here is one its calls can read.
The slot's configuration may still change after; the call's own guard stays the net.
"""

from src.core.config import settings
from src.core.i18n import resolve_language
from src.core.llm_config_helper import get_llm_config_for_agent, resolve_context_window_for_slot
from src.domains.training.errors import refuse
from src.domains.training.features import TrainingPolicy
from src.domains.training.history_window import prompt_tokens
from src.domains.training.schemas import AttemptContent


def require_scene_fits(policy: TrainingPolicy, content: AttemptContent) -> None:
    """Refuse a preparation one of its calls could never read.

    CPU work (token counts): an async caller runs it in a thread.

    Args:
        policy: The feature's policy.
        content: The session's content as it would be stored, its turns included.

    Raises:
        BaseAPIException: ``training_scene_too_long`` (422) when a call's scene alone, every
            turn left out, outgrows its slot's window less its output budget.
    """
    language = resolve_language()
    turns = len(policy.dialogue(content.evidence))
    for purpose in sorted(policy.scene_purposes):
        slot = policy.slot_for(purpose)
        config = get_llm_config_for_agent(settings, slot)
        room = resolve_context_window_for_slot(slot, snapshot=config).tokens - config.max_tokens
        scene = policy.messages_for(purpose, content, language, omitted=turns)
        if prompt_tokens(scene) > room:
            refuse("training_scene_too_long", 422)
