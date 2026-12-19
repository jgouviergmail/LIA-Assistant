"""The exchange read in four Scores: the shipped request of the psyche observation, replayed.

Two corpora, both asked with the state and the four questions the observation builds
(``domains/agents/services/jev_psyche_appraisal.py``):

- ``calibration``: the campaign's eighteen exchanges (``experiments/appraisal.py``), whose
  labels are folded onto the bands the observation compares;
- ``holdout``: the twelve exchanges written after the four questions were fixed
  (``scripts/psyche/appraisal_corpus.py``), labelled on those bands.

A dimension an exchange does not make plain is left unlabelled (``None``). The
production-door bench is ``scripts/psyche/measure_appraisal.py``; this experiment keeps
every distribution of several draws, so the same states answer under two model versions
(``run.py --model``).
"""

from __future__ import annotations

from typing import Any

from scripts.jev_practices.trial import Trial

DIMENSIONS = ("valence", "energy", "initiative", "quality")
#: The campaign's labels, on the bands the observation compares (0 to 2).
_CAMPAIGN_BANDS: dict[str, dict[str, int]] = {
    "valence": {"neg": 0, "neutral": 1, "pos": 2},
    "energy": {"low": 0, "mid": 1, "high": 2},
    "initiative": {"person": 0, "both": 1, "assistant": 2},
    "quality": {"low": 0, "mid": 1, "high": 2},
}


def campaign_bands(labels: dict[str, str | None]) -> dict[str, int | None]:
    """A campaign exchange's labels as bands; an unknown label is refused, never guessed.

    Args:
        labels: Dimension → the campaign's label, or None where the exchange is not plain.

    Returns:
        Dimension → band (0 to 2), or None.
    """
    return {
        dimension: None if label is None else _CAMPAIGN_BANDS[dimension][label]
        for dimension, label in labels.items()
    }


async def trials() -> list[Trial]:
    """Both corpora, under the four Scores the observation asks in one request."""
    from scripts.jev_practices.experiments.appraisal import EXCHANGES as CAMPAIGN
    from scripts.psyche.appraisal_corpus import EXCHANGES as HELD_OUT
    from src.domains.agents.services.jev_psyche_appraisal import (
        appraisal_questions,
        appraisal_state,
    )

    specs = {key: question.model_dump() for key, question in appraisal_questions().items()}

    def trial(case: str, split: str, lang: str, said: str, answered: str, bands: Any) -> Trial:
        return Trial(
            exp="psyche",
            case=case,
            split=split,
            variant="current",
            state=appraisal_state(said, answered),
            specs=specs,
            gold={"bands": bands},
            meta={"lang": lang},
        )

    out = [
        trial(
            f"x{index:02d}",
            "calibration",
            lang,
            said,
            answered,
            campaign_bands(
                {"valence": valence, "energy": energy, "initiative": led, "quality": quality}
            ),
        )
        for index, (lang, said, answered, valence, energy, led, quality, _emotions) in enumerate(
            CAMPAIGN
        )
    ]
    out += [
        trial(
            exchange.case_id,
            "holdout",
            exchange.lang,
            exchange.person_message,
            exchange.assistant_answer,
            dict(exchange.bands),
        )
        for exchange in HELD_OUT
    ]
    return out
