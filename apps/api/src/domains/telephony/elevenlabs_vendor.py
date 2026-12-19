"""ElevenLabs behind the telephony seam (ADR-393; behaviour as measured since 2026-09-16).

Everything LIA asks of the vendor whose agent phones (``vendor.TelephonyVendor``),
answered with the ElevenAgents API. Nothing here decides: the dial path, the
wizard, the tools' provisioning and the post-call webhook own their rules and
read this class for the vendor's part.

What is ElevenLabs' own, each fact measured on a real workspace:

- a ``PATCH`` of the agent is MERGED with what it stores, so the tools of a call
  are attached and detached by one small patch, and a sync never touches what
  the portal administers;
- a per-call mandate travels as ``conversation_config_override``, which the
  agent must allow field by field;
- a call-back tool is a ``tool_config`` of type ``webhook`` whose body schema
  binds ``call_id`` to the dial's dynamic variable, and the vendor posts the
  model's arguments as the JSON object the schema describes;
- the cue palette lives on the agent's speaking engine (ADR-373);
- the post-call event is signed ``t=<ts>,v0=<hex>`` over ``"{t}.{body}"``, and
  its payload IS the call record ``payload.py`` reads.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Final

import httpx
import structlog

from src.core.vendor_refusal import VoiceVendorRefusal
from src.domains.connectors.models import ConnectorType
from src.domains.telephony.agent_prompt import AgentConfig, agent_config_fingerprint
from src.domains.telephony.agent_toolbox import AgentToolbox
from src.domains.telephony.client import ElevenLabsAgentsClient
from src.domains.telephony.models import CallKind
from src.domains.telephony.tool_wire import (
    ARRAY_ITEM_DESCRIPTION,
    CALL_ID_VARIABLE,
    LIVE_TOOL_HEADER,
    LiveToolParameter,
)
from src.domains.telephony.vendor import (
    AgentState,
    ConversationProbe,
    DialAnswer,
    DialRequest,
    PhoneLine,
)
from src.domains.telephony.webhook_signature import verify_timestamped_hmac
from src.domains.telephony.workspace_tools import (
    agent_tool_ids,
    create_tools,
    read_workspace_tools,
    repair_set,
)
from src.domains.voice.cue_prompt import palette
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.domains.voice_sessions.expression import (
    PERSON_PALETTE_CUES,
    STRANGER_CUES,
    agent_dialect,
    expression_of,
    palette_block,
)
from src.infrastructure.observability.metrics_live import live_cue_palette_synced_total

if TYPE_CHECKING:
    from src.domains.telephony.mandates import MandateOverride
    from src.domains.telephony.schemas import PhoneNumberInfo
    from src.domains.voice_sessions.tool_sets import SetRepair

logger = structlog.get_logger(__name__)

#: The header the post-call webhook carries its signature in.
SIGNATURE_HEADER: Final = "ElevenLabs-Signature"
#: The system tools LIA enables on the agent (``client._agent_config_body``):
#: without ``end_call`` the agent can never hang up, and ``voicemail_detection``
#: lets the vendor play the voicemail message configured on its portal.
ELEVENLABS_TOOLBOX: Final = AgentToolbox(hang_up="end_call", voicemail="voicemail_detection")
#: Vendor conversation statuses meaning the call itself is over (« processing »
#: = ended, transcript still being prepared).
_TERMINAL_CONVERSATION_STATUSES: Final = frozenset({"done", "failed", "processing"})

ClientFactory = Callable[[str], ElevenLabsAgentsClient]


def webhook_tool_body(
    *,
    name: str,
    description: str,
    url: str,
    token: str,
    parameters: Sequence[LiveToolParameter],
    timeout_seconds: int,
    asynchronous: bool = False,
) -> dict[str, Any]:
    """The vendor's ``POST /convai/tools`` body for one live tool.

    Shape measured 2026-09-16 on the production workspace: ``tool_config`` of
    type ``webhook`` with an ``api_schema`` whose ``request_body_schema``
    binds ``call_id`` to the dial path's dynamic variable. An ASYNCHRONOUS
    tool (measured 2026-09-20, ADR-301 lot 0: ``execution_mode: async`` and
    ``pre_tool_speech: force``) lets the voice announce the call in one
    sentence and keep talking while the result is on its way — the shape of
    the Live mode's delegation.

    Args:
        name: The tool's name (the vendor shows it to its model).
        description: What the model reads to decide when to call it.
        url: Where the vendor posts.
        token: The derived call-back token, sent as a header.
        parameters: The exposed parameters, in order.
        timeout_seconds: The vendor's own timeout on the call-back.
        asynchronous: Whether the voice keeps talking while the tool runs.

    Returns:
        The request body.
    """
    properties: dict[str, Any] = {
        CALL_ID_VARIABLE: {"type": "string", "dynamic_variable": CALL_ID_VARIABLE}
    }
    required = [CALL_ID_VARIABLE]
    for parameter in parameters:
        prop: dict[str, Any] = {"type": parameter.type, "description": parameter.description}
        if parameter.enum:
            prop["enum"] = list(parameter.enum)
        if parameter.type == "array":
            prop["items"] = {
                "type": parameter.items_type or "string",
                "description": ARRAY_ITEM_DESCRIPTION,
            }
        properties[parameter.name] = prop
        if parameter.required:
            required.append(parameter.name)
    config: dict[str, Any] = {
        "type": "webhook",
        "name": name,
        "description": description,
        "response_timeout_secs": timeout_seconds,
    }
    if asynchronous:
        config["execution_mode"] = "async"
        config["pre_tool_speech"] = "force"
    return {
        "tool_config": {
            **config,
            "api_schema": {
                "url": url,
                "method": "POST",
                "request_headers": {LIVE_TOOL_HEADER: token},
                "request_body_schema": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                },
            },
        }
    }


def live_tools_fingerprint(bodies: Iterable[dict[str, Any]]) -> str:
    """A stable digest of a set of tool bodies, order-independent.

    Args:
        bodies: The vendor bodies of every live tool.

    Returns:
        A short hex digest stored beside the vendor ids; any drift of a body
        (wording, URL, token, timeout) changes it.
    """
    canonical = json.dumps(
        sorted(bodies, key=lambda body: str(body["tool_config"]["name"])),
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def verify_signature(body: bytes, sig_header: str, secret: str, tolerance_seconds: int) -> bool:
    """Verify an ``ElevenLabs-Signature`` HMAC header, Stripe-style.

    The header is ``t=<unix_ts>,v0=<hex_hmac>``; the signed payload is
    ``f"{t}.{body}"`` and the digest is HMAC-SHA256 with the workspace secret.
    Rejects a timestamp outside ``tolerance_seconds`` (replay protection) and
    compares digests in constant time.
    """
    return verify_timestamped_hmac(body, sig_header, secret, tolerance_seconds, version="v0")


def conversation_override(override: MandateOverride | None) -> dict[str, Any] | None:
    """A mandate's override on ElevenLabs' wire — the prompt and the greeting, nothing else.

    The language and the duration cap are the portal's (owner decision
    2026-09-16), and the tools are the agent's: the vendor refuses ``tool_ids``
    inside an override.
    """
    if override is None:
        return None
    return {
        "agent": {
            "prompt": {"prompt": override.prompt},
            "first_message": override.first_message,
        },
    }


class ElevenLabsTelephony:
    """The telephony vendor seam, answered by ElevenLabs (``vendor.TelephonyVendor``)."""

    connector_type: Final = ConnectorType.ELEVENLABS_TELEPHONY
    service_name: Final = "elevenlabs"
    display_name: Final = "ElevenLabs"
    agent_toolbox: Final = ELEVENLABS_TOOLBOX
    signature_header: Final = SIGNATURE_HEADER
    #: The post-call webhook is the WORKSPACE's, created by hand on the portal:
    #: the person pastes its secret into the wizard.
    webhook_secret_from_person: Final = True

    def __init__(self, *, client_factory: ClientFactory = ElevenLabsAgentsClient) -> None:
        self._client_factory = client_factory

    # -- the wizard ----------------------------------------------------------------

    async def validate_key(self, api_key: str) -> bool:
        """Whether the key lists the workspace's agents."""
        return await self._client_factory(api_key).validate_key()

    async def list_numbers(self, api_key: str) -> list[PhoneNumberInfo]:
        """The phone numbers imported in the workspace."""
        return await self._client_factory(api_key).list_phone_numbers()

    async def provision_agent(
        self, api_key: str, config: AgentConfig, *, webhook_secret: str
    ) -> str:
        """Create the agent with what is LIA's; the portal administers the rest."""
        del webhook_secret  # the workspace's webhook is set on the portal
        return await self._client_factory(api_key).create_agent(
            name=config.name,
            system_prompt=config.system_prompt,
            first_message=config.first_message,
            data_collection=config.data_collection,
        )

    async def release(self, api_key: str, *, agent_id: str | None, tool_ids: Sequence[str]) -> None:
        """Delete the agent, then the tools it referenced (forced); best effort."""
        client = self._client_factory(api_key)
        if agent_id:
            await client.delete_agent(agent_id)
        for tool_id in tool_ids:
            await client.delete_tool(tool_id)

    # -- the agent, before a dial --------------------------------------------------

    def agent_fingerprint(self, config: AgentConfig, *, webhook_secret: str) -> str:
        """The fingerprint of what ``update_agent`` sends (``agent_config_fingerprint``)."""
        del webhook_secret  # not written on the agent
        return agent_config_fingerprint(config)

    async def update_agent(self, line: PhoneLine, config: AgentConfig) -> None:
        """One merged PATCH carrying what is LIA's."""
        await self._client_factory(line.api_key).update_agent(
            line.agent_id,
            name=config.name,
            system_prompt=config.system_prompt,
            first_message=config.first_message,
            data_collection=config.data_collection,
        )

    async def read_agent(self, line: PhoneLine) -> AgentState:
        """The agent as the vendor serves it: a PATCH is live at once."""
        agent = await self._client_factory(line.api_key).get_agent(line.agent_id)
        return AgentState(tool_ids=tuple(agent_tool_ids(agent)), raw=agent)

    async def set_agent_tools(self, line: PhoneLine, tool_ids: Sequence[str]) -> None:
        """One small PATCH of the prompt's ``tool_ids``."""
        await self._client_factory(line.api_key).set_agent_tool_ids(line.agent_id, list(tool_ids))

    async def arm_expression(
        self, line: PhoneLine, kind: CallKind, agent: AgentState | None
    ) -> CueDialect:
        """Give the agent the cue palette of the call it is about to make (ADR-373).

        The palette lives on the AGENT (the vendor reads it on every
        conversation, and a per-call override cannot carry it), and one agent
        serves the person and strangers: the person's call gets every cue
        their personality may choose, a stranger's the cordial ones — written
        before the dial, only when the agent holds another. Best-effort: an
        agent that cannot be read or written costs the cues, never the call —
        a write that got no answer included, after which what the agent holds
        is unknown and the voice is told to speak in words.
        """
        if agent is None:
            return NO_CUES
        raw = dict(agent.raw)
        dialect = agent_dialect(raw)
        if expression_of(dialect) != "cues":
            return dialect
        tts = palette_block(
            raw, palette(dialect, PERSON_PALETTE_CUES if kind is CallKind.SELF else STRANGER_CUES)
        )
        if tts is None:
            return dialect
        try:
            await self._client_factory(line.api_key).patch_agent(
                line.agent_id, {"conversation_config": {"tts": tts}}
            )
        except VoiceVendorRefusal as exc:
            logger.warning("telephony_agent_palette_refused", status_code=exc.status_code)
            live_cue_palette_synced_total.labels(surface="phone", outcome="refused").inc()
            return NO_CUES
        except httpx.RequestError as exc:
            logger.warning("telephony_agent_palette_unanswered", error_type=type(exc).__name__)
            live_cue_palette_synced_total.labels(surface="phone", outcome="unanswered").inc()
            return NO_CUES
        live_cue_palette_synced_total.labels(surface="phone", outcome="written").inc()
        return dialect

    # -- the call ------------------------------------------------------------------

    async def dial(self, line: PhoneLine, request: DialRequest) -> DialAnswer:
        """Place the call; the vendor answers 200 even when it declines to dial."""
        result = await self._client_factory(line.api_key).initiate_outbound_call(
            agent_id=line.agent_id,
            agent_phone_number_id=line.phone_number_id,
            to_number=request.to_number,
            dynamic_variables=dict(request.dynamic_variables),
            ringing_timeout_secs=request.ringing_timeout_seconds,
            conversation_config_override=conversation_override(request.override),
        )
        return DialAnswer(
            accepted=result.success,
            conversation_id=result.conversation_id,
            message=result.message,
        )

    async def probe_conversation(self, line: PhoneLine, conversation_id: str) -> ConversationProbe:
        """The conversation's status, as the conversations API names it."""
        status = await self._client_factory(line.api_key).get_conversation_status(conversation_id)
        return ConversationProbe(ended=status in _TERMINAL_CONVERSATION_STATUSES, status=status)

    # -- the call-back tools -------------------------------------------------------

    def tool_body(
        self,
        *,
        name: str,
        description: str,
        url: str,
        token: str,
        parameters: Sequence[LiveToolParameter],
        timeout_seconds: int,
        asynchronous: bool = False,
    ) -> dict[str, Any]:
        """One webhook tool (:func:`webhook_tool_body`)."""
        return webhook_tool_body(
            name=name,
            description=description,
            url=url,
            token=token,
            parameters=parameters,
            timeout_seconds=timeout_seconds,
            asynchronous=asynchronous,
        )

    def tools_fingerprint(self, bodies: Sequence[dict[str, Any]]) -> str:
        """The set's digest (:func:`live_tools_fingerprint`)."""
        return live_tools_fingerprint(bodies)

    async def create_tools(self, api_key: str, bodies: Sequence[dict[str, Any]]) -> list[str]:
        """Create a whole set, all or nothing."""
        return await create_tools(self._client_factory(api_key), bodies)

    async def hold_tools(
        self, api_key: str, recorded: Sequence[str], bodies: Sequence[dict[str, Any]]
    ) -> SetRepair:
        """Hold a recorded set against the workspace's webhook tools, read in one listing."""
        client = self._client_factory(api_key)
        served = await read_workspace_tools(client, "webhook")
        return await repair_set(client, recorded, bodies, served, surface="phone")

    async def delete_tool(self, api_key: str, tool_id: str) -> None:
        """Delete a tool LIA created, forced."""
        await self._client_factory(api_key).delete_tool(tool_id)

    def tool_arguments(
        self, body: Mapping[str, Any], declared: Callable[[], Sequence[LiveToolParameter]]
    ) -> dict[str, Any]:
        """The posted object minus the call's id: the vendor sends the model's own values."""
        del declared  # the body already carries typed values: nothing to read them by
        return {key: value for key, value in body.items() if key != CALL_ID_VARIABLE}

    # -- the post-call event -------------------------------------------------------

    def verify_signature(
        self, body: bytes, signature: str, secret: str, *, tolerance_seconds: int
    ) -> bool:
        """The ``ElevenLabs-Signature`` check (:func:`verify_signature`)."""
        return verify_signature(body, signature, secret, tolerance_seconds)

    def call_record(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """The payload itself: the vendor sends ONE post-call event, in the record's shape."""
        return payload


__all__ = [
    "ELEVENLABS_TOOLBOX",
    "SIGNATURE_HEADER",
    "ClientFactory",
    "ElevenLabsTelephony",
    "conversation_override",
    "live_tools_fingerprint",
    "verify_signature",
    "webhook_tool_body",
]
