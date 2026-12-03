"""Opaque scope of the credentials that actually fetched the displayed content."""

import hashlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from pydantic import BaseModel, ConfigDict, Field


class ContentSourceIdentity(BaseModel):
    """Private credential identity, containing no token or readable account address."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    provider: str = Field(description="Actual connector type that supplied the client")
    binding: str = Field(description="Opaque account fingerprint; empty means unproven")
    owner: str = Field(description="LIA account named by the actual client")
    category: str | None = Field(default=None, description="Provider selection category")


_OBSERVER: ContextVar[Callable[[ContentSourceIdentity], None] | None] = ContextVar(
    "content_source_observer", default=None
)


@contextmanager
def content_source_scope(observer: Callable[[ContentSourceIdentity], None]) -> Iterator[None]:
    """Publish a caller-owned observation sink, isolated across concurrent tasks."""
    token = _OBSERVER.set(observer)
    try:
        yield
    finally:
        _OBSERVER.reset(token)


def observe_content_source(client: object, provider: str, category: str | None) -> None:
    """Capture the resolved read client without exporting evidence into its payload."""
    observer = _OBSERVER.get()
    if observer is not None:
        actual = getattr(client, "connector_type", None)
        matches = getattr(actual, "value", actual) == provider
        observer(
            ContentSourceIdentity(
                provider=provider,
                binding=content_source_binding(client) if matches else "",
                owner=str(getattr(client, "user_id", "")),
                category=category,
            )
        )


def content_source_binding(client: object) -> str:
    credentials = getattr(client, "credentials", None)
    binding = getattr(credentials, "account_binding", None)
    if not isinstance(binding, str) or not binding:
        binding = getattr(credentials, "apple_id", None)
    if not isinstance(binding, str) or not binding:
        bridge_id = getattr(credentials, "bridge_id", None)
        binding = f"hue-bridge:{bridge_id}" if isinstance(bridge_id, str) and bridge_id else None
    if not isinstance(binding, str) or not binding:
        return ""
    return hashlib.sha256(binding.encode()).hexdigest()
