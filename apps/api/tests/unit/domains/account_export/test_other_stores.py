"""Account data outside what the archive reads states why the archive carries none of it.

The archive reads the classified tables, the users row and the per-account file roots.
Redis keeps what LIA learned about the person across resets (``USER_LEARNING``), and
LangGraph keeps its checkpoints and store in tables of its own: until 2026-12-16 nothing
asked whether a new family there held the only copy of something about the person.
"""

import pytest

from src.domains.account_export.other_stores import (
    EXTERNAL_TABLES_OUT_OF_THE_ARCHIVE,
    LEARNING_FAMILIES_OUT_OF_THE_ARCHIVE,
    SCOPES_OUT_OF_THE_ARCHIVE,
)
from src.domains.users.user_data_map import EXTERNAL_TABLES
from src.infrastructure.cache.key_families import BARE_PREFIX_FAMILIES, KEY_FAMILIES, KeyScope


def _learning(families: dict[str, KeyScope]) -> set[str]:
    return {family for family, scope in families.items() if scope is KeyScope.USER_LEARNING}


def _undecided(families: dict[str, KeyScope]) -> set[str]:
    return _learning(families) - set(LEARNING_FAMILIES_OUT_OF_THE_ARCHIVE)


@pytest.mark.unit
class TestEveryOtherStoreIsDecided:
    def test_every_learning_family_states_why_the_archive_carries_none_of_it(self) -> None:
        families = {**KEY_FAMILIES, **BARE_PREFIX_FAMILIES}
        undecided = _undecided(families)
        assert not undecided, (
            f"Redis families of what LIA learned about the person, with no word on the "
            f"archive: {sorted(undecided)} — carry their content, or say in "
            "account_export/other_stores.py why it is already the person's or no data of theirs."
        )
        stale = set(LEARNING_FAMILIES_OUT_OF_THE_ARCHIVE) - _learning(families)
        assert not stale, f"Decisions for families no longer learning: {sorted(stale)}"

    def test_a_new_learning_family_is_refused_until_decided(self) -> None:
        added = {**KEY_FAMILIES, "fictional:inference": KeyScope.USER_LEARNING}
        assert _undecided(added) == {"fictional:inference"}

    def test_every_other_scope_is_decided_by_what_it_is(self) -> None:
        assert set(SCOPES_OUT_OF_THE_ARCHIVE) == set(KeyScope) - {KeyScope.USER_LEARNING}

    def test_every_table_outside_the_metadata_states_why(self) -> None:
        assert set(EXTERNAL_TABLES_OUT_OF_THE_ARCHIVE) == set(EXTERNAL_TABLES)

    def test_every_reason_is_written(self) -> None:
        reasons = [
            *LEARNING_FAMILIES_OUT_OF_THE_ARCHIVE.values(),
            *SCOPES_OUT_OF_THE_ARCHIVE.values(),
            *EXTERNAL_TABLES_OUT_OF_THE_ARCHIVE.values(),
        ]
        assert reasons and all(reason.strip() for reason in reasons)
