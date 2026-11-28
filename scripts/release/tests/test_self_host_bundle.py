"""Deterministic host bundle + embedded source context (B05).

What must hold:
- two builds from the same fixture tree produce byte-identical archives
  (sorted paths, uid/gid 0, empty owner names, mtime 0, gzip mtime 0);
- symlinks and paths resolving outside the root are rejected;
- `__pycache__`, `.pyc`, `.pyo` never enter an archive even when present;
- the production bundle excludes installer tests; the source context
  excludes `.git`, env files, node_modules, virtualenvs, and caches;
- the source-context inventory is anchored to the Dockerfiles' COPY
  sources — a new build-context COPY fails until the inventory is reviewed;
- archive and canonical-tree SHA-256 pairs are returned for the manifest.
"""

from __future__ import annotations

import io
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.release.build_self_host_bundle import (  # noqa: E402
    BundleDigests,
    BundleError,
    build_archive,
    iter_bundle_files,
)
from scripts.release.build_self_host_source_context import (  # noqa: E402
    _EXCLUDED_SUFFIXES,
    SOURCE_CONTEXT_ROOTS,
    dockerfile_copy_sources,
    iter_source_context_files,
)

pytestmark = pytest.mark.unit


def _make_fixture(root: Path) -> list[str]:
    (root / "scripts/install").mkdir(parents=True)
    (root / "scripts/install/__init__.py").write_text("", encoding="utf-8")
    (root / "install.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    # Pollution that must never enter an archive:
    (root / "scripts/install/__pycache__").mkdir()
    (root / "scripts/install/__pycache__/x.cpython-312.pyc").write_bytes(b"junk")
    return ["install.sh", "LICENSE", "scripts/install/__init__.py"]


def test_two_builds_are_byte_identical(tmp_path: Path) -> None:
    files = _make_fixture(tmp_path / "src")
    out1 = tmp_path / "a.tar.gz"
    out2 = tmp_path / "b.tar.gz"
    d1 = build_archive(tmp_path / "src", files, out1)
    d2 = build_archive(tmp_path / "src", files, out2)
    assert isinstance(d1, BundleDigests)
    assert out1.read_bytes() == out2.read_bytes()
    assert d1 == d2
    assert len(d1.archive_sha256) == 64
    assert len(d1.tree_sha256) == 64


def test_archive_members_are_normalized(tmp_path: Path) -> None:
    files = _make_fixture(tmp_path / "src")
    out = tmp_path / "a.tar.gz"
    build_archive(tmp_path / "src", files, out)
    with tarfile.open(fileobj=io.BytesIO(out.read_bytes()), mode="r:gz") as tar:
        names = tar.getnames()
        assert names == sorted(names)
        for member in tar.getmembers():
            assert member.uid == 0 and member.gid == 0
            assert member.uname == "" and member.gname == ""
            assert member.mtime == 0
            assert "__pycache__" not in member.name
            assert not member.name.endswith((".pyc", ".pyo"))


def test_symlink_is_rejected(tmp_path: Path) -> None:
    files = _make_fixture(tmp_path / "src")
    link = tmp_path / "src" / "evil"
    try:
        link.symlink_to(tmp_path / "src" / "LICENSE")
    except OSError:
        pytest.skip("symlinks unavailable on this host")
    with pytest.raises(BundleError, match="symlink"):
        build_archive(tmp_path / "src", [*files, "evil"], tmp_path / "a.tar.gz")


def test_missing_allowlisted_path_fails_closed(tmp_path: Path) -> None:
    files = _make_fixture(tmp_path / "src")
    with pytest.raises(BundleError, match="missing"):
        build_archive(
            tmp_path / "src", [*files, "does/not/exist.txt"], tmp_path / "a.tar.gz"
        )


def test_live_bundle_inventory_excludes_tests_and_bytecode() -> None:
    files = list(iter_bundle_files(REPO_ROOT))
    joined = "\n".join(files)
    # install.sh / Caddyfile.template arrive with the wizard tasks; the
    # complete-live-build checkpoint (build_bundle) fails closed on them.
    assert "docker-compose.prod.yml" in files
    assert "docker-compose.skill-sandbox.yml" in files
    assert ".env.min.prod.example" in files
    assert "infrastructure/docker/postgres-init.sql" in files
    assert "scripts/install/manifest.py" in files
    # The upgrade guide sources this shared, crash-resumable migration before
    # starting the API. A prebuilt installation has no repository checkout.
    assert "scripts/deploy/lib/deploy_volume_carry.sh" in files
    # The wizard READS this catalogue at preflight (manifest validation):
    # it lived under scripts/release/, which the bundle does not ship, so
    # every prebuilt install crashed on FileNotFoundError before its first
    # step (v1.30.1 qualification matrix). A runtime dependency of the
    # wizard lives inside the wizard's shipped tree.
    assert "scripts/install/self_host_dependencies.json" in files
    # The wizard READS it too when an install behind Caddy runs the instance's
    # ntfy server (ADR-391): left out, that install stops on FileNotFoundError.
    assert "infrastructure/caddy/Caddyfile.ntfy.template" in files
    # The API mounts ./docs/runbooks read-only for the diagnostician (ADR-266):
    # a bundle without them ships an empty mount and diagnoses with no runbook.
    assert "docs/runbooks/alerts/EmbeddingOperationsFailing.md" in files
    assert "docs/knowledge/34_self_diagnostics.md" in files
    assert "scripts/install/tests" not in joined
    assert "__pycache__" not in joined
    assert ".pyc" not in joined
    assert "docker-compose.devops.yml" not in files  # maintainer-only overlay


def test_source_context_inventory_covers_every_dockerfile_copy() -> None:
    copies = dockerfile_copy_sources(REPO_ROOT)
    assert copies, "the Dockerfiles must declare COPY build inputs"
    for source in copies:
        covered = any(
            source == root or source.startswith(root.rstrip("/") + "/")
            for root in SOURCE_CONTEXT_ROOTS
        )
        assert covered, (
            f"Dockerfile COPY source {source!r} is not covered by "
            "SOURCE_CONTEXT_ROOTS — review the inventory before shipping"
        )


def test_source_context_roots_exclude_secret_and_cache_material() -> None:
    for root in SOURCE_CONTEXT_ROOTS:
        assert ".git" not in root
        assert "node_modules" not in root
        assert ".venv" not in root
        assert not root.startswith(".env")


def test_source_context_never_drops_tracked_code() -> None:
    """The exclusion filter must not swallow git-tracked CODE.

    `config` sat in the excluded directory NAMES to keep the gitignored
    `apps/api/config` credentials out — and took `apps/api/src/core/config`
    (the Settings package) with it: the v1.30.1 candidate built an API image
    whose settings validator died on `ModuleNotFoundError: src.core.config`
    on all four qualification legs. Tracked files under the context roots
    are code by definition (credentials are gitignored), so every tracked
    file must be in the inventory — except env files, which the filter
    excludes by name on purpose.
    """
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files", "--", *SOURCE_CONTEXT_ROOTS],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert len(tracked) > 3000, "git inventory implausibly small"
    inventory = set(iter_source_context_files(REPO_ROOT))
    dropped = [
        path
        for path in tracked
        if path not in inventory
        and not path.rsplit("/", 1)[-1].startswith(".env")
        and not path.endswith(_EXCLUDED_SUFFIXES)
        and (REPO_ROOT / path).is_file()  # tolerate a locally deleted file
        and not (REPO_ROOT / path).is_symlink()
    ]
    assert dropped == [], (
        f"{len(dropped)} tracked code files dropped from the source "
        f"context, first ten: {dropped[:10]}"
    )

    # And the credentials directory stays out, whatever it contains.
    assert not any(path.startswith("apps/api/config/") for path in inventory)


#: Relative bind-mount sources the HOST creates rather than the bundle ships:
#: `prepare_host_paths` mkdir's the API config target on the target machine.
_HOST_CREATED_MOUNTS = frozenset({"apps/api/config"})


def _relative_bind_mounts(compose: str) -> set[str]:
    """Every ``./path`` a shipped compose file bind-mounts, without the `./`."""
    sources: set[str] = set()
    for line in (REPO_ROOT / compose).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("- ./"):
            sources.add(stripped[len("- ./") :].split(":", 1)[0])
    return sources


def test_bundle_ships_every_bind_mount_of_the_compose_files_it_ships() -> None:
    """A compose file the bundle ships mounts nothing the bundle leaves behind.

    The skill-sandbox overlay bind-mounts `./infrastructure/sandbox-egress`
    (the egress proxy's entrypoint, ADR-298) and the API waits for that proxy
    to be healthy: a bundle without the directory starts a proxy with no
    entrypoint, and the API never comes up. The same shape already bit the
    runbooks (ADR-266) and the dependency catalogue (v1.30.1): a mount is a
    runtime dependency of the installer, so the inventory is read off the
    compose files rather than remembered.
    """
    files = set(iter_bundle_files(REPO_ROOT))
    missing: list[str] = []
    for compose in ("docker-compose.prod.yml", "docker-compose.skill-sandbox.yml"):
        for source in sorted(_relative_bind_mounts(compose) - _HOST_CREATED_MOUNTS):
            shipped = source in files or any(f.startswith(source + "/") for f in files)
            if not shipped:
                missing.append(f"{compose}: ./{source}")
    assert missing == [], missing
