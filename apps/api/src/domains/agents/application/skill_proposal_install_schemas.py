"""Exact consent to install a skill proposed in the chat: its package, by name and size.

The confirmation states what the proposal's own card states — the skill's name
and description, each file with its size, what a replacement adds, changes and
removes — and never a file's text (ADR-327 amendment 2026-12-24). The approval
is bound to a fingerprint of the package (``package_digest``), kept out of what
the person and the editor are shown: what installs is the package they read
about, or nothing.
"""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.skill_proposal_read_schemas import (
    SkillProposalFile,
    model_disposition,
    package_files,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.skills.proposals import (
    PROPOSAL_ID_PATTERN,
    ProposalChanges,
    SkillProposal,
    package_fingerprint,
)

#: The envelope key of the operation, and the one field a commit of it changes.
SKILL_PROPOSAL_INSTALL_KEY = "skill_proposal_install"
#: The most a confirmation weighs, as every management draft: a package too
#: large to be described on a card is installed from its own card.
SKILL_PROPOSAL_INSTALL_MAX_BYTES = 64_000

# Why each value names no object (the semantic census, scripts/audit/semantic_contracts.py).
_REQUEST = SemanticDisposition("control", "Which pending skill proposal is installed")
_ID = SemanticDisposition(
    "control", "The proposal's identifier, as the pending proposals read returned it"
)


class SkillProposalInstallInput(BaseModel):
    """The one thing the assistant names: which pending proposal."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_extra=model_disposition(_REQUEST)
    )
    proposal_id: Annotated[str, _ID] = Field(
        pattern=PROPOSAL_ID_PATTERN,
        description="The pending proposal's id, from get_lia_skill_proposals_tool",
    )


class SkillProposalChangeSet(BaseModel):
    """What a replacement does to the person's installed skill, file by file."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    added: tuple[str, ...]
    modified: tuple[str, ...]
    removed: tuple[str, ...]

    @classmethod
    def of(cls, changes: ProposalChanges) -> Self:
        """The proposal's own statement of its changes.

        Args:
            changes: What the proposal recorded against the installed version.

        Returns:
            The same paths, as the envelope carries them.
        """
        return cls(added=changes.added, modified=changes.modified, removed=changes.removed)


class SkillProposalInstallSnapshot(BaseModel):
    """What the person approves: the proposal as it stood when the card was drawn."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    request: SkillProposalInstallInput
    name: str
    description: str
    files: tuple[SkillProposalFile, ...]
    #: The name of the person's own skill it replaces; None for a new skill.
    replaces: str | None
    changes: SkillProposalChangeSet | None
    package_digest: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)

    @classmethod
    def of(cls, proposal: SkillProposal) -> Self:
        """Seal one pending proposal: what its card states, and its package's fingerprint.

        Args:
            proposal: The stored proposal, still holding its files.

        Returns:
            The snapshot a confirmation is drawn from and an install is held to.
        """
        return cls(
            request=SkillProposalInstallInput(proposal_id=proposal.id),
            name=proposal.name,
            description=proposal.description,
            files=package_files(proposal),
            replaces=proposal.name if proposal.replaces is not None else None,
            changes=(
                None if proposal.changes is None else SkillProposalChangeSet.of(proposal.changes)
            ),
            package_digest=package_fingerprint(proposal.files),
        )

    def public_scope(self) -> dict[str, JsonValue]:
        """What the card and the editor may read: everything but the fingerprint."""
        return self.model_dump(mode="json", exclude={"package_digest"})


class SkillProposalInstallPatch(BaseModel):
    """The operation's sealed intent."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    skill_proposal_install: SkillProposalInstallSnapshot


class SkillProposalInstallField(StrEnum):
    """The key a committed install names in its UI invalidation hint."""

    INSTALL = SKILL_PROPOSAL_INSTALL_KEY


def canonical_skill_proposal_install(draft: ApplicationActionDraftContent) -> bool:
    """Whether a draft's two sides are exactly what its sealed intent describes.

    Args:
        draft: The draft a card is drawn from or an install is run from.

    Returns:
        True when nothing stood before and the after side is the snapshot's
        public scope — a draft reworded since its preparation is refused.
    """
    selected = SkillProposalInstallPatch.model_validate(draft.intent).skill_proposal_install
    return draft.before == {SKILL_PROPOSAL_INSTALL_KEY: None} and draft.after == {
        SKILL_PROPOSAL_INSTALL_KEY: selected.public_scope()
    }
