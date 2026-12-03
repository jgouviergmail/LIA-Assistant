"""Offline inventory of native semantic contracts, including optional families.

Discovery follows declarations rather than feature flags: a disabled family
must still satisfy the integrity checks before a deployment enables it. This
does not connect to MCP servers; their contracts are request-scoped.
"""

import ast
from collections.abc import Iterable, Iterator
from importlib import import_module
from importlib.util import resolve_name
from pathlib import Path

from src.domains.agents.registry.catalogue import ToolManifest

_CATALOGUE_MODULE = "src.domains.agents.registry.catalogue"


class _ModuleCalls(ast.NodeVisitor):
    """Read eager module expressions without entering runtime factories or classes."""

    def __init__(self) -> None:
        self.calls: set[str] = set()
        self.bindings: dict[str, str] = {}

    def visit_Call(self, node: ast.Call) -> None:
        """Record the structural callable name and visit its argument expressions."""
        self.calls.add(ast.unparse(node.func))
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """A runtime factory is not a module-level declaration."""

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """A runtime async function is not a module-level declaration."""

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Class members are not exported module-level declarations."""

    def visit_Lambda(self, node: ast.Lambda) -> None:
        """A lazy factory does not construct its result during module import."""

    def visit_Assign(self, node: ast.Assign) -> None:
        """Keep simple class aliases without treating arbitrary strings as code."""
        if isinstance(node.value, (ast.Name, ast.Attribute)):
            self.bindings.update(
                {
                    target.id: ast.unparse(node.value)
                    for target in node.targets
                    if isinstance(target, ast.Name)
                }
            )
        self.generic_visit(node)


def _from_constructor_names(node: ast.ImportFrom, package: str) -> set[str]:
    """Resolve a type import or a catalogue-module import against its real package."""
    module = node.module or ""
    if node.level:
        module = resolve_name("." * node.level + module, package)
    if module == _CATALOGUE_MODULE:
        return {alias.asname or alias.name for alias in node.names if alias.name == "ToolManifest"}
    return {
        f"{alias.asname or alias.name}.ToolManifest"
        for alias in node.names
        if f"{module}.{alias.name}" == _CATALOGUE_MODULE
    }


def _constructor_names(tree: ast.Module, package: str) -> set[str]:
    """Resolve explicit imports of the catalogue type, including import aliases."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.update(_from_constructor_names(node, package))
        elif isinstance(node, ast.Import):
            names.update(
                f"{alias.asname or alias.name}.ToolManifest"
                for alias in node.names
                if alias.name == _CATALOGUE_MODULE
            )
    return names


def _declares_manifest(path: Path, module_name: str) -> bool:
    """Detect a direct declaration without importing an unrelated runtime module."""
    source = path.read_text(encoding="utf-8-sig")
    if "ToolManifest" not in source:
        return False
    tree = ast.parse(source, filename=str(path))
    package = module_name if path.name == "__init__.py" else module_name.rpartition(".")[0]
    constructors = _constructor_names(tree, package)
    if not constructors:
        return False
    calls = _ModuleCalls()
    calls.visit(tree)
    for _ in range(len(calls.bindings)):
        aliases = {name for name, source in calls.bindings.items() if source in constructors}
        if aliases <= constructors:
            break
        constructors.update(aliases)
    return bool(constructors & calls.calls)


def _manifest_modules(domains_dir: Path) -> list[str]:
    """Find native declaration owners; retained aggregators expose generated schemas.

    Direct declarations may live in any domain and need no filename convention.
    Runtime factory results are checked independently against the boot catalogue
    by the inventory completeness guard; discovering a factory never executes it.
    """
    modules: set[str] = set()
    for path in domains_dir.rglob("*.py"):
        relative = path.relative_to(domains_dir)
        parts = relative.with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        module_name = "src.domains." + ".".join(parts)
        legacy_owner = (
            relative.parts[0] in {"agents", "skills"}
            and "registry" not in relative.parts
            and ("manifest" in path.stem or path.stem == "catalogue_registration")
        )
        if legacy_owner or _declares_manifest(path, module_name):
            modules.add(module_name)
    return sorted(modules)


def _exported_manifests(values: Iterable[object]) -> Iterator[ToolManifest]:
    """Walk exported metadata containers once, including mappings and cyclic aliases."""
    pending = list(values)
    seen: set[int] = set()
    while pending:
        value = pending.pop()
        if isinstance(value, ToolManifest):
            yield value
        elif isinstance(value, (dict, list, tuple)) and id(value) not in seen:
            seen.add(id(value))
            pending.extend(value.values() if isinstance(value, dict) else value)


def collect_static_manifests() -> list[ToolManifest]:
    """Collect every declared native manifest, deduplicating re-exports by name."""
    domains_dir = Path(__file__).resolve().parents[2]
    by_name: dict[str, ToolManifest] = {}
    for module_name in _manifest_modules(domains_dir):
        module = import_module(module_name)
        for candidate in _exported_manifests(vars(module).values()):
            existing = by_name.get(candidate.name)
            if existing is not None and existing != candidate:
                raise ValueError(f"Conflicting manifests for {candidate.name!r}")
            by_name[candidate.name] = candidate
    return [by_name[name] for name in sorted(by_name)]
