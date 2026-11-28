"""Every durable storage root is a mount wherever the API runs in a container.

Measured in production on 2026-11-19: ``/app/data/rag_uploads`` had no volume
in ``docker-compose.prod.yml`` — every original of every knowledge-space
document (2 635 of them, uploads, Drive, mail, meetings, kept answers) lived in
the container's writable layer and was destroyed by each ``up
--force-recreate``, four times that day alone. The search kept answering from
the passages in PostgreSQL, so nothing looked broken until a document was
attached to a message and the copy answered « not found ». ``plugins/users``
and ``exports`` had the same hole. The guided installer starts from that very
file, so every self-hosted instance lost them too.

The ownership guard (``test_volume_mount_ownership_guard.py``) checks the
volumes that ARE declared; nothing checked that a directory the application
writes HAS one. This guard closes that: the storage roots are declared once
(``src/core/storage_roots.py``), discovered here by the VALUE of their default
— a setting naming a directory under the application's ``data/`` — never by
their name, and each durable one must be covered by a mount of the API
service in the development, production and demonstrator compose files (a
named volume, a bind, or, on the throwaway demonstrator, a tmpfs).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath
from typing import Any

import pytest
import yaml

from src.core.config import Settings
from src.core.storage_roots import STORAGE_ROOTS, Durability, StorageRoot
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
DOCKERFILE_PROD = REPO_ROOT / "apps" / "api" / "Dockerfile.prod"

#: Where the API runs in each compose file, and the service that runs it.
DEPLOYMENTS: dict[str, tuple[str, str]] = {
    "dev": ("docker-compose.dev.yml", "api"),
    "prod": ("docker-compose.prod.yml", "api"),
    "demo": ("docker-compose.demo-instance.yml", "demo-instance-api"),
}

#: The image's working directory: a relative storage setting lands under it.
CONTAINER_APP_ROOT = PurePosixPath("/app")
CONTAINER_DATA_DIR = CONTAINER_APP_ROOT / "data"


def _container_path(value: str) -> PurePosixPath:
    """Where a storage setting's value points inside the container."""
    path = PurePosixPath(value)
    return path if path.is_absolute() else CONTAINER_APP_ROOT / path


def _is_storage_value(value: object) -> bool:
    """A default naming a directory under the application's data directory."""
    if not isinstance(value, str) or not value:
        return False
    path = _container_path(value)
    return path == CONTAINER_DATA_DIR or CONTAINER_DATA_DIR in path.parents


def discovered_storage_settings(fields: Mapping[str, Any]) -> set[str]:
    """The settings whose DEFAULT points into the data directory (by value, not name)."""
    return {name for name, field in fields.items() if _is_storage_value(field.default)}


def _mount_target(entry: object, *, tmpfs: bool) -> PurePosixPath:
    """The container path of one ``volumes:`` or ``tmpfs:`` entry, short or long syntax."""
    if isinstance(entry, Mapping):
        return PurePosixPath(str(entry["target"]))
    text = str(entry)
    if tmpfs:
        return PurePosixPath(text.split(":", 1)[0])
    parts = text.split(":")
    return PurePosixPath(parts[1] if len(parts) > 1 else parts[0])


def api_mount_targets(service: Mapping[str, Any]) -> set[PurePosixPath]:
    """Every container path a service mounts: volumes, binds and tmpfs."""
    targets = {_mount_target(entry, tmpfs=False) for entry in service.get("volumes") or []}
    raw_tmpfs = service.get("tmpfs") or []
    tmpfs_entries: Iterable[object] = [raw_tmpfs] if isinstance(raw_tmpfs, str) else raw_tmpfs
    targets |= {_mount_target(entry, tmpfs=True) for entry in tmpfs_entries}
    return targets


def unmounted_durable_roots(
    roots: Iterable[StorageRoot], fields: Mapping[str, Any], targets: set[PurePosixPath]
) -> list[str]:
    """The durable roots no mount covers, as ``setting -> path`` lines."""
    missing: list[str] = []
    for root in roots:
        if root.durability is not Durability.DURABLE:
            continue
        path = _container_path(str(fields[root.setting].default))
        if not any(path == target or target in path.parents for target in targets):
            missing.append(f"{root.setting} -> {path}")
    return missing


def _service(deployment: str) -> Mapping[str, Any]:
    filename, service = DEPLOYMENTS[deployment]
    document = yaml.safe_load((REPO_ROOT / filename).read_text(encoding="utf-8"))
    return document["services"][service]


class TestTheRegistryKnowsEveryRoot:
    def test_the_image_runs_from_the_application_root(self) -> None:
        workdirs = [
            line.split(None, 1)[1].strip()
            for line in DOCKERFILE_PROD.read_text(encoding="utf-8").splitlines()
            if line.startswith("WORKDIR ")
        ]

        assert workdirs and PurePosixPath(workdirs[-1]) == CONTAINER_APP_ROOT

    def test_every_setting_pointing_into_data_is_declared(self) -> None:
        declared = {root.setting for root in STORAGE_ROOTS}

        undeclared = sorted(discovered_storage_settings(Settings.model_fields) - declared)

        assert not undeclared, (
            f"{undeclared} point the application at a directory under data/ that "
            "src/core/storage_roots.py does not declare: say whether it is durable "
            "(and mount it), ephemeral or shipped, and why"
        )

    def test_no_declared_root_points_outside_data(self) -> None:
        stale = sorted(
            root.setting
            for root in STORAGE_ROOTS
            if not _is_storage_value(Settings.model_fields[root.setting].default)
        )

        assert not stale, f"declared roots whose default left data/: {stale}"


class TestEveryDurableRootIsMounted:
    @pytest.mark.parametrize("deployment", sorted(DEPLOYMENTS))
    def test_every_durable_root_is_a_mount(self, deployment: str) -> None:
        targets = api_mount_targets(_service(deployment))

        missing = unmounted_durable_roots(STORAGE_ROOTS, Settings.model_fields, targets)

        assert not missing, (
            f"{DEPLOYMENTS[deployment][0]}: {missing} would live in the container's own "
            "filesystem — lost at every replacement (writable layer) or unwritable "
            "(read-only root). Mount a volume there (a tmpfs on the demonstrator)."
        )


class TestTheGuardBites:
    """A guard that runs for no case guards nothing (ADR-245 amendment)."""

    def test_it_flags_the_production_regression(self) -> None:
        service = {
            "volumes": [
                "attachments_data:/app/data/attachments",
                "tool_cache_data:/app/data/tool_cache",
            ]
        }

        missing = unmounted_durable_roots(
            STORAGE_ROOTS, Settings.model_fields, api_mount_targets(service)
        )

        assert any(line.startswith("rag_spaces_storage_path ->") for line in missing)
        assert not any(line.startswith("attachments_storage_path ->") for line in missing)

    def test_a_parent_mount_covers_its_children(self) -> None:
        service = {"tmpfs": ["/app/data:size=256m"]}

        assert not unmounted_durable_roots(
            STORAGE_ROOTS, Settings.model_fields, api_mount_targets(service)
        )

    def test_a_sibling_with_a_shared_prefix_is_no_cover(self) -> None:
        service = {"volumes": ["x:/app/dat"]}

        assert unmounted_durable_roots(
            STORAGE_ROOTS, Settings.model_fields, api_mount_targets(service)
        )

    def test_the_long_syntax_is_read(self) -> None:
        service = {"volumes": [{"type": "volume", "source": "x", "target": "/app/data"}]}

        assert not unmounted_durable_roots(
            STORAGE_ROOTS, Settings.model_fields, api_mount_targets(service)
        )

    def test_discovery_reads_the_value_not_the_name(self) -> None:
        class _Field:
            def __init__(self, default: object) -> None:
                self.default = default

        fields = {
            "innocent_name": _Field("data/new_store"),
            "storage_path_but_elsewhere": _Field("/var/log/lia/x.log"),
            "not_a_path": _Field(42),
        }

        assert discovered_storage_settings(fields) == {"innocent_name"}
