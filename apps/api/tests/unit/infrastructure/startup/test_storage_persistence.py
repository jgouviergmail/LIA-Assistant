"""The boot refuses a durable storage root left on the container's own filesystem.

The static guard pins the compose files this repository ships; it cannot see
an operator who changed ``RAG_SPACES_STORAGE_PATH``, wrote their own compose or
runs the image elsewhere. The running process can: ``/proc/self/mountinfo``
names the mount holding every path. Measured in production on 2026-11-19, the
signal is clean — the four mounted roots were held by their ``ext4`` volumes,
``rag_uploads``, ``plugins/users``, ``exports`` and ``radio`` by ``/``, the
container's ``overlay`` writable layer.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path, PurePosixPath

import pytest
from structlog.testing import capture_logs

from src.core.storage_roots import STORAGE_ROOTS, Durability, StorageRoot
from src.infrastructure.startup import storage as storage_module
from src.infrastructure.startup.errors import StartupCompletenessError
from src.infrastructure.startup.storage import (
    Mount,
    holding_mount,
    parse_mountinfo,
    runs_in_container,
    unpersisted_roots,
    verify_storage_persistence,
)
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_module_logger() -> Iterator[None]:
    """Keep `capture_logs` reliable under xdist — see `tests/support`."""
    yield from fresh_module_logger(storage_module)


#: The shape of the production API's mountinfo (2026-11-19), devices elided.
PRODUCTION_MOUNTINFO = (
    "1045 875 0:76 / / rw,relatime master:410 - overlay overlay rw,lowerdir=/l,upperdir=/u\n"
    "1046 1045 0:79 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw\n"
    "1071 1045 259:2 /var/lib/docker/volumes/lia_attachments_data/_data /app/data/attachments"
    " rw,relatime - ext4 /dev/nvme0n1p2 rw\n"
    "1072 1045 259:2 /var/lib/docker/volumes/lia_meetings_data/_data /app/data/meetings"
    " rw,relatime - ext4 /dev/nvme0n1p2 rw\n"
    "1073 1045 259:2 /var/lib/docker/volumes/lia_skills_data/_data /app/data/skills/users"
    " rw,relatime - ext4 /dev/nvme0n1p2 rw\n"
    "1074 1045 259:2 /var/lib/docker/volumes/lia_tool_cache_data/_data /app/data/tool_cache"
    " rw,relatime - ext4 /dev/nvme0n1p2 rw\n"
    "1080 1045 0:85 / /tmp rw,nosuid,nodev shared:3 - tmpfs tmpfs rw,size=512000k,mode=1777\n"
)

RAG = next(r for r in STORAGE_ROOTS if r.setting == "rag_spaces_storage_path")
ATTACHMENTS = next(r for r in STORAGE_ROOTS if r.setting == "attachments_storage_path")
RADIO = next(r for r in STORAGE_ROOTS if r.setting == "radio_storage_path")


def _roots(*pairs: tuple[StorageRoot, str]) -> list[tuple[StorageRoot, PurePosixPath]]:
    return [(root, PurePosixPath(path)) for root, path in pairs]


class TestReadingTheMounts:
    def test_the_production_shape_is_read(self) -> None:
        mounts = parse_mountinfo(PRODUCTION_MOUNTINFO)

        points = {str(m.point): m.fstype for m in mounts}
        assert points["/"] == "overlay"
        assert points["/app/data/attachments"] == "ext4"
        assert points["/tmp"] == "tmpfs"

    def test_an_escaped_space_in_a_mount_point_is_decoded(self) -> None:
        mounts = parse_mountinfo("1 0 0:1 / /mnt/my\\040disk rw - ext4 /dev/sda rw\n")

        assert mounts[0].point == PurePosixPath("/mnt/my disk")

    def test_the_mount_options_say_read_only(self) -> None:
        mounts = parse_mountinfo("1 0 0:1 / / ro,relatime - overlay overlay rw\n")

        assert mounts[0].read_only is True

    def test_an_unreadable_line_is_skipped_not_guessed(self) -> None:
        assert parse_mountinfo("garbage without separator\n\n") == []


class TestWhichMountHoldsAPath:
    def test_the_deepest_covering_mount_holds_it(self) -> None:
        mounts = parse_mountinfo(PRODUCTION_MOUNTINFO)

        held = holding_mount(PurePosixPath("/app/data/attachments/u/file.pdf"), mounts)

        assert held is not None and held.point == PurePosixPath("/app/data/attachments")

    def test_a_shared_prefix_is_not_a_parent(self) -> None:
        mounts = [
            Mount(PurePosixPath("/"), "overlay", read_only=False),
            Mount(PurePosixPath("/app/data/att"), "ext4", read_only=False),
        ]

        held = holding_mount(PurePosixPath("/app/data/attachments"), mounts)

        assert held is not None and held.point == PurePosixPath("/")


class TestInAContainer:
    def test_a_runtime_marker_says_so(self) -> None:
        root = Mount(PurePosixPath("/"), "ext4", read_only=False)

        assert runs_in_container(marker_exists=True, root=root)

    def test_an_overlay_root_says_so_without_a_marker(self) -> None:
        """containerd and Kubernetes leave no ``/.dockerenv``."""
        root = Mount(PurePosixPath("/"), "overlay", read_only=False)

        assert runs_in_container(marker_exists=False, root=root)

    def test_a_host_is_not_a_container(self) -> None:
        root = Mount(PurePosixPath("/"), "ext4", read_only=False)

        assert not runs_in_container(marker_exists=False, root=root)


class TestWhatIsNotPersisted:
    def test_the_production_regression_is_named(self) -> None:
        mounts = parse_mountinfo(PRODUCTION_MOUNTINFO)

        found = unpersisted_roots(
            mounts,
            _roots(
                (RAG, "/app/data/rag_uploads"),
                (ATTACHMENTS, "/app/data/attachments"),
            ),
        )

        assert [root.setting for root, _ in found] == ["rag_spaces_storage_path"]

    def test_an_ephemeral_root_may_stay_in_the_container(self) -> None:
        mounts = parse_mountinfo(PRODUCTION_MOUNTINFO)

        assert RADIO.durability is Durability.EPHEMERAL
        assert unpersisted_roots(mounts, _roots((RADIO, "/app/data/radio"))) == []


class TestTheBootCheck:
    @pytest.fixture
    def mountinfo(self, tmp_path: Path) -> Path:
        path = tmp_path / "mountinfo"
        path.write_text(PRODUCTION_MOUNTINFO, encoding="utf-8")
        return path

    @pytest.fixture
    def marker(self, tmp_path: Path) -> Path:
        path = tmp_path / ".dockerenv"
        path.touch()
        return path

    def test_it_refuses_the_production_regression(self, mountinfo: Path, marker: Path) -> None:
        """The operator reads the variable to change and the path to mount."""
        with pytest.raises(
            StartupCompletenessError, match="RAG_SPACES_STORAGE_PATH=/app/data/rag_uploads"
        ):
            verify_storage_persistence(
                mountinfo_path=mountinfo,
                markers=(marker,),
                roots=_roots((RAG, "/app/data/rag_uploads")),
            )

    def test_it_passes_once_the_volume_is_mounted(self, tmp_path: Path, marker: Path) -> None:
        mountinfo = tmp_path / "mountinfo"
        mountinfo.write_text(
            PRODUCTION_MOUNTINFO
            + "1090 1045 259:2 /var/lib/docker/volumes/lia_rag_uploads_data/_data"
            " /app/data/rag_uploads rw,relatime - ext4 /dev/nvme0n1p2 rw\n",
            encoding="utf-8",
        )

        verify_storage_persistence(
            mountinfo_path=mountinfo,
            markers=(marker,),
            roots=_roots((RAG, "/app/data/rag_uploads")),
        )

    def test_a_read_only_root_is_refused_too(self, tmp_path: Path, marker: Path) -> None:
        """Nothing would be lost there, but nothing could be written either."""
        mountinfo = tmp_path / "mountinfo"
        mountinfo.write_text("1 0 0:1 / / ro,relatime - overlay overlay rw\n", encoding="utf-8")

        with pytest.raises(StartupCompletenessError, match="read-only"):
            verify_storage_persistence(
                mountinfo_path=mountinfo,
                markers=(marker,),
                roots=_roots((RAG, "/app/data/rag_uploads")),
            )

    def test_a_host_install_is_not_judged(self, tmp_path: Path) -> None:
        mountinfo = tmp_path / "mountinfo"
        mountinfo.write_text("1 0 259:2 / / rw,relatime - ext4 /dev/sda rw\n", encoding="utf-8")

        verify_storage_persistence(
            mountinfo_path=mountinfo,
            markers=(tmp_path / "absent",),
            roots=_roots((RAG, "/srv/lia/rag_uploads")),
        )

    def test_no_mount_table_no_verdict(self, tmp_path: Path) -> None:
        """Windows and macOS hosts (the unit-test machines) have no mountinfo."""
        verify_storage_persistence(
            mountinfo_path=tmp_path / "absent",
            markers=(tmp_path / "absent",),
            roots=_roots((RAG, "/app/data/rag_uploads")),
        )

    def test_an_unreadable_table_is_said_never_read_as_persisted(
        self, tmp_path: Path, marker: Path
    ) -> None:
        mountinfo = tmp_path / "mountinfo"
        mountinfo.write_text("no separator on this line\n", encoding="utf-8")

        with capture_logs() as logs:
            verify_storage_persistence(
                mountinfo_path=mountinfo,
                markers=(marker,),
                roots=_roots((RAG, "/app/data/rag_uploads")),
            )

        events = [entry["event"] for entry in logs]
        assert "storage_persistence_unverifiable" in events
        assert "storage_roots_persisted" not in events

    def test_a_read_error_is_said_and_does_not_stop_the_boot(
        self, tmp_path: Path, marker: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mountinfo = tmp_path / "mountinfo"
        mountinfo.write_text(PRODUCTION_MOUNTINFO, encoding="utf-8")

        def _refused(self: Path, *args: object, **kwargs: object) -> str:
            raise PermissionError(13, "denied")

        monkeypatch.setattr(Path, "read_text", _refused)
        with capture_logs() as logs:
            verify_storage_persistence(
                mountinfo_path=mountinfo,
                markers=(marker,),
                roots=_roots((RAG, "/app/data/rag_uploads")),
            )

        assert [entry["reason"] for entry in logs] == ["unreadable"]
