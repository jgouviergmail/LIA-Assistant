"""Native declaration discovery is checked independently of filenames and boot flags."""

import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from src.domains.agents.registry import semantic_inventory
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import CostProfile, PermissionProfile, ToolManifest

pytestmark = pytest.mark.unit

# These declarations are consumed only inside browser_task_tool's sub-loop.
# Exact equality on the all-enabled profile rejects every stale exception.
INTERNAL_DECLARATIONS: dict[str, str] = {
    "browser_navigate_tool": "Internal browser sub-loop navigation; not a turn-level capability.",
    "browser_click_tool": "Internal browser sub-loop click; not a turn-level capability.",
    "browser_fill_tool": "Internal browser sub-loop form input; not a turn-level capability.",
    "browser_press_key_tool": "Internal browser sub-loop keyboard; not a turn-level capability.",
    "browser_snapshot_tool": "Internal browser sub-loop snapshot; not a turn-level capability.",
}


def _manifest(name: str) -> ToolManifest:
    """Build one declaration with a real catalogue contract."""
    return ToolManifest(
        name=name,
        agent="query_agent",
        description="Inventory fixture",
        parameters=[],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


@pytest.mark.parametrize(
    ("relative", "declaration"),
    [
        (
            "agents/neutral.py",
            "from src.domains.agents.registry.catalogue import ToolManifest\n"
            "entry = ToolManifest(name='new_tool')\n",
        ),
        (
            "new_domain/operations.py",
            "from src.domains.agents.registry.catalogue import ToolManifest as Spec\n"
            "entries = [Spec(name='new_tool')]\n",
        ),
        (
            "new_domain/registry/operations.py",
            "import src.domains.agents.registry.catalogue as vocabulary\n"
            "entry = vocabulary.ToolManifest(name='new_tool')\n",
        ),
        (
            "agents/registry/neutral.py",
            "from .catalogue import ToolManifest as Spec\n" "entry = Spec(name='new_tool')\n",
        ),
        (
            "new_domain/neutral.py",
            "from src.domains.agents.registry import catalogue as vocabulary\n"
            "entry = vocabulary.ToolManifest(name='new_tool')\n",
        ),
        (
            "new_domain/aliases.py",
            "from src.domains.agents.registry.catalogue import ToolManifest\n"
            "Spec = ToolManifest\nentry = Spec(name='new_tool')\n",
        ),
        (
            "agents/registry/__init__.py",
            "from .catalogue import ToolManifest\nentry = ToolManifest(name='new_tool')\n",
        ),
    ],
)
def test_a_module_level_declaration_is_collected_without_a_naming_convention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative: str,
    declaration: str,
) -> None:
    """Only a selected metadata owner is imported; unrelated heavy modules stay cold."""
    owner = tmp_path / relative
    owner.parent.mkdir(parents=True)
    owner.write_text(declaration, encoding="utf-8")
    unrelated = tmp_path / "new_domain" / "heavy_service.py"
    unrelated.parent.mkdir(exist_ok=True)
    unrelated.write_text(
        "from src.domains.agents.registry.catalogue import ToolManifest\n"
        "def build_for_request():\n    return ToolManifest(name='dynamic')\n"
        "factory = lambda: ToolManifest(name='lazy_dynamic')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        semantic_inventory, "__file__", str(tmp_path / "agents/registry/semantic_inventory.py")
    )
    declaration_module = ModuleType("fixture_owner")
    vars(declaration_module)["entry"] = _manifest("new_tool")
    imported: list[str] = []
    qualified = relative.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
    expected = "src.domains." + qualified

    def import_owner(name: str) -> ModuleType:
        imported.append(name)
        assert name == expected, "discovery imported an unrelated runtime module"
        return declaration_module

    monkeypatch.setattr(semantic_inventory, "import_module", import_owner)
    assert [m.name for m in semantic_inventory.collect_static_manifests()] == ["new_tool"]
    assert imported == [expected]


def _assert_registered_coverage(
    static: Sequence[ToolManifest], registered: Sequence[ToolManifest]
) -> None:
    """The canonical boot registry is an independent oracle for factory outputs."""
    inventoried = {manifest.name: manifest for manifest in static}
    missing = sorted(manifest.name for manifest in registered if manifest.name not in inventoried)
    assert not missing, f"Registered native manifests absent from inventory: {missing}"
    for manifest in registered:
        assert inventoried[manifest.name] == manifest, f"Conflicting contract: {manifest.name}"


def _assert_internal_exemptions(
    static: Sequence[ToolManifest],
    registered: Sequence[ToolManifest],
    exemptions: Mapping[str, str],
) -> None:
    """Every all-enabled unoffered declaration needs a reason, with no stale allowance."""
    assert all(reason.strip() for reason in exemptions.values()), "An exemption needs a reason"
    unused = {m.name for m in static} - {m.name for m in registered}
    assert unused == set(exemptions), f"Unaccounted declarations or stale exemptions: {unused}"


def test_a_factory_result_missing_from_discovery_is_detected() -> None:
    """The runtime half catches what the static half did not discover."""
    known = _manifest("known")
    generated = _manifest("factory_result")
    registry = AgentRegistry()
    registry.register_tool_manifest(known)
    registry.register_tool_manifest(generated)
    with pytest.raises(AssertionError, match="factory_result"):
        _assert_registered_coverage([known], registry.list_tool_manifests())


def test_exported_containers_are_walked_without_losing_mappings_or_looping_on_cycles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = tmp_path / "agents" / "fixture_manifest.py"
    owner.parent.mkdir()
    owner.write_text("# Generated declaration aggregator\n", encoding="utf-8")
    monkeypatch.setattr(
        semantic_inventory, "__file__", str(tmp_path / "agents/registry/semantic_inventory.py")
    )
    module = ModuleType("fixture")
    entry = _manifest("contained")
    recursive: list[object] = [{"nested": (entry,)}]
    recursive.append(recursive)
    vars(module)["entries"] = recursive
    vars(module)["same_entry_reexported"] = entry
    monkeypatch.setattr(semantic_inventory, "import_module", lambda name: module)
    assert semantic_inventory.collect_static_manifests() == [entry]


def test_conflicting_reexports_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = tmp_path / "agents" / "fixture_manifest.py"
    owner.parent.mkdir()
    owner.write_text("# Generated declaration aggregator\n", encoding="utf-8")
    monkeypatch.setattr(
        semantic_inventory, "__file__", str(tmp_path / "agents/registry/semantic_inventory.py")
    )
    module = ModuleType("fixture")
    entry = _manifest("conflicting")
    vars(module)["entries"] = [entry, replace(entry, description="Different contract")]
    monkeypatch.setattr(semantic_inventory, "import_module", lambda name: module)
    with pytest.raises(ValueError, match="Conflicting manifests"):
        semantic_inventory.collect_static_manifests()


def test_an_inventory_copy_cannot_mask_a_changed_registered_contract() -> None:
    known = _manifest("known")
    with pytest.raises(AssertionError, match="Conflicting contract"):
        _assert_registered_coverage([known], [replace(known, description="Changed contract")])


@pytest.mark.parametrize("exemptions", [{"stale": "Removed tool"}, {"internal": ""}, {}])
def test_internal_exemptions_are_scoped_and_cannot_silently_go_stale(
    exemptions: dict[str, str],
) -> None:
    with pytest.raises(AssertionError):
        _assert_internal_exemptions([_manifest("internal")], [], exemptions)


@pytest.mark.parametrize("enabled", [False, True])
def test_every_registered_native_manifest_is_in_the_independent_inventory(enabled: bool) -> None:
    """Fresh workers prevent optional imports from contaminating another test's registry."""
    code = (
        "from scripts.audit.semantic_bootstrap import canonicalize_settings; "
        "canonicalize_settings(); "
        "import runpy, sys; "
        "runpy.run_path(sys.argv[1])['_runtime_inventory_profile'](sys.argv[2] == 'on')"
    )
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-c",
            code,
            str(Path(__file__).resolve()),
            "on" if enabled else "off",
        ],
        cwd=Path(__file__).resolve().parents[7],
        capture_output=True,
        text=True,
        encoding="utf-8",
        # The existing cold-import guards measured 93 s on saturated test workers.
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _runtime_inventory_profile(enabled: bool) -> None:
    """Independent offline bootstrap oracle, called only in a disposable process."""

    def offline(event: str, arguments: tuple[object, ...]) -> None:
        if event in {"socket.connect", "socket.getaddrinfo"}:
            raise AssertionError(f"Inventory attempted network access: {event}")

    sys.addaudithook(offline)
    from src.core.config import settings
    from src.domains.feature_switches.registry import CAPABILITY_SPECS

    flags = {spec.env_flag for spec in CAPABILITY_SPECS.values()}
    # Telemetry tools have no operator capability; the loader reads this deployment flag.
    flags.add("diagnostics_enabled")
    for flag in flags:
        setattr(settings, flag, enabled)
    # Importing tool_registry executes tools.__init__, including diagnostics.
    # Apply its switch first so the all-enabled profile really owns every tool.
    from src.domains.agents.tools.tool_registry import _FLAG_GATED_TOOL_MODULES

    for flag, _, _ in _FLAG_GATED_TOOL_MODULES:
        setattr(settings, flag, enabled)
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    initialize_catalogue(registry)
    static = semantic_inventory.collect_static_manifests()
    registered = registry.list_tool_manifests()
    assert static and registered
    _assert_registered_coverage(static, registered)
    if enabled:
        assert {m.name for m in registered} <= set(registry.list_tool_instances())
        _assert_internal_exemptions(static, registered, INTERNAL_DECLARATIONS)
        internal = [m for m in static if m.name in INTERNAL_DECLARATIONS]
        assert all(m.agent == "browser_agent" for m in internal)
