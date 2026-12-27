"""Prometheus metrics for the post-response background extractions.

The response node schedules six fire-and-forget subsystems after every turn —
long-term memory, interests, open loops, personal journal, psyche and the
recurrence ledger — each behind its own chain of guards.

Until this module existed, the only way to know whether a given turn actually
fed any of them was to read the code: every skip was logged at ``debug`` level
and nothing aggregated the decisions. Two production defects survived precisely
because of that blind spot — external channels never feeding journals, and HITL
draft turns extracting nothing at all.

All metrics are best-effort: incrementing them must never break the response
node. Emission sites wrap the call in ``contextlib.suppress``.
"""

from __future__ import annotations

from typing import Final

from prometheus_client import Counter

from src.infrastructure.observability.series_at_zero import export_at_zero

# The label vocabulary of ``post_response_extraction_scheduled_total``. Not every
# kind emits every outcome — the guards genuinely differ; which kind emits which
# outcome is tabled next to the emission sites, in
# domains/agents/nodes/post_response_extractions.py.
KIND_MEMORY: Final[str] = "memory"
KIND_INTERESTS: Final[str] = "interests"
KIND_OPEN_LOOPS: Final[str] = "open_loops"
KIND_JOURNAL: Final[str] = "journal"
KIND_PSYCHE: Final[str] = "psyche"
KIND_RECURRENCE: Final[str] = "recurrence"

OUTCOME_SCHEDULED: Final[str] = "scheduled"
OUTCOME_AUTOMATED_SOURCE: Final[str] = "automated_source"
OUTCOME_USER_DISABLED: Final[str] = "user_disabled"
OUTCOME_FEATURE_DISABLED: Final[str] = "feature_disabled"
OUTCOME_TRIVIAL: Final[str] = "trivial"
OUTCOME_NO_USER: Final[str] = "no_user"
OUTCOME_NOT_APPLICABLE: Final[str] = "not_applicable"
OUTCOME_ERROR: Final[str] = "error"

post_response_extraction_scheduled_total = Counter(
    "post_response_extraction_scheduled_total",
    "Outcome of every post-response background extraction decision. A sustained "
    "'trivial', 'user_disabled' or 'no_user' share on a given kind means that "
    "subsystem is silently starving.",
    ["kind", "outcome"],
)
# RecurrenceLedgerSilent reads one pair as « nothing happened »: a series born with
# its first decision would read the same (ADR-119). A pair a kind never emits stays
# at zero, which is what it is.
export_at_zero(
    post_response_extraction_scheduled_total,
    kind=(KIND_MEMORY, KIND_INTERESTS, KIND_OPEN_LOOPS, KIND_JOURNAL, KIND_PSYCHE, KIND_RECURRENCE),
    outcome=(
        OUTCOME_SCHEDULED,
        OUTCOME_AUTOMATED_SOURCE,
        OUTCOME_USER_DISABLED,
        OUTCOME_FEATURE_DISABLED,
        OUTCOME_TRIVIAL,
        OUTCOME_NO_USER,
        OUTCOME_NOT_APPLICABLE,
        OUTCOME_ERROR,
    ),
)

extraction_action_rejected_total = Counter(
    "extraction_action_rejected_total",
    "Actions an extraction proposed and the pipeline refused to apply. A "
    "sustained 'delete_cap' share means a prompt is asking to destroy user "
    "data; 'blocked_interest' means the proactive engine keeps rediscovering "
    "a subject the user rejected.",
    ["kind", "reason"],
    # kind:   interests | memory
    # reason: delete_cap        — more deletions than one turn can justify
    #         blocked_interest  — the subject matches an interest the user blocked
)


# Lot 2-B6 (evolution program): consolidation effectiveness census. The merge
# job logged its per-pair decisions but nothing aggregated them — a dedup
# mechanism whose yield nobody can read cannot be judged (lot-0 doctrine:
# instrument before tuning; a third dedup layer is refused until this says so).
memory_consolidation_pairs_total = Counter(
    "memory_consolidation_pairs_total",
    "Near-duplicate memory pairs examined by the consolidation job, by outcome.",
    # merged | skipped_distinct | skipped_category | skipped_emotional | stale
    ["outcome"],
)

email_attachment_reads_total = Counter(
    "email_attachment_reads_total",
    "Outcome of every mail attachment the assistant was asked to read "
    "(get_email_attachment). 'route' is how it was read: 'text' (extracted, no model "
    "call), 'vision' (the vision slot, one paid call), 'none' (refused before any "
    "reading). 'outcome' is 'ok', or the refusal by name: 'unsupported' (a type nothing "
    "reads), 'too_large' (past the published bound), 'empty' (no text and not a scan), "
    "'skipped_quota' (a ceiling refusal), 'truncated' (the vision answer was cut — a "
    "refusal, ADR-275), 'failed' (the provider or the extractor failed). A rising "
    "'vision' share is the vision slot's bill; a rising 'failed' share names an "
    "extractor or a model that cannot read what people send.",
    ["route", "outcome"],
)

email_digest_cache_total = Counter(
    "email_digest_cache_total",
    "Outcome of every message handed to the e-mail digest step (ADR-287). "
    "'hit' costs nothing; 'computed' is one short model call, written to the cache; "
    "'failed' is a model refusal (the body is served instead, nothing invented); "
    "'skipped_quota' is a ceiling refusal; 'skipped_disabled' the operator switch; "
    "'skipped_empty' a message with no body. A rising 'failed' share names a model "
    "that cannot hold the schema; a 'computed' share that never falls names a cache "
    "that never hits.",
    ["result"],
)

image_prompt_enhancement_total = Counter(
    "image_prompt_enhancement_total",
    "Outcome of every image prompt handed to the optional enhancement step (ADR-315), "
    "for the accounts that turned it on. 'enhanced' is one short model call whose "
    "rewrite was sent to the image model; 'unchanged' a call that returned the request "
    "as it was; 'rejected' a rewrite discarded by the deterministic checks (empty, "
    "past the published bound, or a quoted text lost); 'failed' a model refusal or a "
    "truncated answer (ADR-275); 'skipped_quota' a ceiling refusal. Every outcome but "
    "'enhanced' sends the ORIGINAL prompt. A rising 'rejected' or 'failed' share names "
    "a model that cannot hold the rules; an 'unchanged' share that dominates names a "
    "prompt that no longer improves anything.",
    ["outcome"],
)
