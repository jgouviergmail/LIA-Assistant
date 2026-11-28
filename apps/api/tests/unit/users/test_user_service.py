"""
Unit tests for UserService (domains/users/service.py).

Session 30 - PHASE 4.1 Coverage Tests
Target: 80%+ coverage

Test Structure:
1. TestUserServiceInit - Initialization tests
2. TestGetUserById - Get user by ID
3. TestDeleteUser - Soft/hard delete
4. TestSearchUsersByEmail - Email pattern search
5. TestGetAllUsers - Pagination tests
6. TestUpdateUser - Update with tracking
7. TestSearchUsers - Admin search
8. TestUpdateUserActivation - Admin activation
9. TestDeleteUserGDPR - GDPR compliance
10. TestInvalidateAllUserSessions - Redis session invalidation
"""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.i18n import _, language_scope
from src.domains.users.models import User
from src.domains.users.schemas import UserActivationUpdate, UserSearchParams, UserUpdate
from src.domains.users.service import UserService
from src.infrastructure.database.registry import import_all_models

# Ensure all SQLAlchemy models are loaded so relationship() references resolve
import_all_models()


@pytest.fixture(autouse=True)
def account_lifecycles(monkeypatch: pytest.MonkeyPatch) -> tuple[AsyncMock, AsyncMock]:
    """Focus and training settle a deactivated account through their ports: recorded here.

    The ports are installed by their domains at import and run real SQL; a unit session is a
    mock, so each port is replaced by a fake whose calls the tests read.
    """
    focus, training = AsyncMock(), AsyncMock()
    monkeypatch.setattr(
        "src.domains.users.service.focus_lifecycle", lambda: SimpleNamespace(account=focus)
    )
    monkeypatch.setattr(
        "src.domains.users.service.training_lifecycle", lambda: SimpleNamespace(account=training)
    )
    return focus, training


# ==============================================================================
# FACTORY FUNCTIONS
# ==============================================================================


def create_mock_user(
    user_id: uuid.UUID | None = None,
    email: str = "test@example.com",
    full_name: str = "Test User",
    is_active: bool = True,
    is_verified: bool = True,
    is_superuser: bool = False,
    language: str = "fr",
    timezone: str = "Europe/Paris",
    memory_enabled: bool = True,
    voice_enabled: bool = False,
    theme: str = "system",
    color_theme: str = "default",
    response_display_mode: str = "cards",
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
) -> User:
    """
    Factory function to create mock User with all required fields.

    Returns a User model instance with BaseModel fields (id, created_at, updated_at)
    automatically populated if not provided.
    """
    now = datetime.now(UTC)
    user = User(
        id=user_id or uuid.uuid4(),
        email=email,
        full_name=full_name,
        hashed_password="hashed_password_123",  # Required field
        is_active=is_active,
        is_verified=is_verified,
        is_superuser=is_superuser,
        language=language,
        timezone=timezone,
        memory_enabled=memory_enabled,
        voice_enabled=voice_enabled,
        theme=theme,
        color_theme=color_theme,
        response_display_mode=response_display_mode,
        created_at=created_at or now,
        updated_at=updated_at or now,
        # Image generation defaults (required by UserProfile schema)
        image_generation_enabled=True,
        image_generation_default_quality="low",
        image_generation_default_size="portrait",
        image_generation_output_format="png",
        execution_mode="pipeline",
        # Transient instances never flush, so the column default doesn't
        # apply; UserProfile's strict bool rejects the resulting None.
        login_notifications_enabled=True,
    )
    return user


# ==============================================================================
# PHASE 1: TESTS BASIQUES (10 tests, 1h)
# ==============================================================================


class TestUserServiceInit:
    """Test UserService initialization."""

    @pytest.mark.asyncio
    async def test_init_sets_db_and_repository(self):
        """Test that __init__ correctly sets db and initializes UserRepository."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)

        # Act
        service = UserService(mock_db)

        # Assert
        assert service.db == mock_db
        assert service.repository is not None
        # Verify repository was initialized with same db session
        assert service.repository.db == mock_db


class TestGetUserById:
    """Test get_user_by_id method."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("display_mode", ["cards", "html", "html_cards", "markdown"])
    async def test_get_user_by_id_success(self, display_mode):
        """Test getting user by ID successfully returns user profile."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(
            user_id=user_id,
            email="user@example.com",
            full_name="John Doe",
            response_display_mode=display_mode,
        )

        # Mock repository.get_by_id to return mock user
        service.repository.get_by_id = AsyncMock(return_value=mock_user)

        # Act
        result = await service.get_user_by_id(user_id)

        # Assert
        assert result.id == user_id
        assert result.email == "user@example.com"
        assert result.full_name == "John Doe"
        # Regression guard: the profile must carry the user's display-mode
        # preference from the ORM model. It was silently dropped by
        # _build_user_profile, which forced scheduled actions to "cards".
        assert result.response_display_mode == display_mode
        service.repository.get_by_id.assert_awaited_once_with(user_id)

    @pytest.mark.asyncio
    async def test_get_user_by_id_not_found_raises(self):
        """Test getting non-existent user raises HTTPException."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()

        # Mock repository.get_by_id to return None (not found)
        service.repository.get_by_id = AsyncMock(return_value=None)

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.get_user_by_id(user_id)

        assert exc_info.value.status_code == 404
        assert "User not found" in str(exc_info.value.detail)


class TestDeleteUser:
    """Test delete_user method (soft/hard delete)."""

    @pytest.mark.asyncio
    async def test_delete_user_soft_delete_default(self):
        """Test soft delete (default) calls repository.delete()."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, is_active=True)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.delete = AsyncMock(return_value=None)

        # Act
        result = await service.delete_user(user_id, hard_delete=False)

        # Assert
        assert result is None  # Method returns None
        service.repository.delete.assert_awaited_once_with(mock_user)
        mock_db.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_delete_user_hard_delete(self):
        """Test hard delete permanently removes user from database."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.hard_delete = AsyncMock(return_value=None)

        # Act
        result = await service.delete_user(user_id, hard_delete=True)

        # Assert
        assert result is None  # Method returns None
        service.repository.hard_delete.assert_awaited_once_with(mock_user)
        mock_db.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_delete_user_not_found_raises(self):
        """Test deleting non-existent user raises HTTPException."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        service.repository.get_by_id = AsyncMock(return_value=None)

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.delete_user(user_id)

        assert exc_info.value.status_code == 404


class TestSearchUsersByEmail:
    """Test search_users_by_email method."""

    @pytest.mark.asyncio
    async def test_search_users_by_email_pattern_match(self):
        """Test searching users by email pattern returns matching users."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_users = [
            create_mock_user(email="john@example.com", full_name="John Doe"),
            create_mock_user(email="jane@example.com", full_name="Jane Doe"),
        ]

        service.repository.search_by_email = AsyncMock(return_value=mock_users)

        # Act
        result = await service.search_users_by_email("@example.com")

        # Assert
        assert len(result) == 2
        assert result[0].email == "john@example.com"
        assert result[1].email == "jane@example.com"
        service.repository.search_by_email.assert_awaited_once_with("@example.com")

    @pytest.mark.asyncio
    async def test_search_users_by_email_no_match(self):
        """Test searching with no matches returns empty list."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        service.repository.search_by_email = AsyncMock(return_value=[])

        # Act
        result = await service.search_users_by_email("nonexistent@example.com")

        # Assert
        assert len(result) == 0
        assert result == []

    @pytest.mark.asyncio
    async def test_search_users_by_email_multiple_results(self):
        """Test searching returns all matching users."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_users = [create_mock_user(email=f"user{i}@test.com") for i in range(5)]

        service.repository.search_by_email = AsyncMock(return_value=mock_users)

        # Act
        result = await service.search_users_by_email("@test.com")

        # Assert
        assert len(result) == 5
        for i, user in enumerate(result):
            assert user.email == f"user{i}@test.com"


# ==============================================================================
# PHASE 2: TESTS PAGINATION (11 tests, 1h30)
# ==============================================================================


class TestGetAllUsers:
    """Test get_all_users method with pagination."""

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.validate_pagination")
    @patch("src.core.pagination_helpers.calculate_skip")
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_get_all_users_default_pagination(
        self, mock_calc_pages, mock_calc_skip, mock_validate
    ):
        """Test getting all users with default pagination (page=1, page_size=20)."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_users = [create_mock_user(email=f"user{i}@example.com") for i in range(20)]
        total_count = 50

        # Mock pagination helpers (local imports in method)
        mock_validate.return_value = (1, 20)  # Returns tuple (page, page_size)
        mock_calc_skip.return_value = 0  # First page, skip=0
        mock_calc_pages.return_value = 3  # 50 users / 20 per page = 3 pages

        service.repository.get_all_with_count = AsyncMock(return_value=(mock_users, total_count))

        # Act
        result = await service.get_all_users(page=1, page_size=20)

        # Assert
        assert result.total == 50
        assert result.page == 1
        assert result.page_size == 20
        assert result.total_pages == 3
        assert len(result.users) == 20
        mock_validate.assert_called_once_with(1, 20)
        mock_calc_skip.assert_called_once_with(1, 20)
        service.repository.get_all_with_count.assert_awaited_once_with(
            skip=0, limit=20, is_active=None
        )

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.validate_pagination")
    @patch("src.core.pagination_helpers.calculate_skip")
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_get_all_users_with_filter_active(
        self, mock_calc_pages, mock_calc_skip, mock_validate
    ):
        """Test filtering users by is_active=True."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_users = [
            create_mock_user(email=f"active{i}@example.com", is_active=True) for i in range(10)
        ]
        total_count = 10

        mock_validate.return_value = (1, 20)
        mock_calc_skip.return_value = 0
        mock_calc_pages.return_value = 1

        service.repository.get_all_with_count = AsyncMock(return_value=(mock_users, total_count))

        # Act
        result = await service.get_all_users(page=1, page_size=20, is_active=True)

        # Assert
        assert result.total == 10
        assert len(result.users) == 10
        for user in result.users:
            assert user.is_active is True
        service.repository.get_all_with_count.assert_awaited_once_with(
            skip=0, limit=20, is_active=True
        )

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.validate_pagination")
    @patch("src.core.pagination_helpers.calculate_skip")
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_get_all_users_with_filter_inactive(
        self, mock_calc_pages, mock_calc_skip, mock_validate
    ):
        """Test filtering users by is_active=False."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_users = [
            create_mock_user(email=f"inactive{i}@example.com", is_active=False) for i in range(5)
        ]
        total_count = 5

        mock_validate.return_value = (1, 20)
        mock_calc_skip.return_value = 0
        mock_calc_pages.return_value = 1

        service.repository.get_all_with_count = AsyncMock(return_value=(mock_users, total_count))

        # Act
        result = await service.get_all_users(page=1, page_size=20, is_active=False)

        # Assert
        assert result.total == 5
        assert len(result.users) == 5
        for user in result.users:
            assert user.is_active is False

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.validate_pagination")
    async def test_get_all_users_pagination_validation(self, mock_validate):
        """Test that invalid pagination parameters raise HTTPException."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        # Mock validation to raise HTTPException
        mock_validate.side_effect = HTTPException(status_code=400, detail="Invalid page")

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.get_all_users(page=-1, page_size=20)

        assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.validate_pagination")
    @patch("src.core.pagination_helpers.calculate_skip")
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_get_all_users_empty_result(self, mock_calc_pages, mock_calc_skip, mock_validate):
        """Test getting all users when database is empty."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_validate.return_value = (1, 20)
        mock_calc_skip.return_value = 0
        mock_calc_pages.return_value = 0

        service.repository.get_all_with_count = AsyncMock(return_value=([], 0))

        # Act
        result = await service.get_all_users(page=1, page_size=20)

        # Assert
        assert result.total == 0
        assert result.total_pages == 0
        assert len(result.users) == 0


class TestUpdateUser:
    """Test update_user method."""

    @pytest.mark.asyncio
    async def test_update_user_name_success(self):
        """Test updating user full name."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, full_name="Old Name")

        service.repository.get_by_id = AsyncMock(return_value=mock_user)

        # Mock update to return updated user
        updated_user = create_mock_user(user_id=user_id, full_name="New Name")
        service.repository.update = AsyncMock(return_value=updated_user)

        update_data = UserUpdate(full_name="New Name")

        # Act
        result = await service.update_user(user_id, update_data)

        # Assert
        assert result.full_name == "New Name"
        service.repository.update.assert_awaited_once()
        mock_db.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_update_user_cannot_change_email(self):
        """SEC-005: the address is not settable through the generic profile PATCH.

        Was ``test_update_user_email_success``, which asserted the address DID
        change — the exact behaviour that turns a stolen session into an account
        takeover (swap address, then run password recovery). ``email`` is no
        longer a field of ``UserUpdate``, so the key never reaches the repository.
        """
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, email="old@example.com")

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)

        update_data = UserUpdate.model_validate({"email": "attacker@example.com"})

        # Act
        result = await service.update_user(user_id, update_data)

        # Assert
        assert "email" not in update_data.model_dump(exclude_unset=True)
        assert result.email == "old@example.com"
        # Nothing to persist: the only supplied key was dropped by the schema.
        service.repository.update.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_timezone_change_moves_reminders_as_well_as_routines(self):
        """Both surfaces, from the SAME block.

        Reminders were absent from this chokepoint — correct while their
        instant was frozen at creation, wrong the moment they gained a wall
        clock. A second block elsewhere would be a second place to remember,
        so the assertion is that ONE change moves BOTH.
        """
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        service.repository.get_by_id = AsyncMock(
            return_value=create_mock_user(user_id=user_id, timezone="Europe/Paris")
        )
        service.repository.update = AsyncMock(
            return_value=create_mock_user(user_id=user_id, timezone="Asia/Tokyo")
        )

        with (
            patch("src.domains.scheduled_actions.service.ScheduledActionService") as sa_cls,
            patch("src.domains.reminders.service.ReminderService") as reminder_cls,
        ):
            sa_cls.return_value.recalculate_all_for_user = AsyncMock(return_value=2)
            reminder_cls.return_value.recalculate_all_for_user = AsyncMock(return_value=3)

            await service.update_user(user_id, UserUpdate(timezone="Asia/Tokyo"))

        sa_cls.return_value.recalculate_all_for_user.assert_awaited_once_with(user_id, "Asia/Tokyo")
        reminder_cls.return_value.recalculate_all_for_user.assert_awaited_once_with(
            user_id, "Asia/Tokyo"
        )

    @pytest.mark.asyncio
    async def test_a_failing_surface_does_not_strand_the_other(self):
        """One best-effort each: a reminder that cannot move must not leave
        the routines on their old clock."""
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        service.repository.get_by_id = AsyncMock(
            return_value=create_mock_user(user_id=user_id, timezone="Europe/Paris")
        )
        service.repository.update = AsyncMock(
            return_value=create_mock_user(user_id=user_id, timezone="Asia/Tokyo")
        )

        with (
            patch("src.domains.scheduled_actions.service.ScheduledActionService") as sa_cls,
            patch("src.domains.reminders.service.ReminderService") as reminder_cls,
        ):
            sa_cls.return_value.recalculate_all_for_user = AsyncMock(return_value=2)
            reminder_cls.return_value.recalculate_all_for_user = AsyncMock(
                side_effect=RuntimeError("boom")
            )

            result = await service.update_user(user_id, UserUpdate(timezone="Asia/Tokyo"))

        # The routines moved and the profile update stands: each surface is
        # independently best-effort inside the composition module.
        assert result.timezone == "Asia/Tokyo"
        sa_cls.return_value.recalculate_all_for_user.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_update_user_timezone_change_logged(self):
        """Test that timezone changes are logged with logger.info."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, timezone="Europe/Paris")

        service.repository.get_by_id = AsyncMock(return_value=mock_user)

        updated_user = create_mock_user(user_id=user_id, timezone="America/New_York")
        service.repository.update = AsyncMock(return_value=updated_user)

        update_data = UserUpdate(timezone="America/New_York")

        # Act — isolate the propagation (it has its own suite); running the
        # real implementation against the mock session would raise and leak an
        # un-awaited AsyncMock coroutine (F028).
        with (
            patch(
                "src.infrastructure.scheduler.timezone_propagation.propagate_timezone",
                AsyncMock(return_value={}),
            ),
            patch("src.domains.users.service.logger") as mock_logger,
        ):
            result = await service.update_user(user_id, update_data)

            # Assert
            assert result.timezone == "America/New_York"
            # Verify logger.info was called with timezone change
            mock_logger.info.assert_called()
            call_args = str(mock_logger.info.call_args)
            assert "timezone" in call_args.lower()

    @pytest.mark.asyncio
    async def test_update_user_language_change_logged(self):
        """Test that language changes are logged with logger.info."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, language="fr")

        service.repository.get_by_id = AsyncMock(return_value=mock_user)

        updated_user = create_mock_user(user_id=user_id, language="en")
        service.repository.update = AsyncMock(return_value=updated_user)

        update_data = UserUpdate(language="en")

        # Act
        with patch("src.domains.users.service.logger") as mock_logger:
            result = await service.update_user(user_id, update_data)

            # Assert
            assert result.language == "en"
            # Verify logger.info was called with language change
            mock_logger.info.assert_called()
            call_args = str(mock_logger.info.call_args)
            assert "language" in call_args.lower()

    @pytest.mark.asyncio
    async def test_update_user_not_found_raises(self):
        """Test updating non-existent user raises HTTPException."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        service.repository.get_by_id = AsyncMock(return_value=None)

        update_data = UserUpdate(full_name="New Name")

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.update_user(user_id, update_data)

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_update_user_no_changes_returns_profile(self):
        """Test updating user with no changes returns current profile without calling update."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, full_name="Test User")

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)

        # Empty update (no fields changed)
        update_data = UserUpdate()

        # Act
        result = await service.update_user(user_id, update_data)

        # Assert
        assert result.full_name == "Test User"
        # Update should NOT be called when no fields changed (early return at line 148)
        service.repository.update.assert_not_awaited()


# ==============================================================================
# PHASE 3: TESTS ADMIN SEARCH (6 tests, 1h)
# ==============================================================================


class TestSearchUsers:
    """Test search_users method (admin search)."""

    @pytest.fixture(autouse=True)
    def _mock_batch_counts(self):
        """Mock batch count methods that require real DB access."""
        with patch.object(
            UserService, "_get_memory_counts_batch", new_callable=AsyncMock, return_value={}
        ):
            with patch.object(
                UserService, "_get_interests_counts_batch", new_callable=AsyncMock, return_value={}
            ):
                yield

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_search_users_by_email_query(self, mock_calc_pages):
        """Test searching users by email query."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        admin_user_id = uuid.uuid4()
        mock_users = [
            create_mock_user(email="john@example.com", full_name="John Doe"),
            create_mock_user(email="jane@example.com", full_name="Jane Doe"),
        ]
        total_count = 2

        mock_calc_pages.return_value = 1

        # Return tuples of (user, stats) where stats is None
        service.repository.get_users_with_stats_paginated = AsyncMock(
            return_value=[(u, None, 0, None, 0, 0, 0, 0, False, 0, 0) for u in mock_users]
        )
        service.repository.count_users = AsyncMock(return_value=total_count)

        search_params = UserSearchParams(q="example.com", page=1, page_size=20)

        # Act
        result = await service.search_users(search_params, admin_user_id)

        # Assert
        assert result.total == 2
        assert len(result.users) == 2
        service.repository.get_users_with_stats_paginated.assert_awaited_once()
        service.repository.count_users.assert_awaited_once()

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_search_users_by_name_query(self, mock_calc_pages):
        """Test searching users by name query."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        admin_user_id = uuid.uuid4()
        mock_users = [create_mock_user(full_name="John Smith")]
        total_count = 1

        mock_calc_pages.return_value = 1

        service.repository.get_users_with_stats_paginated = AsyncMock(
            return_value=[(u, None, 0, None, 0, 0, 0, 0, False, 0, 0) for u in mock_users]
        )
        service.repository.count_users = AsyncMock(return_value=total_count)

        search_params = UserSearchParams(q="John", page=1, page_size=20)

        # Act
        result = await service.search_users(search_params, admin_user_id)

        # Assert
        assert result.total == 1
        assert result.users[0].full_name == "John Smith"

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_search_users_with_active_filter(self, mock_calc_pages):
        """Test filtering users by is_active=True."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        admin_user_id = uuid.uuid4()
        mock_users = [create_mock_user(email="active@example.com", is_active=True)]
        total_count = 1

        mock_calc_pages.return_value = 1

        service.repository.get_users_with_stats_paginated = AsyncMock(
            return_value=[(u, None, 0, None, 0, 0, 0, 0, False, 0, 0) for u in mock_users]
        )
        service.repository.count_users = AsyncMock(return_value=total_count)

        search_params = UserSearchParams(is_active=True, page=1, page_size=20)

        # Act
        result = await service.search_users(search_params, admin_user_id)

        # Assert
        assert result.total == 1
        assert result.users[0].is_active is True

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_search_users_with_verified_filter(self, mock_calc_pages):
        """Test filtering users by is_verified=True."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        admin_user_id = uuid.uuid4()
        mock_users = [create_mock_user(email="verified@example.com", is_verified=True)]
        total_count = 1

        mock_calc_pages.return_value = 1

        service.repository.get_users_with_stats_paginated = AsyncMock(
            return_value=[(u, None, 0, None, 0, 0, 0, 0, False, 0, 0) for u in mock_users]
        )
        service.repository.count_users = AsyncMock(return_value=total_count)

        search_params = UserSearchParams(is_verified=True, page=1, page_size=20)

        # Act
        result = await service.search_users(search_params, admin_user_id)

        # Assert
        assert result.total == 1
        assert result.users[0].is_verified is True

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_search_users_with_sorting(self, mock_calc_pages):
        """Test sorting users by email."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        admin_user_id = uuid.uuid4()
        mock_users = [
            create_mock_user(email="a@example.com"),
            create_mock_user(email="b@example.com"),
        ]
        total_count = 2

        mock_calc_pages.return_value = 1

        service.repository.get_users_with_stats_paginated = AsyncMock(
            return_value=[(u, None, 0, None, 0, 0, 0, 0, False, 0, 0) for u in mock_users]
        )
        service.repository.count_users = AsyncMock(return_value=total_count)

        search_params = UserSearchParams(page=1, page_size=20, sort_by="email", sort_order="asc")

        # Act
        result = await service.search_users(search_params, admin_user_id)

        # Assert
        assert result.total == 2
        # Verify sort_by and sort_order were passed to repository
        call_args = service.repository.get_users_with_stats_paginated.call_args
        assert call_args.kwargs["sort_by"] == "email"
        assert call_args.kwargs["sort_order"] == "asc"

    @pytest.mark.asyncio
    @patch("src.core.pagination_helpers.calculate_total_pages")
    async def test_search_users_no_results(self, mock_calc_pages):
        """Test searching with no matching results."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        admin_user_id = uuid.uuid4()
        total_count = 0

        mock_calc_pages.return_value = 0

        service.repository.get_users_with_stats_paginated = AsyncMock(return_value=[])
        service.repository.count_users = AsyncMock(return_value=total_count)

        search_params = UserSearchParams(q="nonexistent", page=1, page_size=20)

        # Act
        result = await service.search_users(search_params, admin_user_id)

        # Assert
        assert result.total == 0
        assert len(result.users) == 0


# ==============================================================================
# PHASE 4: TESTS ADMIN ACTIVATION (8 tests, 1h30-2h)
# ==============================================================================


class TestUpdateUserActivation:
    """Test update_user_activation method (admin actions)."""

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_update_user_activation_activate_success(self, mock_get_email):
        """Test activating user account."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, is_active=False)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()

        # Mock email service
        mock_email_service = AsyncMock()
        mock_email_service.send_user_activated_notification = AsyncMock(return_value=True)
        mock_get_email.return_value = mock_email_service

        update_data = UserActivationUpdate(is_active=True)

        # Act
        result = await service.update_user_activation(
            user_id, update_data, admin_user_id, request=None
        )

        # Assert
        assert result.user.id == user_id
        assert result.email_notification_sent is True
        assert result.email_notification_error is None
        service.repository.create_audit_log.assert_awaited_once()
        mock_email_service.send_user_activated_notification.assert_awaited_once()

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_update_user_activation_deactivate_success(self, mock_get_email):
        """Test deactivating user account."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, is_active=True)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()
        service._invalidate_all_user_sessions = AsyncMock()

        # Mock email service
        mock_email_service = AsyncMock()
        mock_email_service.send_user_deactivated_notification = AsyncMock(return_value=True)
        mock_get_email.return_value = mock_email_service

        update_data = UserActivationUpdate(is_active=False, reason="Policy violation")

        # Act
        result = await service.update_user_activation(
            user_id, update_data, admin_user_id, request=None
        )

        # Assert
        assert result.user.id == user_id
        assert result.email_notification_sent is True
        service._invalidate_all_user_sessions.assert_awaited_once_with(user_id)

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_update_user_activation_deactivate_invalidates_sessions(self, mock_get_email):
        """Test that deactivating user invalidates all sessions."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, is_active=True)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()
        service._invalidate_all_user_sessions = AsyncMock()

        # Mock email service
        mock_email_service = AsyncMock()
        mock_email_service.send_user_deactivated_notification = AsyncMock(return_value=True)
        mock_get_email.return_value = mock_email_service

        update_data = UserActivationUpdate(is_active=False, reason="Policy violation")

        # Act
        await service.update_user_activation(user_id, update_data, admin_user_id, request=None)

        # Assert
        # Verify session invalidation was called
        service._invalidate_all_user_sessions.assert_awaited_once_with(user_id)

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_update_user_activation_sends_email_deactivate(self, mock_get_email):
        """Test email is sent when deactivating user."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(
            user_id=user_id, email="user@example.com", full_name="Test User"
        )

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()
        service._invalidate_all_user_sessions = AsyncMock()

        # Mock email service
        mock_email_service = AsyncMock()
        mock_email_service.send_user_deactivated_notification = AsyncMock(return_value=True)
        mock_get_email.return_value = mock_email_service

        update_data = UserActivationUpdate(is_active=False, reason="Test reason")

        # Act
        result = await service.update_user_activation(
            user_id, update_data, admin_user_id, request=None
        )

        # Assert
        assert result.email_notification_sent is True
        mock_email_service.send_user_deactivated_notification.assert_awaited_once()
        # Verify email was sent with correct parameters
        call_args = mock_email_service.send_user_deactivated_notification.call_args
        assert call_args.kwargs["user_email"] == "user@example.com"
        assert call_args.kwargs["user_name"] == "Test User"
        assert call_args.kwargs["reason"] == "Test reason"

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_update_user_activation_sends_email_activate(self, mock_get_email):
        """Test email is sent when activating user."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(
            user_id=user_id, email="user@example.com", full_name="Test User"
        )

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()

        # Mock email service
        mock_email_service = AsyncMock()
        mock_email_service.send_user_activated_notification = AsyncMock(return_value=True)
        mock_get_email.return_value = mock_email_service

        update_data = UserActivationUpdate(is_active=True)

        # Act
        result = await service.update_user_activation(
            user_id, update_data, admin_user_id, request=None
        )

        # Assert
        assert result.email_notification_sent is True
        mock_email_service.send_user_activated_notification.assert_awaited_once()
        # Verify email was sent with correct parameters
        call_args = mock_email_service.send_user_activated_notification.call_args
        assert call_args.kwargs["user_email"] == "user@example.com"
        assert call_args.kwargs["user_name"] == "Test User"

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_update_user_activation_email_failure_tracked(self, mock_get_email):
        """Test email failure is tracked in response."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()

        # Mock email service to fail
        mock_email_service = AsyncMock()
        mock_email_service.send_user_activated_notification = AsyncMock(return_value=False)
        mock_get_email.return_value = mock_email_service

        update_data = UserActivationUpdate(is_active=True)

        # Act
        result = await service.update_user_activation(
            user_id, update_data, admin_user_id, request=None
        )

        # Assert
        assert result.email_notification_sent is False
        assert result.email_notification_error is not None

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_the_deactivation_email_speaks_the_users_language(self, mock_get_email):
        """The e-mail reaches the ACCOUNT, in its language — never the acting
        administrator's (ADR-323)."""
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)
        user_id = uuid.uuid4()
        # Three different languages: the person's, the admin's, the default —
        # so neither a fallback nor the requester can pass for the person. The
        # row holds a canonical code: every write schema refuses any other,
        # and so does the profile this call returns.
        person = next(code for code in ("zh-CN", "de") if code != settings.default_language)
        admin = next(
            code for code in ("fr", "es") if code not in (settings.default_language, person)
        )
        mock_user = create_mock_user(user_id=user_id, is_active=True, language=person)
        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()
        service._invalidate_all_user_sessions = AsyncMock()
        mock_email_service = AsyncMock()
        mock_email_service.send_user_deactivated_notification = AsyncMock(return_value=True)
        mock_get_email.return_value = mock_email_service

        with language_scope(admin):  # the admin's own language
            await service.update_user_activation(
                user_id,
                UserActivationUpdate(is_active=False, reason="Abuse"),
                uuid.uuid4(),
                request=None,
            )

        kwargs = mock_email_service.send_user_deactivated_notification.call_args.kwargs
        assert kwargs["reason"] == "Abuse"
        assert kwargs["user_language"] == person

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_email_service")
    async def test_email_failure_is_reported_in_the_admins_language(self, mock_get_email):
        """The failure is returned to the ADMIN who acted, so it is written in the
        declared language — never in the language of the account acted upon."""
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)
        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, language="de")
        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()
        mock_email_service = AsyncMock()
        mock_email_service.send_user_activated_notification = AsyncMock(return_value=False)
        mock_get_email.return_value = mock_email_service

        # Neither the account's language nor the instance default, so the
        # assertion can only pass if the DECLARED language was used.
        from src.core.config import settings
        from src.core.i18n import _

        declared = next(code for code in ("es", "it", "en") if code != settings.default_language)
        with language_scope(declared):
            result = await service.update_user_activation(
                user_id, UserActivationUpdate(is_active=True), uuid.uuid4(), request=None
            )

        expected = _("Failed to send activation email notification", declared)
        assert result.email_notification_error == expected
        assert expected != _("Failed to send activation email notification", "de")
        kwargs = mock_email_service.send_user_activated_notification.call_args.kwargs
        assert kwargs["user_language"] == "de"

    @pytest.mark.asyncio
    async def test_update_user_activation_creates_audit_log(self):
        """Test that audit log is created with correct details."""
        # Arrange

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, email="user@example.com")

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()

        # Mock email service
        with patch("src.domains.users.service.get_email_service") as mock_get_email:
            mock_email_service = AsyncMock()
            mock_email_service.send_user_activated_notification = AsyncMock(return_value=True)
            mock_get_email.return_value = mock_email_service

            # Mock Request object (don't use spec=Request as it makes mock falsy)
            mock_request = MagicMock()
            mock_request.client = MagicMock()
            mock_request.client.host = "127.0.0.1"
            mock_headers = MagicMock()
            mock_headers.get = MagicMock(return_value="Mozilla/5.0")
            mock_request.headers = mock_headers

            update_data = UserActivationUpdate(is_active=True)

            # Act
            await service.update_user_activation(
                user_id, update_data, admin_user_id, request=mock_request
            )

            # Assert
            service.repository.create_audit_log.assert_awaited_once()
            call_args = service.repository.create_audit_log.call_args
            assert call_args.kwargs["admin_user_id"] == admin_user_id
            assert call_args.kwargs["action"] == "user_activated"
            assert call_args.kwargs["resource_type"] == "user"
            assert call_args.kwargs["resource_id"] == user_id
            assert call_args.kwargs["ip_address"] == "127.0.0.1"
            assert call_args.kwargs["user_agent"] == "Mozilla/5.0"

    @pytest.mark.asyncio
    async def test_the_audit_names_the_caller_not_the_proxy_in_front(self):
        """ADR-213: the audit records the address Cloudflare vouches for.

        Admin actions arrive through a Next.js server action, so the connection
        peer is the web container: the 2026-09-22 deactivation was audited from
        172.18.0.19, the address of lia-web-prod.
        """
        from starlette.requests import Request

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()
        service = UserService(mock_db)
        user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, email="user@example.com")
        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.update = AsyncMock(return_value=mock_user)
        service.repository.create_audit_log = AsyncMock()
        request = Request(
            {
                "type": "http",
                "method": "PATCH",
                "path": f"/api/v1/users/admin/{user_id}/activation",
                "headers": [(b"user-agent", b"Mozilla/5.0"), (b"cf-connecting-ip", b"203.0.113.9")],
                "client": ("172.18.0.19", 41000),
            }
        )

        with patch("src.domains.users.service.get_email_service") as mock_get_email:
            mock_get_email.return_value.send_user_activated_notification = AsyncMock(
                return_value=True
            )
            await service.update_user_activation(
                user_id, UserActivationUpdate(is_active=True), uuid.uuid4(), request=request
            )

        audit = service.repository.create_audit_log.call_args.kwargs
        assert audit["ip_address"] == "203.0.113.9"

    @pytest.mark.asyncio
    async def test_update_user_activation_not_found_raises(self):
        """Test updating activation for non-existent user raises exception."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()

        service.repository.get_by_id = AsyncMock(return_value=None)

        update_data = UserActivationUpdate(is_active=False, reason="Policy violation")

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.update_user_activation(user_id, update_data, admin_user_id, request=None)

        assert exc_info.value.status_code == 404


# ==============================================================================
# PHASE 5: TESTS GDPR + INFRASTRUCTURE (11 tests, 1h30-2h)
# ==============================================================================


class TestDeleteUserGDPR:
    """Test delete_user_gdpr method (GDPR compliance)."""

    @pytest.mark.asyncio
    @patch("src.domains.users.service.SessionStore")
    @patch("src.domains.users.service.get_redis_session")
    async def test_delete_user_gdpr_success(self, mock_get_redis, mock_store_cls):
        """Test GDPR deletion with full cascade."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, email="user@example.com", is_superuser=False)
        mock_user.deleted_at = datetime.now(UTC)  # Must be soft-deleted first

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.count_user_connectors = AsyncMock(return_value=3)
        service.repository.create_audit_log = AsyncMock()
        service.repository.hard_delete = AsyncMock()

        # Mock session invalidation at the SessionStore boundary
        mock_get_redis.return_value = AsyncMock()
        mock_store = MagicMock()
        mock_store.delete_all_user_sessions = AsyncMock(return_value=0)
        mock_store_cls.return_value = mock_store

        # Act
        await service.delete_user_gdpr(user_id, admin_user_id, request=None)

        # Assert
        service.repository.create_audit_log.assert_awaited_once()
        call_args = service.repository.create_audit_log.call_args
        assert call_args.kwargs["action"] == "user_deleted_gdpr"
        assert call_args.kwargs["details"]["had_connectors"] == 3
        service.repository.hard_delete.assert_awaited_once_with(mock_user)
        assert mock_db.commit.await_count == 2

    @pytest.mark.asyncio
    async def test_delete_user_gdpr_not_found_raises(self):
        """Test GDPR deletion raises when user not found."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()

        service.repository.get_by_id = AsyncMock(return_value=None)

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.delete_user_gdpr(user_id, admin_user_id, request=None)

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_user_gdpr_superuser_rejected(self):
        """Test GDPR deletion rejects superusers."""
        # Arrange
        from fastapi import HTTPException

        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, is_superuser=True)

        service.repository.get_by_id = AsyncMock(return_value=mock_user)

        # Act & Assert
        with pytest.raises(HTTPException) as exc_info:
            await service.delete_user_gdpr(user_id, admin_user_id, request=None)

        assert exc_info.value.status_code == 403

    @pytest.mark.asyncio
    @patch("src.domains.users.service.SessionStore")
    @patch("src.domains.users.service.get_redis_session")
    async def test_delete_user_gdpr_invalidates_sessions(self, mock_get_redis, mock_store_cls):
        """Test GDPR deletion invalidates all user sessions via SessionStore."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id, is_superuser=False)
        mock_user.deleted_at = datetime.now(UTC)  # Must be soft-deleted first

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.count_user_connectors = AsyncMock(return_value=0)
        service.repository.create_audit_log = AsyncMock()
        service.repository.hard_delete = AsyncMock()

        mock_get_redis.return_value = AsyncMock()
        mock_store = MagicMock()
        mock_store.delete_all_user_sessions = AsyncMock(return_value=1)
        mock_store_cls.return_value = mock_store

        # Act
        await service.delete_user_gdpr(user_id, admin_user_id, request=None)

        # Assert - Verify session invalidation delegated to the indexed store
        mock_store.delete_all_user_sessions.assert_awaited_once_with(str(user_id))

    @pytest.mark.asyncio
    @patch("src.domains.users.service.SessionStore")
    @patch("src.domains.users.service.get_redis_session")
    async def test_delete_user_gdpr_creates_audit_log(self, mock_get_redis, mock_store_cls):
        """Test GDPR deletion creates detailed audit log."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(
            user_id=user_id,
            email="user@example.com",
            full_name="Test User",
            is_verified=True,
            is_active=True,
        )
        mock_user.deleted_at = datetime.now(UTC)  # Must be soft-deleted first

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.count_user_connectors = AsyncMock(return_value=5)
        service.repository.create_audit_log = AsyncMock()
        service.repository.hard_delete = AsyncMock()

        mock_get_redis.return_value = AsyncMock()
        mock_store = MagicMock()
        mock_store.delete_all_user_sessions = AsyncMock(return_value=0)
        mock_store_cls.return_value = mock_store

        # Act
        await service.delete_user_gdpr(user_id, admin_user_id, request=None)

        # Assert
        service.repository.create_audit_log.assert_awaited_once()
        call_args = service.repository.create_audit_log.call_args
        assert call_args.kwargs["action"] == "user_deleted_gdpr"
        assert call_args.kwargs["resource_type"] == "user"
        assert call_args.kwargs["resource_id"] == user_id
        assert call_args.kwargs["admin_user_id"] == admin_user_id
        details = call_args.kwargs["details"]
        assert details["user_email"] == "user@example.com"
        assert details["user_name"] == "Test User"
        assert details["had_connectors"] == 5
        assert details["was_verified"] is True
        assert details["was_active"] is True

    @pytest.mark.asyncio
    @patch("src.domains.users.service.SessionStore")
    @patch("src.domains.users.service.get_redis_session")
    async def test_delete_user_gdpr_counts_connectors(self, mock_get_redis, mock_store_cls):
        """Test GDPR deletion counts connectors before deletion."""
        # Arrange
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.commit = AsyncMock()
        service = UserService(mock_db)

        user_id = uuid.uuid4()
        admin_user_id = uuid.uuid4()
        mock_user = create_mock_user(user_id=user_id)
        mock_user.deleted_at = datetime.now(UTC)  # Must be soft-deleted first

        service.repository.get_by_id = AsyncMock(return_value=mock_user)
        service.repository.count_user_connectors = AsyncMock(return_value=7)
        service.repository.create_audit_log = AsyncMock()
        service.repository.hard_delete = AsyncMock()

        mock_get_redis.return_value = AsyncMock()
        mock_store = MagicMock()
        mock_store.delete_all_user_sessions = AsyncMock(return_value=0)
        mock_store_cls.return_value = mock_store

        # Act
        await service.delete_user_gdpr(user_id, admin_user_id, request=None)

        # Assert
        service.repository.count_user_connectors.assert_awaited_once_with(user_id)
        call_args = service.repository.create_audit_log.call_args
        assert call_args.kwargs["details"]["had_connectors"] == 7


class TestInvalidateAllUserSessions:
    """_invalidate_all_user_sessions delegates to the indexed SessionStore.

    The former O(N) SCAN implementation was consolidated into
    SessionStore.delete_all_user_sessions (security program Lot 0, fact F5);
    SCAN-behavior tests moved with it (see tests/unit/test_session_store.py).
    """

    @pytest.mark.asyncio
    @patch("src.domains.users.service.SessionStore")
    @patch("src.domains.users.service.get_redis_session")
    async def test_delegates_to_session_store(self, mock_get_redis, mock_store_cls):
        """Delegates to SessionStore.delete_all_user_sessions with str(user_id)."""
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)
        user_id = uuid.uuid4()

        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis
        mock_store = MagicMock()
        mock_store.delete_all_user_sessions = AsyncMock(return_value=3)
        mock_store_cls.return_value = mock_store

        await service._invalidate_all_user_sessions(user_id)

        mock_store_cls.assert_called_once_with(mock_redis)
        mock_store.delete_all_user_sessions.assert_awaited_once_with(str(user_id))

    @pytest.mark.asyncio
    @patch("src.domains.users.service.SessionStore")
    @patch("src.domains.users.service.get_redis_session")
    async def test_store_error_is_swallowed_and_logged(self, mock_get_redis, mock_store_cls):
        """Best-effort semantics: a Redis failure never blocks the caller."""
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)

        mock_get_redis.return_value = AsyncMock()
        mock_store = MagicMock()
        mock_store.delete_all_user_sessions = AsyncMock(
            side_effect=Exception("Redis connection failed")
        )
        mock_store_cls.return_value = mock_store

        # Must not raise — deactivation/deletion flows treat this as best-effort.
        await service._invalidate_all_user_sessions(uuid.uuid4())

        mock_store.delete_all_user_sessions.assert_awaited_once()

    @pytest.mark.asyncio
    @patch("src.domains.users.service.get_redis_session")
    async def test_redis_acquisition_error_is_swallowed(self, mock_get_redis):
        """A failure to even reach Redis is also swallowed."""
        mock_db = MagicMock(spec=AsyncSession)
        service = UserService(mock_db)
        mock_get_redis.side_effect = Exception("Redis down")

        await service._invalidate_all_user_sessions(uuid.uuid4())


class TestDeactivationReason:
    """The reason is checked on the model, omitted field included."""

    @pytest.mark.parametrize("reason", [None, "", "   "])
    def test_a_deactivation_without_a_reason_is_refused(self, reason: str | None) -> None:
        with language_scope("en"), pytest.raises(ValidationError, match="must state its reason"):
            UserActivationUpdate(is_active=False, reason=reason)

    def test_an_omitted_reason_is_refused_too(self) -> None:
        with language_scope("en"), pytest.raises(ValidationError, match="must state its reason"):
            UserActivationUpdate.model_validate({"is_active": False})

    def test_the_refusal_speaks_the_declared_language(self) -> None:
        """The acting administrator reads it (ADR-323) — never the default."""
        msgid = "A deactivation must state its reason."
        declared = next(code for code in ("de", "it") if code != settings.default_language)
        with language_scope(declared), pytest.raises(ValidationError) as refused:
            UserActivationUpdate.model_validate({"is_active": False})

        told = _(msgid, declared)
        assert told != _(msgid, settings.default_language)
        assert told in str(refused.value)

    def test_an_activation_needs_no_reason(self) -> None:
        assert UserActivationUpdate(is_active=True).reason is None
