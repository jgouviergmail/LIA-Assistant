"""The UI and native phone reader share the source identity projection."""

from typing import get_args

from src.domains.shared.phone_domains import served_phone_domains
from src.domains.telephony.identity import PhoneIdentity
from src.domains.telephony.schemas import TelephonyIdentityResponse
from src.domains.users.models import User
from src.infrastructure.phone_identity import (
    NativePhoneCallMode,
    PhoneIdentityData,
    PhoneIdentityProjection,
)


def assert_identity_projection_coverage() -> None:
    if set(TelephonyIdentityResponse.model_fields) != set(PhoneIdentityData.model_fields):
        raise AssertionError("New phone identity fields require native projection review")
    for name in ("call_mode", "call_mode_effective"):
        if set(get_args(TelephonyIdentityResponse.model_fields[name].annotation)) != set(
            get_args(NativePhoneCallMode)
        ):
            raise AssertionError("New phone call modes require native projection review")


assert_identity_projection_coverage()


def project_identity(
    identity: PhoneIdentity, *, verification_pending: bool = False
) -> TelephonyIdentityResponse:
    """Project the service's identity onto the public schema.

    The domains offered a switch are the ones this instance SERVES a voice lookup of: a
    family the deployment does not mount reads nothing, and a switch for it would control
    nothing. The person's own choices are published whole — a choice about a domain not
    served today is kept for the day it is.

    Args:
        identity: The person's phone identity.
        verification_pending: Whether a verification call is awaiting its code.

    Returns:
        What the settings page and the assistant's reader are shown.
    """
    return TelephonyIdentityResponse(
        phone_number=identity.phone_number,
        verified=identity.verified,
        verified_at=identity.verified_at,
        rich_context_enabled=identity.rich_context_enabled,
        disabled_domains=list(identity.disabled_domains),
        call_mode=identity.call_mode,
        call_mode_effective=identity.call_mode_effective,
        live_available=identity.live_available,
        live_unavailable_reason=identity.live_unavailable_reason,
        available_domains=list(served_phone_domains()),
        verification_pending=verification_pending,
    )


def native_identity_projection(
    user: User, identity: TelephonyIdentityResponse
) -> PhoneIdentityProjection:
    status = "available" if identity.phone_number is not None else "unset"
    if user.phone_number_encrypted and identity.phone_number is None:
        status = "unreadable"
    return PhoneIdentityProjection(
        identity=PhoneIdentityData.model_validate(identity.model_dump(mode="json")),
        number_status=status,
    )
