"""``profile.json``: the person's own columns leave readable, secrets never (ADR-145).

The users row was exported minus every column the account deletion scrubs: the phone
number, the home, the last position, the profile picture, the sign-in identity and
LIA's portrait of the person never reached their archive (measured 2026-12-16).
"""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.security.utils import encrypt_data
from src.domains.account_export.profile import UNREADABLE, USER_COLUMN_OPENERS, profile_values
from src.domains.users.models import User
from src.domains.users.user_column_export import USER_COLUMN_EXPORTS, ColumnExport
from src.domains.users.user_column_map import USER_COLUMNS

SEEN = datetime(2026, 12, 16, 9, 30, tzinfo=UTC)


def _person() -> User:
    user = User(id=uuid4(), email="person@example.org", hashed_password="$argon2id$hash")
    user.phone_number_encrypted = encrypt_data("+33612345678")
    user.phone_number_verified_at = SEEN
    user.home_location_encrypted = encrypt_data(
        json.dumps({"address": "1 rue de l'Exemple, Lyon", "lat": 45.76, "lon": 4.83})
    )
    user.last_known_location_encrypted = encrypt_data(
        json.dumps({"lat": 45.75, "lon": 4.85, "accuracy": 12.0})
    )
    user.last_known_location_updated_at = SEEN
    user.picture_url = "https://example.org/picture.png"
    user.oauth_provider = "google"
    user.oauth_provider_id = "provider-subject-1"
    user.journal_portrait_full = "A full portrait."
    user.journal_portrait_brief = "A brief portrait."
    user.journal_portrait_compiled_at = SEEN
    user.journal_portrait_sources = {"memories": "used"}
    user.ingestion_key_encrypted = encrypt_data("v1:" + "f" * 64)
    return user


@pytest.mark.unit
class TestEveryOpenedColumnHasItsReader:
    def test_the_opened_columns_and_their_readers_are_the_same_set(self) -> None:
        """A column declared opened without a reader would sink every archive."""
        opened = {
            name for name, rule in USER_COLUMN_EXPORTS.items() if rule.export is ColumnExport.OPENED
        }
        assert opened == set(USER_COLUMN_OPENERS)


@pytest.mark.unit
class TestProfileLeavesThePersonsDataReadable:
    def test_the_sealed_columns_leave_opened(self) -> None:
        exported = profile_values(_person())

        assert exported["phone_number_encrypted"] == "+33612345678"
        assert exported["home_location_encrypted"] == {
            "address": "1 rue de l'Exemple, Lyon",
            "lat": 45.76,
            "lon": 4.83,
            "place_id": None,
        }
        assert exported["last_known_location_encrypted"] == {
            "lat": 45.75,
            "lon": 4.85,
            "accuracy": 12.0,
            "updated_at": SEEN.isoformat(),
        }

    def test_the_personal_columns_erased_with_the_account_leave_as_they_are(self) -> None:
        exported = profile_values(_person())

        assert exported["phone_number_verified_at"] == SEEN
        assert exported["last_known_location_updated_at"] == SEEN
        assert exported["picture_url"] == "https://example.org/picture.png"
        assert exported["oauth_provider"] == "google"
        assert exported["oauth_provider_id"] == "provider-subject-1"
        assert exported["journal_portrait_full"] == "A full portrait."
        assert exported["journal_portrait_brief"] == "A brief portrait."
        assert exported["journal_portrait_compiled_at"] == SEEN
        assert exported["journal_portrait_sources"] == {"memories": "used"}

    def test_secret_material_never_leaves_and_no_ciphertext_remains(self) -> None:
        person = _person()
        exported = profile_values(person)

        assert "hashed_password" not in exported
        assert "ingestion_key_encrypted" not in exported
        withheld = {
            name
            for name, rule in USER_COLUMN_EXPORTS.items()
            if rule.export is ColumnExport.WITHHELD
        }
        assert set(exported) == set(USER_COLUMNS) - withheld
        assert "gAAAAA" not in json.dumps(exported, default=str)

    def test_an_unreadable_sealed_value_is_said_never_dropped(self) -> None:
        person = _person()
        person.phone_number_encrypted = "not-a-fernet-token"
        person.home_location_encrypted = encrypt_data("{not json")
        person.last_known_location_encrypted = "garbage"

        exported = profile_values(person)

        assert exported["phone_number_encrypted"] == UNREADABLE
        assert exported["home_location_encrypted"] == UNREADABLE
        assert exported["last_known_location_encrypted"] == UNREADABLE

    def test_an_absent_value_stays_absent(self) -> None:
        person = User(id=uuid4(), email="person@example.org")

        exported = profile_values(person)

        assert exported["phone_number_encrypted"] is None
        assert exported["home_location_encrypted"] is None
        assert exported["last_known_location_encrypted"] is None
