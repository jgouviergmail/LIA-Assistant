"""The typed facts an executor's exception carries, read by the card and the ledger alike.

One projection for two readers: the confirmation card (``draft_result_adaptation``)
and the effect gate closing its row (``runtime._perform_and_close``). It lives
below both, importing nothing that reaches back to the gate.
"""

from typing import Final

from src.core.field_names import FIELD_ERROR_CODE, FIELD_SUCCESS
from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.effects.capability_admission import draft_admission_failure
from src.domains.agents.tools.common import ToolErrorCode, connector_not_activated_refusal
from src.domains.connectors.errors import ConnectorRevokedError
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.infrastructure.email.smtp_outcome import SMTPPartialAcceptanceError

#: Raised with a known disposition that a replayed approval must serve, never re-run:
#: a partial delivery, a refused admission, a source refused before any provider write.
#: A revoked connector is not among them: it can surface after part of an act ran.
LEDGER_KNOWN_FAILURES: Final = (
    SMTPPartialAcceptanceError,
    CapabilityAdmissionError,
    SourceTargetChangedError,
)


def raised_failure(error: BaseException) -> dict[str, object]:
    """The facts an executor's exception carries for its card, never its text.

    A message may quote a provider, a URL or a mailbox (ADR-303): the card
    reads a typed fact when the exception carries one and the generic sentence
    otherwise.

    Args:
        error: What the executor raised.

    Returns:
        The refusal the card reads — a partial SMTP acceptance, the connector a
        revocation names, a withdrawn capability or a source the preview no longer
        proves — and ``{}`` for anything else.
    """
    if isinstance(error, SMTPPartialAcceptanceError):
        return error.to_failure()
    if isinstance(error, ConnectorRevokedError):
        return connector_not_activated_refusal(error.connector_type)
    if isinstance(error, CapabilityAdmissionError):
        return draft_admission_failure(error)
    if isinstance(error, SourceTargetChangedError):
        return {FIELD_SUCCESS: False, FIELD_ERROR_CODE: ToolErrorCode.STALE_STATE.value}
    return {}
