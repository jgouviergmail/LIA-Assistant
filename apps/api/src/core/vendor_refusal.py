"""A voice vendor's refusal, read the same way whichever vendor answered (ADR-393).

LIA phones and opens live sessions through agents in the PERSON's own vendor
workspace, on more than one vendor. Each vendor client raises its own error
class, with its own structured codes; the code that decides what a refusal
MEANS — retrying can help, the key must be replaced — reads two facts only,
and reads them here, so it never names a vendor.

A leaf of ``core``: a vendor client of ``infrastructure`` and one of ``domains``
both subclass it, and neither layer imports the other for it.
"""

from __future__ import annotations

import httpx


class VoiceVendorRefusal(RuntimeError):
    """A voice vendor answered a request with a refusal.

    Attributes:
        status_code: The HTTP status of the refusal.
        is_auth_error: The stored key no longer authenticates: retrying is
            pointless, the connector's key must be replaced.
    """

    status_code: int
    is_auth_error: bool


#: What a vendor operation may fail with: a refusal, or a request that never
#: got an answer (which may still have been acted on — ADR-221).
VOICE_VENDOR_FAILURES: tuple[type[Exception], ...] = (VoiceVendorRefusal, httpx.RequestError)

__all__ = ["VOICE_VENDOR_FAILURES", "VoiceVendorRefusal"]
