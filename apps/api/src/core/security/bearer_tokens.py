"""The wire and storage primitives of a high-entropy bearer credential, shared by every door.

A credential opens one door, named by its mandatory prefix (``hm_``, ``pi_``, ``lak_``): the
extraction refuses any other early, before a database read. Only the SHA-256 digest is ever
stored; the credential itself is shown once, to the person who made it.
"""

from hashlib import sha256

_BEARER_SCHEME = "bearer "


def extract_token(authorization: str | None, *, prefix: str) -> str | None:
    """Read a credential from an ``Authorization`` header, bearer or bare.

    Args:
        authorization: The header's raw value, if any.
        prefix: The prefix the door's credentials carry.

    Returns:
        The credential when the header carries one of this door's, else None. A query string is
        never read: a credential there would end in every log and proxy on its way.
    """
    if not authorization:
        return None
    stripped = authorization.strip()
    if stripped.lower().startswith(_BEARER_SCHEME):
        stripped = stripped[len(_BEARER_SCHEME) :].strip()
    return stripped if stripped.startswith(prefix) else None


def hash_token(raw_token: str) -> str:
    """The digest a credential is stored and looked up by.

    Args:
        raw_token: The credential as the client sent it.

    Returns:
        Its SHA-256 hex digest.
    """
    return sha256(raw_token.encode("utf-8")).hexdigest()
