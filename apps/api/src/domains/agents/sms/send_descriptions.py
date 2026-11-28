"""What the model reads about the SMS sending tools' parameters (spec 2026-11-18, § 5.8).

One wording for the ``@tool`` schema and the catalogue manifest, so the two never disagree
(ADR-184); technical English for the model (ADR-256).
"""

from typing import Final

from src.domains.agents.emails.catalogue_manifests import DICTATED_WORDS

RECIPIENTS_DESCRIPTION: Final = (
    "Who receives the SMS: contact names or phone numbers, one per item; each must resolve to "
    "ONE mobile line (an SMS never goes to a landline). One e-mail per recipient."
)
BODY_DESCRIPTION: Final = (
    f"The SMS's text ONLY when it is {DICTATED_WORDS}; otherwise leave it out and give "
    "content_instruction: LIA writes the SMS, in the user's own voice"
)
INSTRUCTION_DESCRIPTION: Final = (
    "What the SMS must say, in the user's words (e.g. 'say I am running 10 minutes late'), "
    "when they did not dictate the exact text."
)
MESSAGE_ID_DESCRIPTION: Final = (
    "The UUID of the RECEIVED SMS being answered, as a read tool returned it."
)

__all__ = [
    "BODY_DESCRIPTION",
    "INSTRUCTION_DESCRIPTION",
    "MESSAGE_ID_DESCRIPTION",
    "RECIPIENTS_DESCRIPTION",
]
