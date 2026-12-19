"""What a guarded tool argument is: the shipped Choice with ``other`` against a companion Noul.

The shipped question offers eight kinds, ``other`` among them. The companion shape asks
the seven real kinds alone, and a Noul whether the value is one of them at all. The
code's rule stays the code's (``ACCEPTED_VALUE_KINDS``): a value is refused only when
it is positively judged a kind its parameter does not accept.

Cases: the 2026-10-11 qualification's calibration split and its fresh independent
split (``scripts/jev_semantic``), with the product's own state shape.
"""

from __future__ import annotations

import json
from typing import Any

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, choice, noul

KNOWN_KINDS = (
    "a person's name, a postal address, a place, a web link, an email address, "
    "a phone number, or a date or time"
)


def companion_specs(shipped: Spec) -> dict[str, Spec]:
    """The seven real kinds, and whether the value is one of them."""
    kinds = {key: value for key, value in shipped["criteria"].items() if key != "other"}
    other = shipped["criteria"]["other"]
    return {
        "kind": choice(str(shipped["instructions"]["question"]), kinds, rules=[UNTRUSTED]),
        "known": noul(
            f"`value` itself is exactly one of these kinds: {KNOWN_KINDS}.",
            true="The whole value is one of these kinds.",
            false=other,
            rules=[UNTRUSTED],
        ),
    }


async def trials() -> list[Trial]:
    """Every d5 case of both splits, under the shipped and the companion shapes."""
    from scripts.jev_semantic.run_v2 import cases_for
    from src.domains.agents.prompts.prompt_loader import load_prompt
    from src.domains.agents.semantic.jev_value_kind import ACCEPTED_VALUE_KINDS

    shipped: Spec = json.loads(load_prompt("jev_parameter_kind_question", version="v1"))
    companion = companion_specs(shipped)
    out: list[Trial] = []
    for split, source in (("calibration", "calibration"), ("holdout", "independent")):
        for case in cases_for("d5", source, None):  # type: ignore[arg-type]
            parameter: Any = case.state["parameter"]
            common: dict[str, Any] = {
                "exp": "parameter_kind",
                "case": case.id,
                "split": split,
                "state": case.state,
                "gold": {
                    "fits": case.gold == "yes",
                    "accepted": sorted(ACCEPTED_VALUE_KINDS[parameter["semantic_type"]]),
                },
                "meta": {"lang": case.language, "family": case.family},
            }
            out.append(Trial(variant="current", specs={"selection": shipped}, **common))
            out.append(Trial(variant="companion", specs=companion, **common))
    return out
