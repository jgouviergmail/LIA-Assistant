"""Skills domain exceptions — centralized raisers for the skills router.

Thin wrappers around ``src.core.exceptions`` that add skill-specific log
context so HTTP responses and structured logs stay consistent across the
skills API (import, delete, toggle, description update, etc.).

Pattern mirrors ``src.domains.attachments.service`` module-local raisers,
and complies with CLAUDE.md §18 (never raise raw HTTPException in routers).
"""

from __future__ import annotations

from typing import Final, Literal, NoReturn

from fastapi import status

from src.core.exceptions import (
    AuthorizationError,
    BaseAPIException,
    ResourceNotFoundError,
    ValidationError,
    raise_structured_validation_error,
)

#: What an import refusal means to a caller that names its own refusals — the
#: library and a skill proposal (ADR-327).
ImportRefusalKind = Literal["name_taken", "quota_reached", "invalid"]

#: Read from the STATUS the raisers below set, never from their wording.
_IMPORT_REFUSAL_KINDS: Final[dict[int, ImportRefusalKind]] = {
    status.HTTP_409_CONFLICT: "name_taken",
    status.HTTP_429_TOO_MANY_REQUESTS: "quota_reached",
}


def import_refusal_kind(exc: BaseAPIException) -> ImportRefusalKind:
    """What the import pipeline refused, for a caller that names it in its own words.

    Args:
        exc: The refusal the pipeline raised.

    Returns:
        ``name_taken`` (a system skill or a managed one holds the name),
        ``quota_reached``, or ``invalid`` for everything else.
    """
    return _IMPORT_REFUSAL_KINDS.get(exc.status_code, "invalid")


def raise_skill_not_found(skill_name: str, *, scope: str | None = None) -> NoReturn:
    """Raise 404 for a missing skill.

    Args:
        skill_name: Skill identifier used in URL path.
        scope: Optional ``"admin"`` or ``"user"`` for more specific logging.

    Raises:
        ResourceNotFoundError: 404 Not Found.
    """
    resource_type = f"{scope}_skill" if scope else "skill"
    raise ResourceNotFoundError(
        resource_type=resource_type,
        resource_id=skill_name,
        detail=f"Skill '{skill_name}' not found",
    )


def raise_skill_previous_version_unavailable(skill_name: str) -> NoReturn:
    """Raise 404 when a skill has no previous version the person may restore (lot 14).

    One answer for every reason — no skill of that name, a skill that is not the
    person's own words, or nothing kept — so the existence of another account's
    skill is never confirmed.

    Args:
        skill_name: Skill identifier from the URL path.

    Raises:
        ResourceNotFoundError: 404 Not Found.
    """
    raise ResourceNotFoundError(
        resource_type="skill_previous_version",
        resource_id=skill_name,
        detail=f"Skill '{skill_name}' has no previous version to restore",
    )


def raise_skill_locked_by_plugin(skill_name: str) -> NoReturn:
    """Raise 400 when deleting a skill owned by an installed plugin (ADR-225).

    Arbitrage F: a plugin's skill leaves through the plugin uninstall, never
    through individual deletion — a silently amputated plugin is the same
    anti-pattern as a false success.

    Args:
        skill_name: Skill identifier from the URL path.

    Raises:
        ValidationError: 400 Bad Request.
    """
    raise ValidationError(
        f"The skill '{skill_name}' belongs to an installed plugin — " "uninstall the plugin instead"
    )


def raise_admin_skill_delete_forbidden() -> NoReturn:
    """Raise 403 when a non-superuser attempts to delete an admin skill.

    Raises:
        AuthorizationError: 403 Forbidden.
    """
    raise AuthorizationError(
        detail="Cannot delete admin skills",
        action="delete",
        resource_type="admin_skill",
    )


def raise_skill_invalid_format(detail: str) -> NoReturn:
    """Raise 400 for an invalid SKILL.md or zip payload.

    Args:
        detail: Specific validation error message.

    Raises:
        ValidationError: 400 Bad Request.
    """
    raise ValidationError(detail=detail, resource_type="skill")


def raise_skill_file_too_large(file_size: int, max_size_kb: int) -> NoReturn:
    """Raise 413 when an imported skill archive exceeds the size limit.

    Args:
        file_size: Actual size in bytes.
        max_size_kb: Configured ceiling in KB.

    Raises:
        BaseAPIException: 413 Request Entity Too Large.
    """
    raise BaseAPIException(
        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        detail=f"File exceeds {max_size_kb}KB limit",
        log_event="skill_file_too_large",
        file_size=file_size,
        max_size_kb=max_size_kb,
    )


def raise_skill_name_conflict(skill_name: str) -> NoReturn:
    """Raise 409 when an imported skill name collides with a protected name.

    Covers two cases (deliberately not distinguished in the response so the
    existence of another user's skill is not confirmed):
    - name of a system skill (shadowing is forbidden at import time)
    - name already registered by another user (``skills.name`` is unique)

    Args:
        skill_name: Conflicting skill name from the frontmatter.

    Raises:
        BaseAPIException: 409 Conflict.
    """
    raise BaseAPIException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"Skill name '{skill_name}' is not available — choose a different "
            "name (system skill names and names used by other users are reserved)"
        ),
        log_event="skill_name_conflict",
        skill_name=skill_name,
    )


def raise_skill_quota_exceeded(user_id: str, max_per_user: int) -> NoReturn:
    """Raise 429 when a user has reached the maximum number of imported skills.

    Args:
        user_id: User UUID (for audit logging).
        max_per_user: Configured per-user cap.

    Raises:
        BaseAPIException: 429 Too Many Requests.
    """
    raise BaseAPIException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Maximum {max_per_user} skills per user",
        log_event="skill_quota_exceeded",
        user_id=user_id,
        max_per_user=max_per_user,
    )


def raise_skill_translation_invalid(skill_name: str) -> NoReturn:
    """Raise 422 when the LLM-generated translation payload is malformed.

    Args:
        skill_name: Skill being translated.

    Raises:
        BaseAPIException: 422 Unprocessable Entity.
    """
    raise BaseAPIException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="LLM returned invalid JSON for translations",
        log_event="skill_translation_invalid",
        skill_name=skill_name,
    )


def raise_skill_translation_failed(skill_name: str) -> NoReturn:
    """Raise 500 when the LLM-backed translation call fails unexpectedly.

    Args:
        skill_name: Skill being translated.

    Raises:
        BaseAPIException: 500 Internal Server Error.
    """
    raise BaseAPIException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Translation failed",
        log_event="skill_translation_failed",
        skill_name=skill_name,
    )


def raise_skill_write_failed(skill_name: str, target: str) -> NoReturn:
    """Raise 500 when writing a skill file fails at OS level.

    Args:
        skill_name: Skill identifier.
        target: Short name of the file that failed (e.g., ``"SKILL.md"``).

    Raises:
        BaseAPIException: 500 Internal Server Error.
    """
    raise BaseAPIException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Failed to write {target}",
        log_event="skill_write_failed",
        skill_name=skill_name,
        target=target,
    )


# ============================================================================
# URL-sourced import (UXR Lot 10, B12)
# ============================================================================
# The ``url_*`` detail PREFIXES below are a stable contract with the frontend
# (mapped to i18n toast keys) — never reword the prefix, only the tail.


def raise_url_import_not_https(url_scheme: str) -> NoReturn:
    """Raise 400 when the import URL is not https (strict, no upgrade).

    Args:
        url_scheme: The refused scheme (for logging; never the full URL).

    Raises:
        ValidationError: 400 Bad Request.
    """
    raise ValidationError(
        detail="url_not_https: only https:// sources are allowed",
        resource_type="skill_url_import",
        url_scheme=url_scheme,
    )


def raise_url_import_blocked(reason: str) -> NoReturn:
    """Raise 400 when the URL fails SSRF validation or answers with a redirect.

    Args:
        reason: Validator error (hostname/IP class — no user data beyond that).

    Raises:
        ValidationError: 400 Bad Request.
    """
    raise ValidationError(
        detail=f"url_blocked: {reason}",
        resource_type="skill_url_import",
    )


def raise_url_import_fetch_failed(reason: str) -> NoReturn:
    """Raise 502 when the remote host cannot be fetched (network, non-200).

    Args:
        reason: Short failure class (status code or exception class name).

    Raises:
        BaseAPIException: 502 Bad Gateway.
    """
    raise BaseAPIException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"url_fetch_failed: {reason}",
        log_event="skill_url_import_fetch_failed",
        reason=reason,
    )


def raise_url_import_too_large(max_bytes: int) -> NoReturn:
    """Raise 413 when the streamed body exceeds the configured cap.

    Args:
        max_bytes: The configured ceiling.

    Raises:
        BaseAPIException: 413 Content Too Large.
    """
    raise BaseAPIException(
        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        detail=f"url_too_large: body exceeds {max_bytes} bytes",
        log_event="skill_url_import_too_large",
        max_bytes=max_bytes,
    )


def raise_url_import_not_skill_content() -> NoReturn:
    """Raise 422 when the fetched body is neither a zip nor a SKILL.md.

    Raises:
        BaseAPIException: 422 Unprocessable Content.
    """
    raise BaseAPIException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="url_not_skill_content: expected a .zip package or a SKILL.md file",
        log_event="skill_url_import_not_skill_content",
    )


# ----------------------------------------------------------------------
# Skill keys (ADR-327 amendment 2026-12-04)
# ----------------------------------------------------------------------


def raise_skill_key_not_found() -> NoReturn:
    """Raise 404 for a key the scope does not keep.

    The name stays out of the refusal: it is the person's own wording.

    Raises:
        ResourceNotFoundError: 404 Not Found.
    """
    raise ResourceNotFoundError(
        resource_type="skill_key", resource_id="key", detail="Skill key not found"
    )


def raise_skill_key_invalid(field: str, reason: str) -> NoReturn:
    """Raise 422 for a key the screen must correct, by the field at fault.

    Args:
        field: ``name``, ``host``, ``header_name`` or ``value``.
        reason: The stable code of what is wrong with it (``malformed``,
            ``reserved``, ``empty``, ``too_short``, ``too_long``).

    Raises:
        StructuredValidationError: 422, typed ``skill_key_<field>_<reason>`` —
            what the screen translates; never the value typed.
    """
    raise_structured_validation_error(
        error_type=f"skill_key_{field}_{reason}",
        loc=["path" if field == "name" else "body", field],
        msg=f"The key's {field} is not acceptable ({reason}).",
        input_value=None,
        ctx={"field": field, "reason": reason},
    )


def raise_skill_keys_limit_reached(max_keys: int) -> NoReturn:
    """Raise 422 when a skill or a plugin already keeps as many keys as it may.

    Args:
        max_keys: The ceiling the instance publishes (``0``: the feature is off).

    Raises:
        StructuredValidationError: 422 ``skill_keys_limit_reached``, or
            ``skill_keys_disabled`` when the instance keeps none at all.
    """
    raise_structured_validation_error(
        error_type="skill_keys_limit_reached" if max_keys > 0 else "skill_keys_disabled",
        loc=["path", "name"],
        msg=f"A skill or a plugin keeps at most {max_keys} keys.",
        input_value=None,
        ctx={"max_keys": max_keys},
    )
