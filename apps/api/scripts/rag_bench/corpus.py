"""Free step: rebuild the bench corpora from the public documentation, cut as the spaces cut.

The documentation is read at the commit its questions were written from (``DOCS_COMMIT``,
through ``git archive``: the working tree's later edits never leak in), and cut by the
spaces' own splitter (``processing.split_into_passages``). A document past the spaces'
per-document passage limit is left out, as a space refuses it. Writes
``corpus_main.jsonl`` (``docs/``) and ``corpus_fresh.jsonl`` (the public guides, six
languages) under the bench's data directory. Runs on the host, where git is.

    python -m scripts.rag_bench.corpus [--commit 013cc1e5d]
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import structlog

from scripts.rag_bench.common import API_ROOT, CORPORA, DATA, DOCS_COMMIT, write_jsonl
from src.core.config import settings
from src.domains.rag_spaces.processing import split_into_passages

logger = structlog.get_logger(__name__)

REPOSITORY: Final = API_ROOT.parents[1]
_HEADING: Final = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
_FRENCH: Final = re.compile(
    r"\b(le|la|les|des|est|une|pour|dans|qui|pas|sur|avec|sont|cette|être)\b", re.IGNORECASE
)
_ENGLISH: Final = re.compile(
    r"\b(the|and|of|is|to|for|with|that|this|are|from|which|not|was|has)\b", re.IGNORECASE
)
#: Where a passage's start is looked for in its document: its first characters, behind the
#: previous passage's end by the overlap (and a margin).
_LOCATE_CHARS: Final = 80
_LOCATE_MARGIN: Final = 50
#: A passage keeps this much of its document's title and section.
_LABEL_CHARS: Final = 160
#: How much of a document the language is judged on.
_LANGUAGE_SAMPLE_CHARS: Final = 20_000


@dataclass(frozen=True, slots=True)
class CorpusSource:
    """Where a corpus's documents are, and whether their file name carries the language."""

    root: str
    pattern: str
    hinted: bool


SOURCES: Final = {
    "main": CorpusSource("docs", "**/*.md", hinted=False),
    "fresh": CorpusSource("apps/web/src/data/guides", "*.md", hinted=True),
}


def language_of(text: str, hint: str | None) -> str:
    """A document's language: its file name's when it says, else the commoner of fr and en.

    Args:
        text: The document (or its opening).
        hint: The language its file name carries (``how.fr.md``), if any.

    Returns:
        A language code, or ``other`` when too few common words say either.
    """
    if hint:
        return hint
    french, english = len(_FRENCH.findall(text)), len(_ENGLISH.findall(text))
    if french + english < 5:
        return "other"
    return "fr" if french > english else "en"


def passages_of(
    text: str, doc_id: str, hint: str | None, *, max_passages: int
) -> list[dict[str, Any]]:
    """A document's passages as the spaces store them, each with its title and section.

    Args:
        text: The document.
        doc_id: Its path in the repository.
        hint: The language its file name carries, if any.
        max_passages: The spaces' per-document limit: past it, the document is left out.

    Returns:
        The passages in reading order; none for an empty or refused document.
    """
    chunks = split_into_passages(text)
    if not chunks or len(chunks) > max_passages:
        return []
    headings = [(match.start(), match.group(2)) for match in _HEADING.finditer(text)]
    title = next((name for _, name in headings), Path(doc_id).stem)
    language = language_of(text[:_LANGUAGE_SAMPLE_CHARS], hint)
    overlap = settings.rag_spaces_chunk_overlap
    rows: list[dict[str, Any]] = []
    cursor = 0
    for index, chunk in enumerate(chunks):
        found = text.find(chunk[:_LOCATE_CHARS], max(0, cursor - overlap - _LOCATE_MARGIN))
        offset = found if found >= 0 else cursor
        cursor = offset + max(1, len(chunk) - overlap)
        section = next((name for start, name in reversed(headings) if start <= offset), title)
        rows.append(
            {
                "id": f"{doc_id}#{index}",
                "doc": doc_id,
                "title": title[:_LABEL_CHARS],
                "section": section[:_LABEL_CHARS],
                "idx": index,
                "total": len(chunks),
                "lang": language,
                "text": chunk,
            }
        )
    return rows


def export_documentation(commit: str, target: Path) -> None:
    """Extract the corpora's sources at ``commit`` under ``target`` (nothing else is read).

    Args:
        commit: The commit to read.
        target: An empty directory.

    Raises:
        subprocess.CalledProcessError: git refused (an unknown commit).
    """
    archive = subprocess.run(
        ["git", "-C", str(REPOSITORY), "archive", "--format=tar", commit, "--"]
        + [source.root for source in SOURCES.values()],
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")


def build(
    root: Path, source: CorpusSource, *, max_passages: int
) -> tuple[list[dict[str, Any]], int]:
    """Every passage of a corpus's documents under ``root``, and how many were left out."""
    rows: list[dict[str, Any]] = []
    left_out = 0
    for path in sorted((root / source.root).glob(source.pattern)):
        hint = path.suffixes[-2].lstrip(".") if source.hinted and len(path.suffixes) >= 2 else None
        found = passages_of(
            path.read_text(encoding="utf-8", errors="replace"),
            path.relative_to(root).as_posix(),
            hint,
            max_passages=max_passages,
        )
        left_out += not found
        rows.extend(found)
    return rows, left_out


def main(argv: list[str] | None = None) -> int:
    """Rebuild the corpora and log their counts.

    Args:
        argv: The arguments, the process's own when None.

    Returns:
        The exit status.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--commit", default=DOCS_COMMIT, help="the documentation's commit")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        export_documentation(args.commit, root)
        for corpus in CORPORA:
            rows, left_out = build(
                root, SOURCES[corpus], max_passages=settings.rag_spaces_max_chunks_per_document
            )
            write_jsonl(DATA / f"corpus_{corpus}.jsonl", rows)
            logger.info(
                "rag_bench_corpus_built",
                corpus=corpus,
                commit=args.commit,
                documents=len({row["doc"] for row in rows}),
                left_out=left_out,
                passages=len(rows),
                languages=dict(Counter(str(row["lang"]) for row in rows).most_common()),
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
