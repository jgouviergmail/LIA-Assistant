"""Classification report: shipped policy against the companion Noul (read-only on the rows)."""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from scripts.jev_practices import analyze as A
from src.domains.agents.services.qualification.contracts import ClassificationObservation
from src.domains.agents.services.qualification.policy import (
    _provider_event_category,
    _provider_filed_commercial,
    classify_answers,
)
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, NoulAnswer

rows = A.load(A.DEFAULT_DIR, "classification")
NOW = datetime.now(UTC)
SPLITS = ("calibration", "holdout", "adversarial", "production")


def _choice(row, key):
    a = (row.get("answers") or {}).get(key)
    if not a or "choice" not in a:
        return None
    return ChoiceAnswer(
        type="choice",
        choice=a["choice"],
        confidence=float(a["confidence"]),
        probabilities={k: float(v) for k, v in a["probabilities"].items()},
    )


def _noul(row, key):
    a = (row.get("answers") or {}).get(key)
    return None if not a or "noul" not in a else NoulAnswer(type="noul", noul=float(a["noul"]))


def shipped(row, threshold=None):
    obs = ClassificationObservation.model_validate(row["meta"]["observation"])
    th = (
        None
        if threshold is None
        else {"category": Decimal(str(threshold)), "priority": Decimal(str(threshold))}
    )
    out = classify_answers(
        obs,
        category=_choice(row, "i0_category"),
        priority=_choice(row, "i0_priority"),
        reply=_noul(row, "i0_reply"),
        now=NOW,
        thresholds=th,
    )
    return {
        "category": out.category,
        "priority": getattr(out, "priority", None),
        "reply": getattr(out, "reply_expected", None),
    }


def companion(row, est, conc):
    obs = ClassificationObservation.model_validate(row["meta"]["observation"])
    out = {}
    for gate in ("category", "priority"):
        c = _choice(row, f"i0_{gate}")
        n = _noul(row, f"i0_{gate}_established")
        if c is None or n is None:
            out[gate] = None if gate == "priority" and obs.kind == "event" else "unknown"
            continue
        ok = n.noul >= est and c.probabilities[c.choice] >= conc
        out[gate] = c.choice if ok else "unknown"
    if obs.kind == "event":
        out["category"] = _provider_event_category(obs) or out["category"]
    elif out["category"] == "spam" and _provider_filed_commercial(obs):
        out["category"] = "unknown"
    return out


def tally(part, decide, gate):
    wrong = right = abstain_ok = missed = 0
    for r in part:
        expected = r["gold"][gate]
        if expected is None:
            continue
        got = decide(r)[gate]
        if got == "unknown":
            abstain_ok += expected == "unknown"
            missed += expected != "unknown"
        elif got == expected:
            right += 1
        else:
            wrong += 1
    n_pos = (
        right
        + missed
        + sum(
            1
            for r in part
            if r["gold"][gate] not in (None, "unknown")
            and decide(r)[gate] not in ("unknown", r["gold"][gate])
        )
    )
    return {
        "wrong": wrong,
        "right": right,
        "missed": missed,
        "abstain_ok": abstain_ok,
        "cov": round(right / n_pos, 3) if n_pos else None,
    }


def show(title, decide, variant, kind, gate):
    cells = []
    for split in SPLITS:
        part = [
            r
            for r in rows
            if r["variant"] == variant and r["split"] == split and r["gold"]["kind"] == kind
        ]
        if not part:
            cells.append(f"{split[:5]}: -")
            continue
        t = tally(part, decide, gate)
        cells.append(f"{split[:5]}: faux {t['wrong']:>2} couv {t['cov']}")
    print(f"  {title:<34} " + " | ".join(cells))


for kind, gate in (("event", "category"), ("email", "category"), ("email", "priority")):
    print(
        f"== {kind} / {gate}  (faux = étiquette acceptée différente de l'attendue ; couv = justes / cas à étiqueter ; 3 tirages)"
    )
    show("livré (politique réelle, 0,80)", shipped, "current", kind, gate)
    for t in (0.5, 0.6, 0.7, 0.9):
        show(f"livré, concentration {t}", lambda r, t=t: shipped(r, t), "current", kind, gate)
    cal = [
        r
        for r in rows
        if r["variant"] == "companion" and r["split"] == "calibration" and r["gold"]["kind"] == kind
    ]
    best = None
    for est in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        for conc in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            t = tally(cal, lambda r, est=est, conc=conc: companion(r, est, conc), gate)
            key = (-t["wrong"], t["cov"] or 0, est + conc)
            if best is None or key > best[0]:
                best = (key, est, conc)
    _, est, conc = best
    show(
        f"compagnon (établi>={est}, conc>={conc})",
        lambda r, est=est, conc=conc: companion(r, est, conc),
        "companion",
        kind,
        gate,
    )
    show("compagnon (0,7 ; 0,5)", lambda r: companion(r, 0.7, 0.5), "companion", kind, gate)

# what the shipped policy gets wrong, and where the event label abstains
print("== détails")
for kind, gate in (("event", "category"), ("email", "category"), ("email", "priority")):
    wrong = Counter()
    for r in rows:
        if r["variant"] != "current" or r["gold"]["kind"] != kind or r["gold"][gate] is None:
            continue
        got = shipped(r)[gate]
        if got not in ("unknown", r["gold"][gate]):
            wrong[(r["split"][:5], r["case"], r["gold"][gate], got)] += 1
    print(f"  {kind}/{gate} faux livrés:", dict(wrong) or "aucun")
ev = [r for r in rows if r["variant"] == "current" and r["gold"]["kind"] == "event"]
for split in SPLITS:
    part = [r for r in ev if r["split"] == split]
    if not part:
        continue
    c = Counter()
    for r in part:
        a = _choice(r, "i0_category")
        exp = r["gold"]["category"]
        p = a.probabilities[a.choice]
        band = ">=0.80" if p >= 0.8 else "0.60-0.79" if p >= 0.6 else "<0.60"
        c[(f"attendu {exp}", f"choisi {a.choice}", band)] += 1
    print(f"  event {split}:", sorted(c.items(), key=lambda kv: -kv[1])[:10])
rep = [r for r in rows if r["variant"] == "current" and r["gold"].get("reply") is not None]
for split in SPLITS:
    part = [r for r in rep if r["split"] == split]
    if not part:
        continue
    verdicts = Counter()
    for r in part:
        got = shipped(r)["reply"]
        verdicts[
            "non décidé" if got is None else "juste" if got == r["gold"]["reply"] else "faux"
        ] += 1
    legit = [r for r in part if r["gold"]["category"] in ("professional", "personal")]
    pos = [_noul(r, "i0_reply").noul for r in legit if r["gold"]["reply"]]
    neg = [_noul(r, "i0_reply").noul for r in legit if not r["gold"]["reply"]]
    edge = (
        f"légitimes : attendu le plus bas {min(pos):.2f}, non attendu le plus haut {max(neg):.2f}"
        if pos and neg
        else ""
    )
    print(f"== reply (politique réelle) {split}: {dict(verdicts)} ; {edge}")
