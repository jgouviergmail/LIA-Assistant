"""Detailed mailbox reads performed inside the email tool's consultation gate.

The public tool bounds the batch before calling this shared implementation.
Successes remain usable, a partial read is counted by its caller, and a total
failure never masquerades as a successfully read empty mailbox.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import structlog

from src.core.constants import GMAIL_FORMAT_FULL
from src.core.field_names import (
    FIELD_PAGE_CEILING,
    FIELD_SEARCH_TRUNCATED,
    FIELD_SET_ASIDE_ON_PAGE,
)
from src.domains.agents.emails.message_finishing import finish_messages
from src.domains.connectors.clients.protocols import EmailClientProtocol

logger = structlog.get_logger(__name__)


async def fetch_messages(
    client: EmailClientProtocol, message_ids: list[str], *, use_cache: bool
) -> list[dict[str, Any]]:
    """Preserve successes, propagate cancellation and raise on a fully failed batch."""
    results = await asyncio.gather(
        *(
            client.get_message(message_id=mid, format=GMAIL_FORMAT_FULL, use_cache=use_cache)
            for mid in message_ids
        ),
        return_exceptions=True,
    )
    fetched: list[dict[str, Any]] = []
    for message_id, result in zip(message_ids, results, strict=True):
        if isinstance(result, BaseException):
            if isinstance(result, asyncio.CancelledError):
                raise result
            logger.warning(
                "get_emails_fetch_error", message_id=message_id, error_type=type(result).__name__
            )
            continue
        fetched.append(result)
    if not fetched:
        failure = next((result for result in results if isinstance(result, BaseException)), None)
        if failure is not None:
            raise failure
    return await finish_messages(client, fetched)


def what_the_page_leaves_out(result: Mapping[str, Any]) -> str:
    """What a page of e-mails does not hold, in the words its tool's message ends on.

    The model that answers a pipeline turn reads the tool's message and its data, never
    the manifest that explains them (ADR-347): told a bare ``set_aside_on_page``, it said
    there was no other e-mail (2026-12-25).

    Args:
        result: The page, as the tool built it.

    Returns:
        One sentence per fact, each on its line; empty for a page that holds everything.
    """
    said: list[str] = []
    if own := result.get(FIELD_SET_ASIDE_ON_PAGE):
        said.append(
            f"{own} e-mail(s) LIA exchanged with the account owner were left out: LIA's own "
            "e-mails are never listed."
        )
    if result.get(FIELD_SEARCH_TRUNCATED):
        said.append(
            "The search stopped before the number asked was found: more matching e-mails may "
            "exist, never say there is no other."
        )
    if ceiling := result.get(FIELD_PAGE_CEILING):
        said.append(
            f"This page holds at most {ceiling} e-mails per request, the most one request "
            "serves: more matching e-mails may exist, never say there is no other; "
            "next_page_token continues."
        )
    if failed := result.get("failed_read_count"):
        said.append(f"{failed} requested message(s) could not be read; these results are partial.")
    return "".join(f"\n{sentence}" for sentence in said)
