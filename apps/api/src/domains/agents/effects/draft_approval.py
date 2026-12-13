"""What approves a draft: its card, the person's grants, their own message's words, or one of
their Complete external-access keys (ADR-420).

Bound to THIS draft whichever approved it. The strict draft families (an application
command, a peer message, an SMS) run only under an approval that names the draft it was
given for and the content it was given on; the register files the same kinds
(``approval_kind``), the draft as their reference (``approval_ref``).
"""

from collections.abc import Mapping
from typing import Final

from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.effects.scope import EffectScope

#: The person answered the draft's card.
DRAFT_CRITIQUE_KIND: Final[str] = "draft_critique"
#: The person's grant answered it before its card (ADR-418, ``authority/standing``).
STANDING_AUTHORIZATION_KIND: Final[str] = "standing_authorization"
#: The person's own message dispensed it from its card (ADR-418 C4, ``message_waiver``).
MESSAGE_WAIVER_KIND: Final[str] = "message_waiver"
#: A Complete external-access key answered it, for a turn the key started (ADR-420,
#: ``authority/external_keys``). Which key: the turn's archive stamp, never the reference.
EXTERNAL_KEY_AUTHORIZATION_KIND: Final[str] = "external_key_authorization"
#: Every way a draft is approved.
DRAFT_APPROVAL_KINDS: Final[frozenset[str]] = frozenset(
    {
        DRAFT_CRITIQUE_KIND,
        STANDING_AUTHORIZATION_KIND,
        MESSAGE_WAIVER_KIND,
        EXTERNAL_KEY_AUTHORIZATION_KIND,
    }
)


def valid_draft_approval(scope: EffectScope | None, content: Mapping[str, object]) -> bool:
    """Whether the running scope approves THIS draft, with THIS content.

    Args:
        scope: The effect scope the draft executor published.
        content: The draft content about to be executed.

    Returns:
        True when the scope is approved by a draft approval whose reference is the draft
        the executor's key names, on the digest of the very content it runs.
    """
    return bool(
        scope is not None
        and scope.approved
        and scope.approval_kind in DRAFT_APPROVAL_KINDS
        and scope.approval_ref
        and scope.idempotency_key == f"draft:{scope.approval_ref}"
        and scope.draft_digest == draft_digest(content)
    )
