"""The assistant's SMS sending (spec 2026-11-18, § 5.8): ``send_sms_tool`` and ``reply_sms_tool``.

Draft-producing tools (``mutation_policy="draft"``): they resolve each recipient to the ONE
mobile line an SMS may go to (``contact_lines.resolve_mobile_line``; several candidates are
asked, never chosen), settle the words — the person's own, else ONE writer
(``agents/sms/writing.draft_sms_body``, ADR-383) — and return an ``SMS`` draft the person
confirms; nothing leaves before. The confirmed draft runs through the one sending door
(``domains/sms/sending.send_sms``, ``author="assistant"``) under a submission key derived from
what is sent and a nonce drawn with the draft: a replayed confirmation sends nothing twice, and
an edited draft is a new submission. ``reply_sms_tool`` reads the answered SMS and its thread
through the assistant's consented read; a new SMS reads no archive. Messages to the model are
technical English (ADR-256); the card the person confirms is worded by the draft registries.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Sequence
from typing import Annotated, Any, Final
from uuid import UUID, uuid5

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import ValidationError

from src.core.config import settings
from src.core.exceptions import (
    AuthorizationError,
    BaseAPIException,
    ResourceConflictError,
    ResourceNotFoundError,
    StructuredValidationError,
)
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.i18n import resolve_language
from src.domains.agents.authority.disclosure import room_for_words
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.drafts import SmsDraftInput, SmsDraftRecipient
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.emails.authorship import person_words_of, settle_words
from src.domains.agents.sms.answer_context import read_answer_context
from src.domains.agents.sms.send_descriptions import (
    BODY_DESCRIPTION,
    INSTRUCTION_DESCRIPTION,
    MESSAGE_ID_DESCRIPTION,
    RECIPIENTS_DESCRIPTION,
)
from src.domains.agents.sms.writing import ConversationLine, draft_sms_body
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.contact_lines import MobileLines, resolve_mobile_line
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import parse_user_id, validate_runtime_config
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.sms.read_schemas import SmsView
from src.domains.sms.sending import require_sendable_text, send_sms
from src.domains.sms.sending_schemas import SmsSendRequest, SmsSendResult
from src.domains.sms.sending_settings import sending_row
from src.domains.telephony.phone_numbers import reply_line
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.structured_output_errors import StructuredOutputError

logger = structlog.get_logger(__name__)

SEND_SOURCE: Final = "send_sms_tool"
REPLY_SOURCE: Final = "reply_sms_tool"
#: Names the submission a confirmed draft makes, with what is sent and the draft's nonce.
_SUBMISSION_NAMESPACE: Final = UUID("5f0c3a9e-2b7d-5e41-9c6a-8d3f1b2e4a70")
#: The door's refusals the card tells as « sending is not ready » / « a limit is reached ».
_NOT_READY: Final = frozenset(
    {
        "DESTINATION_CHANGED",
        "SMS_SENDING_DISABLED",
        "CAPABILITY_DISABLED",
        "MAIL_CONNECTOR_NONE",
        "MAIL_CONNECTOR_NO_ADDRESS",
    }
)
_CAPS: Final = frozenset({"SMS_SEND_DAY_CAP", "SMS_SEND_MINUTE_CAP", "STORAGE_FULL"})

_NOT_READY_MESSAGE: Final = (
    "Sending SMS is not set up for this user: they turn it on in Settings > SMS (it needs their "
    "mail connector and their iPhone's Shortcut). Tell them; do not retry."
)


def _failure(code: ToolErrorCode, message: str) -> UnifiedToolOutput:
    """A refusal the model reads, by its code's VALUE (``str()`` of the member names its class)."""
    return UnifiedToolOutput.failure(message=message, error_code=code.value)


async def _sending_ready(owner: UUID) -> bool:
    """Whether the operator's switches and the person's activation allow sending, read now.

    The mailbox is not opened here (no network at draft time): the door checks it, with every
    other condition, when the confirmed draft runs.
    """
    if not await is_capability_enabled(PlatformCapability.SMS):
        return False
    if not await is_capability_enabled(PlatformCapability.SMS_SENDING):
        return False
    async with get_db_context() as db:
        row = await sending_row(db, owner)
    return bool(row is not None and row.enabled)


def _unresolved(reference: str, found: MobileLines) -> UnifiedToolOutput:
    """Why a recipient could not be resolved to one mobile line, and what to ask."""
    if found.kind == "ambiguous":
        listed = "; ".join(f"{name} {line}" for name, line in found.candidates)
        return _failure(
            ToolErrorCode.DISAMBIGUATION_REQUIRED,
            f"Several mobile lines answer to {reference!r}: {listed}. Ask the user which one, "
            "then pass that number.",
        )
    if found.kind == "no_mobile":
        return _failure(
            ToolErrorCode.CONSTRAINT_VIOLATION,
            f"{found.name} has no mobile line in the contacts: an SMS goes to a mobile only. "
            "Ask the user for a mobile number.",
        )
    if found.kind == "not_mobile":
        return _failure(
            ToolErrorCode.CONSTRAINT_VIOLATION,
            f"{reference!r} is a {found.line_kind} number: it cannot receive an SMS from LIA.",
        )
    return _failure(
        ToolErrorCode.NOT_FOUND,
        f"No contact is named {reference!r}. Ask the user for the name as saved, or a number.",
    )


async def _resolve_all(
    owner: UUID, references: Sequence[str]
) -> list[SmsDraftRecipient] | UnifiedToolOutput:
    """Every recipient's ONE mobile line, duplicates folded; the first one unresolved refuses."""
    resolved: list[SmsDraftRecipient] = []
    for reference in references:
        found = await resolve_mobile_line(owner, reference.strip())
        if found.kind != "resolved":
            return _unresolved(reference, found)
        if all(kept.line != found.line for kept in resolved):
            resolved.append(SmsDraftRecipient(name=found.name, line=found.line))
    return resolved


async def _written(
    *,
    instruction: str,
    recipients: Sequence[str],
    conversation: Sequence[ConversationLine],
    runtime: ToolRuntime[LiaRuntimeContext, Any],
    owner: UUID,
    language: str,
) -> str | UnifiedToolOutput:
    """LIA's writer's words for an instruction, or the refusal saying why there are none."""
    try:
        text = await draft_sms_body(
            instruction=instruction,
            recipients=recipients,
            conversation=conversation,
            user_language=language,
            user_id=str(owner),
            config=runtime.config,
        )
    except UsageLimitExceededError:
        return _failure(
            ToolErrorCode.RATE_LIMIT_EXCEEDED,
            "A spending ceiling refused writing the SMS: give its exact words, or try later.",
        )
    except StructuredOutputError:
        return _failure(
            ToolErrorCode.EXTERNAL_API_ERROR, "The SMS could not be written: give its exact words."
        )
    return text or _failure(ToolErrorCode.EMPTY_RESULT, "No SMS was written: give its words.")


async def _words(
    *,
    tool: str,
    body: str | None,
    instruction: str | None,
    runtime: ToolRuntime[LiaRuntimeContext, Any],
    recipients: Sequence[str],
    conversation: Sequence[ConversationLine],
    owner: UUID,
    language: str,
) -> str | UnifiedToolOutput:
    """The SMS's words: the person's own, else LIA's writer's (ADR-383); checked as the door does."""
    settled = settle_words(
        tool=tool, body=body, instruction=instruction, person_words=person_words_of(runtime)
    )
    if settled.body is not None:
        text: str | UnifiedToolOutput = settled.body.strip()
    elif settled.instruction:
        text = await _written(
            instruction=settled.instruction,
            recipients=recipients,
            conversation=conversation,
            runtime=runtime,
            owner=owner,
            language=language,
        )
    else:
        return _failure(
            ToolErrorCode.MISSING_REQUIRED_PARAM,
            "Give the SMS's dictated words (body) or what it must say (content_instruction).",
        )
    if isinstance(text, UnifiedToolOutput):
        return text
    limit = room_for_words(settings.sms_send_max_body_chars, language)
    if len(text) > limit:
        return _failure(
            ToolErrorCode.CONSTRAINT_VIOLATION,
            f"The SMS is {len(text)} characters; at most {limit}. Shorten it.",
        )
    try:
        require_sendable_text(text)
    except StructuredValidationError:
        return _failure(
            ToolErrorCode.CONSTRAINT_VIOLATION,
            "The text looks like a code or a password: LIA never sends one. The user sends it "
            "from their phone.",
        )
    return text


def _draft(
    recipients: list[SmsDraftRecipient],
    body: str,
    in_reply_to: str | None,
    language: str,
    source: str,
) -> UnifiedToolOutput:
    """The SMS draft the person confirms; a nonce drawn now names its submission."""
    content = SmsDraftInput(
        recipients=recipients,
        body=body,
        in_reply_to_id=in_reply_to,
        nonce=secrets.token_hex(16),
        user_language=language,
    )
    logger.info(
        "sms_draft_prepared", source=source, recipients=len(recipients), answer=bool(in_reply_to)
    )
    return DraftService().create_draft(
        draft_type=DraftType.SMS,
        content=content.model_dump(),
        related_registry_ids=[],
        source_tool=source,
        user_language=language,
    )


@connector_tool(name="send_sms", agent_name="sms_agent", category="write")
async def send_sms_tool(
    recipients: Annotated[list[str], RECIPIENTS_DESCRIPTION],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    body: Annotated[str | None, BODY_DESCRIPTION] = None,
    content_instruction: Annotated[str | None, INSTRUCTION_DESCRIPTION] = None,
) -> UnifiedToolOutput:
    """Prepare an SMS sent from the user's own iPhone (a draft the user confirms first).

    Each recipient resolves to one mobile line.
    ``body`` holds the user's own words, dictated in quotes or after a colon, exactly as given;
    otherwise LIA writes the SMS from content_instruction. Nothing leaves before the user
    confirms the card.

    Args:
        recipients: Contact names or phone numbers, one per item.
        runtime: LangChain tool runtime.
        body: The dictated words, if any.
        content_instruction: What the SMS must say, when the words were not dictated.

    Returns:
        An ``SMS`` draft awaiting confirmation, or a refusal saying what to ask.
    """
    config = validate_runtime_config(runtime, SEND_SOURCE)
    if isinstance(config, UnifiedToolOutput):
        return config
    owner = parse_user_id(config.user_id)
    # The turn's declared language (ADR-323): the writer's fallback and the card's.
    language = resolve_language()
    if not await _sending_ready(owner):
        return _failure(ToolErrorCode.CONFIGURATION_ERROR, _NOT_READY_MESSAGE)
    bound = settings.sms_send_max_recipients
    if not recipients or len(recipients) > bound:
        return _failure(ToolErrorCode.CONSTRAINT_VIOLATION, f"Give 1 to {bound} recipients.")
    resolved = await _resolve_all(owner, recipients)
    if isinstance(resolved, UnifiedToolOutput):
        return resolved
    words = await _words(
        tool=SEND_SOURCE,
        body=body,
        instruction=content_instruction,
        runtime=runtime,
        recipients=[recipient.name for recipient in resolved],
        conversation=(),
        owner=owner,
        language=language,
    )
    if isinstance(words, UnifiedToolOutput):
        return words
    return _draft(resolved, words, None, language, SEND_SOURCE)


async def _answer_line(owner: UUID, answered: SmsView) -> SmsDraftRecipient | UnifiedToolOutput:
    """The line an answer goes to: the number that texted, else the sender's ONE mobile line."""
    line = reply_line(answered.sender)
    if line is not None:
        return SmsDraftRecipient(name=answered.display_name or line, line=line)
    found = await resolve_mobile_line(owner, answered.display_name or answered.sender)
    if found.kind != "resolved":
        return _unresolved(answered.display_name or answered.sender, found)
    return SmsDraftRecipient(name=found.name, line=found.line)


@connector_tool(name="reply_sms", agent_name="sms_agent", category="write")
async def reply_sms_tool(
    message_id: Annotated[str, MESSAGE_ID_DESCRIPTION],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    body: Annotated[str | None, BODY_DESCRIPTION] = None,
    content_instruction: Annotated[str | None, INSTRUCTION_DESCRIPTION] = None,
) -> UnifiedToolOutput:
    """Prepare the answer to a received SMS, sent from the user's own iPhone (a draft first).

    The answer goes to the number that texted (a sender that is a name: their one mobile line).
    ``body`` holds the user's own words, dictated in quotes or after a colon, exactly as given;
    otherwise LIA writes the answer from content_instruction, reading the answered SMS and the
    thread's latest messages with the user's SMS assistant consent.

    Args:
        message_id: The received SMS's UUID.
        runtime: LangChain tool runtime.
        body: The dictated words, if any.
        content_instruction: What the answer must say, when the words were not dictated.

    Returns:
        An ``SMS`` draft awaiting confirmation, or a refusal saying what to ask.
    """
    config = validate_runtime_config(runtime, REPLY_SOURCE)
    if isinstance(config, UnifiedToolOutput):
        return config
    owner = parse_user_id(config.user_id)
    # The turn's declared language (ADR-323): the writer's fallback and the card's.
    language = resolve_language()
    if not await _sending_ready(owner):
        return _failure(ToolErrorCode.CONFIGURATION_ERROR, _NOT_READY_MESSAGE)
    try:
        context = await read_answer_context(owner, UUID(message_id))
    except ValueError:
        return _failure(ToolErrorCode.INVALID_INPUT, "message_id is the UUID a read tool returned.")
    except AuthorizationError:
        return _failure(
            ToolErrorCode.FORBIDDEN,
            "Reading SMS needs the user's SMS assistant consent (Settings > SMS): tell them.",
        )
    except ResourceNotFoundError:
        return _failure(ToolErrorCode.NOT_FOUND, "No SMS has this id: read it again.")
    answered = context.answered
    if answered.direction != "in":
        return _failure(
            ToolErrorCode.INVALID_INPUT,
            "Only a received SMS is answered; to write to that number again, use send_sms_tool.",
        )
    recipient = await _answer_line(owner, answered)
    if isinstance(recipient, UnifiedToolOutput):
        return recipient
    words = await _words(
        tool=REPLY_SOURCE,
        body=body,
        instruction=content_instruction,
        runtime=runtime,
        # Whom it addresses as the person sees them: the assist hands the same (§ 5.9).
        recipients=[context.addressee],
        conversation=context.thread,
        owner=owner,
        language=language,
    )
    if isinstance(words, UnifiedToolOutput):
        return words
    return _draft([recipient], words, message_id, language, REPLY_SOURCE)


def submission_key(draft: SmsDraftInput) -> UUID:
    """The submission a confirmed draft makes: what is sent, and the nonce drawn with it."""
    named = {
        "lines": [recipient.line for recipient in draft.recipients],
        "body": draft.body,
        "in_reply_to": draft.in_reply_to_id,
        "nonce": draft.nonce,
    }
    return uuid5(_SUBMISSION_NAMESPACE, json.dumps(named, sort_keys=True, ensure_ascii=False))


def _door_code(error: BaseAPIException) -> str:
    """The code a door refusal names (its detail's ``error_code``)."""
    detail = error.detail if isinstance(error.detail, dict) else {}
    return str(detail.get("error_code") or "")


def _settled(draft: SmsDraftInput, result: SmsSendResult) -> dict[str, Any]:
    """What a confirmed SMS became: handed over for all, for some, for none, or not known."""
    states = [outcome.state for outcome in result.outcomes]
    outcomes = [outcome.model_dump(mode="json") for outcome in result.outcomes]
    if states and all(state == "emailed" for state in states):
        names = ", ".join(recipient.name for recipient in draft.recipients)
        return {"success": True, "name": names, "outcomes": outcomes}
    if any(state == "emailed" for state in states):
        return {"success": False, "error_code": "PARTIAL_SEND", "outcomes": outcomes}
    if states and all(state == "failed" for state in states):
        return {"success": False, "error_code": "SMS_NOT_HANDED_OVER", "outcomes": outcomes}
    return {"success": False, "error_code": "SMS_HAND_OFF_UNKNOWN", "outcomes": outcomes}


async def execute_sms_draft(
    draft_content: dict[str, Any], user_id: UUID, deps: object
) -> dict[str, Any]:
    """Run a confirmed SMS draft through the one sending door (``author="assistant"``).

    Registered in ``draft_executor_registry``; the effect gate claims the act before it runs and
    closes it from this explicit result (ADR-263). A refusal is returned by its code, worded on
    the card (``core/i18n_draft_refusals``); nothing here says « sent ».

    Args:
        draft_content: The ``SmsDraftInput`` the person confirmed.
        user_id: Whose SMS.
        deps: Unused: the door opens its own sessions.

    Returns:
        ``success`` with the recipients' names when every e-mail was handed over; else
        ``success: False`` with the code the card tells, and each recipient's outcome.
    """
    try:
        draft = SmsDraftInput.model_validate(draft_content)
    except ValidationError:
        return {"success": False, "error_code": "INVALID_DRAFT"}
    request = SmsSendRequest(
        recipients=tuple(recipient.line for recipient in draft.recipients),
        body=draft.body,
        in_reply_to=UUID(draft.in_reply_to_id) if draft.in_reply_to_id else None,
        idempotency_key=submission_key(draft),
    )
    try:
        result = await send_sms(user_id, request, author="assistant")
    except (ResourceConflictError, AuthorizationError) as error:
        code = _door_code(error)
        return {
            "success": False,
            "error_code": (
                "SMS_SEND_CAP"
                if code in _CAPS
                else "SMS_SENDING_NOT_READY" if code in _NOT_READY else "SMS_DRAFT_REFUSED"
            ),
        }
    except StructuredValidationError, ResourceNotFoundError:
        return {"success": False, "error_code": "SMS_DRAFT_REFUSED"}
    return _settled(draft, result)


__all__ = [
    "REPLY_SOURCE",
    "SEND_SOURCE",
    "execute_sms_draft",
    "reply_sms_tool",
    "send_sms_tool",
    "submission_key",
]
