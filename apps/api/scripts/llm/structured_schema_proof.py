"""Every schema the structured-output door is given, SENT to each family that compiles it (LS-2).

A MEASUREMENT, never a gate (ADR-155): it calls real provider APIs on the instance's keys and
spends money, on the PROOF account alone (``scripts/proof_account.py``). Run it inside the API
container, which holds the keys (never printed)::

    docker exec -w /app lia-api-dev python -m scripts.llm.structured_schema_proof \\
        --models anthropic:<model>,openai:<model>,gemini:<model>,ollama:<model> \\
        --budget-eur 0.15 [--schemas Name,Name] [--dry-run] [--out /tmp/proof.jsonl]

``--schemas`` re-proves only the named schemas (class names), after a change moved them to
another path.

What it settles (ADR-306 amendment, 2026-11-25): whether each provider ACCEPTS the request
shape of each schema the census finds (``tests/unit/test_output_schema_census_guard.py``),
asked through the production door (``get_structured_output``) on that family's own path —
Claude's native JSON or its tool, OpenAI's strict ``json_schema`` or its plain function,
Gemini's function calling (the prompted JSON for a union of objects), Ollama's ``format``.
An answer or a cut answer say the shape was accepted. An answer the read refused is told
apart by WHAT the read refused (:func:`read_verdict`): a VALUE that broke a rule of the read —
a length, a range, a pattern, a validator — came back in the shape asked
(``content_refused``: the fault of this bench's own prompt, never of the request); a key left
out, a wrong type or an unreadable tag did not (``shape_broken``: a decoder that does not hold
the shape, which is what the proof is looking for on a permissive path); nothing readable at
all is ``no_answer``. A failed call (``call_failed``) says nothing of the shape, and two in a
row with nothing else mark the family unreachable. A ``form_rescued`` or ``form_refused``
outcome of the door's own census (``llm_structured_output_outcomes_total``) says the provider
refused the shape and the tolerant form had to answer (``shape_refused``). The answer is asked
short, and within the bounds the read enforces, which the prompt states for each schema
(:func:`prompt_for`): what is proven is the request, not the answer.

Before any call the run is SIZED: each request's input (the prompt and the schema as the
adapters send it) and its capped output, priced by the platform's tariffs. A run whose estimate
passes ``--budget-eur`` asks nothing; ``--dry-run`` only sizes. The spend is read from each
response's usage, and the run stops once it reaches the budget.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Final

from langchain_core.language_models import BaseChatModel
from prometheus_client import REGISTRY
from pydantic import BaseModel, TypeAdapter, ValidationError

from scripts.llm_families import Family, UsageCapture, named_families, prepare_bench
from scripts.proof_account import proof_user
from src.core.config import settings
from src.core.constants import MAIL_ANALYSIS_SORT_LLM_TYPE
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.prompt_layout import single_call_messages
from src.core.reasoning_intent import ReasoningIntent
from src.domains.agents.utils.token_utils import count_tokens
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputCallError,
    StructuredOutputError,
    StructuredOutputRefusedError,
    StructuredOutputTruncatedError,
)
from tests.unit.test_output_schema_census_guard import _census

#: The slot whose settings every family is asked on (only provider, model, level and the
#: output cap are replaced): the analysis' short structured answers.
SLOT: Final = MAIL_ANALYSIS_SORT_LLM_TYPE
NODE: Final = "structured_schema_proof"
#: What each answer may cost in output: enough to begin the shape, never to fill a long one.
OUTPUT_CAP: Final = 160
#: The adapters wrap a schema (a tool, a response format): its tokens, a little more.
ADAPTER_OVERHEAD: Final = 1.25
#: Asked short, yet valid where it can be: the first run (2026-11-25) asked for empty strings and
#: read seven accepted shapes as « no answer », each refused by a ``min_length`` of the read.
PROMPT: Final = (
    "This request tests the answer FORMAT only. Answer with the smallest valid example of the "
    "requested structure: one short word for each text, the fewest items each list allows, "
    "null where null is allowed, the smallest allowed number, the first allowed value of each "
    "choice."
)
#: The door's census outcomes that say a provider refused the request shape.
_REFUSED_SHAPE: Final = ("form_rescued", "form_refused")
#: The keywords of a JSON schema that bound a VALUE: what the read enforces and no shape says.
_BOUNDS: Final = (
    "minLength",
    "maxLength",
    "pattern",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minItems",
    "maxItems",
)
#: The refusals of a read that judge a VALUE — a length, a range, a pattern, a validator —,
#: the answer being in the shape asked. Any other refusal says the shape was not followed.
_VALUE_RULES: Final = frozenset(
    {
        "string_too_short",
        "string_too_long",
        "string_pattern_mismatch",
        "too_short",
        "too_long",
        "greater_than",
        "greater_than_equal",
        "less_than",
        "less_than_equal",
        "multiple_of",
        "value_error",
        "assertion_error",
    }
)
#: How much of a refusal's detail a row keeps.
_DETAIL_MAX_CHARS: Final = 400


@dataclass
class Row:
    """One schema asked of one family, and what became of the request."""

    family: str
    schema: str
    estimate_eur: float
    verdict: str = "not_asked"
    detail: str = ""
    cost_eur: float = 0.0


@dataclass
class Run:
    """Every row, and what the run spent."""

    rows: list[Row] = field(default_factory=list)

    @property
    def spent(self) -> float:
        return sum(row.cost_eur for row in self.rows)


def _schemas(only: frozenset[str] = frozenset()) -> dict[str, type[BaseModel]]:
    """Every schema the census finds the door is given, by its ``module:Name``.

    Args:
        only: Class names to keep; empty keeps every schema.

    Raises:
        SystemExit: A name in ``only`` is no schema of the census.
    """
    found = dict(sorted(_census().schemas.items()))
    if not only:
        return found
    unknown = sorted(only - {schema.__name__ for schema in found.values()})
    if unknown:
        raise SystemExit(f"not a schema of the census: {unknown}")
    return {name: schema for name, schema in found.items() if schema.__name__ in only}


def stated_bounds(schema: type[BaseModel]) -> list[str]:
    """Every bound the read enforces on a value, by the path of its field.

    Args:
        schema: The schema the door is given.

    Returns:
        One line per bounded field, in the schema's order (``lines[].text: minLength 3``).
    """
    root = TypeAdapter(schema).json_schema()
    definitions: Mapping[str, object] = root.get("$defs", {})
    lines: list[str] = []

    def walk(node: object, at: str, seen: frozenset[str]) -> None:
        if not isinstance(node, dict):
            return
        reference = node.get("$ref")
        if isinstance(reference, str):
            if reference not in seen:
                walk(definitions.get(reference.rsplit("/", 1)[-1]), at, seen | {reference})
            return
        bounds = [f"{keyword} {node[keyword]}" for keyword in _BOUNDS if keyword in node]
        if bounds and at:
            lines.append(f"{at}: {', '.join(bounds)}")
        for branch in node.get("anyOf", []):
            walk(branch, at, seen)
        for name, held in node.get("properties", {}).items():
            walk(held, f"{at}.{name}" if at else name, seen)
        walk(node.get("items"), f"{at}[]", seen)

    walk(root, "", frozenset())
    return lines


def prompt_for(schema: type[BaseModel]) -> str:
    """The proof's prompt for one schema: the plain one, and the bounds its answer must hold.

    A bound the read enforces is stated to whoever writes the value (ADR-184): several
    adapters move a bound out of the schema they send, or drop it.

    Args:
        schema: The schema the door is given.

    Returns:
        The prompt to ask this schema with.
    """
    bounds = stated_bounds(schema)
    if not bounds:
        return PROMPT
    stated = "\n".join(f"- {bound}" for bound in bounds)
    return f"{PROMPT} Every value stays within these bounds, which the reader enforces:\n{stated}"


def _validation(failed: BaseException) -> ValidationError | None:
    """The read's own refusal, wherever the door chained it."""
    seen: set[int] = set()
    current: BaseException | None = failed
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ValidationError):
            return current
        current = getattr(current, "original_error", None) or current.__cause__
    return None


def read_verdict(failed: StructuredOutputError) -> tuple[str, str]:
    """Why an answer was not read: its SHAPE was not the one asked, or a VALUE broke a rule.

    Args:
        failed: What the door raised for an answer it could not use.

    Returns:
        ``shape_broken`` when one refusal at least is about the structure (a key left out, a
        wrong type, an unknown tag), ``content_refused`` when every refusal judges a value
        (``_VALUE_RULES``), ``no_answer`` when the read refused nothing because nothing was
        readable; and the refusals' types and paths — never an input, never a message.
    """
    refused = _validation(failed)
    if refused is None:
        return "no_answer", type(failed.original_error or failed).__name__
    errors = refused.errors(include_url=False, include_context=False, include_input=False)
    named = sorted(
        {f"{error['type']} at {'.'.join(str(part) for part in error['loc'])}" for error in errors}
    )
    broken = any(error["type"] not in _VALUE_RULES for error in errors)
    return ("shape_broken" if broken else "content_refused"), "; ".join(named)[:_DETAIL_MAX_CHARS]


def _family_name(family: Family) -> str:
    provider, model, level = family
    return f"{provider}:{model}@{level}"


def _llm(family: Family) -> BaseChatModel:
    """The family on the slot's own settings, its output capped."""
    provider, model, level = family
    config = get_llm_config_for_agent(settings, SLOT).model_copy(
        update={
            "provider": provider,
            "model": model,
            "reasoning_effort": ReasoningIntent(level=level),
            "max_tokens": OUTPUT_CAP,
        }
    )
    return get_llm(SLOT, config_override=config)


def _estimate_eur(model: str, schema: type[BaseModel]) -> float:
    """What one request is expected to cost: its input sized, its output at the cap."""
    sent = json.dumps(schema.model_json_schema())
    tokens_in = int((count_tokens(prompt_for(schema)) + count_tokens(sent)) * ADAPTER_OVERHEAD)
    _usd, eur = get_cached_cost_usd_eur(model, tokens_in, OUTPUT_CAP)
    return eur


def _refusals(provider: str, schema_name: str) -> dict[str, float]:
    """The door's census of refused shapes for one provider and schema, as it stands now."""
    return {
        outcome: REGISTRY.get_sample_value(
            "llm_structured_output_outcomes_total",
            {"provider": provider, "schema": schema_name, "outcome": outcome},
        )
        or 0.0
        for outcome in _REFUSED_SHAPE
    }


async def _ask(
    row: Row, family: Family, llm: BaseChatModel, schema: type[BaseModel], user_id: str
) -> None:
    """Ask one schema of one family through the production door; file what the request met."""
    provider, model, _level = family
    before = _refusals(provider, schema.__name__)
    usage = UsageCapture()
    try:
        await get_structured_output(
            llm,
            single_call_messages(prompt_for(schema)),
            schema,
            provider,
            node_name=NODE,
            user_id=user_id,
            config={"callbacks": [usage]},
        )
        row.verdict = "accepted"
    except StructuredOutputTruncatedError:
        row.verdict, row.detail = "accepted", "cut at the output cap"
    except StructuredOutputRefusedError as refused:
        row.verdict, row.detail = "refused", f"HTTP {refused.status_code}"
    except StructuredOutputCallError as failed:
        row.verdict, row.detail = "call_failed", type(failed).__name__
    except StructuredOutputError as failed:
        # The provider answered: the shape was accepted. What the read refused says the rest.
        row.verdict, row.detail = read_verdict(failed)
    except Exception as failed:  # noqa: BLE001 - a measurement files every outcome by its type
        row.verdict, row.detail = "call_failed", type(failed).__name__
    after = _refusals(provider, schema.__name__)
    rescued = [outcome for outcome in _REFUSED_SHAPE if after[outcome] > before[outcome]]
    if rescued:
        row.verdict, row.detail = "shape_refused", ",".join(rescued)
    row.cost_eur = usage.priced(model).cost_eur


#: Call failures in a row, with no answer yet, after which a family is unreachable.
UNREACHABLE_AFTER: Final = 2


def _unreachable(rows: list[Row]) -> bool:
    """Whether a family's first rows all failed at the call: its server answers nothing.

    An answer that did not validate is an answer: only a failed CALL counts.
    """
    asked = [row for row in rows if row.verdict != "not_asked"]
    return (
        len(asked) >= UNREACHABLE_AFTER
        and all(row.verdict == "call_failed" for row in asked[:UNREACHABLE_AFTER])
        and not any(row.verdict != "call_failed" for row in asked)
    )


async def run(
    families: list[Family],
    budget_eur: float,
    dry_run: bool,
    out: Path | None = None,
    only: frozenset[str] = frozenset(),
) -> Run:
    """Size the whole run, then ask every schema of every family while the budget lasts.

    Each row is written to ``out`` (one JSON line) as soon as it is asked: a run stopped
    halfway keeps what it proved.

    Raises:
        SystemExit: The estimate passes the budget: nothing is asked.
    """
    # Every model registered before the first query, as the API does at boot.
    import_all_models()
    await prepare_bench()
    schemas = _schemas(only)
    result = Run()
    for family in families:
        for name, schema in schemas.items():
            result.rows.append(Row(_family_name(family), name, _estimate_eur(family[1], schema)))
    estimate = sum(row.estimate_eur for row in result.rows)
    print(f"{len(schemas)} schemas x {len(families)} families: estimate {estimate:.4f} EUR")
    if dry_run:
        return result
    if estimate > budget_eur:
        raise SystemExit(f"the estimate {estimate:.4f} EUR passes the budget {budget_eur} EUR")
    async with get_db_context() as db:
        user_id = str((await proof_user(db)).id)
    rows = iter(result.rows)
    for family in families:
        llm = _llm(family)
        asked: list[Row] = []
        for _name, schema in schemas.items():
            row = next(rows)
            if result.spent >= budget_eur:
                row.verdict = "not_asked_budget"
            elif _unreachable(asked):
                row.verdict = "not_asked_unreachable"
            else:
                await _ask(row, family, llm, schema, user_id)
                asked.append(row)
            print(f"{row.family} {row.schema}: {row.verdict} {row.detail}", flush=True)
            if out is not None:
                with out.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(asdict(row)) + "\n")
    return result


def _report(result: Run) -> None:
    by_family: dict[str, dict[str, int]] = {}
    for row in result.rows:
        counts = by_family.setdefault(row.family, {})
        counts[row.verdict] = counts.get(row.verdict, 0) + 1
    for family, counts in by_family.items():
        print(family, dict(sorted(counts.items())))
    for row in result.rows:
        if row.verdict not in ("accepted", "not_asked"):
            print(f"  {row.family} {row.schema}: {row.verdict} {row.detail}")
    print(f"spent {result.spent:.4f} EUR")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--models", required=True, help="provider:model[@level],...")
    parser.add_argument("--budget-eur", type=float, required=True)
    parser.add_argument("--dry-run", action="store_true", help="Size the run, ask nothing")
    parser.add_argument("--out", type=Path, help="Append every row, as it is asked (JSON lines)")
    parser.add_argument("--schemas", default="", help="Only these class names, comma-separated")
    args = parser.parse_args()
    only = frozenset(name.strip() for name in args.schemas.split(",") if name.strip())
    result = asyncio.run(
        run(named_families(args.models), args.budget_eur, args.dry_run, args.out, only)
    )
    _report(result)
    sys.exit(0)


if __name__ == "__main__":
    main()
