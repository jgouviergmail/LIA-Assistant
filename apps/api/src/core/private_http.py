"""The response policy of private practice routes: nothing is cached anywhere."""

from fastapi import Response


def private_response(response: Response) -> None:
    """Forbid HTTP intermediaries and shared browser caches from keeping owner state."""
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie"
