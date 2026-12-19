"""Every per-account storage root is carried by the archive or withheld with its reason.

Until 2026-12-16 the archive copied two roots written by hand (attachments, knowledge
originals); the meetings' kept recordings and the skills a person wrote never reached it,
and nothing said so. ``core/storage_roots.py`` declares the roots, the account deletion
purges each per-account one, and ``account_export/file_roots.py`` decides each one's
place in the archive (ADR-145 amendment).
"""

import pytest

from src.core.config import settings
from src.core.storage_roots import (
    Durability,
    Layout,
    StorageRoot,
    per_account_roots,
)
from src.domains.account_export.archive_stream import RAG_FILES_FOLDER
from src.domains.account_export.file_roots import FILE_ROOTS, Carried, Withheld


def _undecided(roots: tuple[StorageRoot, ...]) -> set[str]:
    return {root.setting for root in roots} - set(FILE_ROOTS)


@pytest.mark.unit
class TestEveryPerAccountRootIsDecided:
    def test_every_per_account_root_is_carried_or_withheld(self) -> None:
        undecided = _undecided(per_account_roots())
        assert not undecided, (
            f"Per-account storage roots whose place in the account archive nobody decided: "
            f"{sorted(undecided)} — declare each in account_export/file_roots.FILE_ROOTS."
        )

    def test_a_new_per_account_root_is_refused_until_decided(self) -> None:
        added = StorageRoot(
            setting="fictional_storage_path",
            durability=Durability.DURABLE,
            layout=Layout.PER_ACCOUNT,
            reason="A fictional root a later change could add.",
            purge_count_key="fictional_files",
        )
        assert _undecided((*per_account_roots(), added)) == {"fictional_storage_path"}

    def test_no_decision_names_a_root_that_is_not_per_account(self) -> None:
        stale = set(FILE_ROOTS) - {root.setting for root in per_account_roots()}
        assert not stale, f"Archive decisions for roots no longer per account: {sorted(stale)}"

    def test_every_decided_root_names_a_setting(self) -> None:
        assert all(hasattr(settings, setting) for setting in FILE_ROOTS)

    def test_every_decision_says_why(self) -> None:
        assert all(root.reason.strip() for root in FILE_ROOTS.values())

    def test_every_carried_root_has_a_folder_of_its_own_under_files(self) -> None:
        folders = [root.folder for root in FILE_ROOTS.values() if isinstance(root, Carried)]
        assert all(folder.startswith("files/") for folder in folders)
        assert len(folders) == len(set(folders))

    def test_the_knowledge_originals_land_where_their_missing_list_is_kept(self) -> None:
        rag = FILE_ROOTS["rag_spaces_storage_path"]
        assert isinstance(rag, Carried) and rag.folder == RAG_FILES_FOLDER

    def test_what_the_owner_decided_2026_12_16(self) -> None:
        """Recordings and the person's own skills are carried; packages and archives not."""
        for carried in ("attachments_storage_path", "rag_spaces_storage_path"):
            whole = FILE_ROOTS[carried]
            assert isinstance(whole, Carried) and whole.choose is None
        for chosen in ("meetings_storage_path", "skills_users_path"):
            root = FILE_ROOTS[chosen]
            assert isinstance(root, Carried) and root.choose is not None
        for withheld in ("plugins_users_path", "exports_storage_path"):
            assert isinstance(FILE_ROOTS[withheld], Withheld)
