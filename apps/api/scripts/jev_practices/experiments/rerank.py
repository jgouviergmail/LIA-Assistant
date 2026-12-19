"""Candidate usage: does a retrieved passage answer the person's question?

The knowledge spaces rank passages by embedding similarity alone (plus a small lexical
bonus). This experiment asks one request per (question, passage) couple — the vendor's
reranking recipe: each passage is judged on its own text, no request sees another — over the
passages a bench retrieved for each question.

The couples come from a retrieval bench built on 2026-12-18 on the repository's PUBLIC
documentation (37,852 passages cut as the spaces cut them, embedded by the spaces' own
client): 314 questions written by a model from one passage each, 60 questions on rare
identifiers, 60 everyday messages unrelated to the corpus. Questions and gold passages were
written BEFORE any wording below was tried; ``fresh`` is a second corpus (the public guides,
six languages) whose questions were written after the reading was frozen. The bench writes
the couples to ``.tmp/rag-bench/data/jev_pairs_<corpus>.jsonl``; without that file this
experiment has nothing to ask.

Three questions per request, the state billed once:

- ``answers`` and ``relevance`` are the shapes measured on thirty short couples on
  2026-12-15 (``appraisal.py``, variant ``passages``), unchanged;
- ``useful`` is a softer condition, for a passage that holds part of the answer.

Variants: ``pair`` (the 15 nearest passages, what production retrieves), ``pair_deep``
(ranks 16 to 30, calibration only: is a wider pool worth it), ``pair_lex`` (the passages a
lexical search would add to the 15 nearest: is a second road in worth it), ``titled`` (the
document's title added to the state, for questions that name their document), ``batch15`` and
``batch25`` (held out only: a question's whole candidate list in ONE request, two conditions
per passage — the shape the application's door takes natively, against one request per couple).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, noul, score

BENCH = Path("/app/.tmp/rag-bench/data")
NEAREST = 15

SPECS: dict[str, Spec] = {
    "answers": noul(
        "`passage` contains the answer to `question`.",
        true="The passage states the fact the question asks for.",
        false="The passage does not state it, even when it is about the same subject or comes "
        "from the same document.",
        rules=[UNTRUSTED],
    ),
    "useful": noul(
        "`passage` holds information that serves the answer to `question`.",
        true="The passage states the answer, a part of it, or a fact the answer needs.",
        false="The passage is about something else, or shares the subject without any fact "
        "that serves the answer.",
        rules=[UNTRUSTED],
    ),
    "relevance": score(
        "How much does `passage` help answer `question`?",
        [
            "Unrelated: another subject entirely.",
            "Same subject or document, but the fact asked is not there.",
            "Part of the answer, or the answer to a close variant of the question.",
            "It states the fact the question asks for.",
        ],
        rules=[UNTRUSTED],
    ),
}

#: The same questions when the state also names the document the passage was cut from.
TITLE_RULE = "`document_title` names the document `passage` was cut from."
TITLED_SPECS: dict[str, Spec] = {
    key: {
        **spec,
        "instructions": {
            "question": spec["instructions"]["question"],
            "rules": [*spec["instructions"]["rules"], TITLE_RULE],
        },
    }
    for key, spec in SPECS.items()
}


def _couples(corpus: str) -> list[dict[str, Any]]:
    path = BENCH / f"jev_pairs_{corpus}.jsonl"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def _trial(couple: dict[str, Any], variant: str, split: str) -> Trial:
    titled = variant == "titled"
    state: dict[str, Any] = {"question": couple["question"]}
    if titled:
        state["document_title"] = couple["title"]
    state["passage"] = couple["text"]
    return Trial(
        exp="rerank",
        case=f"{couple['qid']}|{couple['rank']:02d}",
        split=split,
        variant=variant,
        state=state,
        specs=TITLED_SPECS if titled else SPECS,
        gold={"gold": bool(couple["gold"])},
        meta={
            "qid": couple["qid"],
            "kind": couple["kind"],
            "lang": couple["lang"],
            "rank": couple["rank"],
            "cos": couple["cos"],
            "pid": couple["pid"],
        },
    )


#: Said in a request that holds every candidate: each question judges ONE passage.
ALONE_RULE = "Judge the passage the question names alone: the other passages are not evidence."


def _batch_trial(couples: list[dict[str, Any]], variant: str, split: str) -> Trial:
    """One request for a question's whole candidate list: two conditions per passage.

    The shape the application's door takes natively (one state, many questions, one bill),
    against the vendor's recipe of one request per couple: same questions, same passages.
    """
    first = couples[0]
    keys = [f"p{number:02d}" for number in range(1, len(couples) + 1)]
    specs: dict[str, Spec] = {}
    for key in keys:
        specs[f"answers_{key}"] = noul(
            f"`passages.{key}` contains the answer to `question`.",
            true="The passage states the fact the question asks for.",
            false="The passage does not state it, even when it is about the same subject or "
            "comes from the same document.",
            rules=[UNTRUSTED, ALONE_RULE],
        )
        specs[f"useful_{key}"] = noul(
            f"`passages.{key}` holds information that serves the answer to `question`.",
            true="The passage states the answer, a part of it, or a fact the answer needs.",
            false="The passage is about something else, or shares the subject without any fact "
            "that serves the answer.",
            rules=[UNTRUSTED, ALONE_RULE],
        )
    return Trial(
        exp="rerank",
        case=f"{first['qid']}|{variant}",
        split=split,
        variant=variant,
        state={
            "question": first["question"],
            "passages": {key: couple["text"] for key, couple in zip(keys, couples, strict=True)},
        },
        specs=specs,
        gold={key: bool(couple["gold"]) for key, couple in zip(keys, couples, strict=True)},
        meta={
            "qid": first["qid"],
            "kind": first["kind"],
            "lang": first["lang"],
            "pids": {key: couple["pid"] for key, couple in zip(keys, couples, strict=True)},
            "ranks": {key: couple["rank"] for key, couple in zip(keys, couples, strict=True)},
            "cos": {key: couple["cos"] for key, couple in zip(keys, couples, strict=True)},
        },
    )


async def trials() -> list[Trial]:
    """Every couple of the bench, under the variant its rank and its question's kind call for."""
    out: list[Trial] = []
    nearest: dict[str, list[dict[str, Any]]] = {}
    lexical: dict[str, list[dict[str, Any]]] = {}
    for couple in _couples("main"):
        split, rank, kind = couple["split"], int(couple["rank"]), couple["kind"]
        if couple.get("src") == "lex":
            out.append(_trial(couple, "pair_lex", split))
            if split == "holdout":
                lexical.setdefault(couple["qid"], []).append(couple)
        elif rank <= NEAREST:
            out.append(_trial(couple, "pair", split))
            if split == "holdout":
                nearest.setdefault(couple["qid"], []).append(couple)
            if kind == "anchored":
                out.append(_trial(couple, "titled", split))
        elif split == "calibration" and kind != "offtopic":
            out.append(_trial(couple, "pair_deep", split))
    for qid, couples in nearest.items():
        out.append(_batch_trial(couples, "batch15", "holdout"))
        out.append(_batch_trial([*couples, *lexical.get(qid, [])], "batch25", "holdout"))
    fresh_nearest: dict[str, list[dict[str, Any]]] = {}
    fresh_lexical: dict[str, list[dict[str, Any]]] = {}
    for couple in _couples("fresh"):
        if couple.get("src") == "lex":
            out.append(_trial(couple, "pair_lex", "fresh"))
            fresh_lexical.setdefault(couple["qid"], []).append(couple)
        elif int(couple["rank"]) <= NEAREST:
            out.append(_trial(couple, "pair", "fresh"))
            fresh_nearest.setdefault(couple["qid"], []).append(couple)
    for qid, couples in fresh_nearest.items():
        out.append(_batch_trial([*couples, *fresh_lexical.get(qid, [])], "batch25", "fresh"))
    return out
