"""A gesture's identity includes explicit normalized input, never a later preference."""

import hashlib
import json

from src.domains.media.ai.schemas import AIRequest


def request_digest(feature: str, request: AIRequest) -> str:
    """Hash caller-owned parameters; the durable store encrypts this sensitive fingerprint."""
    data = request.model_dump(mode="json", exclude={"request_id"}, exclude_none=True)
    country = data.get("country")
    if isinstance(country, str):
        data["country"] = country.upper()
    raw = json.dumps([feature, data], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()
