"""
LangChain v1 tools for Gmail operations.

Pattern:
    @tool
    async def my_tool(
        arg: str,
        runtime: ToolRuntime,  # Unified access to runtime resources
    ) -> UnifiedToolOutput:
        user_id = tool_user_id_str(runtime)
        # Use runtime.config, runtime.store, runtime.state, etc.

Data Registry Mode (LOT 5):
    - Tools return UnifiedToolOutput (migrated from StandardToolOutput 2025-12-30)
    - Data Registry mode enabled via registry_enabled=True class attribute
    - Uses ToolOutputMixin for registry item creation
    - parallel_executor detects UnifiedToolOutput and extracts registry
    - Registry propagates to state and SSE stream for frontend rendering

Migration Note (2025-12-30):
    - Migrated from StandardToolOutput to UnifiedToolOutput
    - All functions now return UnifiedToolOutput directly (no conversion needed)
    - Factory methods used: UnifiedToolOutput.data_success(), UnifiedToolOutput.failure()
"""

from typing import Annotated, Any
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import BaseModel

from src.core.config import settings
from src.core.constants import EMAILS_TOOL_ID_BATCH_MAX
from src.core.field_names import (
    FIELD_PAGE_CEILING,
    FIELD_SEARCH_TRUNCATED,
    FIELD_SET_ASIDE_ON_PAGE,
)
from src.core.i18n import get_locale_for_language
from src.core.i18n_api_messages import APIMessages
from src.domains.agents.constants import AGENT_EMAIL, CONTEXT_DOMAIN_EMAILS
from src.domains.agents.context import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.context.runtime_context import (
    LiaRuntimeContext,
    tool_owner_identity,
)
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.emails.authorship import person_words_of, settle_words
from src.domains.agents.emails.catalogue_manifests import (
    MAIL_DRIVE_FILES_DESCRIPTION,
    MAIL_FILE_NAMES_DESCRIPTION,
    NEW_MAIL_BODY_DESCRIPTION,
    NEW_MAIL_INSTRUCTION_DESCRIPTION,
    REPLY_BODY_DESCRIPTION,
    REPLY_INSTRUCTION_DESCRIPTION,
    SEND_SUBJECT_DESCRIPTION,
)
from src.domains.agents.emails.content_generation import resolve_email_content
from src.domains.agents.emails.detail_levels import (
    DEFAULT_DETAIL,
    EmailDetail,
    apply_detail_level,
    coerce_detail,
)
from src.domains.agents.emails.get_emails_manifest import WHOLE_CONVERSATION_DESCRIPTION
from src.domains.agents.emails.mail_query import normalize_gmail_query
from src.domains.agents.emails.message_finishing import finish_messages
from src.domains.agents.emails.previous_reply import answered_fields
from src.domains.agents.tools.base import ConnectorTool
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.draft_source_preview import (
    capture_preview_destination,
    capture_preview_source,
    require_preview_record,
)
from src.domains.agents.tools.email_address_validation import (
    validate_email_addresses,
    validate_send_email_inputs,
)
from src.domains.agents.tools.email_draft_formatting import forward_draft_output, reply_draft_output
from src.domains.agents.tools.email_files import (
    card_files,
    original_files,
    separate_file_sources,
    signed_body,
)
from src.domains.agents.tools.email_reading import fetch_messages, what_the_page_leaves_out
from src.domains.agents.tools.exceptions import (
    EmailValidationError,
)
from src.domains.agents.tools.mailbox_draft_base import (
    MAIL_SEARCH_REFUSALS,
    refusal,
    refusal_for,
)
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.reply_writing import reply_words
from src.domains.agents.tools.runtime_helpers import (
    get_user_preferences,
    resolve_recipients_to_emails,
)
from src.domains.agents.tools.validation_helpers import validate_positive_int_or_default
from src.domains.connectors.clients.email_compose import reply_recipients
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.mail_authorship import attach_mail_authorship
from src.domains.connectors.mail_reply_states import attach_reply_states
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.readable_mail import search_readable_mail
from src.domains.shared.lia_own_mail import lia_addresses_of, without_lia_traffic
from src.infrastructure.owner_identity import OwnerIdentity

logger = structlog.get_logger(__name__)


# ============================================================================
# CONTEXT REGISTRATION
# ============================================================================


class EmailItem(BaseModel):
    """
    Standardized email item schema for context manager.

    Used for reference resolution (e.g., "the 2nd email", "the one from John",
    "the draft for Marie" — a mailbox draft is always from the person, so it is
    found by its recipient).
    """

    id: str  # Gmail message ID
    snippet: str  # Email preview text
    from_email: str = ""  # Sender email
    subject: str = ""  # Email subject
    to: str = ""  # Recipients, as the message states them


# Register email context types for context manager
# This enables contextual references like "the 2nd email", "the one from John"
ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_EMAILS,  # Primary identifier (domain-based architecture)
        agent_name=AGENT_EMAIL,
        item_schema=EmailItem,  # Type-safe validation
        primary_id_field="id",
        display_name_field="snippet",
        # The STORED payload's keys (ADR-367): `from` carries the sender's name
        # AND address (`from_email` is the address alone, or None); the preview
        # is content, read only when no sender, subject or recipient matches.
        reference_fields=["from", "subject", "to"],
        content_reference_fields=["snippet"],
        # Two e-mails from one sender, in one thread: the date tells them apart.
        candidate_fields=["from", "subject", "date_formatted"],
        icon="📧",  # Optional emoji for UI
    )
)


# ============================================================================
# TOOL 1: GET EMAILS (Unified - replaces search + details)
# ============================================================================


# ============================================================================
# TOOL IMPLEMENTATION CLASSES (Phase 3.2 - New Architecture)
# ============================================================================


class GetEmailsTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """
    Unified email retrieval tool — one tool, three detail levels (ADR-287).

    Modes:
    1. Query mode: query provided → search, then what ``detail`` asks for
    2. ID mode: message_id/message_ids provided → fetch specific emails, or
       with ``whole_conversation`` the messages of one's conversation
    3. No params: latest emails

    Detail levels (``detail``) shape what the MODEL reads; every level reads
    the messages whole, so the card always draws the body and the attachments:
    - ``metadata``: no body for the model (kept for the card, ``meta.display``)
    - ``full`` (default): bodies fetched, each served one PART at a time
      (``part``, paginated by paragraph under ``emails_body_part_tokens``)
    - ``summary``: a digest per message, computed once and cached

    A search continues with ``page_token`` / ``next_page_token``; the total is
    the provider's ESTIMATE (``result_size_estimate``), never the page size.

    Data Registry Mode (LOT 5.3):
    - registry_enabled=True: Returns UnifiedToolOutput with registry items
    - Registry items contain full email data for frontend rendering
    - parallel_executor extracts registry and routes to SSE stream

    Benefits vs old architecture:
    - Single tool instead of two (search + details)
    - No need for chained calls (search → details)
    - Simplified LLM reasoning (one tool covers all read operations)
    - Reduced token consumption in manifests/prompts
    """

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = "email"

    # Data Registry mode enabled
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize unified get emails tool."""
        super().__init__(tool_name="get_emails_tool", operation="get")

    async def execute_api_call(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Execute unified email retrieval - query mode or ID mode.

        Query mode: Search + fetch full details for each result
        ID mode: Direct fetch with full details
        """
        query: str | None = kwargs.get("query")
        message_id: str | None = kwargs.get("message_id")
        message_ids: list[str] | None = kwargs.get("message_ids")
        use_cache: bool = kwargs.get("use_cache", True)
        user_timezone: str = kwargs.get("user_timezone", "UTC")
        locale: str = kwargs.get("locale", get_locale_for_language(None))
        detail = coerce_detail(kwargs.get("detail"))
        part = validate_positive_int_or_default(kwargs.get("part"), 1)
        conversation_cut = False
        if kwargs.get("whole_conversation"):
            if not message_id:
                return refusal(
                    ToolErrorCode.INVALID_INPUT,
                    "whole_conversation starts from one message: pass message_id.",
                )
            conversation = await client.get_conversation(message_id, EMAILS_TOOL_ID_BATCH_MAX)
            message_ids = [str(item["id"]) for item in conversation["messages"]]
            conversation_cut = bool(conversation["truncated"])

        # Which mailbox is LIA's own: asked once, for the reading and the reply states.
        lia_addresses = await lia_addresses_of(user_id)
        # Who the person is: which side of a search they asked for, which mail they wrote.
        owner = tool_owner_identity(self.runtime)
        # Route to appropriate mode
        if message_id or message_ids:
            result = await self._execute_by_ids(
                client,
                user_id,
                message_id,
                message_ids,
                use_cache,
                user_timezone,
                locale,
                lia_addresses=lia_addresses,
            )
        else:
            result = await self._execute_by_query(
                client,
                user_id,
                query or "",
                kwargs.get("max_results"),
                use_cache,
                user_timezone,
                locale,
                lia_addresses=lia_addresses,
                owner=owner,
                detail=detail,
                page_token=kwargs.get("page_token"),
            )
        if "error_code" in result:
            return result
        # Where each message stands in its conversation (ADR-379): one read for the page.
        await attach_reply_states(
            client, result["emails"], lia_addresses=lia_addresses, user_timezone=user_timezone
        )
        # Which messages the person wrote, sent or drafted (ADR-412): no read of its own.
        attach_mail_authorship(result["emails"], owner)
        await self._shape_for_detail(result["emails"], user_id, detail, part, locale)
        from src.domains.agents.tools.email_card_binding import bind_email_card_accounts

        result["emails"] = bind_email_card_accounts(client, result["emails"])
        result["detail"] = detail.value
        result["conversation_truncated"] = conversation_cut or None
        return result

    async def _shape_for_detail(
        self,
        emails: list[dict[str, Any]],
        user_id: UUID,
        detail: EmailDetail,
        part: int,
        locale: str,
    ) -> None:
        """Give each message the shape its level asks for (ADR-287).

        ``summary`` condenses first — one digest per message, computed once
        and cached — then the level sheds the bodies the digests replace.
        """
        if detail is EmailDetail.SUMMARY and emails:
            from src.domains.agents.emails.digest import EmailDigestService

            # The runtime's config carries the turn's token-tracking callback:
            # without it the digests are spent and never recorded (ADR-272).
            runtime = self.runtime
            await EmailDigestService().digest_many(
                user_id=str(user_id),
                emails=emails,
                language=locale,
                config=runtime.config if runtime else None,
            )
        apply_detail_level(
            emails, detail=detail, part=part, part_tokens=settings.emails_body_part_tokens
        )

    async def _execute_by_query(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        query: str,
        max_results: int | None,
        use_cache: bool,
        user_timezone: str,
        locale: str,
        *,
        lia_addresses: frozenset[str],
        owner: OwnerIdentity,
        detail: EmailDetail = DEFAULT_DETAIL,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        """
        Search emails by query and read each hit whole, whatever the level.

        The level shapes what the MODEL reads (``_shape_for_detail``), never
        what the card draws: a ``metadata`` listing used to read headers only,
        so its cards showed no body and no attachment. A client whose hits are
        already whole (``SEARCH_HITS_ARE_WHOLE``: Gmail, IMAP) is not asked for
        them again — N+1 requests for N hits — and one that lists a preview
        (Graph) is asked once per hit.

        LIA's own traffic is never read back: its SMS command e-mails (spec
        2026-11-18: their subject is the sending code) and what it exchanged with
        the person from its own mailbox (spec 2026-12-23: it would offer to answer
        its own e-mail; nothing here proves who sent one, so none is named « from
        LIA » either). The door reads on past it (``connectors/readable_mail``):
        the number asked is the number answered, and the page says how many of
        LIA's were passed over (ADR-185).

        A search of the person's RECEIVED mail (``mail_query``: a needle with no
        folder) passes over, at the same door, what ``owner`` wrote without
        receiving it, and keeps the notes they sent themselves: the number asked
        is the number of received messages answered (owner's rule, 2026-12-26).
        """
        normalized = normalize_gmail_query(query)
        query = normalized.text

        # Determine max_results: the published default (ADR-184: one contract),
        # not the maximum.
        max_results = validate_positive_int_or_default(
            max_results, settings.emails_tool_default_limit
        )

        # Cap at the domain setting (settings.emails_tool_default_max_results)
        security_cap = settings.emails_tool_default_max_results
        if max_results > security_cap:
            # A clamp is a mechanical repair, never a defect (ADR-184): the bound is published
            # to the planner and to the loop's schema; a model that still exceeds it is said at INFO.
            logger.info(
                "get_emails_limit_capped",
                requested_max_results=max_results,
                capped_max_results=security_cap,
            )
            max_results = security_cap

        try:
            found = await search_readable_mail(
                client,
                query,
                count=max_results,
                lia_addresses=lia_addresses,
                page_token=page_token,
                use_cache=use_cache,
                received_by=owner if normalized.received_only else None,
            )
        except MAIL_SEARCH_REFUSALS as error:
            # The query refused as the mailbox reads it — a folder said with
            # the folders that exist, never the inbox read in its place; never
            # an internal error.
            return refusal_for(error)

        if client.SEARCH_HITS_ARE_WHOLE:
            emails = await finish_messages(client, found.messages)
        else:
            emails = await self._fetch_full_details(
                client, user_id, [hit["id"] for hit in found.messages], use_cache
            )

        logger.info(
            "get_emails_query_success",
            user_id=str(user_id),
            query_length=len(query),
            total_results=len(emails),
            own_set_aside=found.own_set_aside,
            received_only=normalized.received_only,
            unreceived_set_aside=found.unreceived_set_aside,
            stopped_short=found.stopped_short,
            detail=detail.value,
            from_cache=found.from_cache,
        )

        return {
            "emails": emails,
            "query": query,
            "from_cache": found.from_cache,
            "user_timezone": user_timezone,
            "locale": locale,
            "mode": "query",
            # F11: a hit listed but not read makes the page partial.
            "failed_read_count": len(found.messages) - len(emails) + found.skipped_hits,
            # ADR-185: the provider's ESTIMATE, published as one — never the page size.
            "result_size_estimate": found.size_estimate,
            "next_page_token": found.next_page_token,
            FIELD_SET_ASIDE_ON_PAGE: found.own_set_aside or None,
            FIELD_SEARCH_TRUNCATED: found.stopped_short or None,
            # A count asked above the ceiling arrives brought down to it: a full page the
            # mailbox goes on after says so (ADR-185), never « all of them ».
            FIELD_PAGE_CEILING: (
                security_cap
                if max_results >= security_cap
                and len(emails) >= security_cap
                and found.next_page_token
                else None
            ),
        }

    async def _execute_by_ids(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        message_id: str | None,
        message_ids: list[str] | None,
        use_cache: bool,
        user_timezone: str,
        locale: str,
        *,
        lia_addresses: frozenset[str],
    ) -> dict[str, Any]:
        """
        Fetch emails by ID(s) with full details.
        """
        # Determine IDs to fetch
        if message_ids and len(message_ids) > 0:
            ids_to_fetch = message_ids
        elif message_id:
            ids_to_fetch = [message_id]
        else:
            raise ValueError("Either message_id or message_ids must be provided for ID mode")

        # Cap batch size
        if len(ids_to_fetch) > EMAILS_TOOL_ID_BATCH_MAX:
            # A clamp is a mechanical repair, never a defect (ADR-184): the bound is published
            # to the planner and to the loop's schema; a model that still exceeds it is said at INFO.
            logger.info(
                "get_emails_batch_capped",
                user_id=str(user_id),
                requested=len(ids_to_fetch),
                capped=EMAILS_TOOL_ID_BATCH_MAX,
            )
            ids_to_fetch = ids_to_fetch[:EMAILS_TOOL_ID_BATCH_MAX]

        # Fetch full details; LIA's own traffic is never read back (its SMS command e-mails,
        # spec 2026-11-18; what it exchanged with the person by e-mail, spec 2026-12-23).
        fetched = await self._fetch_full_details(client, user_id, ids_to_fetch, use_cache)
        emails_with_details, own = without_lia_traffic(fetched, lia_addresses)

        logger.info(
            "get_emails_id_success",
            user_id=str(user_id),
            total_fetched=len(emails_with_details),
        )

        return {
            "emails": emails_with_details,
            "query": None,
            "from_cache": False,  # Batch doesn't track individual cache status
            "user_timezone": user_timezone,
            "locale": locale,
            "mode": "id",
            "message_ids": ids_to_fetch,
            "failed_read_count": len(ids_to_fetch) - len(fetched),
            FIELD_SET_ASIDE_ON_PAGE: own or None,
        }

    async def _fetch_full_details(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        message_ids: list[str],
        use_cache: bool,
    ) -> list[dict[str, Any]]:
        """
        Fetch full details for a list of message IDs (parallel).
        """
        return await fetch_messages(client, message_ids, use_cache=use_cache)

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """
        Format as Data Registry UnifiedToolOutput with full email details.
        """
        if "error_code" in result:
            return UnifiedToolOutput.failure(
                message=str(result["message"]), error_code=str(result["error_code"])
            )
        emails = result.get("emails", [])
        query = result.get("query")
        from_cache = result.get("from_cache", False)
        user_timezone = result.get("user_timezone", "UTC")
        locale = result.get("locale", get_locale_for_language(None))

        # Use ToolOutputMixin helper (with timezone conversion); the level and
        # the paging travel with the items (ADR-287, ADR-185: an estimate is
        # published as one, never as a count).
        output = self.build_emails_output(
            emails=emails,
            query=query,
            from_cache=from_cache,
            user_timezone=user_timezone,
            locale=locale,
            detail=result.get("detail"),
            result_size_estimate=result.get("result_size_estimate"),
            next_page_token=result.get("next_page_token"),
            conversation_truncated=result.get("conversation_truncated"),
            **{
                field: result.get(field)
                for field in (FIELD_SET_ASIDE_ON_PAGE, FIELD_SEARCH_TRUNCATED)
            },
        )
        if failed := result.get("failed_read_count"):
            output.metadata["failed_read_count"] = failed
        output.message += what_the_page_leaves_out(result)
        return output


# Create unified tool instance (singleton)
_get_emails_tool_instance = GetEmailsTool()


@connector_tool(
    name="get_emails",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="read",
)
async def get_emails_tool(
    query: Annotated[
        str | None, "Gmail search query (optional, supports all Gmail operators)"
    ] = None,
    message_id: Annotated[str | None, "Gmail message ID for direct fetch (optional)"] = None,
    message_ids: Annotated[
        list[str] | None, "List of Gmail message IDs for batch fetch (optional)"
    ] = None,
    whole_conversation: Annotated[bool, WHOLE_CONVERSATION_DESCRIPTION] = False,
    max_results: Annotated[
        int, "Maximum number of results for query mode (see the catalogue for the bound)"
    ] = settings.emails_tool_default_limit,
    detail: Annotated[
        str,
        "What each message carries: 'metadata' (no body, for listings), 'full' "
        "(default; the clean body, one part at a time) or 'summary' (a digest per "
        "message for syntheses over many messages)",
    ] = "full",
    page_token: Annotated[
        str | None, "next_page_token of a previous page, to continue the same search"
    ] = None,
    part: Annotated[int, "1-based part of a long body under 'full' (see body_parts)"] = 1,
    use_cache: Annotated[bool, "Use cached results if available (default True)"] = True,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Get emails — unified search and retrieval, three detail levels (ADR-287).

    Modes:
    - Query mode: get_emails_tool(query="from:john") → search, then ``detail``
    - ID mode: get_emails_tool(message_id="abc123") → fetch one message
    - Batch mode: get_emails_tool(message_ids=["abc", "def"]) → fetch several
    - Conversation mode: get_emails_tool(message_id="abc", whole_conversation=True)
    - List mode: get_emails_tool() → latest messages

    Detail levels:
    - metadata: sender, subject, date, snippet, labels, attachments; no body
    - full (default): the clean text body, paginated by paragraph (``part``)
    - summary: a digest per message, computed once and cached

    Gmail search operators (for query mode):
    - from:john@example.com - Emails from specific sender
    - to:jane@example.com - Emails to specific recipient
    - subject:meeting - Emails with keyword in subject
    - is:unread - Unread emails
    - has:attachment - Emails with attachments
    - after:2025/01/01 - Emails after date
    - label:inbox - Emails with specific label

    Args:
        query: Gmail search query (optional)
        message_id: Specific message ID to fetch (optional)
        message_ids: List of message IDs for batch fetch (optional)
        whole_conversation: Read the conversation of ``message_id`` instead
        max_results: Maximum number of results for query mode (the catalogue
            publishes the default and the bound)
        detail: ``metadata`` | ``full`` | ``summary``
        page_token: Continuation token of a previous page
        part: 1-based body part under ``full``
        use_cache: Use cached results if available (default True)
        runtime: Tool runtime (injected)

    Returns:
        UnifiedToolOutput with registry items containing the messages;
        ``set_aside_on_page``, when present, counts LIA's own e-mails (what it
        exchanged with the account owner from its own mailbox, and its SMS command
        e-mails), never read back: a search reads on past them to the number asked;
        ``search_truncated``, when present, says it stopped before that number: more
        may match, and ``next_page_token`` continues it. And
        each message carries `reply_state` when its mailbox could tell where it
        stands in its conversation: `answered` (the person already replied;
        `summary` says when, to whom and their first words), `answer_drafted`
        (an unsent reply sits in their drafts), `unanswered`, and for a message
        the person sent `reply_received` or `awaiting_reply`; `not_checked` or
        no `reply_state` means not known.
    """
    # Get user timezone/locale for formatting (cached per user, valid BCP 47)
    user_timezone, _, locale = await get_user_preferences(runtime)

    # Delegate to unified tool instance
    result = await _get_emails_tool_instance.execute(
        runtime=runtime,
        query=query,
        message_id=message_id,
        message_ids=message_ids,
        whole_conversation=whole_conversation,
        max_results=max_results,
        detail=detail,
        page_token=page_token,
        part=part,
        use_cache=use_cache,
        user_timezone=user_timezone,
        locale=locale,
    )

    # Dynamic save mode: ID params → CURRENT (preserves search list), else → LIST
    if isinstance(result, UnifiedToolOutput):
        if message_id or message_ids:
            result.context_save_mode = ContextSaveMode.CURRENT
        else:
            result.context_save_mode = ContextSaveMode.LIST

    return result


# ============================================================================
# TOOL 3: SEND EMAIL (Data Registry LOT 5.4 - Draft/HITL Integration)
# ============================================================================


class SendEmailDraftTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """
    Send email tool with Draft/HITL integration.

    Data Registry LOT 5.4: Write operations with confirmation flow.

    This tool creates a DRAFT that requires user confirmation before sending.
    The actual email is NOT sent until the user confirms via HITL.

    Flow:
    1. Tool creates draft → UnifiedToolOutput with requires_confirmation=True
    2. LIAToolNode detects requires_confirmation → sets pending_draft_critique
    3. Graph routes to draft_critique node
    4. User confirms/edits/cancels via HITL
    5. On confirm: execute_fn sends the email

    Benefits:
    - User can review email before sending
    - User can edit subject/body before confirming
    - Prevents accidental email sends
    - Audit trail of drafts and confirmations
    """

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = "email"

    # Data Registry mode enabled - creates draft for HITL confirmation
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize send email draft tool."""
        super().__init__(tool_name="send_email_tool", operation="send_draft")

    async def execute(
        self,
        runtime: ToolRuntime[LiaRuntimeContext, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        """
        Execute send email with automatic recipient resolution.

        If 'to', 'cc', or 'bcc' is a name instead of an email, automatically searches
        contacts to find the email address using the centralized helper.

        This enables flows like:
        - User says "my wife" → memory resolves to "Jane Smith"
        - Planner uses "Jane Smith" as recipient
        - This method resolves "Jane Smith" → "jane.smith@example.com"
        """
        # Resolve recipient fields via centralized helper
        # Each field is resolved independently: "Name" → "Name <email>"
        for field in ("to", "cc", "bcc"):
            value = kwargs.get(field, "")
            if value:
                resolved = await resolve_recipients_to_emails(runtime, value, field)
                if resolved:
                    kwargs[field] = resolved

        return await super().execute(runtime=runtime, **kwargs)

    async def execute_api_call(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Prepare email draft data (no API call yet).

        The actual send happens after user confirms via HITL.
        Note: Content generation (if content_instruction was provided) is handled
        by send_email_tool BEFORE calling this method.

        Args:
            client: GoogleGmailClient (not used here, but required by base class)
            user_id: User UUID
            **kwargs: Email parameters (to, subject, body, cc, bcc, is_html)

        Returns:
            Dict with email draft data for Data Registry formatting
        """
        to: str = kwargs["to"]
        subject: str | None = kwargs.get("subject")
        body: str | None = kwargs.get("body")
        cc: str | None = kwargs.get("cc")
        bcc: str | None = kwargs.get("bcc")
        is_html: bool = kwargs.get("is_html", False)

        # Centralized validation (DRY)
        validate_send_email_inputs(to, subject, body, cc, bcc)
        files, source_dependencies = separate_file_sources(
            await card_files(
                client, user_id, kwargs.get("file_names"), kwargs.get("drive_file_ids")
            )
        )

        # No PII at INFO: recipients/subjects are contents
        logger.info(
            "send_email_draft_prepared",
            user_id=str(user_id),
        )

        # Return draft data for Data Registry formatting
        # Note: No API call here - email will be sent after user confirms
        return {
            "to": to,
            "subject": subject,
            "body": await signed_body(user_id, body or "", is_html=is_html),
            "source_target": capture_preview_destination(client),
            "cc": cc,
            "bcc": bcc,
            "is_html": is_html,
            "files": files,
            "source_dependencies": source_dependencies,
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """
        Create email draft via DraftService.

        Returns UnifiedToolOutput with:
        - DRAFT registry item containing email content
        - requires_confirmation=True in metadata
        - Actions: confirm, edit, cancel

        The LIAToolNode will detect requires_confirmation and route
        to draft_critique node for HITL flow.
        """
        from src.domains.agents.drafts import create_email_draft

        # create_email_draft returns UnifiedToolOutput directly
        return create_email_draft(
            source_target=result.get("source_target"),
            source_dependencies=result.get("source_dependencies", []),
            to=result["to"],
            subject=result["subject"],
            body=result["body"],
            cc=result.get("cc"),
            bcc=result.get("bcc"),
            is_html=result.get("is_html", False),
            files=result.get("files"),
            source_tool="send_email_tool",
            user_language=self.get_user_language(),
        )


# Create tool instance (singleton)
_send_email_draft_tool_instance = SendEmailDraftTool()


@connector_tool(
    name="send_email",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
async def send_email_tool(
    to: Annotated[str, "Recipient email address (or comma-separated list)"],
    subject: Annotated[str | None, SEND_SUBJECT_DESCRIPTION] = None,
    body: Annotated[str | None, NEW_MAIL_BODY_DESCRIPTION] = None,
    content_instruction: Annotated[str | None, NEW_MAIL_INSTRUCTION_DESCRIPTION] = None,
    cc: Annotated[str | None, "CC recipients (optional, comma-separated)"] = None,
    bcc: Annotated[str | None, "BCC recipients (optional, comma-separated)"] = None,
    is_html: Annotated[bool, "True if body is HTML, False for plain text (default False)"] = False,
    file_names: Annotated[list[str] | None, MAIL_FILE_NAMES_DESCRIPTION] = None,
    drive_file_ids: Annotated[list[str] | None, MAIL_DRIVE_FILES_DESCRIPTION] = None,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Send an e-mail to someone; the user confirms it before it leaves.

    Who writes it: `body` holds the user's own words, dictated in quotes or after a colon,
    exactly as given; otherwise give `content_instruction` (what the e-mail must say)
    and LIA's writer writes it in the user's own voice. An e-mail to the user
    THEMSELVES goes through ``send_email_to_me_tool`` instead (ADR-314).

    Args:
        to: Recipient email address (or comma-separated list).
        subject: The subject, when the user gave it; otherwise LIA writes it.
        body: The user's own words, dictated in quotes or after a colon.
        content_instruction: What the e-mail must say when the user did not dictate it.
        cc: CC recipients (optional, comma-separated).
        bcc: BCC recipients (optional, comma-separated).
        is_html: True if body is HTML, False for plain text.
        file_names: Files LIA holds, by name, to attach.
        drive_file_ids: Files of the person's drive, by id, to attach.
        runtime: Tool runtime (injected).

    Returns:
        UnifiedToolOutput with the e-mail's card, awaiting the user's confirmation.
    """
    # The person's words, else LIA's writer's: never the agent's own (ADR-383).
    words = settle_words(
        tool="send_email_tool",
        body=body,
        instruction=content_instruction,
        person_words=person_words_of(runtime),
    )
    content = await resolve_email_content(
        runtime=runtime,
        recipient=to,
        subject=subject,
        body=words.body,
        content_instruction=words.instruction,
    )
    if isinstance(content, UnifiedToolOutput):
        return content

    # Delegate to draft tool instance (Data Registry mode)
    return await _send_email_draft_tool_instance.execute(
        runtime=runtime,
        to=to,
        subject=content.subject,
        body=content.body,
        cc=cc,
        bcc=bcc,
        is_html=is_html and not content.written,
        file_names=file_names,
        drive_file_ids=drive_file_ids,
    )


# ============================================================================
# TOOL 4: REPLY EMAIL (LOT 5.4 - Draft/HITL Integration)
# ============================================================================


class ReplyEmailDraftTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """
    Reply email tool with Draft/HITL integration.

    Data Registry LOT 5.4: Write operations with confirmation flow.
    This tool creates a DRAFT (UnifiedToolOutput) that requires user confirmation before replying.
    """

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = "email"
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize reply email draft tool."""
        super().__init__(tool_name="reply_email_tool", operation="reply_draft")

    async def execute_api_call(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Prepare email reply draft data (no API call yet).

        The actual reply happens after user confirms via HITL.
        """
        message_id: str = kwargs["message_id"]
        # A blank text is no text: LIA's writer writes the reply (ADR-344, ADR-383).
        body = str(kwargs.get("body") or "").strip()
        reply_all: bool = kwargs.get("reply_all", False)

        if not message_id:
            raise EmailValidationError(
                APIMessages.email_field_required("message_id"),
                field="message_id",
            )

        # The original, in the provider-neutral vocabulary (ADR-287): Outlook and
        # iCloud carry no Gmail header tree, and their cards used to name nobody.
        original = await client.get_message(message_id)
        require_preview_record(original, "id", message_id)
        # Whether the person wrote it (ADR-412): their own e-mail is followed up, never answered.
        attach_mail_authorship([original], tool_owner_identity(self.runtime))
        # The person's words, else LIA's writer's; and what they already answered (ADR-379).
        words, previous = await reply_words(
            client,
            original,
            body=body,
            instruction=kwargs.get("content_instruction"),
            runtime=self.runtime,
            user_id=user_id,
            language=self.get_user_language(),
        )
        if isinstance(words, dict):
            return words
        body = words
        original_subject = str(original.get("subject") or "")
        original_from = str(original.get("from") or "")
        # The card shows whom the reply reaches, by the clients' own rule (ADR-344):
        # showing the sender alone, then imposing it, lost a reply-all's recipients.
        to, cc = reply_recipients(
            original_from,
            str(original.get("to") or ""),
            str(original.get("cc") or ""),
            own_address=await client.get_own_address(),
            reply_all=reply_all,
            reply_to=str(original.get("reply_to") or ""),
        )
        files, source_dependencies = separate_file_sources(
            await card_files(
                client, user_id, kwargs.get("file_names"), kwargs.get("drive_file_ids")
            )
        )

        logger.info(
            "reply_email_draft_prepared",
            user_id=str(user_id),
            message_id=message_id,
            reply_all=reply_all,
        )

        return {
            "message_id": message_id,
            "body": await signed_body(user_id, body),
            "source_target": capture_preview_source(client, item_id=message_id),
            "reply_all": reply_all,
            "original_subject": original_subject,
            "original_from": original_from,
            "to": to,
            "cc": cc,
            "thread_id": original.get("threadId"),
            "files": files,
            "source_dependencies": source_dependencies,
            # Whether the person already answered it (ADR-379): the card says so.
            **answered_fields(previous),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Build the typed confirmation card from the complete prepared content."""
        return reply_draft_output(result, self.get_user_language())


_reply_email_draft_tool_instance = ReplyEmailDraftTool()


@connector_tool(
    name="reply_email",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
async def reply_email_tool(
    message_id: Annotated[str, "Original message ID to reply to (required)"],
    body: Annotated[str | None, REPLY_BODY_DESCRIPTION] = None,
    reply_all: Annotated[bool, "Reply to all recipients (default False)"] = False,
    file_names: Annotated[list[str] | None, MAIL_FILE_NAMES_DESCRIPTION] = None,
    drive_file_ids: Annotated[list[str] | None, MAIL_DRIVE_FILES_DESCRIPTION] = None,
    content_instruction: Annotated[str | None, REPLY_INSTRUCTION_DESCRIPTION] = None,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Reply to an e-mail, in its thread; the user confirms the reply before it leaves.

    Who writes it: `body` holds the user's own words, dictated in quotes or after a colon,
    exactly as given; otherwise LIA's writer writes the reply from the received e-mail,
    in the user's own voice, following `content_instruction` when given (ADR-383).

    Args:
        message_id: Original message ID to reply to (required)
        body: The user's own words, dictated; absent, LIA writes the reply
        reply_all: Reply to all recipients (default False)
        file_names: Files LIA holds, by name, to attach
        drive_file_ids: Files of the person's drive, by id, to attach
        content_instruction: What the reply must say, when LIA writes it
        runtime: Tool runtime (injected)

    Returns:
        UnifiedToolOutput with DRAFT registry item and requires_confirmation=True
    """
    return await _reply_email_draft_tool_instance.execute(
        runtime=runtime,
        message_id=message_id,
        body=body,
        reply_all=reply_all,
        file_names=file_names,
        drive_file_ids=drive_file_ids,
        content_instruction=content_instruction,
    )


# ============================================================================
# TOOL 5: FORWARD EMAIL (LOT 5.4 - Draft/HITL Integration)
# ============================================================================


class ForwardEmailDraftTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """
    Forward email tool with Draft/HITL integration.

    Data Registry LOT 5.4: Write operations with confirmation flow.
    This tool creates a DRAFT (UnifiedToolOutput) that requires user confirmation before forwarding.
    """

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = "email"
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize forward email draft tool."""
        super().__init__(tool_name="forward_email_tool", operation="forward_draft")

    async def execute(
        self,
        runtime: ToolRuntime[LiaRuntimeContext, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        """
        Execute forward email with automatic recipient resolution.

        If 'to' or 'cc' is a name instead of an email, automatically searches
        contacts to find the email address using the centralized helper.

        This enables flows like:
        - User says "forward to my wife" → memory resolves to "Jane Smith"
        - Planner uses "Jane Smith" as recipient
        - This method resolves "Jane Smith" → "jane.smith@example.com"
        """
        # Resolve recipient fields via centralized helper
        # Each field is resolved independently: "Name" → "Name <email>"
        for field in ("to", "cc"):
            value = kwargs.get(field, "")
            if value:
                resolved = await resolve_recipients_to_emails(runtime, value, field)
                if resolved:
                    kwargs[field] = resolved

        return await super().execute(runtime=runtime, **kwargs)

    async def execute_api_call(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Prepare email forward draft data (no API call yet).

        The actual forward happens after user confirms via HITL.
        Includes attachment info for draft preview.
        """
        message_id: str = kwargs["message_id"]
        to: str = kwargs["to"]
        body: str | None = kwargs.get("body")
        cc: str | None = kwargs.get("cc")

        # Required fields validation
        if not message_id:
            raise EmailValidationError(
                APIMessages.email_field_required("message_id"),
                field="message_id",
            )
        if not to:
            raise EmailValidationError(
                APIMessages.email_field_required("to"),
                field="to",
            )

        # Email format validation (centralized helpers)
        validate_email_addresses(to, "to")
        if cc:
            validate_email_addresses(cc, "cc")

        # The original, in the provider-neutral vocabulary (ADR-287): Outlook and
        # iCloud carry no Gmail header tree.
        original = await client.get_message(message_id)
        require_preview_record(original, "id", message_id)
        original_subject = str(original.get("subject") or "")
        original_from = str(original.get("from") or "")
        attachments_info = original_files(original)
        files, source_dependencies = separate_file_sources(
            await card_files(
                client, user_id, kwargs.get("file_names"), kwargs.get("drive_file_ids")
            )
        )

        logger.info(
            "forward_email_draft_prepared",
            user_id=str(user_id),
            message_id=message_id,
            attachments_count=len(attachments_info),
        )

        return {
            "message_id": message_id,
            "to": to,
            "body": await signed_body(user_id, body or ""),
            "source_target": capture_preview_source(client, item_id=message_id),
            "cc": cc,
            "original_subject": original_subject,
            "original_from": original_from,
            # Include attachments for draft preview display
            "attachments": attachments_info,
            "files": files,
            "source_dependencies": source_dependencies,
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Build the typed confirmation card from the complete prepared content."""
        return forward_draft_output(result, self.get_user_language())


_forward_email_draft_tool_instance = ForwardEmailDraftTool()


@connector_tool(
    name="forward_email",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
async def forward_email_tool(
    message_id: Annotated[str, "Original message ID to forward (required)"],
    to: Annotated[str, "Forward recipient email (required)"],
    body: Annotated[str | None, "Additional message to prepend (optional)"] = None,
    cc: Annotated[str | None, "CC recipients (optional)"] = None,
    file_names: Annotated[list[str] | None, MAIL_FILE_NAMES_DESCRIPTION] = None,
    drive_file_ids: Annotated[list[str] | None, MAIL_DRIVE_FILES_DESCRIPTION] = None,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Forward an email in Gmail (with user confirmation).

    IMPORTANT: This tool creates a DRAFT that requires user confirmation.
    The forward is NOT sent until the user confirms via HITL.

    Creates a new thread with the forwarded message.

    Args:
        message_id: Original message ID to forward (required)
        to: Forward recipient email (required)
        body: Additional message to prepend (optional)
        cc: CC recipients (optional)
        file_names: Files LIA holds, by name, to attach
        drive_file_ids: Files of the person's drive, by id, to attach
        runtime: Tool runtime (injected)

    Returns:
        UnifiedToolOutput with DRAFT registry item and requires_confirmation=True
    """
    return await _forward_email_draft_tool_instance.execute(
        runtime=runtime,
        message_id=message_id,
        to=to,
        body=body,
        cc=cc,
        file_names=file_names,
        drive_file_ids=drive_file_ids,
    )


# ============================================================================
# TOOL 6: DELETE EMAIL (LOT 5.4 - Draft/HITL Integration)
# ============================================================================


class DeleteEmailDraftTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """
    Delete email tool with Draft/HITL integration.

    Data Registry LOT 5.4: Destructive operations require explicit confirmation.

    This tool creates a DRAFT that requires user confirmation before moving
    the email to trash. The email is NOT deleted until user confirms via HITL.

    Emails are moved to TRASH (soft delete). Recovery depends on the mailbox provider.
    Permanent deletion is NOT exposed through this tool for safety.

    Flow:
    1. Tool fetches email details → shows what will be deleted
    2. Creates DRAFT → UnifiedToolOutput with requires_confirmation=True
    3. Graph routes to draft_critique node
    4. User confirms/cancels via HITL
    5. On confirm: trash_email() moves to trash
    """

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = "email"
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize delete email draft tool."""
        super().__init__(tool_name="delete_email_tool", operation="delete_draft")

    async def execute_api_call(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Prepare email deletion draft data.

        First fetches email details to show user what will be deleted.
        The actual deletion happens after user confirms via HITL.
        """
        message_id: str = kwargs["message_id"]

        if not message_id:
            raise EmailValidationError(
                APIMessages.email_field_required("message_id"),
                field="message_id",
            )

        # Fetch email details to show user what will be deleted
        email = await client.get_message(message_id)
        require_preview_record(email, "id", message_id)
        headers = email.get("payload", {}).get("headers", [])
        header_dict = {h.get("name", "").lower(): h.get("value", "") for h in headers}

        # Store the raw truth: "" when the email has no subject. The localized
        # "(no subject)" fallback belongs to render time (preview_renderer),
        # never to the stored draft content.
        subject = header_dict.get("subject", "")
        from_addr = header_dict.get("from", "")
        date = header_dict.get("date", "")

        logger.info(
            "delete_email_draft_prepared",
            user_id=str(user_id),
            message_id=message_id,
        )

        return {
            "message_id": message_id,
            "subject": subject,
            "from": from_addr,
            "source_target": capture_preview_source(client, item_id=message_id),
            "date": date,
            "thread_id": email.get("threadId"),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """
        Create email deletion draft.

        Returns UnifiedToolOutput with requires_confirmation=True.
        Shows email subject and sender so user knows what will be deleted.
        """
        from src.domains.agents.drafts import create_email_delete_draft

        # create_email_delete_draft returns UnifiedToolOutput directly
        return create_email_delete_draft(
            source_target=result.get("source_target"),
            message_id=result["message_id"],
            subject=result.get("subject", ""),
            from_addr=result.get("from", ""),
            date=result.get("date", ""),
            thread_id=result.get("thread_id"),
            source_tool="delete_email_tool",
            user_language=self.get_user_language(),
        )


# Direct delete tool for execute_fn callback
_delete_email_draft_tool_instance = DeleteEmailDraftTool()


@connector_tool(
    name="delete_email",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
async def delete_email_tool(
    message_id: Annotated[str, "Message ID to delete (required)"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Move an email to trash in the connected mailbox (with user confirmation).

    IMPORTANT: This tool creates a DRAFT that requires user confirmation.
    The email is NOT deleted until the user confirms via HITL.

    Moves the email to TRASH (soft delete). Recovery depends on the mailbox
    provider; this tool guarantees no fixed retention period.

    Args:
        message_id: Gmail message ID to delete (required)
        runtime: Tool runtime (injected)

    Returns:
        UnifiedToolOutput with DRAFT registry item and requires_confirmation=True
    """
    return await _delete_email_draft_tool_instance.execute(
        runtime=runtime,
        message_id=message_id,
    )


# ============================================================================
# EXPORTS
# ============================================================================

__all__ = [
    # Unified tool (2026-01 - replaces search + details; ADR-287: three detail levels)
    "get_emails_tool",
    "GetEmailsTool",
    # Write operations
    "send_email_tool",
    "reply_email_tool",
    "forward_email_tool",
    "delete_email_tool",
    # Tool classes (Phase 3.2 / LOT 5.4 architecture)
    "SendEmailDraftTool",
    "ReplyEmailDraftTool",
    "ForwardEmailDraftTool",
    "DeleteEmailDraftTool",
]
