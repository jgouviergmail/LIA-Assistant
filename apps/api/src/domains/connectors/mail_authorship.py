"""The one door that tells which listed mail the person wrote (ADR-412).

Every module that hands a model the person's mail goes through it, after its read and
before anything shows the messages: each message gains ``mail_authorship`` when the
person wrote it (sent, or a draft) and loses a stale one otherwise. The predicate is
``core/mail_authorship`` and the words a model reads are the annotation projection's;
which listers must come here is declared in ``mail_listers`` and held by its guard.
"""

from __future__ import annotations

from collections.abc import Iterable, MutableMapping

from src.core.mail_authorship import MAIL_AUTHORSHIP_KEY, mail_authorship
from src.infrastructure.owner_identity import OwnerIdentity


def attach_mail_authorship(
    messages: Iterable[MutableMapping[str, object]], identity: OwnerIdentity
) -> None:
    """Annotate, in place, each message the person wrote.

    Args:
        messages: Messages in the ``EmailMessage`` vocabulary.
        identity: Who the person is.
    """
    for message in messages:
        authorship = mail_authorship(message, identity.owns_address)
        if authorship is None:
            message.pop(MAIL_AUTHORSHIP_KEY, None)
        else:
            message[MAIL_AUTHORSHIP_KEY] = authorship.value


__all__ = ["attach_mail_authorship"]
