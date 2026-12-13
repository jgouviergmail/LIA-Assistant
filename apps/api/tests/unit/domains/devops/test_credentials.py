"""What a credential of the Claude CLI is made of (ADR-408).

The host's kit refuses a credential it cannot carry: too short to be replaced
in what it stores, or made of characters JSON escapes — an escaped occurrence
would hide from the replacement. LIA refuses the same value when an
administrator sets it, rather than at the first run.
"""

from __future__ import annotations

import pytest

from src.domains.devops.credentials import is_carried_by_the_kit

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("value", "carried"),
    [
        ("sk-ant-oat01-" + "A" * 40, True),
        ("A" * 16, True),
        ("A" * 15, False),
        ("A" * 4096, True),
        ("A" * 4097, False),
        ("abc.DEF_123~+/=-xyz0", True),
        ('sk-ant-"quoted"-0123456789', False),
        ("sk-ant-back\\slash-0123456789", False),
        ("sk-ant with space 0123456789", False),
        ("sk-ant-newline-0123456789\n", False),
        ("sk-ant-accentué-0123456789", False),
        ("", False),
    ],
)
def test_a_credential_is_made_of_what_the_kit_carries(value: str, carried: bool) -> None:
    assert is_carried_by_the_kit(value) is carried
