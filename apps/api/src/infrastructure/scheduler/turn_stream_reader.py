"""What one generation said, read chunk by chunk: the ONE reader of a turn's stream.

Whoever drives ``AgentService.stream_chat_response`` away from a browser reads its chunks
here — the out-of-turn engine (``out_of_turn_run.py``) and the resident's door
(``domains/agents/api/resident_gateway.py``) — so that what one path paid for holds for
every other:

- **The post-processed answer REPLACES the deltas.** A ``content_replacement`` chunk
  arrives after the tokens; accumulating only tokens built a notification from the
  pre-post-processing text.
- **A question is read from the chunks the stream actually emits.** The stream never
  carries a bare ``hitl_interrupt`` chunk: an interrupt arrives as
  ``hitl_interrupt_metadata`` (the action requests, and the id a structured decision must
  name), the question's tokens, then ``hitl_interrupt_complete``. Measured 2026-09-09: a
  reader that waited for a chunk type nothing produces settled a turn that stopped on a
  clarification as a SUCCESS with the tokens streamed before it (ADR-276, lot 7).
- **The stream's own verdict is kept, by its code.** An ``error`` chunk is the stream
  saying what went wrong, and a ``done`` chunk may declare that no answer was written
  (ADR-303): neither is dropped, and neither is read from its prose.

A reader holds one generation and nothing else — no session, no client: one instance per
attempt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Protocol
from uuid import UUID

from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    USAGE_LIMIT_EXCEEDED_ERROR_CODE,
)
from src.core.field_names import FIELD_ERROR_CODE, FIELD_TYPE
from src.core.hitl_question import (
    UNKNOWN_INTERACTION,
    AskedDraft,
    drafts_asked,
    first_action_request,
)
from src.domains.agents.services.hitl.protocols import HitlInteractionType
from src.domains.agents.services.nothing_new import DONE_KEY as NOTHING_NEW_DONE_KEY
from src.domains.agents.services.unanswered import DONE_KEY as UNANSWERED_DONE_KEY
from src.domains.agents.services.unanswered import FAILURE_CODE as UNANSWERED_FAILURE_CODE

__all__ = [
    "GENERATED_QUESTION_KEY",
    "QUESTION_ID_KEY",
    "StreamFailure",
    "TurnChunk",
    "TurnInterrupt",
    "TurnStreamReader",
]

#: The error codes a refusal by a spend ceiling arrives under. Read
#: STRUCTURALLY from the chunk's metadata, never matched on its prose: the
#: sentence is localized by the frontend and would change under us.
_QUOTA_ERROR_CODES = frozenset(
    {USAGE_LIMIT_EXCEEDED_ERROR_CODE, INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE}
)
#: Where a question carries its id, in its metadata chunk and in its record of the
#: question store alike: every HITL interaction's metadata builder and the streaming
#: service write it there, and a structured decision names it.
QUESTION_ID_KEY: Final = "message_id"
#: Where a question carries the words the stream settled on: its completion chunk, and
#: its record of the question store.
GENERATED_QUESTION_KEY: Final = "generated_question"


class TurnChunk(Protocol):
    """One chunk of a turn's stream, as the reader needs it.

    A ``ChatStreamChunk`` is one. Its ``metadata`` is read when the chunk carries a
    mapping there, and as empty otherwise.
    """

    @property
    def type(self) -> str:
        """The chunk's kind: ``token``, ``content_replacement``, ``error``, ``done``…"""

    @property
    def content(self) -> object:
        """What the chunk carries: text for the kinds the reader keeps words of."""


@dataclass(frozen=True)
class StreamFailure:
    """What the stream itself said went wrong, read from its error chunk.

    Attributes:
        code: The stable ``error_code`` of the chunk's metadata, when it
            carried one.
        message: The technical sentence the chunk carried, for the row.
    """

    code: str | None
    message: str

    @property
    def is_quota(self) -> bool:
        """Whether a spend ceiling is what refused the call."""
        return self.code in _QUOTA_ERROR_CODES


@dataclass(frozen=True)
class TurnInterrupt:
    """The question a turn stopped on, as the stream described it.

    Attributes:
        kind: The action request type — ``draft_critique``, ``clarification``…
        question: What LIA would have asked, in the person's language: the
            generated question when the stream carried one, else the tokens
            it streamed for it.
        draft: On a draft critique, what must be confirmed — ``draft_id``,
            ``draft_type``, ``draft_content`` and ``tool_name``, exactly what
            the chat's card would have shown. None for any other question.
        drafts: Every draft the question asks to confirm now (``drafts_asked``):
            what a device asking for concise answers is told waits (external
            access). Empty for a question that names no draft.
        question_id: The id the stream gave the question, which a structured
            decision must name to answer THIS question and no other. Empty when
            the stream named none, and for a question a caller builds itself.
    """

    kind: str
    question: str
    draft: dict[str, Any] | None = None
    drafts: tuple[AskedDraft, ...] = ()
    question_id: str = ""


class TurnStreamReader:
    """What one generation said, read chunk by chunk.

    Feed it every chunk, to the stream's end — the generator's tail commits the turn's
    accounting —, then read what the turn produced.

    Attributes:
        register: The register the ``done`` chunk declared (ADR-253), if any.
        nothing_new: Whether the ``done`` chunk carried the answering model's
            declaration that its answer says nothing new.
        made_files: The stored files the ``done`` chunk's cards show.
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        self._tokens: list[str] = []
        self._replacement: str | None = None
        self._asked: Mapping[str, Any] | None = None
        self._question_id: str = ""
        self._question_tokens: list[str] = []
        self._question: str | None = None
        self._refusal: StreamFailure | None = None
        self._unanswered: StreamFailure | None = None
        self.register: str | None = None
        self.nothing_new: bool = False
        self.made_files: tuple[UUID, ...] = ()

    def feed(self, chunk: TurnChunk) -> None:
        """Read one chunk.

        Args:
            chunk: A ``ChatStreamChunk`` (or anything with the same attributes).
        """
        text = chunk.content if isinstance(chunk.content, str) else None
        if chunk.type == "token" and text is not None:
            self._tokens.append(text)
        elif chunk.type == "content_replacement" and text is not None:
            # REPLACES the deltas: the post-processed content is the canonical
            # answer, and appending would ship the pre-processing text too.
            self._replacement = text
        elif chunk.type == "hitl_interrupt_metadata":
            metadata = _metadata_of(chunk)
            self._asked = first_action_request(metadata)
            self._question_id = _text_at(metadata, QUESTION_ID_KEY)
        elif chunk.type == "hitl_question_token" and text is not None:
            self._question_tokens.append(text)
        elif chunk.type == "hitl_interrupt_complete":
            self._question = _text_at(_metadata_of(chunk), GENERATED_QUESTION_KEY)
        elif chunk.type == "error":
            # The stream's OWN verdict. Dropping it is how every refusal — a
            # spend ceiling, a provider failure, a pending question on the
            # conversation — reached the ticket as « LIA answered nothing »:
            # measured 2026-09-10, an error chunk left the reader with no
            # token and no interrupt, and `plan_settle` reads that as
            # `workboard_empty_answer`. An invented diagnosis (ADR-182), on
            # the one line the person reads to know what happened.
            self._refusal = StreamFailure(code=_error_code(chunk), message=text or "")
        elif chunk.type == "done":
            metadata = _metadata_of(chunk)
            self.register = _register_of(metadata)
            self.nothing_new = metadata.get(NOTHING_NEW_DONE_KEY) is True
            self._unanswered = _unanswered_of(metadata)
            self.made_files = _made_files_of(metadata)

    @property
    def answer(self) -> str:
        """The answer: the post-processed one when sent, else the deltas."""
        return self._replacement if self._replacement is not None else "".join(self._tokens)

    @property
    def interrupt(self) -> TurnInterrupt | None:
        """The question the turn stopped on, or None when it ran to its end."""
        if self._asked is None and self._question is None:
            return None
        return _interrupt_of(
            self._asked, self._question or "".join(self._question_tokens), self._question_id
        )

    @property
    def failure(self) -> StreamFailure | None:
        """The failure the stream announced, else the answer it says was not written."""
        return self._refusal if self._refusal is not None else self._unanswered


def _metadata_of(chunk: TurnChunk) -> Mapping[str, Any]:
    """A chunk's metadata, empty when it carries none.

    Args:
        chunk: Any chunk of the stream.

    Returns:
        The mapping, or an empty one — so a chunk that names nothing still settles
        the turn as stopped, failed or finished, never as something else.
    """
    metadata = getattr(chunk, "metadata", None)
    return metadata if isinstance(metadata, Mapping) else {}


def _text_at(metadata: Mapping[str, Any], key: str) -> str:
    """A text the metadata carries under a key, or an empty string.

    Args:
        metadata: A chunk's metadata.
        key: Where the text is.

    Returns:
        The value when it is a string, else an empty string.
    """
    value = metadata.get(key)
    return value if isinstance(value, str) else ""


def _made_files_of(metadata: Mapping[str, Any]) -> tuple[UUID, ...]:
    """The stored files the ``done`` chunk's cards show, as a channel reads them.

    Args:
        metadata: The ``done`` chunk's metadata.

    Returns:
        The attachment ids of the images, then the documents, the turn made; empty
        when it made none.
    """
    if not metadata:
        return ()
    # ONE reading of « the files an answer's cards show », the channels' own; imported
    # here, so the reader loads no channel to read a turn that shows none.
    from src.domains.channels.channel_files import generated_files_of

    return generated_files_of(metadata)


def _unanswered_of(metadata: Mapping[str, Any]) -> StreamFailure | None:
    """The ``done`` chunk's declaration that no answer was written, as a failure.

    An apology stands in the chat for an answer the model did not write; with
    nobody watching, the run that ends on it failed — never a success
    (ADR-303 amendment 2026-11-24).

    Args:
        metadata: The ``done`` chunk's metadata.

    Returns:
        The failure, its reason in the message; None when every answer was written.
    """
    reason = metadata.get(UNANSWERED_DONE_KEY)
    if not isinstance(reason, str):
        return None
    return StreamFailure(
        code=UNANSWERED_FAILURE_CODE, message=f"the answering model wrote no answer ({reason})"
    )


def _register_of(metadata: Mapping[str, Any]) -> str | None:
    """The register the ``done`` chunk's expressivity annotation names, or None.

    Args:
        metadata: The ``done`` chunk's metadata.

    Returns:
        ``metadata.expressivity.register`` when it is a non-empty string.
    """
    annotation = metadata.get("expressivity")
    if not isinstance(annotation, Mapping):
        return None
    register = annotation.get("register")
    return register if isinstance(register, str) and register else None


def _error_code(chunk: TurnChunk) -> str | None:
    """The stable code an error chunk carries, or None when it carries none.

    Args:
        chunk: The error chunk.

    Returns:
        Its ``error_code``, when the metadata is a mapping that has one.
    """
    code = _metadata_of(chunk).get(FIELD_ERROR_CODE)
    return code if isinstance(code, str) else None


def _interrupt_of(
    action: Mapping[str, Any] | None, question: str, question_id: str
) -> TurnInterrupt:
    """Reduce an interrupt to what a settle needs.

    Args:
        action: The first action request, when the stream named one.
        question: What LIA would have asked.
        question_id: The id the stream gave the question.

    Returns:
        The question, and the draft when the interrupt is a draft critique —
        the ONE kind a ticket can carry to the person (lot 7).
    """
    request = dict(action or {})
    kind = str(request.get(FIELD_TYPE) or UNKNOWN_INTERACTION)
    draft: dict[str, Any] | None = None
    if kind == HitlInteractionType.DRAFT_CRITIQUE.value:
        draft = {
            key: request.get(key)
            for key in ("draft_id", "draft_type", "draft_content", "tool_name")
        }
        # A FOR_EACH batch presents its first draft and confirms them ALL on
        # one answer: the ticket must show every one of them, and the replay's
        # identity must cover the whole list (lot 7).
        batch = request.get("batch_drafts")
        if isinstance(batch, list) and len(batch) > 1:
            draft["batch"] = [
                {key: item.get(key) for key in ("draft_id", "draft_type", "draft_content")}
                for item in batch
                if isinstance(item, Mapping)
            ]
    return TurnInterrupt(
        kind=kind,
        question=question.strip(),
        draft=draft,
        drafts=drafts_asked(request),
        question_id=question_id,
    )
