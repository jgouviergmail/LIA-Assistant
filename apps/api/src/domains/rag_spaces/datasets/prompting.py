"""What the two calls of a transcription are told (ADR-284, ADR-309).

Two versioned prompts, read from the central store: the decision of a set's record type,
and the transcription of one document into it. Each keeps what every call of a set repeats
above the dynamic marker — the rules, and for a transcription the record type and what the
records serve — and the call's own data below it: the static part is the system message,
the same for every document of the set, so a provider that caches a prefix reads it once.

A repair is the same transcription asked again, with one more rule and, after the
document, the lines the check found missing.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from functools import lru_cache

from langchain_core.messages import BaseMessage

from src.core.prompt_layout import single_call_messages
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.rag_spaces.datasets.record_type import RecordType


@lru_cache(maxsize=1)
def scaffold_lines() -> dict[str, str]:
    """The one-line scaffolds a model reads around a dataset's own words, by key.

    Returns:
        ``{key: template}``, as ``document_dataset_lines.txt`` declares them: one reader
        for the transcription's messages and for what a writer is told of a dataset.
    """
    return dict(parse_prompt_sections(read_prompt_file("document_dataset_lines"), 2))


def type_messages(purpose: str, extracts: Sequence[tuple[int, str]]) -> list[BaseMessage]:
    """The messages that ask for a set's record type.

    Args:
        purpose: What the records will serve, in the words the request was made in.
        extracts: ``(whole size, opening)`` of the documents shown (``extracts_of``).

    Returns:
        The rules as the system message, the request and the extracts as the question.
    """
    header = scaffold_lines()["extract"]
    shown = "\n\n".join(f"{header.format(chars=chars)}\n{opening}" for chars, opening in extracts)
    return single_call_messages(
        read_prompt_file("document_dataset_type_prompt").format(purpose=purpose, extracts=shown)
    )


def _listed(missing: Sequence[tuple[int, str]]) -> str:
    """The lines a repair is asked about, after the document; nothing for a first pass."""
    if not missing:
        return ""
    lines = scaffold_lines()
    listed = "\n".join(
        lines["listed_line"].format(number=number, line=line) for number, line in missing
    )
    return f"\n\n{lines['missing_lines']}\n{listed}"


def transcription_messages(
    record_type: RecordType,
    purpose: str,
    document: str,
    missing: Sequence[tuple[int, str]] = (),
) -> list[BaseMessage]:
    """The messages that ask for one document's transcription, or for its repair.

    Args:
        record_type: The set's record type.
        purpose: What the records will serve.
        document: The text to transcribe: a document, or one window of a long one.
        missing: For a repair, the lines the check found missing, each with the number
            the answer names it by; none for a first pass.

    Returns:
        The rules, the record type and the purpose as the system message; the document,
        then the missing lines, as the question.
    """
    note = read_prompt_file("document_dataset_repair_note").strip() if missing else ""
    return single_call_messages(
        read_prompt_file("document_dataset_transcription_prompt").format(
            record_type=json.dumps(record_type.model_dump(), ensure_ascii=False, indent=1),
            purpose=purpose,
            repair_note=f"\n{note}\n" if note else "",
            document=document,
            missing_lines=_listed(missing),
        )
    )
