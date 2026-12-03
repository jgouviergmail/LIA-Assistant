"""Displayable content on each typed home card."""

from src.domains.briefing.schemas import MediaData, SmsData, WorkboardData
from src.domains.media.schemas import GuideState


def _media_says_something(data: MediaData) -> bool:
    """The Media card says why it has nothing: a guide not ready, a cinema or a guide that could
    not be looked at is something to say (a cinema the instance does not serve is not). Only an
    evening read whole with nothing in it is the empty state."""
    shown = bool(data.broadcasts or data.film or data.kept or data.stream.picks)
    unread = (
        data.cinema_state == "unavailable"
        or data.kept_state == "unavailable"
        or data.stream.state in ("not_prepared", "stale", "unavailable")
        or not data.stream.complete
    )
    return shown or unread or data.guide_state is not GuideState.READY


def _has_content(data: object) -> bool:
    """Return True if the data payload has at least one displayable item."""
    if data is None:
        return False
    # The workboard card is counts first: an open board with nothing in the
    # « needs me » page still has something to say. Only a board with no open
    # ticket at all is the empty state.
    if isinstance(data, SmsData):
        return data.total > 0
    if isinstance(data, WorkboardData):
        return data.open_total > 0 or data.needs_me > 0
    if isinstance(data, MediaData):
        return _media_says_something(data)
    for attr in ("events", "items"):
        value = getattr(data, attr, None)
        if value is not None:
            return len(value) > 0
    # ForYouData (P15): three optional sub-blocks — content when any is filled.
    if hasattr(data, "open_loops"):
        return bool(
            getattr(data, "open_loops", None)
            or getattr(data, "recent_automations", None)
            or getattr(data, "next_automation", None)
        )
    # Non-list payloads (e.g. WeatherData) — assume present means content.
    return True
