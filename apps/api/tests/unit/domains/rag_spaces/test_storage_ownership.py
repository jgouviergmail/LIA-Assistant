"""A path within the storage root still must belong to the exact account and space."""

from pathlib import Path
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.rag_spaces.upload_storage import prepare_space_directory

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("linked_scope", ["account", "space"])
@pytest.mark.parametrize("entrypoint", ["source_file", "upload_directory"])
async def test_an_in_root_link_cannot_redirect_a_writer_to_another_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, linked_scope: str, entrypoint: str
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner, space, victim = uuid4(), uuid4(), uuid4()
    account = tmp_path / str(owner)
    target = tmp_path / str(victim)
    target.mkdir()
    marker = target / "untouched.txt"
    marker.write_bytes(b"private")
    link = account
    if linked_scope == "space":
        account.mkdir()
        link = account / str(space)
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Host lacks symlink permission; Linux CI exercises the actual filesystem")
    with pytest.raises((RuntimeError, BaseAPIException)):
        if entrypoint == "source_file":
            stored_file_path(owner, space, "candidate.md")
        else:
            await prepare_space_directory(str(tmp_path), owner, space)
    assert sorted(path.name for path in target.iterdir()) == ["untouched.txt"]
    assert marker.read_bytes() == b"private"
