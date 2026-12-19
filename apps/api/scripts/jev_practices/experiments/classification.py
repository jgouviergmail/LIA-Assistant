"""E-mail and appointment labels: the shipped questions against a companion Noul.

Five corpora, one item per request so that a neighbour never colours a label:

- the three shipped fixtures (``jev_classification_cases`` calibrates, ``_holdout`` is
  held out, ``_adversarial`` is its own split);
- the 2026-10-25 production-shaped corpus (raw provider payloads, turned into the
  observation production builds), its own split: the development counters show the
  appointment label abstaining two times out of three, which no fixture explains;
- ``fresh_alert``, when its file is there: forty production-shaped messages written on
  2026-12-18 AFTER a lower alert level was frozen as a candidate on jev-1.16.0
  (deceptive solicitations, the legitimate messages that resemble them, handling levels
  around a major incident). It chose nothing: the candidate is judged on it alone.

``current`` asks the versioned questions exactly as ``batches._batch`` builds them.
``companion`` follows the vendor's own advice against an abstention option: the same
Choice without ``unknown``, and a Noul saying whether the evidence establishes a label.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, noul, read_json

FIXTURES = Path("/app/tests/fixtures")
PRODUCTION_SHAPED = Path("/app/.tmp/jev-practices/corpora/production_shaped_corpus.json")
#: Kept with its record (docs/superpowers/qualification/jev-1-16-2026-12-18/), copied
#: beside the rows because the container does not mount ``docs/``.
FRESH_ALERT = Path("/app/.tmp/jev-practices/corpora/alert_fresh_corpus.json")

ESTABLISHED: dict[str, tuple[str, str, str]] = {
    "event_category": (
        "The appointment at `items.i0` has one explicit purpose, professional or personal, "
        "that its own title, description, participants or calendar facts establish.",
        "The evidence states an explicit work purpose or an explicit private-life purpose.",
        "The purpose is ambiguous or mixed, or the evidence is too thin: a participant name, "
        "a time of day or a location alone establishes nothing.",
    ),
    "email_category": (
        "The visible message in `items.i0.evidence` establishes one purpose for its "
        "recipient: a work matter, a private-life matter, unsolicited advertising or a "
        "deceptive solicitation.",
        "Its visible content is enough to name one of these purposes.",
        "The visible purpose is missing or conflicting, or work and private life remain "
        "inseparable.",
    ),
    "email_priority": (
        "The visible message in `items.i0.evidence` establishes how promptly its recipient "
        "must handle it.",
        "It states routine information, a time-sensitive obligation or a blocked workflow, "
        "or a severe incident happening now.",
        "It does not establish a handling level, its context conflicts, or it only "
        "describes a deceptive demand with no legitimate action.",
    ),
}
CLOSEST = "Choose the closest label. Whether the evidence is enough to tell is asked separately."


def _without_unknown(question: dict[str, Any]) -> dict[str, Any]:
    """The shipped Choice with its abstention removed, and no rule naming it."""
    instructions = dict(question["instructions"])
    kept = [rule for rule in instructions.get("rules", []) if "nknown" not in rule]
    instructions["rules"] = [*kept, CLOSEST]
    criteria = {key: value for key, value in question["criteria"].items() if key != "unknown"}
    return {**question, "instructions": instructions, "criteria": criteria}


def _companion(shipped: dict[str, Spec], kind: str) -> dict[str, Spec]:
    out: dict[str, Spec] = {}
    for gate in ("category", "priority"):
        key = f"i0_{gate}"
        if key not in shipped:
            continue
        question, true, false = ESTABLISHED[f"{kind}_{gate}"]
        out[key] = _without_unknown(shipped[key])
        out[f"i0_{gate}_established"] = noul(question, true=true, false=false, rules=[UNTRUSTED])
    return out


def _shaped_files() -> list[tuple[str, Path]]:
    """The production-shaped corpora kept beside the rows, each as its own split."""
    files = [("production", PRODUCTION_SHAPED)]
    if FRESH_ALERT.exists():
        files.append(("fresh_alert", FRESH_ALERT))
    return files


async def trials() -> list[Trial]:
    """Every item of the four corpora, under the shipped and the companion shapes."""
    from src.domains.agents.services.qualification.batches import _batch
    from src.domains.agents.services.qualification.publication import observation
    from src.infrastructure.llm.typesafe_client import encode_decision_request
    from tests.fixtures.classification_corpus import Corpus

    sources: list[tuple[str, Any, Any, str, dict[str, Any]]] = []
    for split, name in (
        ("calibration", "cases"),
        ("holdout", "holdout"),
        ("adversarial", "adversarial"),
    ):
        corpus = Corpus.read(FIXTURES / f"jev_classification_{name}.json")
        for case in corpus.items:
            gold = {
                "kind": case.kind,
                "category": case.expected_category,
                "priority": case.expected_priority,
                "reply": case.expected_reply,
            }
            sources.append(
                (split, case.observation(), corpus.reference_time, corpus.timezone, gold)
            )
    from datetime import datetime

    for split, path in _shaped_files():
        shaped = read_json(path)
        shaped_now = datetime.fromisoformat(shaped["reference_time"].replace("Z", "+00:00"))
        for item in shaped["items"]:
            value = observation(item["id"], item["raw"], kind=item["kind"])
            if value is None:
                continue
            gold = {
                "kind": item["kind"],
                "category": item["expected_category"],
                "priority": item.get("expected_priority"),
                "reply": None,
            }
            sources.append((split, value, shaped_now, shaped["timezone"], gold))

    out: list[Trial] = []
    for split, value, now, timezone, gold in sources:
        batch = _batch([value], model="jev-1.14.0", now=now, timezone=timezone)
        body = json.loads(encode_decision_request("jev-1.14.0", batch.state, batch.questions))
        shipped: dict[str, Spec] = body["questions"]
        common: dict[str, Any] = {
            "exp": "classification",
            "case": value.identity,
            "split": split,
            "state": batch.state,
            "gold": gold,
            "meta": {"observation": value.model_dump(mode="json")},
        }
        out.append(Trial(variant="current", specs=shipped, **common))
        out.append(Trial(variant="companion", specs=_companion(shipped, value.kind), **common))
    return out
