"""The storage-root registry: one declaration of where the application keeps files.

What is pinned here is the declaration itself — every root names a real
setting, says why it lives as it does, and a per-account root says under which
count its purge is filed. Whether the deployments mount what is declared
durable is ``tests/unit/test_storage_roots_mounted_guard.py``'s job; whether a
running container honours it is the boot check's
(``tests/unit/infrastructure/startup/test_storage_persistence.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.config import Settings, settings
from src.core.storage_roots import (
    APPLICATION_ROOT,
    STORAGE_ROOTS,
    Durability,
    Layout,
    durable_roots,
    per_account_roots,
    storage_root_path,
)

pytestmark = pytest.mark.unit


class TestTheDeclaration:
    def test_every_root_names_a_real_setting_once(self) -> None:
        names = [root.setting for root in STORAGE_ROOTS]

        assert len(names) == len(set(names)), "a setting is declared twice"
        missing = sorted(set(names) - set(Settings.model_fields))
        assert not missing, f"declared roots name no setting: {missing}"

    def test_every_root_states_why_it_lives_as_it_does(self) -> None:
        silent = [root.setting for root in STORAGE_ROOTS if len(root.reason.strip()) < 20]

        assert not silent, f"a durability is a decision, and these give no reason: {silent}"

    def test_a_per_account_root_files_its_purge_under_one_count(self) -> None:
        keys = [root.purge_count_key for root in per_account_roots()]

        assert all(keys), "a per-account root without the count its purge is filed under"
        assert len(keys) == len(set(keys)), f"two roots file their purge under one count: {keys}"

    def test_only_a_per_account_root_carries_a_purge_count(self) -> None:
        stray = [
            root.setting
            for root in STORAGE_ROOTS
            if root.layout is not Layout.PER_ACCOUNT and root.purge_count_key is not None
        ]

        assert not stray, f"a purge count on a root the account deletion never purges: {stray}"

    def test_shipped_content_is_never_an_account_tree(self) -> None:
        shipped = [r for r in STORAGE_ROOTS if r.durability is Durability.SHIPPED]

        assert shipped, "the system skills are shipped content and must be declared as such"
        assert all(r.layout is Layout.SHARED for r in shipped)

    def test_the_durable_view_is_the_durable_declarations(self) -> None:
        expected = {r.setting for r in STORAGE_ROOTS if r.durability is Durability.DURABLE}

        assert {r.setting for r in durable_roots()} == expected

    def test_the_knowledge_originals_are_durable_and_purged_with_the_account(self) -> None:
        """The defect that opened this registry (2026-11-19): 2 635 originals lost."""
        rag = next(r for r in STORAGE_ROOTS if r.setting == "rag_spaces_storage_path")

        assert rag.durability is Durability.DURABLE
        assert rag.layout is Layout.PER_ACCOUNT

    def test_an_account_export_leaves_with_the_account(self) -> None:
        """Its rows cascade with the user, and the sweep only reads rows."""
        exports = next(r for r in STORAGE_ROOTS if r.setting == "exports_storage_path")

        assert exports in per_account_roots()


class TestWhereARootLives:
    def test_the_application_root_holds_the_source_tree(self) -> None:
        assert (APPLICATION_ROOT / "src" / "main.py").is_file()

    def test_an_absolute_setting_is_taken_as_written(self, monkeypatch, tmp_path: Path) -> None:
        root = next(r for r in STORAGE_ROOTS if r.setting == "rag_spaces_storage_path")
        monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path / "rag"))

        assert storage_root_path(root) == tmp_path / "rag"

    def test_a_relative_setting_lies_under_the_application_root_not_the_cwd(
        self, monkeypatch, tmp_path: Path
    ) -> None:
        root = next(r for r in STORAGE_ROOTS if r.setting == "exports_storage_path")
        monkeypatch.setattr(settings, "exports_storage_path", "data/exports")
        monkeypatch.chdir(tmp_path)

        assert storage_root_path(root) == APPLICATION_ROOT / "data" / "exports"
