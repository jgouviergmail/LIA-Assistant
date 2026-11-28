"""Fish Audio behind the telephony seam (ADR-393).

Everything LIA asks of the vendor whose agent phones (``vendor.TelephonyVendor``),
answered with the Fish Audio Agents API (public beta). Nothing here decides: the
dial path, the wizard, the tools' provisioning and the post-call webhook own
their rules and read this class for the vendor's part.

What is Fish Audio's own. Each fact below was MEASURED on the real API through
THIS module (2026-11-18: an agent provisioned with LIA's real configuration, its
tools created from LIA's real bodies and armed by publication, a session run on
it, its post-call events delivered to a collector) unless it says « documented ».
What no measurement could reach, the test account holding no number: the dial
itself (``POST /phone-calls`` was only seen REFUSING), the
``phone_call.dial_finished`` event, and anything specific to a telephone line.
The events, their signature and a tool's call-back were measured on a WEB
session of the same agent — the wire the vendor documents as shared.

- **A call runs the agent's last PUBLISHED version.** What LIA writes on the
  agent — its configuration, the tools of a call — is therefore one atomic
  publication (``voice_sessions/fishaudio_workspace``), and LIA never publishes
  edits the person left unpublished on the portal: it says so instead
  (:class:`AgentNotReady`). The agent's tools are read from the version calls
  run, never from the draft.
- **A per-call mandate travels as two ``overrides``** (``system_prompt``,
  ``first_message``), the only two the agent is opened to.
- **A call names itself twice**: as the ``call_id`` dynamic variable the tools
  read, and as the session's ``metadata`` the post-call events echo back. The
  dial is idempotent on that same id (documented: 24 hours).
- **A call-back tool is a webhook tool whose body is a TEMPLATE.** Left empty,
  the template posts an EMPTY body; a placeholder inside a JSON string arrives
  JSON-escaped — a number as ``"3"``, a list as its JSON text, an absent or null
  argument as ``""`` — and outside a string an absent argument leaves the body
  invalid. So every argument is carried inside a string and read back by the
  declaration the tool was created from (:func:`templated_arguments`).
- **The agent holds one system tool**, ``_end_call``; answering-machine
  detection was removed by the vendor (documented), so no voicemail is ever
  detected and no message is ever left.
- **No cue palette**: the agent's speaking engine performs no cue LIA can write.
- **The post-call webhook is the AGENT's**, written by LIA with a secret LIA
  draws. A session sends ``call.ended`` then ``call.analyzed``, each signed
  ``t=<ts>,v1=<hex>`` over the raw body and echoing the session's ``metadata``;
  an outbound call adds ``phone_call.dial_finished`` first (documented). ONE
  reports the call's end: ``call.analyzed`` — which carries the transcript and
  the data fields LIA asked for, filled — or ``phone_call.dial_finished`` when
  nobody answered (documented: that call sends nothing else).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final

import structlog

from src.core.config import settings
from src.core.constants import (
    FISHAUDIO_AGENT_BACKGROUND_TOOL_TIMEOUT_MAX_SECONDS,
    FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS,
    FISHAUDIO_AGENT_PHONE_OVERRIDES,
    FISHAUDIO_AGENT_VERSION_TITLE,
    FISHAUDIO_TELEPHONY_WEBHOOK_PATH,
)
from src.domains.connectors.models import ConnectorType
from src.domains.telephony.agent_prompt import AgentConfig
from src.domains.telephony.agent_toolbox import AgentToolbox
from src.domains.telephony.callback import callback_base_url
from src.domains.telephony.schemas import PhoneNumberInfo
from src.domains.telephony.tool_wire import (
    ARRAY_ITEM_DESCRIPTION,
    CALL_ID_VARIABLE,
    LIVE_TOOL_HEADER,
    LiveToolParameter,
)
from src.domains.telephony.vendor import (
    AgentNotReady,
    AgentState,
    ConversationProbe,
    DialAnswer,
    DialRequest,
    PhoneLine,
)
from src.domains.telephony.webhook_signature import verify_timestamped_hmac
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.domains.voice_sessions import tool_sets
from src.domains.voice_sessions.fishaudio_workspace import (
    FISHAUDIO_TOOL_SETS,
    FishAudioAgentNotReady,
    grant_overrides,
    publish_requirements,
    read_published,
    repair_recorded_set,
    tool_ids_of,
)
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient

if TYPE_CHECKING:
    from src.domains.telephony.models import CallKind
    from src.domains.voice_sessions.tool_sets import SetRepair

logger = structlog.get_logger(__name__)

#: The header the post-call events carry their signature in.
SIGNATURE_HEADER: Final = "X-Fish-Webhook-Signature"
#: The system tools the agent holds: it hangs up, and nothing hands a voicemail over.
FISHAUDIO_TOOLBOX: Final = AgentToolbox(hang_up="_end_call", voicemail=None)
#: Session statuses meaning the call is over: a conversation took place and
#: ended, or none ever did (documented: ``pending``, ``active``, ``completed``,
#: ``failed``, ``unknown``).
_TERMINAL_SESSION_STATUSES: Final = frozenset({"completed", "failed"})
#: The vendor's field types of the data LIA asks the analysis for, by the type
#: the data contract declares (``agent_prompt._DATA_COLLECTION``).
_FIELD_TYPES: Final[Mapping[str, str]] = {"boolean": "boolean", "string": "text"}
#: Number statuses and providers an agent can place a call from.
_NUMBER_READY: Final = "active"
_DIALLING_PROVIDERS: Final = frozenset({"twilio", "sip", "livekit"})
#: The two events that report a call's end, and the dial outcomes of a call
#: nobody answered (which sends no other event).
_EVENT_ANALYZED: Final = "call.analyzed"
_EVENT_DIAL_FINISHED: Final = "phone_call.dial_finished"
_UNANSWERED: Final[Mapping[str, str]] = {
    "no_answer": "no_answer",
    # A busy line is a call nobody picked up.
    "busy": "no_answer_busy",
    "failed": "dial_failed",
}
#: The roles of the vendor's timeline, in the record's vocabulary.
_ROLES: Final[Mapping[str, str]] = {"assistant": "agent", "user": "user"}

ClientFactory = Callable[[str], FishAudioAgentsClient]


def post_call_url() -> str:
    """Where the vendor posts a call's events: this API's own route, on its public base."""
    return f"{callback_base_url()}{settings.api_prefix}{FISHAUDIO_TELEPHONY_WEBHOOK_PATH}"


def agent_config_body(config: AgentConfig, *, webhook_secret: str) -> dict[str, Any]:
    """The partial configuration LIA writes on the agent — and nothing the portal owns.

    The model, the voice, the language, the audio and the duration cap are
    administered on the vendor's portal (owner decision 2026-09-16, the same on
    every vendor); a publication merges this with what the agent stores.

    Args:
        config: LIA's own content: the prompt, the greeting, the data contract.
        webhook_secret: The secret the post-call events are signed with.

    Returns:
        The ``config`` patch of a creation or a publication.
    """
    return {
        "prompt": {
            "system_prompt": config.system_prompt,
            # A greeting spoken the instant the call connects: an empty one
            # left a silent standoff at pickup (measured at the first vendor).
            "first_message_mode": "fixed",
            "first_message": config.first_message,
        },
        # D-8: no recording, ever. The dial has no field for it: it is the agent's.
        "conversation": {"record_audio": False},
        "analysis": {
            "summary": {"enabled": True},
            "data_fields": [
                {
                    "name": field["identifier"],
                    "type": _FIELD_TYPES[field["type"]],
                    "description": field["description"],
                }
                for field in config.data_collection
            ],
        },
        # The list is replaced whole by the vendor: the agent is LIA's, and so
        # is the one endpoint its calls report to.
        "webhooks": {"post_call": [{"url": post_call_url(), "secret": webhook_secret}]},
        # Without it the agent can never hang up.
        "tools": {"system_tools": {"hang_up_call": True}},
    }


def _tools_requirement(
    tool_ids: Sequence[str],
) -> Callable[[dict[str, Any]], dict[str, Any] | None]:
    """What a call needs of the version it runs: exactly these tools, or None when it holds them."""
    wanted = list(tool_ids)

    def _patch(live: dict[str, Any]) -> dict[str, Any] | None:
        if tool_ids_of(live) == wanted:
            return None
        return {"tools": {"enabled": True, "tool_ids": wanted}}

    return _patch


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
    """The vendor's ``POST /tools`` body for one call-back tool.

    The model reads a typed, CLOSED schema (the vendor validates a call against
    it before it reaches this API — an argument the tool did not declare would
    otherwise win over the dial's variable of the same name); the request
    carries every argument inside a JSON string, beside the call's id.

    Args:
        name: The tool's name (the vendor shows it to its model).
        description: What the model reads to decide when to call it.
        url: Where the vendor posts.
        token: The derived call-back token, sent as a header the vendor keeps secret.
        parameters: The exposed parameters, in order.
        timeout_seconds: How long the vendor may wait, held to its own bound.
        asynchronous: Whether the voice keeps talking while the tool runs
            (the vendor's ``background`` mode: the result is worked into the
            conversation at the next pause).

    Returns:
        The request body.

    Raises:
        ValueError: When a parameter is named like the call's id — the model
            could then name another call.
    """
    properties: dict[str, Any] = {}
    required: list[str] = []
    for parameter in parameters:
        if parameter.name == CALL_ID_VARIABLE:
            raise ValueError(f"a call-back tool never exposes a parameter named {CALL_ID_VARIABLE}")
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
    template = {CALL_ID_VARIABLE: "{{" + CALL_ID_VARIABLE + "}}"}
    template.update({parameter.name: "{{" + parameter.name + "}}" for parameter in parameters})
    bound = (
        FISHAUDIO_AGENT_BACKGROUND_TOOL_TIMEOUT_MAX_SECONDS
        if asynchronous
        else FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS
    )
    return {
        "name": name,
        "description": description,
        "tool_type": "webhook",
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        "method": "POST",
        "url": url,
        "content_type": "application/json",
        "body_template": json.dumps(template),
        "headers": [{"name": LIVE_TOOL_HEADER, "value": token, "kind": "custom"}],
        "timeout_seconds": min(timeout_seconds, bound),
        "execution_mode": "background" if asynchronous else "blocking",
    }


def _typed(raw: str, parameter: LiveToolParameter) -> Any:
    """A templated value as the type its parameter declares; the string itself when it is not one."""
    if parameter.type == "string":
        return raw
    try:
        value = json.loads(raw)
    except ValueError:
        return raw
    if parameter.type == "array" and not isinstance(value, list):
        return raw
    return value


def templated_arguments(
    body: Mapping[str, Any], parameters: Iterable[LiveToolParameter]
) -> dict[str, Any]:
    """Read a call-back's arguments off the strings the body template carried them in.

    Only what the tool declared is read. An empty string is an argument the
    model did not give (the template renders an absent or null one empty — an
    EMPTY string argument cannot be told from it, and is read the same way); a
    value that does not read as its declared type is handed over as it came,
    for the tool's own validation to refuse.

    Args:
        body: The parsed body the vendor posted.
        parameters: The declaration the tool was created from.

    Returns:
        The arguments, typed.
    """
    arguments: dict[str, Any] = {}
    for parameter in parameters:
        raw = body.get(parameter.name)
        if raw is None or raw == "":
            continue
        arguments[parameter.name] = _typed(raw, parameter) if isinstance(raw, str) else raw
    return arguments


def verify_signature(body: bytes, signature: str, secret: str, tolerance_seconds: int) -> bool:
    """Verify an ``X-Fish-Webhook-Signature`` header: ``t=<ts>,v1=<hex>`` (documented)."""
    return verify_timestamped_hmac(body, signature, secret, tolerance_seconds, version="v1")


def _mapping(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _instant(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _offset_seconds(item: Mapping[str, Any], started: datetime | None) -> int | None:
    """How far into the call an item was said, when both instants read."""
    said = _instant(item.get("created_at"))
    if said is None or started is None or (said.tzinfo is None) != (started.tzinfo is None):
        return None
    # Two absolute instants: the difference is elapsed time, never wall clocks (ADR-318).
    return max(0, int((said - started).total_seconds()))


def _turn(item: Mapping[str, Any], started: datetime | None) -> dict[str, Any] | None:
    """One item of the vendor's timeline as a turn of the record; None for one it does not hold."""
    kind = item.get("type")
    turn: dict[str, Any]
    if kind == "message":
        role = _ROLES.get(str(item.get("role") or ""))
        content = item.get("content")
        if role is None or not isinstance(content, str):
            return None
        turn = {"role": role, "message": content}
    elif kind == "tool_call":
        call = {"tool_name": str(item.get("tool_name") or ""), "tool_has_been_called": True}
        turn = {"role": "agent", "message": "", "tool_calls": [call]}
    elif kind == "tool_result":
        result = {
            "tool_name": str(item.get("tool_name") or ""),
            "is_error": item.get("status") == "failed",
        }
        turn = {"role": "agent", "message": "", "tool_results": [result]}
    else:
        return None
    offset = _offset_seconds(item, started)
    if offset is not None:
        turn["time_in_call_secs"] = offset
    return turn


def _collected(analysis: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The analysis' data fields, by name — a field the vendor could not fill is absent."""
    fields = analysis.get("data")
    return {
        str(field["name"]): {"value": field["value"]}
        for field in (fields if isinstance(fields, list) else [])
        if isinstance(field, dict) and field.get("name") and field.get("value") is not None
    }


def _record(
    session: Mapping[str, Any],
    *,
    status: str,
    reason: str,
    analysis: Mapping[str, Any],
    items: object,
) -> dict[str, Any]:
    """The call's record in the shape ``payload.py`` reads (the first vendor's own payload)."""
    started = _instant(session.get("conversation_started_at"))
    turns = [
        turn
        for item in (items if isinstance(items, list) else [])
        if isinstance(item, dict) and (turn := _turn(item, started)) is not None
    ]
    summary = analysis.get("summary")
    return {
        "data": {
            "agent_id": session.get("agent_id"),
            "status": status,
            "conversation_initiation_client_data": {
                "dynamic_variables": {
                    CALL_ID_VARIABLE: _mapping(session.get("metadata")).get(CALL_ID_VARIABLE)
                }
            },
            "metadata": {
                "call_duration_secs": session.get("duration_seconds"),
                "termination_reason": reason,
            },
            "analysis": {
                "transcript_summary": summary if isinstance(summary, str) else "",
                "data_collection_results": _collected(analysis),
            },
            "transcript": turns,
        }
    }


def call_record(payload: dict[str, Any]) -> dict[str, Any] | None:
    """The record of the call an event reports the end of; None for any other event.

    A call sends up to three events, in an order retries may break
    (documented): ``phone_call.dial_finished`` when the dial resolves,
    ``call.ended`` when the session closes, ``call.analyzed`` once the
    transcript is complete. ONE of them closes the call: ``call.analyzed``,
    which carries the transcript and the analysis — or, for a call nobody
    answered, ``phone_call.dial_finished``, the only event that call sends.

    Args:
        payload: The parsed event.

    Returns:
        The record ``payload.py`` reads, or None.
    """
    session = payload.get("session")
    if not isinstance(session, dict):
        return None
    event = payload.get("event")
    if event == _EVENT_ANALYZED:
        took_place = session.get("status") != "failed"
        return _record(
            session,
            status="done" if took_place else "failed",
            reason=str(session.get("end_reason") or ""),
            analysis=_mapping(payload.get("analysis")),
            items=payload.get("items"),
        )
    if event == _EVENT_DIAL_FINISHED:
        outcome = _UNANSWERED.get(str(payload.get("dial_status") or ""))
        if outcome is None:
            return None  # answered: the call's end comes with ``call.analyzed``
        return _record(session, status="done", reason=outcome, analysis={}, items=None)
    return None


class FishAudioTelephony:
    """The telephony vendor seam, answered by Fish Audio (``vendor.TelephonyVendor``)."""

    connector_type: Final = ConnectorType.FISHAUDIO_TELEPHONY
    service_name: Final = "fishaudio"
    display_name: Final = "Fish Audio"
    agent_toolbox: Final = FISHAUDIO_TOOLBOX
    signature_header: Final = SIGNATURE_HEADER
    #: The webhook is the AGENT's and LIA writes it: the secret is LIA's to draw.
    webhook_secret_from_person: Final = False

    def __init__(self, *, client_factory: ClientFactory = FishAudioAgentsClient) -> None:
        self._client_factory = client_factory

    # -- the wizard ----------------------------------------------------------------

    async def validate_key(self, api_key: str) -> bool:
        """Whether the vendor accepts the key."""
        return await self._client_factory(api_key).authenticates()

    async def list_numbers(self, api_key: str) -> list[PhoneNumberInfo]:
        """The workspace's numbers an agent can place a call from.

        A number still provisioning or in error, a WhatsApp number, and an
        imported number with no termination configured (``supports_outbound``
        false) would refuse every dial: none is offered.
        """
        rows = await self._client_factory(api_key).list_phone_numbers()
        return [
            PhoneNumberInfo.model_validate(row)
            for row in rows
            if row.get("status") == _NUMBER_READY
            and row.get("provider") in _DIALLING_PROVIDERS
            and row.get("supports_outbound") is not False
        ]

    async def provision_agent(
        self, api_key: str, config: AgentConfig, *, webhook_secret: str
    ) -> str:
        """Create the agent, open it to a mandate's two overrides, and PUBLISH it.

        A call runs the published version, so an agent left as a draft could
        never phone: one that cannot be opened or published is removed before
        the refusal is raised — nothing half made stays in the person's workspace.
        """
        client = self._client_factory(api_key)
        agent_id = await client.create_agent(
            config.name, agent_config_body(config, webhook_secret=webhook_secret)
        )
        try:
            await client.set_overrides_allowed(agent_id, FISHAUDIO_AGENT_PHONE_OVERRIDES)
            await client.publish(agent_id, config={}, title=FISHAUDIO_AGENT_VERSION_TITLE)
        except FISHAUDIO_TOOL_SETS.failures:
            await client.delete_agent(agent_id)
            raise
        return agent_id

    async def release(self, api_key: str, *, agent_id: str | None, tool_ids: Sequence[str]) -> None:
        """Delete the agent, then the tools it named: the vendor keeps a tool an agent still names."""
        client = self._client_factory(api_key)
        if agent_id:
            await client.delete_agent(agent_id)
        for tool_id in tool_ids:
            await client.delete_tool(tool_id)

    # -- the agent, before a dial --------------------------------------------------

    def agent_fingerprint(self, config: AgentConfig, *, webhook_secret: str) -> str:
        """A digest of what :meth:`update_agent` writes — the secret by its own digest, never itself."""
        body = agent_config_body(config, webhook_secret=webhook_secret)
        body["webhooks"]["post_call"][0]["secret"] = hashlib.sha256(
            webhook_secret.encode("utf-8")
        ).hexdigest()
        payload = {
            "name": config.name,
            "config": body,
            "overrides": list(FISHAUDIO_AGENT_PHONE_OVERRIDES),
        }
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    async def update_agent(self, line: PhoneLine, config: AgentConfig) -> None:
        """Publish LIA's configuration over the version calls run, and reopen its overrides.

        Raises:
            AgentNotReady: The agent was never published, or its draft carries
                edits of the person's own.
        """
        client = self._client_factory(line.api_key)
        patch = agent_config_body(config, webhook_secret=line.webhook_secret)
        try:
            published = await read_published(client, line.agent_id)
            # Always published: the caller already read a drift, and a rotated
            # secret is write-only — the live version cannot be read to hold it.
            await publish_requirements(client, line.agent_id, published, lambda _live: patch)
        except FishAudioAgentNotReady as exc:
            raise AgentNotReady(exc.reason) from exc
        await grant_overrides(
            client,
            line.agent_id,
            await client.get_agent(line.agent_id),
            FISHAUDIO_AGENT_PHONE_OVERRIDES,
        )

    async def read_agent(self, line: PhoneLine) -> AgentState:
        """The version calls run today — never the draft, which no call would carry.

        Raises:
            AgentNotReady: The agent was never published.
        """
        try:
            published = await read_published(self._client_factory(line.api_key), line.agent_id)
        except FishAudioAgentNotReady as exc:
            raise AgentNotReady(exc.reason) from exc
        return AgentState(tool_ids=tuple(published.tool_ids), raw=published.config)

    async def set_agent_tools(self, line: PhoneLine, tool_ids: Sequence[str]) -> None:
        """One atomic publication naming exactly these tools; nothing when the version holds them.

        Raises:
            AgentNotReady: The agent was never published, or its draft carries
                edits of the person's own (which a publication would ship).
        """
        client = self._client_factory(line.api_key)
        try:
            published = await read_published(client, line.agent_id)
            await publish_requirements(
                client, line.agent_id, published, _tools_requirement(tool_ids)
            )
        except FishAudioAgentNotReady as exc:
            raise AgentNotReady(exc.reason) from exc

    async def arm_expression(
        self, line: PhoneLine, kind: CallKind, agent: AgentState | None
    ) -> CueDialect:
        """No palette to write: the agent's engine performs no cue LIA can name."""
        del line, kind, agent
        return NO_CUES

    # -- the call ------------------------------------------------------------------

    async def dial(self, line: PhoneLine, request: DialRequest) -> DialAnswer:
        """Dispatch the dial, idempotent on the call's own id.

        The vendor refuses with an HTTP status, never inside an accepted answer;
        it lets no call set how long the line rings. A dial it accepted without
        naming its session is ACCEPTED all the same (no conversation id): the
        call may be ringing, and the caller keeps its row open.
        """
        body: dict[str, Any] = {
            "agent_id": line.agent_id,
            "phone_number_id": line.phone_number_id,
            "to_number": request.to_number,
            "dynamic_variables": dict(request.dynamic_variables),
            "metadata": {CALL_ID_VARIABLE: str(request.call_id)},
        }
        if request.override is not None:
            body["overrides"] = {
                "system_prompt": request.override.prompt,
                "first_message": request.override.first_message,
            }
        session_id = await self._client_factory(line.api_key).create_phone_call(
            body, idempotency_key=str(request.call_id)
        )
        return DialAnswer(accepted=True, conversation_id=session_id)

    async def probe_conversation(self, line: PhoneLine, conversation_id: str) -> ConversationProbe:
        """The session's status, as the sessions API names it."""
        record = await self._client_factory(line.api_key).get_session(conversation_id)
        status = str(record.get("status") or "")
        return ConversationProbe(ended=status in _TERMINAL_SESSION_STATUSES, status=status)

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
        """A stable digest of a set of tool bodies, order-independent."""
        canonical = json.dumps(
            sorted(bodies, key=lambda body: str(body["name"])), sort_keys=True, ensure_ascii=False
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    async def create_tools(self, api_key: str, bodies: Sequence[dict[str, Any]]) -> list[str]:
        """Create a whole set, all or nothing."""
        return await tool_sets.create_tools(
            self._client_factory(api_key), bodies, vendor=FISHAUDIO_TOOL_SETS
        )

    async def hold_tools(
        self, api_key: str, recorded: Sequence[str], bodies: Sequence[dict[str, Any]]
    ) -> SetRepair:
        """Hold a recorded set against the workspace, read tool by tool."""
        return await repair_recorded_set(
            self._client_factory(api_key), recorded, bodies, surface="phone"
        )

    async def delete_tool(self, api_key: str, tool_id: str) -> None:
        """Remove a tool LIA created; the vendor keeps one an agent's draft still names."""
        await self._client_factory(api_key).delete_tool(tool_id)

    def tool_arguments(
        self, body: Mapping[str, Any], declared: Callable[[], Sequence[LiveToolParameter]]
    ) -> dict[str, Any]:
        """The arguments, read by the tool's declaration (:func:`templated_arguments`)."""
        return templated_arguments(body, declared())

    # -- the post-call event -------------------------------------------------------

    def verify_signature(
        self, body: bytes, signature: str, secret: str, *, tolerance_seconds: int
    ) -> bool:
        """The ``X-Fish-Webhook-Signature`` check (:func:`verify_signature`)."""
        return verify_signature(body, signature, secret, tolerance_seconds)

    def call_record(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """The record of the call the event closes (:func:`call_record`)."""
        return call_record(payload)


__all__ = [
    "FISHAUDIO_TOOLBOX",
    "SIGNATURE_HEADER",
    "ClientFactory",
    "FishAudioTelephony",
    "agent_config_body",
    "call_record",
    "post_call_url",
    "templated_arguments",
    "verify_signature",
    "webhook_tool_body",
]
