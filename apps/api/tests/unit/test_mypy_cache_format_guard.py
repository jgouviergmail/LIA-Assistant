"""Guard: MyPy reads its JSON cache for as long as its binary cache loses ``TypeForm``.

MyPy 1.20 writes a "fixed format" (binary) cache by default, and that format does
not carry ``TypeType.is_type_form`` before MyPy 2.2.0 (read in the wheels of
1.20.1, 1.20.2, 2.0.0, 2.1.0, 2.2.0, 2.3.0 and 2.4.1: ``TypeType.write`` gains
``write_bool(data, self.is_type_form)`` in 2.2.0). A signature typed
``TypeForm[T]`` therefore comes back from the cache as ``type[T]``.

pydantic 2.14 types the argument of ``TypeAdapter`` as a ``TypeForm`` where 2.13
kept an ``Any`` overload, so every ``TypeAdapter(<alias of a union>)`` re-checked
against a cached pydantic read as an ``arg-type`` error. Measured 2026-11-24 on
MyPy 1.20.1 with pydantic 2.14.3: a pass on three files over a fresh cache, then
``mypy src`` on that cache, « Found 13 errors in 11 files », and again at every
run until the cache was deleted; the same sequence with the JSON cache, « Success:
no issues found in 4635 source files ». A cold ``mypy src`` never showed it, which
is why CI stayed green while the pre-commit hook could not.

So the line in ``pyproject.toml`` is OWED while the locked MyPy is below 2.2.0, and
REFUSED from then on: a setting that outlives its reason is dead configuration.
"""

from __future__ import annotations

import re
import tomllib

import pytest
from packaging.version import Version

from tests._repo_paths import find_apps_api_root

pytestmark = pytest.mark.unit

APPS_API = find_apps_api_root()

#: The first MyPy whose binary cache writes ``TypeType.is_type_form``.
BINARY_CACHE_KEEPS_TYPE_FORM_FROM = (2, 2, 0)
SETTING = "fixed_format_cache"


def cache_format_refusal(mypy: tuple[int, ...], setting: object) -> str | None:
    """Say why the cache setting is wrong for this MyPy.

    Args:
        mypy: The locked MyPy version, as integers.
        setting: The value of ``fixed_format_cache`` under ``[tool.mypy]``, ``None``
            when the key is absent.

    Returns:
        The refusal, or ``None`` when the setting is the one this MyPy needs.
    """
    version = ".".join(str(part) for part in mypy)
    fixed = ".".join(str(part) for part in BINARY_CACHE_KEEPS_TYPE_FORM_FROM)
    if mypy < BINARY_CACHE_KEEPS_TYPE_FORM_FROM:
        if setting is False:
            return None
        return (
            f"MyPy {version} loses TypeForm in its binary cache (kept from {fixed}): "
            f"[tool.mypy] must set `{SETTING} = false`, or `mypy src` reports false "
            "arg-type errors on every TypeAdapter(<alias of a union>) once the cache is warm"
        )
    if setting is None:
        return None
    return (
        f"MyPy {version} keeps TypeForm in its binary cache (since {fixed}): remove "
        f"`{SETTING}` from [tool.mypy], the reason it was set is gone"
    )


def _mypy_pin(lock: str) -> tuple[int, ...]:
    """The release a lockfile pins MyPy at; a pre-release is refused for what it is.

    Whether a pre-release carries the fix of its release is unknown to this guard,
    so it says so rather than « pins no mypy », which a ``2.2.0rc1`` once read as.
    """
    pin = re.search(r"^mypy==(\S+?)\s", lock, re.MULTILINE)
    assert pin, "requirements-dev.lock.txt pins no mypy: the guard cannot read its version"
    version = Version(pin.group(1))
    assert not (version.is_prerelease or version.is_devrelease), (
        f"requirements-dev.lock.txt pins a pre-release of mypy ({version}): this guard "
        "reads releases; read its binary cache and say whether it keeps TypeForm"
    )
    return version.release


def _locked_mypy() -> tuple[int, ...]:
    return _mypy_pin((APPS_API / "requirements-dev.lock.txt").read_text(encoding="utf-8"))


def _configured() -> object:
    with (APPS_API / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["mypy"].get(SETTING)


def test_the_cache_format_is_the_one_the_locked_mypy_needs() -> None:
    assert cache_format_refusal(_locked_mypy(), _configured()) is None


@pytest.mark.parametrize(
    ("mypy", "setting"),
    [
        ((1, 20, 1), None),  # the default: the binary cache
        ((1, 20, 1), True),  # the binary cache, asked for
        ((1, 20, 2), None),
        ((2, 0, 0), None),
        ((2, 1, 0), None),
    ],
)
def test_a_mypy_that_loses_typeform_is_refused_its_binary_cache(
    mypy: tuple[int, ...], setting: object
) -> None:
    refusal = cache_format_refusal(mypy, setting)

    assert refusal is not None
    assert f"`{SETTING} = false`" in refusal


@pytest.mark.parametrize("mypy", [(1, 20, 1), (1, 20, 2), (2, 0, 0), (2, 1, 0)])
def test_a_mypy_that_loses_typeform_passes_on_the_json_cache(mypy: tuple[int, ...]) -> None:
    assert cache_format_refusal(mypy, False) is None


@pytest.mark.parametrize("mypy", [(2, 2, 0), (2, 3, 1), (2, 4, 1), (3, 0, 0)])
def test_the_setting_is_refused_once_mypy_keeps_typeform(mypy: tuple[int, ...]) -> None:
    for leftover in (False, True):
        refusal = cache_format_refusal(mypy, leftover)

        assert refusal is not None
        assert "remove" in refusal
    assert cache_format_refusal(mypy, None) is None


@pytest.mark.parametrize(
    ("line", "version"),
    [("mypy==1.20.1 \\", (1, 20, 1)), ("mypy==2.4.1\n", (2, 4, 1))],
)
def test_the_locked_mypy_is_read_from_its_pin(line: str, version: tuple[int, ...]) -> None:
    assert _mypy_pin(f"mccabe==0.7.0 \\\n{line}\n    --hash=sha256:x\n") == version


def test_a_prerelease_pin_is_refused_for_what_it_is() -> None:
    """« pins no mypy » was the diagnosis of a ``mypy==2.2.0rc1`` it could not read."""
    with pytest.raises(AssertionError, match="pre-release"):
        _mypy_pin("mypy==2.2.0rc1 \\\n    --hash=sha256:x\n")
    with pytest.raises(AssertionError, match="pins no mypy"):
        _mypy_pin("mccabe==0.7.0 \\\n")
