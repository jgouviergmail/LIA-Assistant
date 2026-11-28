"""Read the closed code of a private refusal, the one the browser translates."""

from collections.abc import Awaitable, Callable

from src.core.exceptions import BaseAPIException


def _code(refusal: BaseAPIException) -> str:
    detail = refusal.detail
    if isinstance(detail, dict) and isinstance(detail.get("error_code"), str):
        return str(detail["error_code"])
    raise AssertionError(f"refusal without a code: {detail!r}") from refusal


async def refusal_code(call: Awaitable[object]) -> str:
    """Await ``call`` and return the ``error_code`` its refusal carries.

    Raises:
        AssertionError: The call succeeded, or its refusal carries no code.
    """
    try:
        await call
    except BaseAPIException as refusal:
        return _code(refusal)
    raise AssertionError("expected a refusal")


def refusal_code_sync(call: Callable[[], object]) -> str:
    """Run ``call`` and return the ``error_code`` its refusal carries.

    Raises:
        AssertionError: The call succeeded, or its refusal carries no code.
    """
    try:
        call()
    except BaseAPIException as refusal:
        return _code(refusal)
    raise AssertionError("expected a refusal")
