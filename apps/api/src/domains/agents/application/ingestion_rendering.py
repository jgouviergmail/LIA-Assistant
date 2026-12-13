"""The health and SMS families' canonical checks; their cards are declared
(``cards/views_personal``, ADR-410)."""

from src.domains.agents.application.health_removal import canonical_health_removal
from src.domains.agents.application.health_token_creation import canonical_health_token_creation
from src.domains.agents.application.health_token_revocation import canonical_health_token_revocation
from src.domains.agents.application.sms_action_spec import SMS_ACTION_SPECS
from src.domains.agents.application.sms_actions import canonical_sms_action

INGESTION_CANONICAL = {
    "health_token.revoke": canonical_health_token_revocation,
    "health_token.create": canonical_health_token_creation,
    "health_samples.delete": canonical_health_removal,
    **dict.fromkeys(SMS_ACTION_SPECS, canonical_sms_action),
}
