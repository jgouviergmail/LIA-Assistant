"""An empty Fish Audio agent for a private session, isolated from the person's own agent.

A Fish Audio session runs its agent's last PUBLISHED version (measured
2026-11-18), so the person's agent cannot be emptied for a rehearsal without
publishing over their work. LIA builds an agent of its own instead: the sound
and the model of the version the person's agent runs (its mode included: a
realtime agent rehearses on its speech-to-speech model), everything that could
act, retrieve, report or remember constructed empty, then publishes it. The
words travel in the session's ``system_prompt`` override, the one field it
opens. A version the portal changed since is refused, never repaired in silence.

The agent is LIA's, so the language it speaks is the REHEARSAL's: a language
session's practised language, the person's agent's own for any other. Copied
from the person's agent alone, it refused every session in another language
(production 2026-11-20, on the other agent-bound provider).

So is its VOICE: a voice is bound to the language it was made in, and the
person's own spoke the practised language with its accent (heard 2026-11-25).
A language session names the voice it speaks with (``fishaudio_voices``); it
then speaks at the vendor's neutral pace, never the one the person tuned for
their own voice.
"""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, Final

from src.core.constants import (
    FISHAUDIO_AGENT_PIPELINE_MODE,
    FISHAUDIO_AGENT_REALTIME_MODE,
    FISHAUDIO_AGENT_SESSION_OVERRIDES,
    FISHAUDIO_AGENT_VERSION_TITLE,
    VOICE_AGENT_NEUTRAL_SPEED,
)
from src.core.i18n_types import Language, canonical_language, iso_639_1_code
from src.domains.live.providers.protocol import LiveAgentGone, LiveAgentNotReady
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.domains.voice_sessions.fishaudio_workspace import (
    FishAudioAgentNotReady,
    grant_overrides,
    read_published,
)
from src.infrastructure.llm.providers.fishaudio_agents import (
    FISHAUDIO_AGENTS_FAILURES,
    FishAudioAgentsClient,
    FishAudioAgentsError,
)

#: The sound of the person's agent: its voice, engine, language and web effect.
_VOICE_FIELDS: Final = (
    "voice_id",
    "speaking_language",
    "expressive",
    "speed",
    "tts_model",
    "engine",
    "live3_prompt",
    "live3_voice",
    "effect",
)
#: How it hears: the recognition model and its language rules (never its key
#: terms). ``strict_language`` is a SWITCH (the vendor's schema, and every
#: configuration read): on, it holds the recognition to the speaking language —
#: the rehearsal's, since that is the one the empty agent is published with.
_ASR_FIELDS: Final = ("model", "multilingual", "strict_language")
#: How it takes turns and how long a conversation may last.
_CONVERSATION_FIELDS: Final = (
    "max_duration_seconds",
    "response_wait_ms",
    "response_max_wait_ms",
    "interruptible",
    "interruption_sensitivity",
    "speculative_response",
    "echo_guard",
)
#: How the empty agent opens: it does not — the rehearsal's own words decide.
_SILENT_OPENING: Final = "off"
#: The ways an agent runs its calls the vendor documents (``config.mode``).
_MODES: Final = frozenset({FISHAUDIO_AGENT_PIPELINE_MODE, FISHAUDIO_AGENT_REALTIME_MODE})


def _object(value: object) -> dict[str, Any]:
    """Treat absent objects as empty, never as a reason to copy an unchecked subtree."""
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _kept(section: Mapping[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """The listed fields the section states (a null states nothing)."""
    return {key: section[key] for key in fields if section.get(key) is not None}


def _spoken(sound: dict[str, Any], language: Language | None, voice: str | None) -> dict[str, Any]:
    """The person's sound, moved to the rehearsal's language and voice when it names them.

    A voice that is not the person's speaks at the vendor's neutral pace: the
    pace they set was tuned for their own.
    """
    spoken = dict(sound)
    if language is not None:
        spoken["speaking_language"] = iso_639_1_code(language)
    if voice is not None:
        spoken["voice_id"] = voice
        spoken["speed"] = VOICE_AGENT_NEUTRAL_SPEED
    return spoken


def _mode_of(source: Mapping[str, Any]) -> str:
    """How the person's agent runs its calls: a documented mode, else the default one.

    Always STATED in the configuration it lands in: a publication is merged
    into the empty agent's draft, so a mode left unsaid would keep the one an
    earlier refresh wrote — a rehearsal running realtime after the person's
    agent went back to its pipeline.
    """
    mode = source.get("mode")
    return mode if isinstance(mode, str) and mode in _MODES else FISHAUDIO_AGENT_PIPELINE_MODE


def isolated_agent_config(
    source: Mapping[str, Any], *, language: Language | None = None, voice: str | None = None
) -> dict[str, Any]:
    """Allowlist sound, hearing, turn-taking and model; construct every capability afresh.

    The model is the one the person's agent runs on: its mode (a realtime agent
    hears, thinks and speaks with one speech-to-speech model) and its platform LLM.

    Args:
        source: The configuration of the version the person's agent runs
            (never mutated).
        language: The language the rehearsal speaks; None keeps the person's
            agent's own.
        voice: The voice it speaks that language with; None keeps the person's
            agent's own.

    Returns:
        The ``config`` of a creation or a publication: every list it names is
        replaced whole by the vendor.
    """
    model = _object(source.get("llm")).get("model")
    sound = _spoken(_kept(_object(source.get("voice")), _VOICE_FIELDS), language, voice)
    asr = _kept(_object(source.get("asr")), _ASR_FIELDS)
    return {
        "mode": _mode_of(source),
        "prompt": {"system_prompt": "", "first_message_mode": _SILENT_OPENING},
        "voice": {
            **sound,
            "pronunciation_dictionary_ids": [],
            "background_sound": {"preset": "off"},
        },
        "asr": {**asr, "keyterms": []},
        "conversation": {
            **_kept(_object(source.get("conversation")), _CONVERSATION_FIELDS),
            "record_audio": False,
            "reengage_enabled": False,
            "transfer_destinations": [],
            "interruption_ignore_phrases": [],
            "timezone": "",
        },
        # A platform model alone: the person's own endpoint carries a secret
        # nobody can read back, and it would receive the rehearsal's words.
        **({"llm": {"model": model}} if isinstance(model, str) and model else {}),
        "tools": {"enabled": False, "tool_ids": [], "system_tools": {"hang_up_call": False}},
        "webhooks": {"post_call": []},
        "knowledge_base": {"enabled": False, "knowledge_source_ids": []},
        "analysis": {"summary": {"enabled": False}, "data_fields": [], "criteria": []},
        "context": {"current_time": False},
        "variables": {"defaults": {}},
    }


def is_isolated(config: Mapping[str, Any]) -> bool:
    """Refuse any tool, retrieval, analysis, callback, recording, transfer or stored word.

    Args:
        config: The configuration of the version the empty agent runs.
    """
    prompt = _object(config.get("prompt"))
    tools = _object(config.get("tools"))
    webhooks = _object(config.get("webhooks"))
    knowledge = _object(config.get("knowledge_base"))
    analysis = _object(config.get("analysis"))
    conversation = _object(config.get("conversation"))
    blocked = (
        prompt.get("system_prompt"),
        prompt.get("first_message_mode") != _SILENT_OPENING,
        tools.get("tool_ids"),
        _object(tools.get("system_tools")).get("hang_up_call"),
        webhooks.get("conversation_init"),
        webhooks.get("post_call"),
        knowledge.get("knowledge_source_ids"),
        _object(analysis.get("summary")).get("enabled"),
        analysis.get("data_fields"),
        analysis.get("criteria"),
        _object(config.get("llm")).get("custom"),
        conversation.get("record_audio") is not False,
        conversation.get("transfer_destinations"),
        conversation.get("reengage_enabled"),
        _object(config.get("variables")).get("defaults"),
    )
    return not any(blocked)


async def _source_config(client: FishAudioAgentsClient, source_agent_id: str) -> dict[str, Any]:
    """The version the person's agent runs; one never published is theirs to publish."""
    try:
        return (await read_published(client, source_agent_id)).config
    except FishAudioAgentNotReady as refusal:
        raise LiveAgentNotReady(refusal.reason) from refusal


async def _open_prompt(client: FishAudioAgentsClient, agent_id: str, description: str) -> None:
    """Allow the one override a session sends (the prompt), and say what the agent is.

    What is already allowed is kept. The description is written only when the
    portal shows another one: an agent built before it existed, or a person
    whose language changed.
    """
    agent = await client.get_agent(agent_id)
    await grant_overrides(client, agent_id, agent, FISHAUDIO_AGENT_SESSION_OVERRIDES)
    if description and agent.get("description") != description:
        await client.set_description(agent_id, description)


async def create_isolated_agent(
    client: FishAudioAgentsClient,
    source_agent_id: str,
    name: str,
    description: str,
    *,
    language: Language | None = None,
    voice: str | None = None,
) -> str:
    """Create, publish and open the empty agent, in ``language`` and ``voice``; returns its id.

    An agent created but not published runs nothing and would be named by no
    record: it is removed before the refusal propagates.
    """
    config = isolated_agent_config(
        await _source_config(client, source_agent_id), language=language, voice=voice
    )
    agent_id = await client.create_agent(name, config, description=description)
    try:
        await client.publish(agent_id, config={}, title=FISHAUDIO_AGENT_VERSION_TITLE)
        await _open_prompt(client, agent_id, description)
    except FISHAUDIO_AGENTS_FAILURES:
        await client.delete_agent(agent_id)
        raise
    return agent_id


async def refresh_isolated_agent(
    client: FishAudioAgentsClient,
    source_agent_id: str,
    agent_id: str,
    description: str,
    *,
    language: Language | None = None,
    voice: str | None = None,
) -> None:
    """Publish the person's CURRENT sound and model on the empty agent (nothing when unchanged).

    The language and the voice are published each time: one empty agent serves
    every rehearsal, and a Theatre one after a language session speaks the
    person's own language, in their own voice, again.
    """
    config = isolated_agent_config(
        await _source_config(client, source_agent_id), language=language, voice=voice
    )
    await client.publish(agent_id, config=config, title=FISHAUDIO_AGENT_VERSION_TITLE)
    await _open_prompt(client, agent_id, description)


async def _gone(client: FishAudioAgentsClient, agent_id: str) -> bool:
    """Whether the workspace no longer holds the agent: its OWN entity answers 404."""
    try:
        await client.get_agent(agent_id)
    except FishAudioAgentsError as refusal:
        if refusal.status_code == HTTPStatus.NOT_FOUND:
            return True
        raise
    return False


async def checked_isolated_agent(
    client: FishAudioAgentsClient,
    agent_id: str,
    *,
    target: Language | None = None,
    voice: str | None = None,
) -> CueDialect | None:
    """Words alone when the version the agent runs is still empty; None otherwise.

    With ``target``, the version must also speak that language; with ``voice``,
    in that voice: what LIA published, read back.

    The engine adds its own delivery: the vendor documents no cue an agent's
    text may carry, and LIA offers none it has not heard performed (ADR-373).

    Raises:
        LiveAgentGone: The workspace no longer holds the agent (measured in
            production 2026-11-18: one deleted on the portal answers 404 on
            its versions and on its entity). A 404 its entity does not
            confirm stays the vendor's refusal.
    """
    try:
        live = await client.live_version(agent_id)
    except FishAudioAgentsError as refusal:
        if refusal.status_code == HTTPStatus.NOT_FOUND and await _gone(client, agent_id):
            raise LiveAgentGone from refusal
        raise
    if live is None:
        return None
    config = _object(live.get("config"))
    sound = _object(config.get("voice"))
    if target and canonical_language(sound.get("speaking_language")) != target:
        return None
    if voice is not None and sound.get("voice_id") != voice:
        return None
    return NO_CUES if is_isolated(config) else None


__all__ = [
    "checked_isolated_agent",
    "create_isolated_agent",
    "is_isolated",
    "isolated_agent_config",
    "refresh_isolated_agent",
]
