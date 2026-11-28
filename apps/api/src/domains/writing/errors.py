"""Private, machine-readable document refusals."""

from typing import NoReturn

from src.core.exceptions import raise_private_refusal


def refuse(code: str, status: int = 409) -> NoReturn:
    """Report a stable refusal without collecting editorial content."""
    raise_private_refusal(code, status, log_event="writing_request_refused")
