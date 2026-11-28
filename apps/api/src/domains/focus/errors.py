"""Stable refusal codes; presentation is translated by the native client."""

from typing import NoReturn

from src.core.exceptions import raise_private_refusal


def refuse(code: str, status: int = 409) -> NoReturn:
    """Refuse with bounded machine facts, never private content."""
    raise_private_refusal(code, status, log_event="focus_request_refused")
