"""Boot-time wiring of one voice session at a time (extracted from ``registries``).

``live`` imports ``telephony``, so telephony asks Live through the seam of
``domains/shared/voice_exclusivity``: whether a Live session is awake, and the
closing of a sleeping one before a call dials. The boot installs both of Live's
sides explicitly (ADR-270) and refuses a process whose calls could start
beside a live session (owner rule 2026-12-16, ADR-085 pattern).
"""

from __future__ import annotations

import structlog

from src.infrastructure.startup.errors import StartupCompletenessError

logger = structlog.get_logger(__name__)


def install_voice_exclusivity() -> None:
    """Let the phone see a Live session and close a sleeping one, and prove it.

    Raises:
        StartupCompletenessError: When a side of the seam is not installed.
    """
    from src.domains.live.activity import live_session_awake
    from src.domains.live.sleep_closing import close_sleeping_session
    from src.domains.shared.voice_exclusivity import (
        assert_live_seam_installed,
        install_live_activity_reader,
        install_sleeping_session_closer,
    )

    install_live_activity_reader(live_session_awake)
    install_sleeping_session_closer(close_sleeping_session)
    try:
        assert_live_seam_installed()
    except RuntimeError as exc:
        logger.error("voice_exclusivity_incomplete", error=str(exc), exc_info=True)
        raise StartupCompletenessError(str(exc)) from exc


__all__ = ["install_voice_exclusivity"]
