"""Human-readable export scope and honest browser-request confirmation."""

from typing import NamedTuple


class ManagementExportCopy(NamedTuple):
    note: str
    interests: str
