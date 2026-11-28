"""The vendor whose agent phones — ONE seam for every telephony provider (ADR-393).

LIA phones through an AGENT in the person's own vendor workspace (full BYO):
the vendor places the call, runs the conversation, calls LIA's tools back and
reports the call's end. What LIA asks of that vendor is declared here once; a
vendor is a class that answers it (``elevenlabs_vendor``, ``fishaudio_vendor``),
found by its connector type (``vendors``). Nothing that decides — the one
active call per account, the mandates, the tool state a call needs, the call's
record — names a vendor: the dial path, the wizard, the tools' provisioning and
the post-call webhook read this seam.

What the seam keeps apart is what vendors genuinely do differently, each
measured on its own API:

- how an agent holds its tools (a merged ``PATCH`` at one, a published version
  at the other), and what a refusal to hold them means;
- the wire a per-call mandate travels on;
- the shape of a call-back tool, and the form its arguments come back in;
- the signature and the payload of the post-call event, which each vendor's
  binding turns into the ONE call record the return synthesis and the owner
  relay read (``payload.py``).

A vendor's refusal is read by two facts, never by its class or its words
(``core/vendor_refusal.VoiceVendorRefusal``): a request that got no answer stays
an ``httpx.RequestError``, because it may have been acted on (ADR-221).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from uuid import UUID

    from src.domains.connectors.models import Connector, ConnectorType
    from src.domains.telephony.agent_prompt import AgentConfig
    from src.domains.telephony.agent_toolbox import AgentToolbox
    from src.domains.telephony.mandates import MandateOverride
    from src.domains.telephony.models import CallKind
    from src.domains.telephony.schemas import PhoneNumberInfo
    from src.domains.telephony.tool_wire import LiveToolParameter
    from src.domains.voice.expressive_cues import CueDialect
    from src.domains.voice_sessions.tool_sets import SetRepair


#: Why an agent cannot be put in the state a call needs: it was never
#: published, or its draft carries edits of the person's own that a publication
#: would ship for them.
AgentNotReadyReason = Literal["unpublished", "draft_pending"]


class AgentNotReady(Exception):
    """The agent cannot be prepared, for a reason the PERSON settles on the vendor's portal.

    Raised by a vendor whose agent runs a PUBLISHED version (``update_agent``,
    ``read_agent``, ``set_agent_tools``): nothing was written, and retrying
    changes nothing until the person acts. Never a ``VoiceVendorRefusal`` —
    the vendor refused nothing — so the dial path tells the person what to do
    instead of « try again ».
    """

    def __init__(self, reason: AgentNotReadyReason) -> None:
        super().__init__(f"telephony agent not ready: {reason}")
        self.reason: AgentNotReadyReason = reason


@dataclass(frozen=True, slots=True)
class PhoneLine:
    """The provisioned agent, its number and its credentials — what a dial needs.

    Attributes:
        connector: The active telephony connector.
        agent_id: The vendor agent LIA provisioned for the account.
        phone_number_id: The vendor's id of the number the agent calls from.
        api_key: The person's own vendor key.
        webhook_secret: The secret the post-call event is signed with, or "".
    """

    connector: Connector
    agent_id: str
    phone_number_id: str
    api_key: str
    webhook_secret: str = ""


def phone_line_of(
    connector: Connector, *, api_key: str, webhook_secret: str | None
) -> PhoneLine | None:
    """The line a connector provisioned, read from its metadata; None when incomplete.

    ONE reader of the two ids every vendor call needs: the dial path and the
    after-call detach build the same line.

    Args:
        connector: The telephony connector.
        api_key: The person's vendor key, decrypted by the caller.
        webhook_secret: The post-call signing secret, or None.
    """
    metadata = connector.connector_metadata or {}
    agent_id = metadata.get("agent_id")
    phone_number_id = metadata.get("agent_phone_number_id")
    if not agent_id or not phone_number_id:
        return None
    return PhoneLine(
        connector=connector,
        agent_id=str(agent_id),
        phone_number_id=str(phone_number_id),
        api_key=api_key,
        webhook_secret=webhook_secret or "",
    )


@dataclass(frozen=True, slots=True)
class DialRequest:
    """One outbound call, as LIA asks for it.

    Attributes:
        call_id: The committed call row — what the vendor echoes back in every
            call-back and in the post-call event, and the dial's idempotency.
        to_number: The destination in E.164 (plaintext to the vendor; only the
            stored column is encrypted).
        dynamic_variables: The per-call values of the baked agent's placeholders.
        override: What an owner or verification mandate replaces on the agent
            for this call; None for the baked third-party mandate.
        ringing_timeout_seconds: How long the line may ring, where the vendor
            lets a call say so.
    """

    call_id: UUID
    to_number: str
    dynamic_variables: Mapping[str, str]
    override: MandateOverride | None
    ringing_timeout_seconds: int


@dataclass(frozen=True, slots=True)
class DialAnswer:
    """What the vendor answered to a dial it did not refuse outright.

    Attributes:
        accepted: False when the vendor answered but declined to dial (a
            configuration reason: retrying changes nothing).
        conversation_id: The vendor's id of the conversation, for the probe of
            a call whose end was never reported; None when it named none.
        message: The vendor's own words on a decline — DEBUG only (ADR-317).
    """

    accepted: bool
    conversation_id: str | None = None
    message: str | None = None


@dataclass(frozen=True, slots=True)
class ConversationProbe:
    """What the vendor says of a conversation whose end LIA was never told.

    Attributes:
        ended: Whether the call itself is over.
        status: The vendor's own word for it — a bounded code, logged.
    """

    ended: bool
    status: str


@dataclass(frozen=True, slots=True)
class AgentState:
    """The agent as the vendor serves it, read ONCE before a dial.

    Attributes:
        tool_ids: The tools the agent would carry on the next call, in order.
        raw: The vendor's own reading, handed back to the vendor's expression
            step so one read serves the tools and the cue palette.
    """

    tool_ids: tuple[str, ...]
    raw: Mapping[str, Any]


class TelephonyVendor(Protocol):
    """What LIA asks of the vendor whose agent phones.

    Every method that reaches the vendor raises its refusal as a
    ``VoiceVendorRefusal`` and lets a request that got no answer through as an
    ``httpx.RequestError``, unless it says otherwise. The three that write or
    read the agent before a dial may also raise :class:`AgentNotReady`.
    """

    # What a vendor declares of itself: read, never written.

    @property
    def connector_type(self) -> ConnectorType:
        """The connector the vendor's credentials are stored under."""
        ...

    @property
    def service_name(self) -> str:
        """The vendor's short name: the service an upstream failure is filed under."""
        ...

    @property
    def display_name(self) -> str:
        """The vendor as the person reads it."""
        ...

    @property
    def agent_toolbox(self) -> AgentToolbox:
        """The system tools the vendor's agent holds on a call, as the prompts name them."""
        ...

    @property
    def signature_header(self) -> str:
        """The header the post-call event carries its signature in."""
        ...

    @property
    def webhook_secret_from_person(self) -> bool:
        """Whether the PERSON provides the post-call signing secret.

        True where the vendor's webhook is set by hand on its portal; False
        where LIA draws the secret and writes it on the agent itself.
        """
        ...

    # -- the wizard ----------------------------------------------------------------

    async def validate_key(self, api_key: str) -> bool:
        """Whether the key authenticates — the wizard reads any failure to ask as « no »."""
        ...

    async def list_numbers(self, api_key: str) -> list[PhoneNumberInfo]:
        """The numbers of the workspace an agent may call from."""
        ...

    async def provision_agent(
        self, api_key: str, config: AgentConfig, *, webhook_secret: str
    ) -> str:
        """Create the agent LIA controls, ready to phone; returns the vendor's id."""
        ...

    async def release(self, api_key: str, *, agent_id: str | None, tool_ids: Sequence[str]) -> None:
        """Remove what LIA created in the workspace — the agent, then its tools.

        Best effort: a failure is the caller's to log, and never keeps the
        person's connector from being taken back.
        """
        ...

    # -- the agent, before a dial --------------------------------------------------

    def agent_fingerprint(self, config: AgentConfig, *, webhook_secret: str) -> str:
        """A stable digest of everything LIA writes on the agent — and nothing the portal owns."""
        ...

    async def update_agent(self, line: PhoneLine, config: AgentConfig) -> None:
        """Write LIA's configuration over the agent, in place."""
        ...

    async def read_agent(self, line: PhoneLine) -> AgentState:
        """The agent as the vendor would run it on the next call."""
        ...

    async def set_agent_tools(self, line: PhoneLine, tool_ids: Sequence[str]) -> None:
        """Make the agent carry exactly these tools on the next call (none detaches)."""
        ...

    async def arm_expression(
        self, line: PhoneLine, kind: CallKind, agent: AgentState | None
    ) -> CueDialect:
        """Give the agent the cue palette of the call it is about to make; never raises.

        Returns:
            What the agent's speaking engine performs — no cue when unreadable.
        """
        ...

    # -- the call ------------------------------------------------------------------

    async def dial(self, line: PhoneLine, request: DialRequest) -> DialAnswer:
        """Place the call."""
        ...

    async def probe_conversation(self, line: PhoneLine, conversation_id: str) -> ConversationProbe:
        """What became of a conversation; a 404 refusal means the vendor no longer holds it."""
        ...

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
        """The vendor's creation body of one call-back tool."""
        ...

    def tools_fingerprint(self, bodies: Sequence[dict[str, Any]]) -> str:
        """A stable digest of a set of tool bodies, order-independent."""
        ...

    async def create_tools(self, api_key: str, bodies: Sequence[dict[str, Any]]) -> list[str]:
        """Create a whole set, all or nothing; the vendor's ids in the bodies' order."""
        ...

    async def hold_tools(
        self, api_key: str, recorded: Sequence[str], bodies: Sequence[dict[str, Any]]
    ) -> SetRepair:
        """Hold a recorded set against the workspace: rewritten where edited, re-created where lost."""
        ...

    async def delete_tool(self, api_key: str, tool_id: str) -> None:
        """Remove a tool LIA created; best effort, never raises."""
        ...

    def tool_arguments(
        self, body: Mapping[str, Any], declared: Callable[[], Sequence[LiveToolParameter]]
    ) -> dict[str, Any]:
        """The arguments of a call-back as the model gave them, read off the vendor's wire.

        Args:
            body: The parsed body the vendor posted.
            declared: Reads the declaration the tool was created from — called
                only by a vendor whose wire cannot be read without it.
        """
        ...

    # -- the post-call event -------------------------------------------------------

    def verify_signature(
        self, body: bytes, signature: str, secret: str, *, tolerance_seconds: int
    ) -> bool:
        """Whether the event was signed with the connector's secret, within the replay window."""
        ...

    def call_record(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """The call's record in the ONE shape ``payload.py`` reads.

        Returns:
            The record, or None for an event that reports no call's end (an
            intermediate event of a vendor that sends several).
        """
        ...


__all__ = [
    "AgentNotReady",
    "AgentNotReadyReason",
    "AgentState",
    "ConversationProbe",
    "DialAnswer",
    "DialRequest",
    "PhoneLine",
    "TelephonyVendor",
    "phone_line_of",
]
