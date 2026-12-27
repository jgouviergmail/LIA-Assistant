"""The retrieval bench's places, files and spend ledger.

The bench replays the knowledge spaces' retrieval on the repository's PUBLIC documentation,
as frozen on 2026-12-18 (plan ``docs/superpowers/plans/2026-12-18-rag-espaces-plan.md``,
lot 5a). Its questions and gold live in the repository (``data/``); what it builds or
buys (corpora, vectors, couples) goes under ``apps/api/.tmp/rag-bench/data/``, outside git.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final

API_ROOT: Final = Path(__file__).resolve().parents[2]
DATA: Final = API_ROOT / ".tmp" / "rag-bench" / "data"
FROZEN: Final = Path(__file__).resolve().parent / "data"
QUESTIONS_FILE: Final = FROZEN / "questions_2026_12_18.jsonl"
GOLD_FILE: Final = FROZEN / "gold_2026_12_18.json"
LEDGER_FILE: Final = DATA / "spend_usd.json"
#: The corpora: ``main`` the documentation, ``fresh`` the public guides in six languages,
#: whose questions were written after the reading was frozen.
CORPORA: Final = ("main", "fresh")
#: The commit whose documentation the questions were written from.
DOCS_COMMIT: Final = "013cc1e5d"
#: How a couple's rank says the road its passage came by, in the bench's files and in the
#: rows kept from them: its place among the admitted passages, past the first base its
#: place among the lexical candidates, past the second its place among the document ones.
#: A file format of the bench: the product declares a candidate's road
#: (``jev_rerank.CandidateRoad``) and infers none from a rank.
LEXICAL_RANK_BASE: Final = 100
DOCUMENT_RANK_BASE: Final = 200


def road_of(rank: int) -> tuple[str, int]:
    """The road a couple's rank says, and the passage's place on it.

    Args:
        rank: A rank as the bench's files hold it.

    Returns:
        ``(road, place)``, the road by the product's own name (``CandidateRoad``).
    """
    if rank > DOCUMENT_RANK_BASE:
        return "document", rank - DOCUMENT_RANK_BASE
    if rank > LEXICAL_RANK_BASE:
        return "lexical", rank - LEXICAL_RANK_BASE
    return "admitted", rank


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """The rows of a JSON-lines file, empty when it does not exist."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    """Write JSON lines, LF-terminated, the whole file at once."""
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def questions_of(corpus: str) -> list[dict[str, Any]]:
    """A corpus's frozen questions, in the order their vectors were computed."""
    return [row for row in read_jsonl(QUESTIONS_FILE) if row["corpus"] == corpus]


def gold_of(corpus: str) -> dict[str, list[str]]:
    """A corpus's frozen gold: each question's right passages (none for an off-topic one)."""
    gold: dict[str, dict[str, list[str]]] = json.loads(GOLD_FILE.read_text(encoding="utf-8"))
    return gold[corpus]


class SpendLedger:
    """What the paid steps spend, in US dollars, against the ceiling a run was given.

    The ceiling bounds ONE run (``--ceiling-usd``, required by every paid step); the file
    keeps the bench's cumulative spend by step, read again before every use so two steps
    running at once never erase each other's lines.
    """

    def __init__(self, ceiling_usd: float, path: Path = LEDGER_FILE) -> None:
        """Open the ledger of a run.

        Args:
            ceiling_usd: The most this run may spend.
            path: The cumulative ledger.

        Raises:
            ValueError: A ceiling that is not positive.
        """
        if ceiling_usd <= 0:
            raise ValueError("a paid step needs a positive ceiling")
        self.ceiling_usd = ceiling_usd
        self.spent_usd = 0.0
        self._path = path

    def allows(self, upcoming_usd: float) -> bool:
        """Whether a call costing ``upcoming_usd`` still fits under this run's ceiling."""
        return self.spent_usd + upcoming_usd <= self.ceiling_usd

    def record(self, step: str, usd: float) -> None:
        """Add a call's cost to this run and to the cumulative ledger."""
        self.spent_usd += usd
        steps: dict[str, float] = (
            json.loads(self._path.read_text(encoding="utf-8")) if self._path.exists() else {}
        )
        steps[step] = steps.get(step, 0.0) + usd
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_bytes((json.dumps(steps, indent=1) + "\n").encode("utf-8"))
