"""The key a device's turn came through: stamped on every row, and a ``read`` key acts on nothing."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.core.field_names import FIELD_EXTERNAL_ACCESS, FIELD_HIDDEN
from src.domains.agents.api.access_scope import (
    ExternalAccessContext,
    concise_answers,
    external_access_ctx,
    reads_only,
)
from src.domains.agents.api.run_origin import RunOrigin, out_of_turn_origin_ctx, with_origin_stamp

pytestmark = pytest.mark.unit


def _access(level: AccessLevel = AccessLevel.STANDARD) -> ExternalAccessContext:
    return ExternalAccessContext(grant_id=uuid4(), kind="personal_key", level=level, concise=False)


@pytest.fixture
def device() -> Iterator[ExternalAccessContext]:
    access = _access()
    token = external_access_ctx.set(access)
    try:
        yield access
    finally:
        external_access_ctx.reset(token)


def test_a_devices_row_names_its_key_on_a_new_dict_and_stays_visible(
    device: ExternalAccessContext,
) -> None:
    original = {"type": "answer"}

    stamped = with_origin_stamp(original)

    assert stamped is not original and original == {"type": "answer"}
    assert stamped[FIELD_EXTERNAL_ACCESS] == {
        "grant_id": str(device.grant_id),
        "kind": "personal_key",
    }
    assert FIELD_HIDDEN not in stamped and stamped["type"] == "answer"


def test_a_device_inside_a_run_carries_both_stamps(device: ExternalAccessContext) -> None:
    token = out_of_turn_origin_ctx.set(RunOrigin(kind="workboard", ticket_id="t", run_id="r"))
    try:
        stamped = with_origin_stamp({})
    finally:
        out_of_turn_origin_ctx.reset(token)

    assert stamped["workboard"] == {"ticket_id": "t", "run_id": "r"}
    assert stamped[FIELD_HIDDEN] is True
    assert stamped[FIELD_EXTERNAL_ACCESS]["grant_id"] == str(device.grant_id)


def test_an_ordinary_turn_is_returned_untouched() -> None:
    original = {"type": "answer"}

    assert with_origin_stamp(original) is original


@pytest.mark.parametrize("concise", [True, False])
def test_concise_answers_are_the_keys_own_option(concise: bool) -> None:
    access = ExternalAccessContext(uuid4(), "personal_key", AccessLevel.STANDARD, concise)
    token = external_access_ctx.set(access)
    try:
        assert concise_answers() is concise
    finally:
        external_access_ctx.reset(token)
    assert concise_answers() is False, "a turn no device started is never concise"


@pytest.mark.parametrize(
    ("level", "reads"),
    [(AccessLevel.READ, True), (AccessLevel.STANDARD, False), (AccessLevel.FULL, False)],
)
def test_only_a_read_key_reads_only(level: AccessLevel, reads: bool) -> None:
    token = external_access_ctx.set(_access(level))
    try:
        assert reads_only() is reads
    finally:
        external_access_ctx.reset(token)
    assert reads_only() is False
