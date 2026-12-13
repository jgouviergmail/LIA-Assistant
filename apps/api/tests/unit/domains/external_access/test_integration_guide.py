"""The integration guide publishes what the device door enforces (ADR-184), in all six languages.

A device author reads `apps/web/src/data/guides/external-access.<lng>.md` and nothing else: a code
the door answers, a status, a query parameter, a header or a route the guide does not name is a
contract nobody can program against. The lists are read from the code, so a code added to the door
is a guide to complete in the same change, not a convention to remember.
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path
from types import ModuleType

import pytest

from src.core.constants import EXTERNAL_ACCESS_SECRET_PREFIX
from src.domains.external_access import errors, observation, text_rendering
from src.domains.external_access import router as device_router
from src.domains.external_access.views import TurnStatus
from tests._routes import served_routes

pytestmark = pytest.mark.unit

_GUIDES = Path(__file__).resolve().parents[5] / "web" / "src" / "data" / "guides"
_LANGUAGES = ("en", "fr", "de", "es", "it", "zh")

#: Codes of the settings routes (the person's screen), never answered to a device.
_SETTINGS_ONLY = {
    errors.KEY_LIMIT: "a key is made on the settings screen, never by a device",
    errors.LABEL_INVALID: "a key's name is typed on the settings screen",
    errors.KEY_UNKNOWN: "a key is rotated or revoked from the settings screen",
}

#: The headers a device reads or sends.
_HEADERS = (
    text_rendering.HEADER_STATUS,
    text_rendering.HEADER_REQUEST,
    text_rendering.HEADER_ERROR,
    "Idempotency-Key",
    "Retry-After",
    "Location",
    "Authorization",
)

#: The marks the guide page writes in from the server's view (`ExternalAccessGuide.guideForInstance`).
_ADDRESS_MARK = "{{REST_URL}}"
_MARKS = {_ADDRESS_MARK, "{{WAIT_DEFAULT}}", "{{WAIT_MAX}}"}


def _public_codes(module: ModuleType) -> set[str]:
    """The public string constants a module DEFINES (an imported name is another module's)."""
    codes = set()
    for node in ast.parse(inspect.getsource(module)).body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        name = node.target.id
        value = getattr(module, name, None)
        if name.isupper() and not name.startswith("_") and isinstance(value, str):
            codes.add(value)
    return codes


def _door_codes() -> set[str]:
    return (_public_codes(errors) - set(_SETTINGS_ONLY)) | set(errors.CEILING_CODES)


def _routes() -> list[str]:
    """Each device route as the guide writes it: under the address, the handle named ``{handle}``."""
    named = []
    for route in served_routes(device_router.router):
        path = route.path.removeprefix(device_router.router.prefix).replace(
            "{request_handle}", "{handle}"
        )
        named.extend(f"{method} {path}" for method in sorted(route.methods or ()))
    return named


@pytest.fixture(scope="module", params=_LANGUAGES)
def guide(request: pytest.FixtureRequest) -> str:
    return (_GUIDES / f"external-access.{request.param}.md").read_text(encoding="utf-8")


def test_the_lists_are_read_from_the_code() -> None:
    assert len(_door_codes()) >= 18
    assert observation.RUN_FAILED in _public_codes(observation)
    assert errors.KEY_REFUSED in _door_codes() and errors.KEY_LIMIT not in _door_codes()
    assert {"POST /messages", "GET /requests/latest", "DELETE /requests/{handle}"} <= set(_routes())


def test_every_code_the_door_answers_is_named(guide: str) -> None:
    codes = _door_codes() | _public_codes(observation) | {text_rendering.STATUS_ERROR}
    assert sorted(code for code in codes if f"`{code}`" not in guide) == []


def test_every_status_is_named(guide: str) -> None:
    assert sorted(status.value for status in TurnStatus if f"`{status.value}`" not in guide) == []


def test_every_query_parameter_and_header_is_named(guide: str) -> None:
    parameters = device_router._SUBMIT_PARAMETERS | device_router._OBSERVE_PARAMETERS
    assert sorted(name for name in parameters if f"`{name}`" not in guide) == []
    assert sorted(name for name in _HEADERS if name not in guide) == []


def test_every_route_is_named(guide: str) -> None:
    assert sorted(route for route in _routes() if route not in guide) == []


def test_the_instance_s_values_are_marks_and_no_key_is_shown(guide: str) -> None:
    assert _ADDRESS_MARK in guide
    assert set(re.findall(r"\{\{[A-Z_]+\}\}", guide)) == _MARKS
    secret = re.compile(rf"{re.escape(EXTERNAL_ACCESS_SECRET_PREFIX)}[A-Za-z0-9_-]{{6,}}")
    assert secret.findall(guide) == []


def test_the_six_guides_share_one_outline() -> None:
    outlines = {
        language: re.findall(
            r"^## (\d+)\. ",
            (_GUIDES / f"external-access.{language}.md").read_text(encoding="utf-8"),
            re.M,
        )
        for language in _LANGUAGES
    }
    assert outlines["en"] == [str(number) for number in range(1, len(outlines["en"]) + 1)]
    assert all(outline == outlines["en"] for outline in outlines.values())
