"""Wire and storage primitives shared with legacy health credentials.

The bodies live in ``core/security/bearer_tokens.py``, the one implementation every bearer door
reads (ingestion, external access); this module keeps the names its callers import.
"""

from src.core.security.bearer_tokens import extract_token, hash_token

__all__ = ["extract_token", "hash_token"]
