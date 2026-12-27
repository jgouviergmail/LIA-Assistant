"""One reading of « the provider cut the answer » (ADR-275).

Five adapters spell it their own way, and until 2026-09-08 none of them was read:
a payload cut by ``max_tokens`` reached ``json_recovery``, which closes an open
structure mechanically, and the shortened object validated — a report missing
its last sections was rendered, stored and announced complete (measured: of 100
cuts of a valid document payload, 12 report cuts and 14 deck cuts validated as
SHORTER documents). When the repair did not validate, the call was retried
three times with the same prompt, which cannot complete what the budget cut.

The predicate reads the provider's own verdict, never the shape of the text.
Each shape was read in the installed adapter and is pinned by a fixture in
``tests/unit/infrastructure/llm/test_output_truncation.py``.

Two more cuts went unread until 2026-12-22 (ADR-275 amendment). A FULL CONTEXT
WINDOW: Claude accepts a request whose input and ``max_tokens`` exceed the window
together, and stops when it is full; the same request would be cut at the same
place. An INTERRUPTION by the provider itself (DeepSeek): nobody may read that text
as an answer either, but no limit of the request is to blame, so the same one may be
answered the next time — :func:`is_generation_interrupted` tells it apart, and
:func:`raise_truncated` is the one place that decides on it. A test sorts every stop
the installed SDKs declare.

A cut answer may also LOOK whole (same amendment). LangChain closes what a parser made
to show an unfinished answer finds open: a JSON answer is therefore read as the text it
arrived as (``structured_output_results``), and no call that binds a tool is streamed
(a stream's calls would have to be read again from their text). Claude's API closes a
cut CALL itself, before anybody can tell: :func:`may_close_a_cut_call` says when no call
of a reply may be used.

One verdict arrives without a message (LS-2 proof, 2026-11-25): langchain-openai
lets the OpenAI SDK parse a Pydantic schema itself, so a strict answer cut at the
budget fails that parse INSIDE the call, and the retry wrapper resent it three
times. :func:`is_failed_parse_truncated` reads the verdict there.

The other unfinished stop is a PAUSE (ADR-404 amendment, 2026-12-07): a provider
running a tool itself — deferred tool loading's search — may pause a long turn,
and the turn goes on when the reply is sent back as is. :func:`is_turn_paused`
reads that verdict, from the provider's own words as well.

The last one is a SCHEMA the provider could not match (ADR-306 amendment, 2026-12-21):
the Claude models after 5.5 may end a structured output that way, with an HTTP 200 and
nothing usable. :func:`is_schema_unmatched` reads it; unlike an answer a limit cut, the
same request may be answered the next time.

Until 2026-12-23 every word nobody had sorted ended a finished answer: four states of the
Responses API, an ``incomplete`` one whose reason was new, and whatever a provider adds
tomorrow (langchain-google-genai writes ``UNKNOWN_<n>`` for a reason its SDK cannot
name). The vocabulary is closed since (same ADR, amendment of that day): a stop word
this module does not know is an INTERRUPTION, for every reader of a cut, and the same
request may be asked again. :func:`unknown_stop` names it, once per worker in the log;
a test holds the lists to what the installed SDKs declare.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, Final, NoReturn

import httpx
import openai
import structlog

from src.core.config import settings
from src.core.constants import (
    MODEL_STOP_WORD_LOG_MAX_CHARS,
    MODEL_STOP_WORDS_SAID_MAX,
    STRUCTURED_OUTPUT_DIAGNOSTIC_MAX_CHARS,
)
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputError,
    StructuredOutputTruncatedError,
)

logger = structlog.get_logger(__name__)

#: The fields of ``response_metadata`` an adapter writes its provider's word for the end
#: of an answer in: Anthropic's, the OpenAI wire's and Gemini's, Ollama's. Two adapters
#: copy a word of their own into ``finish_reason`` too: langchain-anthropic its
#: ``stop_reason``, langchain-openai the status of a Responses API answer.
_STOP_FIELDS: Final = ("stop_reason", "finish_reason", "done_reason")

#: ``finish_reason`` values meaning « output budget exhausted »: OpenAI chat
#: completions (and the OpenAI-compatible DeepSeek / Perplexity) say ``length``, as
#: Ollama does in ``done_reason``; langchain-google-genai forwards the enum name,
#: ``MAX_TOKENS`` or ``CONTINUATION`` (« the per-request token limit, but generation is
#: not yet complete »).
_FINISH_REASONS_TRUNCATED: frozenset[str] = frozenset({"length", "MAX_TOKENS", "CONTINUATION"})

#: ``finish_reason`` values DeepSeek gives an answer it interrupted itself, with an
#: HTTP 200 (API reference, read 2026-12-22).
_FINISH_REASONS_INTERRUPTED: frozenset[str] = frozenset({"insufficient_system_resource", "aborted"})

#: Anthropic's ``stop_reason`` values for a cut answer: the output budget, and the
#: context window filled before the answer ended (every model since Claude 4.5).
_STOP_REASONS_TRUNCATED: frozenset[str] = frozenset({"max_tokens", "model_context_window_exceeded"})

#: The states of a Responses API answer that never completed, ``incomplete`` apart (read
#: through its reason): nobody may read what such an answer holds as an answer.
_STATUSES_UNFINISHED: frozenset[str] = frozenset({"failed", "cancelled", "in_progress", "queued"})

#: The reasons of an ``incomplete`` Responses API answer somebody reads: a cut here, a
#: filter in ``output_refusal``.
_INCOMPLETE_REASONS_READ: frozenset[str] = frozenset({"max_output_tokens", "content_filter"})

#: The model ended its answer itself, or handed over the calls it asks for: Anthropic,
#: the OpenAI wire (and Ollama's ``stop``), the Responses API, Gemini.
_STOPS_FINISHED: frozenset[str] = frozenset(
    {
        "end_turn",
        "stop_sequence",
        "tool_use",
        "stop",
        "tool_calls",
        "function_call",
        "completed",
        "STOP",
    }
)

#: What another predicate reads: a refusal (``output_refusal``: Anthropic's, the OpenAI
#: family's, Gemini's own stops), a pause (:func:`is_turn_paused`), a schema nobody
#: matched (:func:`is_schema_unmatched`), an incomplete Responses API answer (its reason).
_STOPS_READ_ELSEWHERE: frozenset[str] = frozenset(
    {
        "refusal",
        "pause_turn",
        "schema_enforcement_failed",
        "content_filter",
        "incomplete",
        "SAFETY",
        "PROHIBITED_CONTENT",
        "BLOCKLIST",
        "SPII",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
        "RECITATION",
        "LANGUAGE",
        "IMAGE_RECITATION",
    }
)

#: Declared by an SDK or a vendor, and read as before the vocabulary closed: the answer
#: ended, and one that holds nothing is read as empty. No request of LIA asks for a
#: compaction or a picture; a call the model got wrong leaves no call to run; Google
#: does not say whether what precedes ``OTHER`` is whole; Ollama loads and unloads a
#: model with no message.
_STOPS_LEFT_AS_READ: frozenset[str] = frozenset(
    {
        "compaction",
        "FINISH_REASON_UNSPECIFIED",
        "OTHER",
        "MALFORMED_FUNCTION_CALL",
        "UNEXPECTED_TOOL_CALL",
        "TOO_MANY_TOOL_CALLS",
        "NO_IMAGE",
        "IMAGE_OTHER",
        "load",
        "unload",
    }
)

_STOPS_CUT: Final = _FINISH_REASONS_TRUNCATED | _STOP_REASONS_TRUNCATED
_STOPS_INTERRUPTED: Final = _FINISH_REASONS_INTERRUPTED | _STATUSES_UNFINISHED
#: Every word LIA reads the end of an answer from. Any other word is an interruption.
_KNOWN_STOPS: Final = (
    _STOPS_FINISHED | _STOPS_READ_ELSEWHERE | _STOPS_LEFT_AS_READ | _STOPS_CUT | _STOPS_INTERRUPTED
)

#: The unknown words this worker has already reported, each with its field.
_unknown_stops_said: set[tuple[str, str]] = set()


def _stop_words(metadata: Mapping[str, Any]) -> Iterator[tuple[str, str]]:
    """Each stop field that holds a word, with that word."""
    for field in _STOP_FIELDS:
        word = metadata.get(field)
        if isinstance(word, str) and word:
            yield field, word


def _reads_an_end_from(word: str) -> bool:
    """Whether LIA reads an end from this word: its own vocabulary, or its operator's.

    A compatible gateway may end EVERY answer on a word of its own, which no SDK declares:
    its operator names it (``LLM_FINISHED_STOP_WORDS``) and the word then ends a finished
    answer. LIA's own vocabulary is read first: a word it sorts keeps its meaning.
    """
    if word in _KNOWN_STOPS:
        return True
    declared = settings.llm_finished_stop_words
    # The validated setting is a list; its raw spelling would match by substring.
    return not isinstance(declared, str) and word in declared


def is_output_truncated(message: Any) -> bool:
    """Whether the provider itself reports the answer as cut, whatever cut it.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True on a spent output budget, a full context window, an interruption by the
        provider, or an end said in a word LIA does not know; False on every other
        stop, on missing or unusable metadata, and on anything that is not a message.
        A reply that says nothing of its end is read.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return False
    if any(word in _STOPS_CUT for _field, word in _stop_words(metadata)):
        return True
    return is_generation_interrupted(message) or _responses_api_says_truncated(metadata)


def is_generation_interrupted(message: Any) -> bool:
    """Whether the answer ended for a reason of the provider's own, known or not.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True when the provider says it interrupted the answer, when a Responses API
        answer never completed, and when the reply ended on a word LIA does not know
        (:func:`unknown_stop`): the answer is cut (:func:`is_output_truncated` is true
        too), no limit of the request is to blame, and the same request may be answered
        the next time.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return False
    if any(word in _STOPS_INTERRUPTED for _field, word in _stop_words(metadata)):
        return True
    status = metadata.get("status")
    if isinstance(status, str) and status in _STATUSES_UNFINISHED:
        return True
    return unknown_stop(message) is not None


def unknown_stop(message: Any) -> str | None:
    """The word a reply ended on, when LIA knows no such word.

    A provider that adds a way to end an answer says it in a word of its own, and an
    SDK upgrade is not needed for it to arrive. Each one is reported once per worker
    (``model_stop_word_unknown``), so whoever keeps the vocabulary learns it from a log
    line; the verdict never depends on that line.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        The word, cut to a log line's length; for a Responses API answer left
        incomplete, the reason nobody reads, or ``incomplete`` when it gives none.
        None when every end the reply names is a known one, and when it names none.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return None
    for field, word in _stop_words(metadata):
        if not _reads_an_end_from(word):
            return _said_once(field, word, metadata)
    if metadata.get("status") == "incomplete":
        reason = responses_incomplete_reason(metadata)
        if reason not in _INCOMPLETE_REASONS_READ:
            return _said_once("incomplete_details", reason or "incomplete", metadata)
    return None


def _said_once(field: str, word: str, metadata: Mapping[str, Any]) -> str:
    """Report an unknown word the first time this worker meets it; hand it over, bounded."""
    kept = word[:MODEL_STOP_WORD_LOG_MAX_CHARS]
    said = (field, kept)
    if said not in _unknown_stops_said and len(_unknown_stops_said) < MODEL_STOP_WORDS_SAID_MAX:
        _unknown_stops_said.add(said)
        logger.warning(
            "model_stop_word_unknown",
            field=field,
            word=kept,
            provider=_bounded_name(metadata.get("model_provider")),
            model=_bounded_name(metadata.get("model_name")),
        )
    return kept


def _bounded_name(value: object) -> str | None:
    """A provider or model identifier, fit for a log line; None when the reply names none."""
    return value[:MODEL_STOP_WORD_LOG_MAX_CHARS] if isinstance(value, str) and value else None


def names_an_end(message: Any) -> bool:
    """Whether a reply, or one chunk of a stream, says how the answer ended.

    A stream is judged on its end: a frame may carry a word that means « not finished
    yet », and only the last chunk that names an end says how the answer ended.

    Args:
        message: A message or a chunk — anything carrying ``response_metadata``.

    Returns:
        True when a stop field holds a word, or when the Responses API gives a status.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return False
    status = metadata.get("status")
    return any(True for _ in _stop_words(metadata)) or (isinstance(status, str) and bool(status))


def may_close_a_cut_call(message: Any) -> bool:
    """Whether the provider cut this reply and may have closed its last call itself.

    Every other provider sends a call as the text the model wrote, which its adapter reads
    to the end or refuses. Claude's API sends an object, whole in shape and cut in its
    values: run a call only when the stop reason is ``tool_use``, « even a closed block
    isn't safe to run » (strict tool use, read 2026-12-22).

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True on Claude's own verdict of a cut, and on a ``stop_reason`` LIA does not
        know: no call of that reply may be used.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return False
    stop = metadata.get("stop_reason")
    if not isinstance(stop, str) or not stop:
        return False
    return stop in _STOP_REASONS_TRUNCATED or not _reads_an_end_from(stop)


def is_turn_paused(message: Any) -> bool:
    """Whether the provider itself paused the turn this reply belongs to.

    Anthropic says ``stop_reason: "pause_turn"`` when a server-side tool's run
    took long: the reply is unfinished, and the turn continues once it is sent
    back as is. No other provider pauses a turn.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True on that explicit verdict only; False on every other stop, on
        missing metadata, and on anything that is not a message.
    """
    metadata = getattr(message, "response_metadata", None)
    return isinstance(metadata, dict) and metadata.get("stop_reason") == "pause_turn"


def is_schema_unmatched(message: Any) -> bool:
    """Whether the provider itself says the output it returns does not match the schema.

    Anthropic says ``stop_reason: "schema_enforcement_failed"`` on the models after
    Claude 5.5: the content is missing, cut or wrong, billed, and to be discarded
    whatever it looks like (structured outputs, read 2026-12-21).

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True on that explicit verdict only; False on every other stop, on
        missing metadata, and on anything that is not a message.
    """
    metadata = getattr(message, "response_metadata", None)
    return isinstance(metadata, dict) and metadata.get("stop_reason") == "schema_enforcement_failed"


def responses_incomplete_reason(response: Mapping[str, Any]) -> str | None:
    """Why the OpenAI Responses API left an answer incomplete, in its own word.

    Args:
        response: The API's response object, or the metadata copying it.

    Returns:
        ``max_output_tokens`` (a cut) or ``content_filter`` (a refusal, read by
        ``output_refusal``); None when the answer is not declared incomplete.
    """
    details = response.get("incomplete_details")
    if response.get("status") != "incomplete" or not isinstance(details, dict):
        return None
    reason = details.get("reason")
    return reason if isinstance(reason, str) else None


def _responses_api_says_truncated(response: Mapping[str, Any]) -> bool:
    """Whether the Responses API declares the answer cut at its output budget."""
    return responses_incomplete_reason(response) == "max_output_tokens"


def failed_parse_body(error: BaseException | None) -> Mapping[str, Any] | None:
    """The provider's response object behind a parse that failed INSIDE the call, or None.

    The OpenAI SDK parses a Pydantic schema itself on the two paths langchain-openai
    hands it one. The Responses API (outside streaming) fails on JSON that does not read
    before any message exists, and the adapter attaches the HTTP response to the
    exception: its body carries the provider's verdict.

    Args:
        error: What the model call raised.

    Returns:
        The response object; None on no response, and on a body that cannot be read.
    """
    response = getattr(error, "response", None)
    if not isinstance(response, httpx.Response):
        return None
    try:
        body = response.json()
    except ValueError, httpx.ResponseNotRead:  # not JSON, or never read: no verdict to read
        return None
    return body if isinstance(body, dict) else None


def is_failed_parse_truncated(error: BaseException) -> bool:
    """Whether a parse that failed INSIDE the provider call met an answer cut at its budget.

    Args:
        error: What the model call raised.

    Returns:
        True only on an explicit budget verdict: the Chat Completions parse says it with a
        type of its own, the Responses API in the object :func:`failed_parse_body` reads.
        False on any other failure. Doubt never invents a refusal.
    """
    if isinstance(error, openai.LengthFinishReasonError):
        return True
    body = failed_parse_body(error)
    return body is not None and _responses_api_says_truncated(body)


def is_failed_parse_interrupted(error: BaseException) -> bool:
    """Whether a parse that failed INSIDE the provider call met an answer that never ended.

    Args:
        error: What the model call raised.

    Returns:
        True when the response object the Responses API sent says so, as
        :func:`is_generation_interrupted` reads it on a message: a state that is no
        completed answer, or an ``incomplete`` one whose reason nobody reads. False on
        any other failure.
    """
    body = failed_parse_body(error)
    return body is not None and is_generation_interrupted(_Verdict(dict(body)))


class _Verdict:
    """What a response object says of its end, where no message carries it."""

    def __init__(self, response_metadata: dict[str, Any]) -> None:
        self.response_metadata = response_metadata


def raise_truncated(
    raw_message: Any, provider: str, schema_name: str, *, interrupted: bool = False
) -> NoReturn:
    """Refuse a payload the provider reports as cut — before any rescue shortens it.

    Args:
        raw_message: The raw ``AIMessage`` the provider returned.
        provider: Provider name (logging and error payload).
        schema_name: Target schema name.
        interrupted: The caller read an interruption where no message carries it
            (:func:`is_failed_parse_interrupted`).

    Raises:
        StructuredOutputTruncatedError: The answer met a limit the same request
            would meet again: nothing retries it.
        StructuredOutputError: The provider interrupted the answer: the retry
            wrapper may ask again, within its bound.
    """
    raw_text = coerce_content_to_text(getattr(raw_message, "content", None) or "")
    kept = raw_text[:STRUCTURED_OUTPUT_DIAGNOSTIC_MAX_CHARS] or None
    # A refusal, not a failure of the model: the provider cut its own output.
    # The panel of THIS exchange must say so, because the caller sees only an
    # exception (B8).
    from src.core.turn_verdicts import note_verdict

    interrupted = interrupted or is_generation_interrupted(raw_message)
    note_verdict("output_truncated", schema_name[:40])
    logger.warning(
        "structured_output_truncated",
        provider=provider,
        schema=schema_name,
        raw_chars=len(raw_text),
        interrupted=interrupted,
    )
    if interrupted:
        raise StructuredOutputError(
            f"Structured output for {schema_name} was interrupted by the provider",
            provider=provider,
            schema_name=schema_name,
            raw_output=kept,
        )
    raise StructuredOutputTruncatedError(
        f"Structured output for {schema_name} was cut by the provider "
        "(output budget spent, or context window full)",
        provider=provider,
        schema_name=schema_name,
        raw_output=kept,
    )
