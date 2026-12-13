"""One decoder for the source identity and its locked number write owner."""

from uuid import UUID

from src.core.security.utils import decrypt_data
from src.domains.telephony.phone_numbers import to_e164
from src.domains.users.models import User
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


def stored_phone_number(actor: User) -> str | None:
    """The number an account declares, E.164, or None when it declares none or none readable.

    Args:
        actor: The account.

    Returns:
        The number, or None.
    """
    return phone_number_from(actor.phone_number_encrypted, user_id=actor.id)


def phone_number_from(token: str | None, *, user_id: UUID) -> str | None:
    """Decrypt a stored number: the one reading of ``users.phone_number_encrypted``.

    For a reader that selects the column rather than the account (ADR-412: a read on a
    caller's session never touches an instance that session holds).

    Args:
        token: The stored ciphertext, or None.
        user_id: The account, named in the log when the number is unreadable.

    Returns:
        The number, E.164, or None.
    """
    if not token:
        return None
    try:
        number = decrypt_data(token)
        if to_e164(number) != number:
            raise ValueError("Unreadable saved phone number")
        return number
    except ValueError:
        logger.warning("phone_number_decrypt_failed", user_id=str(user_id))
        return None
