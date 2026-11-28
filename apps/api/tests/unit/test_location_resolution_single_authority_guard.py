"""Location-aware consumers must use the common cascade, never its raw sources."""

import ast

import pytest

from tests._repo_paths import find_apps_api_root

pytestmark = pytest.mark.unit

_MODULE = "src.domains.agents.tools.location_resolution"
_RAW_SOURCES = {
    "get_browser_geolocation",
    "get_user_last_known_location",
    "get_user_home_location",
}


def _name(node: ast.expr) -> str:
    """Read an AST call target without interpreting strings or comments."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value)}.{node.attr}"
    return ""


def _raw_source_calls(source: str) -> list[int]:
    """Find real calls through direct imports and qualified module aliases."""
    tree = ast.parse(source)
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bindings[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bindings[alias.asname] = alias.name

    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = _name(node.func)
        head, dot, tail = target.partition(".")
        qualified = bindings.get(head, head) + (dot + tail if dot else "")
        if qualified in {f"{_MODULE}.{name}" for name in _RAW_SOURCES}:
            violations.append(node.lineno)
    return violations


@pytest.mark.parametrize(
    "source",
    [
        f"from {_MODULE} import get_browser_geolocation as position\nposition(runtime)",
        f"import {_MODULE} as location\nlocation.get_user_home_location(runtime)",
        "from src.domains.agents.tools import location_resolution as location\n"
        "location.get_user_last_known_location(runtime)",
        f"import {_MODULE}\n{_MODULE}.get_user_home_location(runtime)",
    ],
)
def test_guard_rejects_a_real_bypass(source: str) -> None:
    """Reintroducing a hand-written cascade is detected even through aliases."""
    assert _raw_source_calls(source)


def test_guard_allows_the_cascade_and_does_not_match_prose() -> None:
    """Only a call to a raw source is a violation."""
    assert not _raw_source_calls(
        f"from {_MODULE} import resolve_implicit_location\n"
        "text = 'get_user_home_location(runtime)'\n"
        "resolve_implicit_location(runtime)"
    )


def test_every_consumer_uses_the_shared_location_cascade() -> None:
    """New tools cannot silently forget the configured-home fallback again."""
    violations: list[str] = []
    root = find_apps_api_root() / "src"
    for path in root.rglob("*.py"):
        if path == root / "domains/agents/tools/location_resolution.py":
            continue
        source = path.read_text(encoding="utf-8-sig")
        if not any(name in source for name in _RAW_SOURCES):
            continue
        violations.extend(f"{path.relative_to(root)}:{line}" for line in _raw_source_calls(source))
    assert not violations, "Use resolve_location/resolve_implicit_location: " + ", ".join(
        violations
    )
