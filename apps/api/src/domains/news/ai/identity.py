"""Non-content lookup identity for owned retained article assistance."""

import hashlib
from collections.abc import Sequence

from src.domains.news.translation.schemas import NewsContentRef


def evidence_key(language: str, refs: Sequence[NewsContentRef]) -> str:
    """The reference set and canonical locale, never question text, identify a history."""
    identities = sorted(ref.model_dump_json() for ref in refs)
    return hashlib.sha256(f"{language}:{':'.join(identities)}".encode()).hexdigest()
