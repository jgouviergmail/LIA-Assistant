"""The grants table takes every target kind the act registry declares (ADR-418, ADR-419).

The ORM's CHECK on ``act_authorizations.target_kind`` is a literal list, written by a
migration: a kind added to ``TargetKind`` without both is refused by PostgreSQL at its first
grant (measured 2026-12-11: « sign in » toward a site answered 500 until the CHECK took it).
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import CheckConstraint

from src.domains.agents.authority.acts import ACT_TARGET_KINDS, TargetKind
from src.domains.agents.authority.models import ActAuthorization

pytestmark = pytest.mark.unit


def _check_kinds() -> set[str]:
    [check] = [
        constraint
        for constraint in ActAuthorization.__table__.constraints
        if isinstance(constraint, CheckConstraint)
        and constraint.name == "ck_act_authorizations_target_kind"
    ]
    return set(re.findall(r"'([a-z_]+)'", str(check.sqltext)))


def test_the_check_takes_exactly_the_declared_target_kinds() -> None:
    assert _check_kinds() == {kind.value for kind in TargetKind}


def test_every_kind_an_act_takes_fits_the_column() -> None:
    column = ActAuthorization.__table__.c.target_kind
    taken = {kind.value for kinds in ACT_TARGET_KINDS.values() for kind in kinds}
    assert taken <= _check_kinds()
    assert max(map(len, taken)) <= column.type.length
