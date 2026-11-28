"""The rehearsal's last adoption check, offered to the native mail composer."""

from typing import Literal, Protocol
from uuid import UUID

MailAdoptionOutcome = Literal["saved", "refused", "unknown"]


class TrainingMailAdoption(Protocol):
    """Claim durably before the provider; settle without reopening the source."""

    async def claim(self, owner: UUID, identity: UUID, submission: UUID) -> UUID:
        """Recheck the source and return this submission's unique authority token."""

    async def settle(
        self,
        owner: UUID,
        identity: UUID,
        token: UUID,
        outcome: MailAdoptionOutcome,
        draft_id: str | None = None,
    ) -> None:
        """Settle only the claim bearing this token, preserving an uncertain act."""


_adoption: TrainingMailAdoption | None = None


def install_training_mail(adoption: TrainingMailAdoption) -> None:
    """Install the owner before either handoffs or native saves can be served."""
    global _adoption
    _adoption = adoption


def training_mail() -> TrainingMailAdoption:
    """Refuse an imported save if its lifecycle owner has not been installed."""
    if _adoption is None:
        raise RuntimeError("training_mail_not_installed")
    return _adoption
