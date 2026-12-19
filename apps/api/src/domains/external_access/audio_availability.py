"""Whether this deployment offers Audio Direct: the one predicate of what it offers.

An Audio Direct key is an external-access key that opens a Live direct session (spec 2026-12-15
§ 5.1), so a key is made, the Live door opens and the web shows the section only where the
deployment holds all three parts: its own flag, Live, and the external-access ceiling. The
person's plain-text switch is not one of them: the two accesses are independent.

Read by ``/config`` (the section's flag) and by the two acts that make a key; the routes module
writes the Live door's mount as the same three flags, in the form the capability route table
guard reads (``test_audio_availability.py`` holds the two equal). The keys' settings routes are
mounted with the API keys' ones, so a key stays listed and revocable after a withdrawal.
"""

from __future__ import annotations

from src.core.config import settings


def audio_direct_deployed() -> bool:
    """Whether the deployment offers the Live door's keys.

    Returns:
        True when ``EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED``, ``LIVE_ENABLED`` and
        ``EXTERNAL_ACCESS_ENABLED`` are all on.
    """
    return bool(
        settings.external_access_audio_direct_enabled
        and settings.live_enabled
        and settings.external_access_enabled
    )
