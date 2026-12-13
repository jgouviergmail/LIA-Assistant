"""How a typed grant can be refused (ADR-418).

Built on the central taxonomy (rule #18: never a raw ``HTTPException``) and kept in the
domain like the bookmarks' raisers. A refusal names itself with a stable code
(``detail: {code}``) the screen translates; no sentence crosses the wire.
"""

from __future__ import annotations

from typing import Final, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException

#: The operator switched grants off: none is added (the existing ones stay revocable).
ACT_AUTHORIZATIONS_DISABLED: Final = "act_authorizations_disabled"
#: The act takes no target of the kind the person chose.
ACT_TARGET_KIND_NOT_TAKEN: Final = "act_target_kind_not_taken"
#: What was typed names no target of its kind (no address, no line).
ACT_TARGET_UNREADABLE: Final = "act_target_unreadable"


def raise_act_authority_refused(code: str) -> NoReturn:
    """422: the grant the person typed cannot be made, said by its code.

    Args:
        code: One of this module's codes.

    Raises:
        BaseAPIException: Always.
    """
    raise BaseAPIException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": code},
        log_level="info",
        log_event="act_authority_grant_refused",
        refusal=code,
    )
