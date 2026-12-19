"""Render private provider input from the admitted repetition, never an ordinary discussion."""

import hashlib
import json

from src.core.token_budget import count_external_tokens
from src.core.training import TrainingFeature
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import LiveSetupInputs, setup_inputs_to_dict
from src.domains.live.schemas import LiveConnectorSettings
from src.domains.training.features import training_policy
from src.domains.training.live_budget import compression_window
from src.domains.training.schemas import AttemptContent


def opening_signal(content: AttemptContent, generation: int) -> str | None:
    """Signal an actor-first opening once; a resumed exchange keeps its existing evidence."""
    if generation == 1 and not content.evidence and content.preparation.opener == "actor":
        return load_prompt("theatre_opening_signal", version=content.policy_version)
    return None


def input_digest(inputs: LiveSetupInputs) -> str:
    """Bind a delayed SDP exchange to its exact opening without retaining private words in Redis."""
    return hashlib.sha256(
        json.dumps(setup_inputs_to_dict(inputs), sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()


def private_inputs(
    chosen: LiveConnectorSettings,
    preferences: LivePreferences,
    content: AttemptContent,
    feature: TrainingFeature,
    language: str,
) -> LiveSetupInputs:
    """Tools and automatic resumption are absent on every provider's private wire.

    Rendering and counting a long rehearsal is CPU work: callers run this off the event loop.
    """
    instruction = training_policy(feature).live_prompt(content, language)
    trigger, target = compression_window(count_external_tokens(instruction))
    return LiveSetupInputs(
        model=chosen.model,
        voice=chosen.voice,
        thinking_level=chosen.thinking_level,
        system_instruction=instruction,
        tool_declaration=None,
        direct_tools=(),
        preferences=preferences,
        trigger_tokens=trigger,
        target_tokens=target,
        resumable=False,
        language=language,
    )
