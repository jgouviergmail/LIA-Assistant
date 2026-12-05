"""Every scheduled job has its label on the agenda screen, and no label outlives its job.

The jobs' agenda (ADR-046 amendment 2026-12-04) names each job by a translated
label keyed by its id. A job registered without one would show a raw id; a
label left behind by a removed job is a word nobody reads. So the registrations
are read from the SOURCE — every ``add_job(..., id=...)`` of the API, constants
resolved, feature-gated ones included — and held equal to the web's English
labels; the six-locale parity gate carries them to the other five.
"""

from __future__ import annotations

import ast
import json
import pathlib

import pytest

from src.core import constants

pytestmark = pytest.mark.unit

_SRC = pathlib.Path("src")
_EN = pathlib.Path("../web/locales/en/translation.json")
_FIXTURE = pathlib.Path("fixture.py")


def _job_id(path: pathlib.Path, value: ast.expr) -> str:
    """The id an ``id=`` argument names: a literal, or a constant of ``core.constants``."""
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if isinstance(value, ast.Name) and isinstance(getattr(constants, value.id, None), str):
        return str(getattr(constants, value.id))
    raise AssertionError(f"{path}: a job id this guard cannot read: {ast.unparse(value)}")


def _job_ids_in(path: pathlib.Path, text: str) -> set[str]:
    """Every job id the ``add_job`` calls of one source register.

    A call naming no id by keyword is refused: APScheduler would draw a random
    one, which no label can match (an id passed positionally or inside
    ``**kwargs`` is refused the same way, since this guard could not read it).
    """
    ids: set[str] = set()
    for node in ast.walk(ast.parse(text)):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_job"
        ):
            continue
        named = [keyword.value for keyword in node.keywords if keyword.arg == "id"]
        if not named:
            raise AssertionError(f"{path}:{node.lineno}: an add_job that names no id")
        ids.add(_job_id(path, named[0]))
    return ids


def _registered_job_ids() -> set[str]:
    """Every job id an ``add_job`` call of the API registers."""
    ids: set[str] = set()
    for path in sorted(_SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "add_job(" in text:
            ids |= _job_ids_in(path, text)
    return ids


def _labels() -> set[str]:
    locale = json.loads(_EN.read_text(encoding="utf-8"))
    return set(locale["settings"]["admin"]["scheduler"]["jobs"])


def test_a_job_registered_without_an_id_is_refused() -> None:
    """APScheduler draws a random id for a job that names none: no label could ever match it."""
    with pytest.raises(AssertionError, match="names no id"):
        _job_ids_in(_FIXTURE, "scheduler.add_job(run, 'interval', seconds=60)\n")


def test_a_job_id_the_guard_cannot_read_is_refused() -> None:
    with pytest.raises(AssertionError, match="cannot read"):
        _job_ids_in(_FIXTURE, "scheduler.add_job(run, id=f'job_{number}')\n")


def test_a_job_id_is_read_from_a_literal_or_a_constant() -> None:
    text = (
        "scheduler.add_job(run, id='literal')\n"
        "scheduler.add_job(run, id=SCHEDULER_JOB_MEMORY_CLEANUP)\n"
    )

    assert _job_ids_in(_FIXTURE, text) == {"literal", constants.SCHEDULER_JOB_MEMORY_CLEANUP}


def test_the_guard_reads_the_registrations() -> None:
    """A guard that finds no job guards nothing: it sees the startup step's and the elector's."""
    ids = _registered_job_ids()

    assert {
        constants.SCHEDULER_JOB_MEMORY_CLEANUP,
        constants.SCHEDULER_JOB_LEADER_LOCK_RENEWAL,
        constants.SCHEDULER_JOB_AGENDA_PUBLISH,
    } <= ids
    assert len(ids) >= 50


def test_every_registered_job_has_its_label() -> None:
    assert sorted(_registered_job_ids() - _labels()) == []


def test_no_label_outlives_its_job() -> None:
    assert sorted(_labels() - _registered_job_ids()) == []
