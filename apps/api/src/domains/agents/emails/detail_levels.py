"""What a message carries at each detail level, and how a long body is served (ADR-287).

The assistant REASONS over e-mails — « summarise my unread e-mails », « digest of
this week's newsletters », a morning routine — so ``get_emails_tool`` serves
three levels chosen by the question:

- ``metadata``: sender, subject, date, snippet, labels, attachments; no body,
  no model call. For listings.
- ``full`` (default): the clean text body, paginated by PARAGRAPH under a token
  budget — never cut mid-sentence, the continuation stated (``body_part`` /
  ``body_parts``; the paging is ``core/text_paging``'s). For one or a few messages.
- ``summary``: one digest per message (``emails/digest.py``), computed once and
  cached; the body sheds where a digest landed and stays where none could.
  For syntheses over many messages.

Before: every search downloaded every body and cut it at 1 500 characters —
a bound published nowhere, which is how a professional assistant came to treat
e-mails superficially. The budget here is in TOKENS (the currency the model
pays in) and a cut is always stated (ADR-184).

A level decides what the MODEL reads, never what the card draws: a body it
withholds is kept whole under ``FIELD_DISPLAY_ONLY``, which the registry moves
out of every payload the model can read (``RegistryItemMeta.display``).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

import structlog

from src.core.field_names import (
    FIELD_BODY,
    FIELD_BODY_PART,
    FIELD_BODY_PARTS,
    FIELD_DISPLAY_ONLY,
)
from src.core.text_paging import paginate_body

logger = structlog.get_logger(__name__)

# What the digest step stamps on a message it condensed; anything else keeps
# its body under ``summary`` so the model can still read the message.
DIGEST_STATUSES_WITH_A_DIGEST: frozenset[str] = frozenset({"cached", "computed"})


class EmailDetail(StrEnum):
    """The detail levels ``get_emails_tool`` publishes (ADR-287)."""

    METADATA = "metadata"
    SUMMARY = "summary"
    FULL = "full"


DEFAULT_DETAIL: EmailDetail = EmailDetail.FULL


def coerce_detail(value: object) -> EmailDetail:
    """Read the level a caller asked for; anything unknown is the default.

    The semantic validator does not enforce ``enum`` constraints (ADR-184
    pointed the other way: a bound must be enforced where it is published), so
    the tool repairs an unknown value to the default rather than failing the
    step — and says so in the log.

    Args:
        value: What the caller passed (a string, an enum member, or nothing).

    Returns:
        The level.
    """
    if isinstance(value, EmailDetail):
        return value
    if isinstance(value, str):
        normalised = value.strip().lower()
        for member in EmailDetail:
            if member.value == normalised:
                return member
    if value is not None:
        # The value is what a model wrote: counted at INFO, quoted at DEBUG only.
        logger.info("email_detail_unknown_defaulted")
        logger.debug("email_detail_unknown_value", requested=str(value)[:32])
    return DEFAULT_DETAIL


def _withholds_body(email: dict[str, Any], detail: EmailDetail) -> bool:
    """Whether the level keeps this message's body from the model."""
    if detail is EmailDetail.METADATA:
        return True
    return (
        detail is EmailDetail.SUMMARY
        and email.get("digest_status") in DIGEST_STATUSES_WITH_A_DIGEST
    )


def _keep_for_display(email: dict[str, Any]) -> None:
    """Move the body out of the model's reach, whole, for the card."""
    body = email.pop(FIELD_BODY, None)
    if isinstance(body, str) and body:
        email[FIELD_DISPLAY_ONLY] = {**email.get(FIELD_DISPLAY_ONLY, {}), FIELD_BODY: body}


def apply_detail_level(
    emails: list[dict[str, Any]], *, detail: EmailDetail, part: int, part_tokens: int
) -> None:
    """Shape each message IN PLACE for the requested level.

    Runs after the fetch and — for ``summary`` — after the digest step, which
    stamps ``digest_status`` on every message it handled.

    Args:
        emails: The messages, as the client normalised them.
        detail: The level asked for.
        part: The 1-based body part wanted under ``full``.
        part_tokens: Tokens one body part may hold.
    """
    for email in emails:
        if _withholds_body(email, detail):
            _keep_for_display(email)
            continue
        body = email.get(FIELD_BODY)
        if not isinstance(body, str):
            continue
        text, total = paginate_body(body, part=part, part_tokens=part_tokens)
        email[FIELD_BODY] = text
        email[FIELD_BODY_PART] = min(max(part, 1), total)
        email[FIELD_BODY_PARTS] = total


__all__ = [
    "DEFAULT_DETAIL",
    "DIGEST_STATUSES_WITH_A_DIGEST",
    "EmailDetail",
    "apply_detail_level",
    "coerce_detail",
]
