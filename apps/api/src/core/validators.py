"""
Core validation utilities.
Centralized validators for common data types.
"""

from zoneinfo import ZoneInfo, available_timezones


def validate_email(email: str) -> bool:
    """
    Validate email address format.

    Checks basic structure: local@domain.tld
    - Must contain exactly one @, with at least one character before it
    - Must have a domain with a dot that has something on both sides (TLD required)
    - No whitespace allowed (leading and trailing blanks are trimmed first)

    Intentionally not stricter, to avoid rejecting valid edge cases.

    The reading is linear in the length of the text. It runs on the event loop over
    values a third party may have written (what a connected server returned, what a
    model put in a tool call), and the pattern it replaces
    (``^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$``) tried every dot of the domain again on a text
    that could not match: 32 KB cost a worker about 2 s of CPU (py/polynomial-redos, ADR-326).
    It decides exactly what that pattern decided (``test_validators.py``).

    Args:
        email: Email address to validate

    Returns:
        True if valid format, False otherwise

    Example:
        >>> validate_email("user@example.com")
        True
        >>> validate_email("user@example")  # Missing TLD
        False
        >>> validate_email("user@hotmail")  # Missing TLD
        False
        >>> validate_email("invalid")
        False
    """
    if not email or not isinstance(email, str):
        return False
    candidate = email.strip()
    local, at, domain = candidate.partition("@")
    if not local or not at or "@" in domain:
        return False
    if any(map(str.isspace, candidate)):
        return False
    # A dot that is neither the domain's first character nor its last.
    return "." in domain[1:-1]


def validate_timezone(timezone: str) -> bool:
    """
    Validate IANA timezone string.

    Args:
        timezone: IANA timezone name (e.g., "Europe/Paris")

    Returns:
        True if valid, False otherwise

    Example:
        >>> validate_timezone("Europe/Paris")
        True
        >>> validate_timezone("Invalid/Zone")
        False
    """
    try:
        # Check if in available timezones
        if timezone not in available_timezones():
            return False

        # Try to create ZoneInfo instance
        ZoneInfo(timezone)
        return True
    except Exception:
        return False


def get_common_timezones() -> dict[str, list[str]]:
    """
    Get list of common timezones grouped by region.

    Returns:
        Dict with regions as keys and timezone lists as values

    Example:
        >>> get_common_timezones()
        {
          "Europe": ["Europe/Paris", "Europe/London", ...],
          "America": ["America/New_York", "America/Los_Angeles", ...],
          ...
        }
    """
    # Pre-selection of the most common timezones
    common = [
        # Europe
        "Europe/Paris",
        "Europe/London",
        "Europe/Berlin",
        "Europe/Madrid",
        "Europe/Rome",
        "Europe/Amsterdam",
        "Europe/Brussels",
        "Europe/Vienna",
        "Europe/Zurich",
        "Europe/Stockholm",
        "Europe/Oslo",
        "Europe/Copenhagen",
        "Europe/Helsinki",
        "Europe/Prague",
        "Europe/Warsaw",
        "Europe/Athens",
        "Europe/Bucharest",
        "Europe/Budapest",
        "Europe/Sofia",
        "Europe/Dublin",
        "Europe/Lisbon",
        "Europe/Moscow",
        "Europe/Istanbul",
        # Americas
        "America/New_York",
        "America/Chicago",
        "America/Denver",
        "America/Los_Angeles",
        "America/Anchorage",
        "America/Phoenix",
        "America/Toronto",
        "America/Vancouver",
        "America/Montreal",
        "America/Mexico_City",
        "America/Sao_Paulo",
        "America/Buenos_Aires",
        "America/Santiago",
        "America/Lima",
        "America/Bogota",
        "America/Caracas",
        # Asia
        "Asia/Dubai",
        "Asia/Kolkata",
        "Asia/Bangkok",
        "Asia/Singapore",
        "Asia/Hong_Kong",
        "Asia/Shanghai",
        "Asia/Tokyo",
        "Asia/Seoul",
        "Asia/Jakarta",
        "Asia/Manila",
        "Asia/Karachi",
        "Asia/Tehran",
        # Pacific
        "Pacific/Auckland",
        "Pacific/Fiji",
        "Pacific/Honolulu",
        "Australia/Sydney",
        "Australia/Melbourne",
        "Australia/Brisbane",
        "Australia/Perth",
        # Africa
        "Africa/Cairo",
        "Africa/Johannesburg",
        "Africa/Lagos",
        "Africa/Nairobi",
        # Atlantic
        "Atlantic/Reykjavik",
        "Atlantic/Azores",
    ]

    # Group by region
    grouped: dict[str, list[str]] = {}
    for tz in sorted(common):
        region = tz.split("/")[0]
        if region not in grouped:
            grouped[region] = []
        grouped[region].append(tz)

    return grouped
