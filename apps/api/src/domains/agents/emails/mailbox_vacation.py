"""A responder's provider constraints and inclusive wall-date bounds, without I/O."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from src.domains.connectors.models import ConnectorType

_ISO_DATE_FORMAT = "%Y-%m-%d"


def _vacation_limits(start_date: str, end_date: str, provider: ConnectorType) -> str | None:
    """What the active mailbox cannot hold: an Outlook schedule has an end."""
    outlook = provider is ConnectorType.MICROSOFT_OUTLOOK
    return "end_date_required" if outlook and start_date and not end_date else None


def _vacation_subject(subject: str, provider: ConnectorType) -> str:
    """An Outlook reply has no subject: the card shows exactly what will be written."""
    outlook = provider is ConnectorType.MICROSOFT_OUTLOOK
    return "" if outlook else subject


def _validate_vacation_request(
    enable: bool, body: str, start_date: str, end_date: str
) -> str | None:
    """Return a machine-readable error code, or None when the request is valid.

    Mechanically repairable issues do not exist here: a missing body or a
    malformed/inverted date range cannot be repaired without inventing intent,
    so they stay real errors the LLM must resolve with the user.
    """
    if not enable:
        return None
    if not body.strip():
        return "vacation_body_required"
    parsed: dict[str, date] = {}
    for name, value in (("start_date", start_date), ("end_date", end_date)):
        if value:
            try:
                parsed[name] = date.fromisoformat(value)
            except ValueError:
                return "invalid_date_format"
    if (
        "start_date" in parsed
        and "end_date" in parsed
        and parsed["end_date"] < parsed["start_date"]
    ):
        return "end_before_start"
    return None


def _date_bounds_ms(
    start_date: str, end_date: str, timezone_name: str
) -> tuple[int | None, int | None]:
    """Convert the draft's YYYY-MM-DD bounds to Gmail epoch milliseconds.

    The user states an INCLUSIVE last day; Gmail's ``endTime`` is exclusive,
    so the end bound is midnight AFTER that day, in the user's timezone.
    """
    try:
        tz = ZoneInfo(timezone_name)
    except KeyError, ValueError:
        tz = ZoneInfo("UTC")
    start_ms: int | None = None
    end_ms: int | None = None
    if start_date:
        start = datetime.strptime(start_date, _ISO_DATE_FORMAT).replace(tzinfo=tz)
        start_ms = int(start.timestamp() * 1000)
    if end_date:
        end = datetime.strptime(end_date, _ISO_DATE_FORMAT).replace(tzinfo=tz) + timedelta(days=1)
        end_ms = int(end.timestamp() * 1000)
    return start_ms, end_ms
