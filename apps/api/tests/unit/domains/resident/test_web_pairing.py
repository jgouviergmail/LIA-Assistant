"""What the screens of the autonomous accounts say of the server is what the server does.

A pause may carry its reason, and the web stops the writing where the server refuses it: the
two bounds are one figure, written on each side of the wire (ADR-184).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.constants import RESIDENT_PAUSE_NOTE_MAX_CHARS

pytestmark = pytest.mark.unit

_WEB_TYPES = Path(__file__).resolve().parents[5] / "web" / "src" / "types" / "residents.ts"


def test_the_reason_of_a_pause_has_one_bound() -> None:
    source = _WEB_TYPES.read_text(encoding="utf-8")
    declared = re.search(r"RESIDENT_PAUSE_NOTE_MAX_CHARS = (\d+);", source)
    assert declared is not None, "types/residents.ts no longer declares the bound of a reason"
    assert int(declared.group(1)) == RESIDENT_PAUSE_NOTE_MAX_CHARS
