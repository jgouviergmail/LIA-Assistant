"""Optional per-attempt transport admission, injected without importing a consumer domain."""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass


class AdmissionLost(Exception):
    """The background reader cannot prove it still owns an HTTP place."""


@dataclass(slots=True)
class AttemptPermit:
    """A monotonic latest-start bound and explicit transport-close acknowledgement."""

    latest_start: float
    closed: bool = False

    def check(self) -> None:
        """Refuse a coroutine resumed too late to finish within its reserved place."""
        if time.monotonic() >= self.latest_start:
            raise AdmissionLost("attempt_start_expired")


type AttemptAdmission = Callable[[], AbstractAsyncContextManager[AttemptPermit]]
