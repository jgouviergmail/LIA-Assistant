"""How a routine can be refused, by refusals a caller tells apart by TYPE.

An MCP pre-approval naming a server the account cannot call (spec 2026-10-29
D9) names itself with a stable code (``detail.code``) the web app translates in
the person's language, the refused keys beside it. The account cap is a
``ValidationError`` like any refused input, of its own type so a caller that
must react to it (a habit proposal stays open and says why, ADR-375) never
reads its words. Built on the central taxonomy (rule #18: never a raw
``HTTPException``) and kept in the domain, like the e-mail share's and the
bookmarks' raisers, because ``core/exceptions.py`` is size-frozen.
"""

from __future__ import annotations

from typing import Final, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException, ValidationError

#: A pre-approval names a server the account cannot call (another account's,
#: one switched off, or one that does not exist).
MCP_SERVER_NOT_CALLABLE: Final = "routine_mcp_server_not_callable"
#: The discussion named by identity is not one of the account's live side
#: discussions (another account's, deleted, or Main, which is named by nothing).
DISCUSSION_UNAVAILABLE: Final = "routine_discussion_unavailable"
#: A name several live side discussions of the account bear: a name is no identity.
DISCUSSION_AMBIGUOUS: Final = "routine_discussion_ambiguous"


class RoutineLimitError(ValidationError):
    """The account already holds the most routines a person may keep."""


def refuse_mcp_preapproval(servers: list[str]) -> NoReturn:
    """Refuse a pre-approval naming servers the account cannot call.

    Args:
        servers: The refused keys, in the order they were sent.

    Raises:
        BaseAPIException: 400 with ``detail = {"code": ..., "servers": [...]}``.
    """
    raise BaseAPIException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={"code": MCP_SERVER_NOT_CALLABLE, "servers": servers},
        log_level="info",
        log_event="routine_mcp_preapproval_refused",
        refused_count=len(servers),
    )


class RoutineDiscussionRefused(BaseAPIException):
    """The discussion a routine names cannot be run in; ``code`` says why, never its name.

    A 400 with ``detail = {"code": code}`` for the web, which translates it; the
    assistant's tools read ``code`` to say what to ask the person.
    """

    def __init__(self, code: str) -> None:
        """Refuse with one of ``DISCUSSION_UNAVAILABLE`` or ``DISCUSSION_AMBIGUOUS``."""
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": code},
            log_level="info",
            log_event="routine_discussion_refused",
            refusal=code,
        )
        self.code = code


def refuse_discussion(code: str) -> NoReturn:
    """Refuse the discussion a routine names; the code alone, never the name typed.

    Args:
        code: ``DISCUSSION_UNAVAILABLE`` or ``DISCUSSION_AMBIGUOUS``.

    Raises:
        RoutineDiscussionRefused: Always.
    """
    raise RoutineDiscussionRefused(code)
