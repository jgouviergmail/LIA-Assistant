"""
Auth service containing business logic for authentication.
Handles user registration, login, OAuth, email verification, and password reset.
"""

from contextlib import suppress
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, DEMO_SIGNUP_LIMIT_ERROR_CODE
from src.core.exceptions import (
    AuthenticationError,
    raise_email_already_exists,
    raise_invalid_credentials,
    raise_invalid_input,
    raise_oauth_flow_failed,
    raise_rate_limit_exceeded,
    raise_token_already_used,
    raise_token_invalid,
    raise_user_not_found,
)
from src.core.field_names import FIELD_IS_ACTIVE
from src.core.i18n import language_from_header, normalize_language, resolve_language
from src.core.security import (
    # Removed: create_access_token, create_refresh_token (BFF Pattern migration v0.3.0)
    # OAuth helpers moved to src.core.oauth module (v0.4.0 refactoring)
    create_password_reset_token,
    create_verification_token,
    get_password_hash,
    mark_token_used,
    read_single_use_token,
    reset_token_matches_account,
    verify_password,
    verify_single_use_token,
)
from src.domains.auth.demo_signup_ceiling import reserve_demo_signup
from src.domains.auth.google_identity import (
    GoogleSignInRefusedError,
    google_email_is_verified,
    google_picture_after_sign_in,
)
from src.domains.auth.new_account_columns import new_account_columns
from src.domains.auth.password_reset_policy import (
    REFUSED_REQUEST_OUTCOMES,
    ResetDecision,
    ResetRequestOutcome,
    ResetUseOutcome,
    acquire_reset_send,
    decide_reset,
    record_reset_request,
    record_reset_use,
    sign_in_provider_label,
)
from src.domains.auth.repository import AuthRepository
from src.domains.auth.schemas import (
    # Removed: AuthResponse, TokenResponse (BFF Pattern migration v0.3.0)
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from src.domains.users.activation_policy import assert_activation_allowed
from src.domains.users.models import User
from src.infrastructure.cache.redis import SessionService, get_redis_session
from src.infrastructure.cache.session_store import SessionStore
from src.infrastructure.observability.log_facts import log_unreadable_text
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)


class AuthService:
    """Service for authentication business logic."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = AuthRepository(db)

    async def register(self, data: UserRegisterRequest) -> UserResponse:
        """
        Register a new user with email and password.

        Args:
            data: User registration data

        Returns:
            UserResponse (BFF Pattern - no tokens)

        Raises:
            HTTPException: If email already exists
        """
        # A demonstrator hands an account to anyone who asks, so it asks for
        # the terms first. The rule lives here rather than in the schema
        # because it depends on the DEPLOYMENT, not on the payload.
        if settings.demo_mode_enabled and not data.terms_accepted:
            raise_invalid_input(
                "terms_not_accepted",
                field="terms_accepted",
                terms_version=settings.demo_terms_version,
            )

        # ... and it RESERVES one of today's slots before doing any work. The
        # per-address limiter bounds one caller; it cannot bound an instance,
        # because its bucket key comes from a header the caller supplies
        # (measured 2026-08-07: thirty accounts in 6,4 seconds, no refusal).
        # Every account costs one verification email against the operator's
        # smarthost quota, which the daily SPEND ceiling does not see.
        #
        # A reservation, not a count: counting rows here and inserting below
        # let forty simultaneous registrations through a ceiling of five.
        if settings.demo_mode_enabled:
            signup = await reserve_demo_signup(self.db, limit=settings.demo_daily_signup_limit)
            if not signup.allowed:
                raise_rate_limit_exceeded(
                    limit=signup.limit or 0,
                    window_seconds=signup.retry_after_seconds,
                    retry_after=signup.retry_after_seconds,
                    # Structured data, never a pre-translated string: the
                    # interface resolves `error` against the active locale.
                    # The first version shipped an English sentence, which a
                    # French visitor would have read in English — and which the
                    # form discarded anyway.
                    detail={
                        "error": DEMO_SIGNUP_LIMIT_ERROR_CODE,
                        "retry_after_seconds": signup.retry_after_seconds,
                    },
                    headers={"Retry-After": str(signup.retry_after_seconds)},
                )

        # Check if user already exists
        existing_user = await self.repository.get_by_email(data.email)
        if existing_user:
            raise_email_already_exists(data.email)

        # Hash password
        hashed_password = get_password_hash(data.password)

        # Create user. Annotated because the literal alone infers a narrower
        # value type than the column set it describes (BaseRepository.create
        # takes dict[str, Any]).
        user_data: dict[str, Any] = {
            "email": data.email,
            "hashed_password": hashed_password,
            "full_name": data.full_name,
            "timezone": data.timezone
            or DEFAULT_USER_DISPLAY_TIMEZONE,  # Browser detection or default
            "language": resolve_language(
                data.language
            ),  # The browser's, else the request's declared one
            FIELD_IS_ACTIVE: False,  # Requires email verification
            "is_verified": False,
            **new_account_columns(),
        }

        if data.terms_accepted:
            # Both columns travel together: a consent with no version cannot
            # be defended once the terms change.
            user_data["terms_accepted_at"] = datetime.now(UTC)
            user_data["terms_version"] = settings.demo_terms_version

        user = await self.repository.create(user_data)
        await self.db.commit()

        # Provision cross-domain defaults (skills, usage limits) — lifecycle
        # cascade owned by the users domain (ADR-126)
        from src.domains.users.account_provisioning_service import AccountProvisioningService

        await AccountProvisioningService(self.db).provision_new_user(user.id, commit_per_step=True)

        # Send verification email
        # Note: Admin notification is sent AFTER email verification (in verify_email method)
        verification_token = create_verification_token(user.email)
        await self._send_verification_email(
            email=user.email,
            token=verification_token,
            user_name=user.full_name,
            language=user.language,
        )

        logger.info(
            "user_registered",
            user_id=str(user.id),
            email=user.email,
            timezone=user.timezone,
            language=user.language,
        )

        # BFF Pattern: Return user only, session created by router
        return UserResponse.model_validate(user)

    async def login(self, data: UserLoginRequest) -> UserResponse:
        """
        Login user with email and password.

        Args:
            data: User login credentials

        Returns:
            UserResponse (BFF Pattern - no tokens)

        Raises:
            HTTPException: If credentials are invalid
        """
        # Get user by email
        user = await self.repository.get_by_email(data.email)

        if not user or not user.hashed_password:
            raise_invalid_credentials(data.email)

        # Type narrowing: user is User (not None) and has hashed_password after check
        assert user is not None
        assert user.hashed_password is not None

        # Verify password
        if not verify_password(data.password, user.hashed_password):
            raise_invalid_credentials(data.email)

        # Update last_login timestamp
        user.last_login = datetime.now(UTC)
        await self.db.commit()

        logger.info("user_logged_in", user_id=str(user.id), email=user.email)

        # BFF Pattern: Return user only, session created by router
        return UserResponse.model_validate(user)

    # ========================================================================
    # REMOVED METHOD: refresh_access_token() (BFF Pattern Migration)
    # ========================================================================
    # This method was removed as part of BFF Pattern migration (v0.3.0).
    #
    # Token refresh is no longer needed:
    # - Sessions have a fixed lifetime (7d / 30d remember-me) set at creation
    # - HTTP-only cookies eliminate client-side token management
    #
    # See /auth/refresh endpoint (now returns HTTP 410 Gone)
    # ========================================================================

    async def verify_email(self, token: str) -> UserResponse:
        """
        Verify user email with verification token.

        Args:
            token: Email verification JWT token

        Returns:
            Updated UserResponse

        Raises:
            HTTPException: If token is invalid or expired, or already used (PROD)
                for an address that is still unverified
        """
        # The spent fact is weighed HERE: a link opened again — a second tab, a
        # double click, another device, a mail scanner that ran the page first —
        # finds its address verified, and refusing it would read a success as a
        # failure. A password reset link stays strictly single-use.
        payload, jti, spent = await read_single_use_token(token, "email_verification")

        email = str(payload.get("sub"))
        user = await self.repository.get_by_email(email)

        if not user:
            if spent:
                logger.warning("email_verification_token_reused", jti=jti)
                raise_token_already_used("email_verification")
            raise_user_not_found(email)

        # Type narrowing: user is User (not None) after check
        assert user is not None

        # The verification token may outlive the beginning of account cleanup.
        await self.db.refresh(user, with_for_update=True)
        assert_activation_allowed(user)

        if spent:
            if not user.is_verified:
                logger.warning("email_verification_token_reused", jti=jti)
                raise_token_already_used("email_verification")
            # Nothing is written: the address was verified by the link's first
            # use, and an account an administrator turned off since stays off.
            logger.info("verification_link_reopened", user_id=str(user.id))
            response = UserResponse.model_validate(user)
            await self.db.commit()
            return response

        if user.is_verified:
            logger.info("verification_already_verified", user_id=str(user.id))
            response = UserResponse.model_validate(user)
            await self.db.commit()
            # Still blacklist token even if already verified (prevent info leakage)
            if jti:
                await mark_token_used(jti, "email_verification")
            return response

        # Mark email as verified (but account still inactive until admin activates)
        user.is_verified = True

        # On a demonstrator the verified mail IS the approval: nobody is
        # watching at 2am, and queuing the account would make the whole
        # journey a dead end. The mail step itself is what remains as the
        # barrier against scripted signups.
        if settings.demo_mode_enabled:
            user.is_active = True

        await self.db.commit()

        # Blacklist token after successful verification (PROD only)
        if jti:
            await mark_token_used(jti, "email_verification")

        logger.info(
            "email_verified",
            user_id=str(user.id),
            auto_activated=settings.demo_mode_enabled,
        )

        if settings.demo_mode_enabled:
            # No admin to notify, and no "pending activation" notice for an
            # account that is already active.
            return UserResponse.model_validate(user)

        # Now that email is verified, notify admins to activate the account
        await self._notify_admins_of_new_registration(
            user_email=user.email,
            user_name=user.full_name,
            registration_method="email",
        )

        # Notify user that their account is pending activation
        await self._send_pending_activation_notification(
            user_email=user.email,
            user_name=user.full_name,
            user_language=user.language,
        )

        return UserResponse.model_validate(user)

    async def request_password_reset(self, email: str) -> None:
        """
        Send password reset email to user.

        The answer never depends on what was done, so nothing here reveals
        whether an address has an account; what was done is counted instead
        (``password_reset_requests_total``, ADR-363).

        Args:
            email: User email address
        """
        record_reset_request(await self._serve_password_reset_request(email))

    async def _serve_password_reset_request(self, email: str) -> ResetRequestOutcome:
        """Decide and send what a reset request deserves (ADR-363).

        Args:
            email: The address the request names.

        Returns:
            What was done, for the request counter.
        """
        user = await self.repository.get_by_email(email)

        # Don't reveal if email exists (security best practice)
        if not user:
            logger.warning("password_reset_requested_nonexistent_email", email=email)
            return ResetRequestOutcome.UNKNOWN_ACCOUNT

        # Who may receive a link (ADR-363): an administrator or a deleted
        # account gets nothing, a provider account without a password a notice.
        decision = decide_reset(user)
        refused = REFUSED_REQUEST_OUTCOMES.get(decision)
        if refused is not None:
            logger.warning("password_reset_refused", user_id=str(user.id), reason=decision.value)
            return refused
        # The account's budget, whatever IP asks (ADR-363): past it, the
        # request answers as usual and nothing leaves.
        if not await acquire_reset_send(user.id):
            logger.info("password_reset_throttled", user_id=str(user.id))
            return ResetRequestOutcome.THROTTLED
        if decision is ResetDecision.NOTICE:
            if await self._send_password_reset_notice(user):
                return ResetRequestOutcome.NOTICE_SENT
            return ResetRequestOutcome.SEND_FAILED

        # Generate reset token, bound to this account and its password (ADR-363)
        reset_token = create_password_reset_token(
            email, user_id=user.id, hashed_password=user.hashed_password
        )

        # Send reset email
        sent = await self._send_password_reset_email(
            email=email,
            token=reset_token,
            user_name=user.full_name,
            language=user.language,
        )

        logger.info("password_reset_requested", user_id=str(user.id), email=email)
        return ResetRequestOutcome.LINK_SENT if sent else ResetRequestOutcome.SEND_FAILED

    async def reset_password(self, token: str, new_password: str) -> UserResponse:
        """
        Reset user password with reset token.

        Args:
            token: Password reset JWT token
            new_password: New password

        Returns:
            Updated UserResponse

        Raises:
            HTTPException: If token is invalid, expired, or already used (PROD)
        """
        # Verify token + JTI check (DRY helper)
        try:
            payload, jti = await verify_single_use_token(token, "password_reset")
        except AuthenticationError:
            record_reset_use(ResetUseOutcome.REJECTED_TOKEN)
            raise

        email = str(payload.get("sub"))
        user = await self.repository.get_by_email(email)

        if not user:
            record_reset_use(ResetUseOutcome.UNKNOWN_ACCOUNT)
            raise_user_not_found(email)

        # Type narrowing: user is User (not None) after check
        assert user is not None

        # A link serves the account it was issued for, as it was then: a
        # password changed since, or an account re-created at the same address,
        # retires it (ADR-363). Refused like any invalid link.
        if not reset_token_matches_account(
            payload, user_id=user.id, email=user.email, hashed_password=user.hashed_password
        ):
            logger.warning("password_reset_token_stale", user_id=str(user.id))
            record_reset_use(ResetUseOutcome.STALE_TOKEN)
            raise_token_invalid("password reset token")

        # The account must still be one a link may serve (same decision as the
        # request): a link never outlives a deletion, a promotion to
        # administrator, or a password the account no longer has.
        decision = decide_reset(user)
        if decision is not ResetDecision.LINK:
            logger.warning(
                "password_reset_refused_at_use", user_id=str(user.id), reason=decision.value
            )
            record_reset_use(ResetUseOutcome.INELIGIBLE)
            raise_token_invalid("password reset token")

        # Hash new password and update
        hashed_password = get_password_hash(new_password)
        user = await self.repository.update_password(user, hashed_password)
        await self.db.commit()

        # Blacklist token after successful reset (PROD only)
        if jti:
            await mark_token_used(jti, "password_reset")

        # Invalidate all active sessions (force re-login on all devices)
        redis = await get_redis_session()
        session_store = SessionStore(redis)
        await session_store.delete_all_user_sessions(str(user.id))

        logger.info("password_reset_completed", user_id=str(user.id), email=email)
        record_reset_use(ResetUseOutcome.COMPLETED)

        return UserResponse.model_validate(user)

    async def initiate_google_oauth(
        self, metadata: dict[str, str] | None = None
    ) -> tuple[str, str]:
        """
        Initiate Google OAuth flow with PKCE (Proof Key for Code Exchange).

        Args:
            metadata: Business-logic values to store alongside the state,
                server-side. The callback reads them back to decide where to
                send the user — a native shell supplies its handoff challenge
                here rather than in the URL, where anyone could forge it.

        Returns:
            Tuple of (authorization_url, state_token)
        """
        # Use generic OAuth flow handler
        redis = await get_redis_session()
        session_service = SessionService(redis)

        from src.core.oauth import GoogleOAuthProvider, OAuthFlowHandler

        provider = GoogleOAuthProvider.for_authentication(settings)
        flow_handler = OAuthFlowHandler(provider, session_service)

        # Initiate flow with Google-specific params
        auth_url, state = await flow_handler.initiate_flow(
            additional_params={
                "access_type": "offline",  # Get refresh token
                "prompt": "consent",  # Force re-consent to get refresh token
            },
            metadata=metadata,
        )

        return auth_url, state

    async def handle_google_callback(self, code: str, state: str) -> UserResponse:
        """
        Handle Google OAuth callback.

        Args:
            code: Authorization code from Google
            state: CSRF state token

        Returns:
            UserResponse (BFF Pattern - no tokens)

        Raises:
            HTTPException: If OAuth flow fails
        """
        # Step 1: Exchange code for tokens (PKCE validation)
        token_response = await self._exchange_oauth_code(code, state)

        # Step 2: Fetch user info from Google
        userinfo = await self._fetch_google_userinfo(token_response.access_token)

        # Step 3: Find or create user
        user = await self._find_or_create_google_user(userinfo)

        await self.db.commit()

        # Which of the three outcomes it was is logged by the branch that took it
        # (oauth_user_login, oauth_linked_to_existing_account,
        # new_user_created_via_oauth). An "is_new_user" field here compared the
        # stored Google id with the one just stored, and was always true.
        logger.info(
            "google_oauth_completed",
            user_id=str(user.id),
            email=user.email,
        )

        # BFF Pattern: Return user only, session created by router
        return UserResponse.model_validate(user)

    async def logout(self, user_id: str, refresh_token: str) -> None:
        """
        Logout user by revoking refresh token.

        Args:
            user_id: User ID
            refresh_token: Refresh token to revoke
        """
        redis = await get_redis_session()
        session_service = SessionService(redis)
        await session_service.remove_session(user_id, refresh_token)

        logger.info("user_logged_out", user_id=user_id)

    async def logout_all_devices(self, user_id: str) -> None:
        """
        Logout user from all devices by revoking all refresh tokens.

        Args:
            user_id: User ID
        """
        redis = await get_redis_session()
        session_service = SessionService(redis)
        await session_service.remove_all_sessions(user_id)

        logger.info("user_logged_out_all_devices", user_id=user_id)

    async def get_current_user(self, user_id: str) -> UserResponse:
        """
        Get current user by ID.

        Args:
            user_id: User UUID as string

        Returns:
            UserResponse

        Raises:
            HTTPException: If user not found
        """
        user = await self.repository.get_by_id(UUID(user_id))

        if not user:
            raise_user_not_found(user_id)

        return UserResponse.model_validate(user)

    # Private helper methods

    async def _exchange_oauth_code(self, code: str, state: str) -> Any:
        """
        Exchange OAuth authorization code for tokens with PKCE validation.

        Args:
            code: Authorization code
            state: CSRF state token

        Returns:
            TokenResponse from OAuth provider

        Raises:
            HTTPException: If token exchange fails
        """
        redis = await get_redis_session()
        session_service = SessionService(redis)

        from src.core.oauth import GoogleOAuthProvider, OAuthFlowHandler

        provider = GoogleOAuthProvider.for_authentication(settings)
        flow_handler = OAuthFlowHandler(provider, session_service)

        try:
            # Exchange code for tokens (handles state validation, PKCE, etc.)
            token_response, _stored_state = await flow_handler.handle_callback(code, state)
            return token_response
        except Exception as e:
            logger.error("oauth_token_exchange_failed", error=str(e), exc_info=True)
            raise_oauth_flow_failed("google", str(e))

    async def _fetch_google_userinfo(self, access_token: str) -> dict:
        """
        Fetch user info from Google OAuth API.

        Args:
            access_token: Google OAuth access token

        Returns:
            User info dictionary from Google

        Raises:
            HTTPException: If API call fails
        """
        import time as _time

        _start = _time.perf_counter()
        async with httpx.AsyncClient(
            verify=shared_http1_tls_context(), follow_redirects=False
        ) as client:
            userinfo_response = await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )

            # Dashboard 10 OAuth user-info fetch duration
            with suppress(Exception):
                from src.infrastructure.observability.metrics_oauth import (
                    oauth_user_info_fetch_duration_seconds,
                )

                oauth_user_info_fetch_duration_seconds.labels(provider="google").observe(
                    _time.perf_counter() - _start
                )

            if userinfo_response.status_code != 200:
                with suppress(Exception):
                    from src.infrastructure.observability.metrics_oauth import (
                        oauth_provider_errors_total,
                    )

                    oauth_provider_errors_total.labels(provider="google", endpoint="userinfo").inc()
                log_unreadable_text(
                    logger,
                    "google_userinfo_api_failed",
                    userinfo_response.text,
                    level="error",
                    status_code=userinfo_response.status_code,
                )
                raise_invalid_input(
                    "Failed to get user info from Google",
                    http_status=userinfo_response.status_code,
                )

            return userinfo_response.json()  # type: ignore[no-any-return]

    async def _find_or_create_google_user(self, userinfo: dict[Any, Any]) -> User:
        """
        Find existing user or create new one from Google OAuth user info.

        Handles three scenarios:
        1. User exists by OAuth provider ID → return existing user
        2. User exists by email → attach the Google identity, granting nothing
           (``_link_google_identity``)
        3. New user → create with OAuth credentials, inactive until an admin
           approves

        The Google ``id`` IS the identity and is matched as-is. The ``email`` is
        a claim: it is trusted, to reach an existing account or to create one,
        only when Google vouches for it (``google_email_is_verified``).

        Args:
            userinfo: User info from Google API

        Returns:
            User model instance

        Raises:
            GoogleSignInRefusedError: The address is explicitly unverified, or
                it belongs to a deleted account.
        """
        from src.infrastructure.observability.metrics_oauth import (
            oauth_user_creation_total,
            oauth_user_login_total,
        )

        google_id = userinfo["id"]
        email = userinfo["email"]
        full_name = userinfo.get("name")
        picture_url = userinfo.get("picture")

        # Google's locale field ("en", "fr", "zh-CN"...) when the instance
        # offers it (SUPPORTED_LANGUAGES), else the language the sign-in request
        # declared (ADR-323).
        detected_language = language_from_header(userinfo.get("locale")) or resolve_language()

        # Check if user exists by OAuth provider
        user = await self.repository.get_by_oauth_provider("google", google_id)

        if user:
            # User already exists with this OAuth account - track login
            user.last_login = datetime.now(UTC)
            user.picture_url = google_picture_after_sign_in(user.picture_url, picture_url)
            oauth_user_login_total.labels(provider="google").inc()
            logger.debug(
                "oauth_user_login",
                user_id=str(user.id),
                email=email,
                provider="google",
            )
            return user

        # Everything below trusts the ADDRESS, so Google must vouch for it.
        if not google_email_is_verified(userinfo):
            raise GoogleSignInRefusedError("email_not_verified")

        # Check if user exists by email
        user = await self.repository.get_by_email(email)

        if user:
            return await self._link_google_identity(
                user, google_id=google_id, picture_url=picture_url
            )

        # Create new user
        user_data = {
            "email": email,
            "full_name": full_name,
            "oauth_provider": "google",
            "oauth_provider_id": google_id,
            "picture_url": picture_url,
            FIELD_IS_ACTIVE: False,  # New users disabled by default (admin approval required)
            "is_verified": True,  # Google verifies emails
            "language": detected_language,  # Auto-detect from Google locale
            "last_login": datetime.now(UTC),  # Track first login
            **new_account_columns(),
        }
        user = await self.repository.create(user_data)

        # Provision cross-domain defaults (skills, usage limits) — lifecycle
        # cascade owned by the users domain (ADR-126). No commit here: the
        # OAuth callback commits once at the end.
        from src.domains.users.account_provisioning_service import AccountProvisioningService

        await AccountProvisioningService(self.db).provision_new_user(user.id, commit_per_step=False)

        # Track new user creation via OAuth
        oauth_user_creation_total.labels(provider="google").inc()
        logger.info(
            "new_user_created_via_oauth",
            user_id=str(user.id),
            email=email,
            provider="google",
            language=detected_language,
            google_locale=userinfo.get("locale"),
        )

        # Notify admins of new registration via OAuth
        await self._notify_admins_of_new_registration(
            user_email=email,
            user_name=full_name,
            registration_method="google",
        )

        # Notify user that their account is pending activation
        await self._send_pending_activation_notification(
            user_email=email,
            user_name=full_name,
            user_language=detected_language,
        )

        return user

    async def _link_google_identity(
        self, user: User, *, google_id: str, picture_url: str | None
    ) -> User:
        """Attach a Google identity to the account a verified address names.

        The link grants the account NOTHING: its activation stays whatever an
        admin decided. Measured in production on 2026-09-18, the link wrote
        ``is_active=True``, so a registration still awaiting approval activated
        itself by signing in with Google (an account an admin had blocked could
        unblock itself the same way), and nobody was told.

        What the link DOES establish is that the signer controls the address.
        When nobody had proven that before, the account passes to them: the
        password and the sessions the registrant held were never tied to the
        address, so they are revoked (pre-account hijacking), and the
        registration awaits approval exactly as after an e-mail verification:
        the admins are asked, the person is told.

        Args:
            user: The account the verified address belongs to.
            google_id: The Google account id to attach.
            picture_url: The Google profile picture, if any.

        Returns:
            The same account, now carrying the Google identity.

        Raises:
            GoogleSignInRefusedError: The account was deleted; its row is kept
                for billing and must not be revived.
        """
        from src.infrastructure.observability.metrics_oauth import oauth_user_login_total

        if user.is_deleted:
            raise GoogleSignInRefusedError("account_deleted")

        address_proven = not user.is_verified
        updates: dict[str, Any] = {
            "oauth_provider": "google",
            "oauth_provider_id": google_id,
            "picture_url": google_picture_after_sign_in(user.picture_url, picture_url),
            "is_verified": True,
            "last_login": datetime.now(UTC),
        }
        if address_proven:
            updates["hashed_password"] = None
        await self.repository.update(user, updates)

        if address_proven:
            redis = await get_redis_session()
            await SessionStore(redis).delete_all_user_sessions(str(user.id))

        oauth_user_login_total.labels(provider="google").inc()
        logger.info(
            "oauth_linked_to_existing_account",
            user_id=str(user.id),
            provider="google",
            address_proven=address_proven,
            is_active=user.is_active,
        )

        if address_proven and not user.is_active:
            await self._notify_admins_of_new_registration(
                user_email=user.email,
                user_name=user.full_name,
                registration_method="google",
            )
            await self._send_pending_activation_notification(
                user_email=user.email,
                user_name=user.full_name,
                user_language=user.language,
            )

        return user

    # ========================================================================
    # REMOVED METHOD: _generate_tokens() (BFF Pattern Migration)
    # ========================================================================
    # This method was removed as part of BFF Pattern migration (v0.3.0).
    #
    # Previously generated JWT access + refresh tokens and stored session.
    # Now session management happens in router layer:
    # - Router creates session via SessionStore after service returns user
    # - HTTP-only cookies used instead of JWT tokens in response
    # - See auth/router.py for session creation in register/login/oauth endpoints
    # ========================================================================

    async def _send_verification_email(
        self, email: str, token: str, user_name: str | None, language: str
    ) -> None:
        """Send email verification email via SMTP.

        ``language`` is the account's stored language, read here — a known
        person's e-mail never falls back to the declared language (ADR-323).
        """
        from src.core.constants import EMAIL_VERIFY_PATH
        from src.infrastructure.email import get_email_service

        verification_url = f"{settings.frontend_url}{EMAIL_VERIFY_PATH}?token={token}"

        email_service = get_email_service()
        sent = await email_service.send_email_verification(
            user_email=email,
            user_name=user_name,
            verification_url=verification_url,
            user_language=normalize_language(language),
        )

        if sent:
            # SEC-012: never log the verification URL — it carries the single-use
            # token in its query string. The central PII filter also strips it as
            # a safety net; not passing it here is defense in depth.
            logger.info(
                "verification_email_sent",
                email=email,
            )
        else:
            logger.error(
                "verification_email_failed",
                email=email,
            )

    async def _send_password_reset_email(
        self, email: str, token: str, user_name: str | None, language: str
    ) -> bool:
        """Send password reset email via SMTP.

        ``language`` is the account's stored language, read here — the reset
        route is unauthenticated, so the declared language is the requester's,
        never the account's (ADR-323).

        Returns:
            True if the e-mail left.
        """
        from src.core.constants import EMAIL_RESET_PASSWORD_PATH
        from src.infrastructure.email import get_email_service

        reset_url = f"{settings.frontend_url}{EMAIL_RESET_PASSWORD_PATH}?token={token}"

        email_service = get_email_service()
        sent = await email_service.send_password_reset(
            user_email=email,
            user_name=user_name,
            reset_url=reset_url,
            user_language=normalize_language(language),
        )

        if sent:
            # SEC-012: never log the reset URL — it carries the single-use token
            # in its query string (central PII filter also strips it; this is
            # defense in depth).
            logger.info(
                "password_reset_email_sent",
                email=email,
            )
        else:
            logger.error(
                "password_reset_email_failed",
                email=email,
            )
        return sent

    async def _send_password_reset_notice(self, user: User) -> bool:
        """Tell a provider account it has no password to reset (ADR-363).

        Sent instead of a link, which would create a password on an account
        that signs in with its provider. Carries no token at all.

        Args:
            user: The account; ``decide_reset`` sends a notice only to one
                that has a provider and no password.

        Returns:
            True if the e-mail left.
        """
        from src.infrastructure.email import get_email_service

        provider = user.oauth_provider
        assert provider is not None  # decide_reset answers NOTICE for a provider account only

        sent = await get_email_service().send_password_reset_notice(
            user_email=user.email,
            user_name=user.full_name,
            provider=sign_in_provider_label(provider),
            user_language=normalize_language(user.language),
        )
        if sent:
            logger.info("password_reset_notice_sent", user_id=str(user.id))
        else:
            logger.error("password_reset_notice_failed", user_id=str(user.id))
        return sent

    async def _notify_admins_of_new_registration(
        self, user_email: str, user_name: str | None, registration_method: str = "email"
    ) -> None:
        """Notify all admin users (superusers) of a new registration."""
        from src.infrastructure.email import get_email_service

        # Get all superusers
        admins = await self.repository.get_all_superusers()

        if not admins:
            logger.warning(
                "no_admins_to_notify",
                new_user_email=user_email,
            )
            return

        email_service = get_email_service()

        for admin in admins:
            sent = await email_service.send_new_registration_admin_notification(
                admin_email=admin.email,
                new_user_email=user_email,
                new_user_name=user_name,
                registration_method=registration_method,
                admin_language=normalize_language(admin.language),
            )

            if sent:
                logger.info(
                    "admin_notification_sent",
                    admin_email=admin.email,
                    new_user_email=user_email,
                )
            else:
                logger.error(
                    "admin_notification_failed",
                    admin_email=admin.email,
                    new_user_email=user_email,
                )

    async def _send_pending_activation_notification(
        self, user_email: str, user_name: str | None, user_language: str
    ) -> None:
        """Send notification to user that their account is pending admin activation.

        ``user_language`` is the account's language, read here (ADR-323).
        """
        from src.infrastructure.email import get_email_service

        email_service = get_email_service()
        sent = await email_service.send_pending_activation_notification(
            user_email=user_email,
            user_name=user_name,
            user_language=normalize_language(user_language),
        )

        if sent:
            logger.info(
                "pending_activation_notification_sent",
                user_email=user_email,
            )
        else:
            logger.error(
                "pending_activation_notification_failed",
                user_email=user_email,
            )
