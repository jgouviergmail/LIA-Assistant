"""An empty ElevenLabs agent for a private session, isolated from the person's own agent.

Only acoustic and model settings are copied from the person's agent. The resource
holds no words: those travel in the per-connection override its permission
allows. Every capability-bearing field is constructed afresh, and an agent the
portal edited since is refused rather than repaired in silence.

The agent is LIA's, so the language it speaks is the REHEARSAL's: a language
session's practised language, the person's agent's own for any other. Copied
from the person's agent alone, it refused every session in another language
(production 2026-11-20: a French agent, eight English starts refused).

So is its VOICE: « the accent […] comes from the voice » (the vendor), and a
voice of another language speaks the practised one with its own (heard
2026-11-25). A language session names the voice it speaks with
(``elevenlabs_voices``); it then speaks at the vendor's neutral pace, never the
one the person tuned for their own voice.
"""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Final

from src.core.constants import VOICE_AGENT_NEUTRAL_SPEED
from src.core.i18n_types import Language, canonical_language, iso_639_1_code
from src.domains.live.providers.protocol import LiveAgentGone
from src.domains.telephony.client import ElevenLabsAgentsClient, ElevenLabsAgentsError
from src.domains.voice.expressive_cues import CueDialect
from src.domains.voice_sessions.expression import agent_dialect

_VOICE_FIELDS = (
    "voice_id",
    "model_id",
    "stability",
    "similarity_boost",
    "speed",
    "optimize_streaming_latency",
    "agent_output_audio_format",
)
_MODEL_FIELDS = ("llm", "temperature", "max_tokens", "reasoning_effort")
#: The language an English-only voice model speaks, and the only one.
_ENGLISH: Final = "en"
#: An English-only voice model and the multilingual model of its family. The
#: vendor documents both facts: Flash v2 and Turbo v2 speak English alone (« Why
#: does my voice change accent or language? »), and an agent given another
#: language is moved to the v2.5 model (« Agent language »: « Additional
#: languages switch the agent to use the v2.5 Multilingual model »).
_MULTILINGUAL_SIBLINGS: Final[dict[str, str]] = {
    "eleven_flash_v2": "eleven_flash_v2_5",
    "eleven_turbo_v2": "eleven_turbo_v2_5",
}


def _object(value: object) -> dict[str, object]:
    """Treat absent objects as empty, never as a reason to copy an unchecked subtree."""
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _spoken_language(persona: Mapping[str, object], language: Language | None) -> str | None:
    """The vendor code the empty agent speaks: the rehearsal's, else the person's agent's."""
    if language is not None:
        return iso_639_1_code(language)
    spoken = persona.get("language")
    return spoken if isinstance(spoken, str) else None


def _voice(tts: Mapping[str, object], spoken: str | None, voice: str | None) -> dict[str, object]:
    """The person's sound, on a model able to speak ``spoken``, in ``voice`` when one is named.

    A voice that is not the person's speaks at the vendor's neutral pace: the
    pace they set was tuned for their own.
    """
    sound = {key: tts[key] for key in _VOICE_FIELDS if key in tts}
    model = sound.get("model_id")
    if spoken is not None and spoken != _ENGLISH and isinstance(model, str):
        sound["model_id"] = _MULTILINGUAL_SIBLINGS.get(model, model)
    if voice is not None:
        sound["voice_id"] = voice
        sound["speed"] = VOICE_AGENT_NEUTRAL_SPEED
    return sound


def isolated_agent_config(
    source: Mapping[str, object],
    name: str,
    *,
    language: Language | None = None,
    voice: str | None = None,
) -> dict[str, object]:
    """Allowlist sound and model settings; construct every capability-bearing field afresh.

    Args:
        source: The person's agent, as the vendor serves it (never mutated).
        name: The name the empty agent carries.
        language: The language the rehearsal speaks; None keeps the person's
            agent's own.
        voice: The voice it speaks that language with (``elevenlabs_voices``);
            None keeps the person's agent's own.

    Returns:
        The whole body of a creation or a patch.
    """
    conversation = _object(source.get("conversation_config"))
    agent = _object(conversation.get("agent"))
    prompt = _object(agent.get("prompt"))
    tts = _object(conversation.get("tts"))
    spoken = _spoken_language(agent, language)
    return {
        "name": name,
        "conversation_config": {
            "agent": {
                **({"language": spoken} if spoken is not None else {}),
                "first_message": "",
                "prompt": {
                    **{key: prompt[key] for key in _MODEL_FIELDS if key in prompt},
                    "prompt": "",
                    "tools": [],
                    "tool_ids": [],
                    "built_in_tools": {},
                    "knowledge_base": [],
                    "mcp_server_ids": [],
                    "native_mcp_server_ids": [],
                    "rag": {"enabled": False},
                },
            },
            "tts": _voice(tts, spoken, voice),
        },
        "platform_settings": {
            "data_collection": {},
            "evaluation": {"criteria": []},
            "privacy": {
                "record_voice": False,
                "delete_transcript_and_pii": True,
                "delete_audio": True,
                "retention_days": 0,
                "user_memory": {"enabled": False},
            },
            "app_connectors": {"enabled": False},
            "workspace_overrides": {
                "webhooks": {
                    "post_call_webhook_id": None,
                    "events": [],
                    "exclude_transcript": True,
                    "send_audio": False,
                },
            },
            "overrides": {
                "conversation_config_override": {
                    "agent": {"prompt": {"prompt": True}, "first_message": True},
                },
            },
        },
    }


def is_isolated(agent: Mapping[str, object]) -> bool:
    """Refuse any inherited execution, retrieval, analysis, callback or long-lived memory."""
    conversation = _object(agent.get("conversation_config"))
    persona = _object(conversation.get("agent"))
    prompt = _object(persona.get("prompt"))
    platform = _object(agent.get("platform_settings"))
    privacy = _object(platform.get("privacy"))
    webhooks = _object(_object(platform.get("workspace_overrides")).get("webhooks"))
    workflow = _object(agent.get("workflow"))
    nodes = _object(workflow.get("nodes"))
    blocked = (
        *(
            prompt.get(key)
            for key in (
                "tools",
                "tool_ids",
                "knowledge_base",
                "mcp_server_ids",
                "native_mcp_server_ids",
                "custom_llm",
                "bedrock",
            )
        ),
        any(_object(prompt.get("built_in_tools")).values()),
        _object(prompt.get("rag")).get("enabled"),
        platform.get("data_collection"),
        _object(platform.get("evaluation")).get("criteria"),
        _object(platform.get("app_connectors")).get("enabled"),
        platform.get("conversation_initiation_client_data_webhook"),
        webhooks.get("post_call_webhook_id"),
        _object(privacy.get("user_memory")).get("enabled"),
        privacy.get("record_voice"),
        agent.get("procedures"),
        agent.get("subagents"),
        workflow.get("edges"),
        workflow.get("subgraphs"),
        any(_object(node).get("type") != "start" for node in nodes.values()),
    )
    return not any(blocked) and not prompt.get("prompt") and not persona.get("first_message")


async def create_isolated_agent(
    client: ElevenLabsAgentsClient,
    source_agent_id: str,
    name: str,
    *,
    language: Language | None = None,
    voice: str | None = None,
) -> str:
    """Create the empty agent from the person's agent's sound and model, in ``language``."""
    source = await client.get_agent(source_agent_id)
    return await client.create_configured_agent(
        isolated_agent_config(source, name, language=language, voice=voice)
    )


async def refresh_isolated_agent(
    client: ElevenLabsAgentsClient,
    source_agent_id: str,
    agent_id: str,
    *,
    language: Language | None = None,
    voice: str | None = None,
) -> None:
    """Copy the person's current sound and model onto the empty agent, keeping its name.

    The language and the voice are written each time: one empty agent serves
    every rehearsal, and a Theatre one after a language session speaks the
    person's own language, in their own voice, again.
    """
    source = await client.get_agent(source_agent_id)
    existing = await client.get_agent(agent_id)
    await client.patch_agent(
        agent_id,
        isolated_agent_config(
            source, str(existing.get("name", "")), language=language, voice=voice
        ),
    )


async def checked_isolated_agent(
    client: ElevenLabsAgentsClient,
    agent_id: str,
    *,
    target: Language | None = None,
    voice: str | None = None,
) -> CueDialect | None:
    """The dialect of the agent's engine when it is still empty; None when the portal changed it.

    With ``target``, the agent must also speak that language; with ``voice``,
    in that voice: what LIA wrote, read back.

    Raises:
        LiveAgentGone: The workspace no longer holds the agent: its entity
            answers 404, the vendor's answer for a resource it does not have.
    """
    try:
        agent = await client.get_agent(agent_id)
    except ElevenLabsAgentsError as refusal:
        if refusal.status_code == HTTPStatus.NOT_FOUND:
            raise LiveAgentGone from refusal
        raise
    conversation = _object(agent.get("conversation_config"))
    if target:
        spoken = _object(conversation.get("agent")).get("language")
        if not isinstance(spoken, str) or canonical_language(spoken) != target:
            return None
    if voice is not None and _object(conversation.get("tts")).get("voice_id") != voice:
        return None
    return agent_dialect(agent) if is_isolated(agent) else None


__all__ = [
    "checked_isolated_agent",
    "create_isolated_agent",
    "is_isolated",
    "isolated_agent_config",
    "refresh_isolated_agent",
]
