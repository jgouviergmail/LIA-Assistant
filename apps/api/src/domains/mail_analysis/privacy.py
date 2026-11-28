"""What the inbox analysis keeps of a mail's words, and how a sender is found again.

Who wrote and the subject are a third party's words: they rest encrypted (``encrypt_data``)
and are read back only to be shown. A sender is found again — by the person's rules on it and
the grouped acts — through a digest of its address keyed by the instance's secret and scoped
to its owner: the same address under another account is another digest, and the table holds
no address in clear. The address is compared as a mailbox compares it: whatever its case and
its surrounding spaces.
"""

from __future__ import annotations

import hashlib
import hmac
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.config import settings
from src.core.constants import MAIL_ANALYSIS_SENDER_DIGEST_PURPOSE
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.shared.text_normalization import fold_email


class MailHeader(BaseModel):
    """Who wrote a mail and what about: what a row shows before and after its analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sender_name: str = Field(description="The sender's display name, empty when none was sent.")
    sender_address: str = Field(description="The sender's address, empty when none was read.")
    subject: str = Field(description="The subject, held to MAIL_ANALYSIS_SUBJECT_MAX_CHARS.")


def sender_digest(owner: UUID, address: str) -> str:
    """The keyed digest a sender is found again by, for ``owner``.

    Args:
        owner: The person whose rows and rules it keys.
        address: The sender's address, as a header wrote it.

    Returns:
        A hexadecimal HMAC-SHA256: the same for every spelling of the address.
    """
    # One folding of an address, the one that never merges two mailboxes (``fold_email``).
    value = f"{MAIL_ANALYSIS_SENDER_DIGEST_PURPOSE}:{owner}:{fold_email(address)}"
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def seal_header(header: MailHeader) -> str:
    """The header, encrypted for its row."""
    return encrypt_data(header.model_dump_json())


def open_header(sealed: str) -> MailHeader:
    """The header a row holds.

    Raises:
        ValueError: The value cannot be decrypted, or is not a header.
    """
    return MailHeader.model_validate_json(decrypt_data(sealed))
