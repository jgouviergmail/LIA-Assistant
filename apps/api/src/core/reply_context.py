"""The message a person answers: the browser's reference, the server's reading of it.

The browser names one of LIA's archived answers by its id (:class:`ReplyToRequest`);
only the server reads what that message says (:class:`ReplyContext`), so the words a
model reads as LIA's earlier message are never the browser's. The reading is framed
for the model by the person-message funnel (``orchestration/person_message``) and
stamped on the person's archived row by ``archive_metadata.with_reply_stamp``.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_UUID_PATTERN = r"^[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}$"


class ReplyUnavailable(ValueError):
    """The message a request answers cannot be read in its discussion."""

    def __init__(self) -> None:
        super().__init__("Reply target is unavailable; choose a current message again")


class ReplyToRequest(BaseModel):
    """The archived answer a person's message replies to, as the browser names it."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[1] = Field(description="Version of this reference's shape.")
    message_id: str = Field(
        pattern=_UUID_PATTERN, description="The archived id of LIA's message being answered."
    )

    @field_validator("version", mode="before")
    @classmethod
    def integer_version(cls, value: object) -> object:
        """Refuse a version that is not an integer (a string, a boolean)."""
        if type(value) is not int:
            raise ValueError("Unsupported reply version")
        return value


@dataclass(frozen=True, slots=True)
class ReplyContext:
    """LIA's message a person answers, as the server read it from the archive.

    Attributes:
        message_id: The archived row.
        written_at: When LIA wrote it (aware).
        written_label: That instant in the person's zone, in a stamp's words.
        quote: What a model reads of it — its model view, or LIA's words — whole or,
            past ``chat_reply_quote_max_tokens``, its beginning; the words of an
            answer holding what LIA drew (an HTML document, Markdown carrying its
            cards) wrapped as external data.
        cut: Whether ``quote`` is only the beginning of the message.
        excerpt: A short single-spaced text the chat shows on the person's bubble.
    """

    message_id: UUID
    written_at: datetime
    written_label: str
    quote: str
    cut: bool
    excerpt: str
