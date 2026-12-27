"""The documents a call asks for by their identifiers: read once, each answering for itself.

Shared by the tools that take ``document_ids`` (the whole read, the transcription into
records): one reading of « which documents », one bound, one wording of what could not be
read. A document that is gone or still being indexed leaves the others read; a call none
of whose documents can be read fails, and says how many of each.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from langchain.tools import ToolRuntime

from src.core.config import settings
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.documents.catalogue_manifests import DOCUMENTS_PER_CALL
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.rag_spaces.document_text import (
    DocumentText,
    DocumentTextRefusal,
    read_documents_text,
)

#: What tells why a document asked for was not read (technical English, ADR-256).
_NOT_FOUND_SAID: Final = (
    "{count} of the ids given name(s) no document of the user's spaces (take the "
    "document_id values a list_user_documents_tool listing or a "
    "search_user_documents_tool excerpt returned)"
)
_NOT_READY_SAID: Final = "{count} document(s) asked are still being indexed and cannot be read yet"

type _Answer = DocumentText | DocumentTextRefusal


@dataclass(frozen=True, slots=True)
class AskedDocuments:
    """What a call's ``document_ids`` answered.

    Attributes:
        user_id: The account asking.
        read: The documents read, in the order asked.
        refused: The identifiers that named no readable document, each with why.
    """

    user_id: str
    read: list[DocumentText]
    refused: dict[str, DocumentTextRefusal]


def _identity(given: str) -> UUID | None:
    """The document an identifier names; None for what is no identifier."""
    try:
        return UUID(given)
    except ValueError:
        return None


def _canonical(document_ids: Sequence[str]) -> list[str]:
    """The identifiers given, once each, in the order given, blanks left out.

    An identifier is kept in its canonical spelling, so the same document given in two
    spellings is read once.
    """
    asked: dict[str, None] = {}
    for given in document_ids:
        stripped = given.strip()
        if stripped:
            identity = _identity(stripped)
            asked.setdefault(stripped if identity is None else str(identity))
    return list(asked)


async def _answers(owner: UUID, asked: Sequence[str]) -> dict[str, _Answer]:
    """What each identifier asked answers, in the order asked.

    What is no identifier names no document: it is never looked up, and answers as a
    document that does not exist.
    """
    named = {given: identity for given in asked if (identity := _identity(given)) is not None}
    read = await read_documents_text(owner, list(named.values())) if named else []
    answers: dict[str, _Answer] = dict.fromkeys(asked, DocumentTextRefusal.NOT_FOUND)
    answers.update(zip(named, read, strict=True))
    return answers


def _nothing_read(refused: Mapping[str, DocumentTextRefusal], done: str) -> UnifiedToolOutput:
    """The failure of a call none of whose documents could be read: how many of each."""
    waiting = sum(1 for refusal in refused.values() if refusal is DocumentTextRefusal.NOT_READY)
    missing = len(refused) - waiting
    said = [
        wording.format(count=count)
        for wording, count in ((_NOT_FOUND_SAID, missing), (_NOT_READY_SAID, waiting))
        if count
    ]
    return UnifiedToolOutput.failure(
        message=f"No document was {done}: {'; '.join(said)}.",
        error_code=ToolErrorCode.NOT_FOUND.value,
    )


async def asked_documents(
    runtime: ToolRuntime[LiaRuntimeContext, Any],
    tool_name: str,
    document_ids: Sequence[str],
    *,
    done: str,
) -> AskedDocuments | UnifiedToolOutput:
    """Read the documents a call asks for, or say why the call cannot be served.

    Args:
        runtime: LangChain tool runtime.
        tool_name: The tool asking, for its runtime check.
        document_ids: The identifiers the call was given.
        done: What the tool does with a document, in the past (« read », « transcribed »):
            the word of the failure that names none.

    Returns:
        The documents read and the identifiers refused; or the failure to return as is:
        no account, spaces switched off, a count outside the published bound, or no
        document read at all.
    """
    config = validate_runtime_config(runtime, tool_name)
    if isinstance(config, UnifiedToolOutput):
        return config
    if not getattr(settings, "rag_spaces_enabled", False):
        return UnifiedToolOutput.failure(
            message="document spaces are not enabled on this deployment",
            error_code="documents_not_configured",
        )
    asked = _canonical(document_ids)
    if not 1 <= len(asked) <= DOCUMENTS_PER_CALL:
        # A tool never replaces a value it cannot serve: it refuses it, with its bound.
        return UnifiedToolOutput.failure(
            message=(
                f"document_ids takes 1 to at most {DOCUMENTS_PER_CALL} documents "
                f"({len(asked)} given): call again with a page of them, then with the "
                "next ones."
            ),
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )
    answers = await _answers(UUID(config.user_id), asked)
    read = [answer for answer in answers.values() if isinstance(answer, DocumentText)]
    refused = {
        given: answer
        for given, answer in answers.items()
        if isinstance(answer, DocumentTextRefusal)
    }
    if not read:
        return _nothing_read(refused, done)
    return AskedDocuments(user_id=config.user_id, read=read, refused=refused)
