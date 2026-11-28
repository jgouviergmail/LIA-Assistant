"""Version the derived lexical projection independently of receipt identities."""

from typing import Literal

SMS_SEARCH_INDEX_VERSION = 1
SMS_CARD_EXCERPT_CHARS = 240

#: Which way a message went: received by the person's phone, or sent from it (2026-11-18).
SmsDirection = Literal["in", "out"]
#: What a reader of the archive reads: what ARRIVED, or the whole conversation.
ReadDirection = Literal["received", "conversation"]
