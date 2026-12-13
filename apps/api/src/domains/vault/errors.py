"""How a login the person types can be refused (ADR-419).

Built on the central taxonomy (rule #18: never a raw ``HTTPException``). A refusal names
itself with a stable code (``detail: {code}``) the screen translates; no sentence crosses the
wire, and none carries what was typed.
"""

from __future__ import annotations

from typing import Final, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException

#: The operator switched the vault off: no login is kept or replaced (the kept ones stay
#: listed and deletable).
VAULT_DISABLED: Final = "vault_disabled"
#: What was typed names no https site.
VAULT_SITE_UNREADABLE: Final = "vault_site_unreadable"
#: A login is already kept for that site: replace it, or delete it first.
VAULT_SITE_ALREADY_KEPT: Final = "vault_site_already_kept"
#: The account keeps as many logins as one account may.
VAULT_FULL: Final = "vault_full"
#: What was typed as an authenticator key is no key a site gives (``vault/authenticator``).
VAULT_AUTHENTICATOR_UNREADABLE: Final = "vault_authenticator_unreadable"


def raise_vault_refused(code: str) -> NoReturn:
    """422: the login the person typed cannot be kept, said by its code.

    Args:
        code: One of this module's codes.

    Raises:
        BaseAPIException: Always.
    """
    raise BaseAPIException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": code},
        log_level="info",
        log_event="vault_login_refused",
        refusal=code,
    )
