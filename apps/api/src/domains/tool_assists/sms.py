"""« Suggest a reply » to a received SMS (spec 2026-11-18, § 5.9; ADR-372).

The words are proposed, never sent: they fill the answer field, the person edits them, and only
their click sends. They come from the ONE writer the assistant's ``reply_sms_tool`` uses, handed
the same answer context (``agents/sms/answer_context``), so the same instruction gets the same
words on both surfaces. Handing SMS words to a model needs the person's SMS assistant consent
(ADR-357): it is asked before anything is opened, so a refusal reads nothing and files nothing.
"""

from __future__ import annotations

from typing import NoReturn
from uuid import UUID

from src.core.exceptions import AuthorizationError, ResourceNotFoundError
from src.domains.agents.sms.answer_context import read_answer_context
from src.domains.agents.sms.writing import draft_sms_body
from src.domains.email_share.recipient_match import reads_as_number
from src.domains.sms.read_authority import SMS_CONSENT_REQUIRED, require_read
from src.domains.telephony.phone_numbers import reply_line
from src.domains.tool_assists.door import AssistRun
from src.domains.workbench.errors import (
    ASSIST_CONSENT,
    ASSIST_EMPTY,
    ASSIST_FAILED,
    ASSIST_NOT_FOUND,
    ITEM_GONE,
    refuse,
)
from src.infrastructure.database.session import get_db_context


async def propose_sms_reply(run: AssistRun, message_id: UUID, instruction: str | None) -> str:
    """The answer the assistant would write to a received SMS, as a proposal: nothing is sent.

    Args:
        run: The assist's run: its language, its config (billed), the read it files.
        message_id: The received SMS answered.
        instruction: What the person said the answer should say, if anything.

    Returns:
        The answer's words.

    Raises:
        AuthorizationError: The SMS read gate refused for another reason (an inactive
            account, SMS switched off): nothing was read.
        BaseAPIException: ``ASSIST_CONSENT`` (no SMS assistant consent: nothing was
            read), ``ITEM_GONE`` (not one of the person's SMS), ``ASSIST_NOT_FOUND``
            (not a received SMS, or a number nobody can text back), ``ASSIST_EMPTY`` (it says
            nothing), ``ASSIST_FAILED`` (no usable answer came).
    """
    try:
        async with get_db_context() as db:
            await require_read(db, run.user_id, assistant=True)
    except AuthorizationError as refused:
        _said(refused)
    try:
        async with run.reading():
            context = await read_answer_context(run.user_id, message_id)
    except ResourceNotFoundError:
        refuse(ITEM_GONE)
    except AuthorizationError as refused:
        # Withdrawn between the check and the read: the same refusal, the same words.
        _said(refused)
    answered = context.answered
    # A received SMS only, and one somebody can answer: a number that cannot be texted back
    # (a short code, a paying number) has no reply line, so no model is paid for nothing. A
    # sender known by name is answered on the line the person chooses (spec § 5.9).
    if answered.direction != "in" or (
        reads_as_number(answered.sender) and reply_line(answered.sender) is None
    ):
        refuse(ASSIST_NOT_FOUND)
    if not answered.body.strip():
        refuse(ASSIST_EMPTY)
    words = await draft_sms_body(
        instruction=instruction,
        recipients=[context.addressee],
        conversation=context.thread,
        user_language=run.language,
        user_id=str(run.user_id),
        config=run.config,
    )
    if not words:
        refuse(ASSIST_FAILED)
    return words


def _said(refused: AuthorizationError) -> NoReturn:
    """The SMS gate's consent refusal in the assists' words; any other refusal stays its own."""
    code = refused.detail.get("error_code") if isinstance(refused.detail, dict) else None
    if code == SMS_CONSENT_REQUIRED:
        refuse(ASSIST_CONSENT)
    raise refused


__all__ = ["propose_sms_reply"]
