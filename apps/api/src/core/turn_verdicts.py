"""Passive, bounded correction facts; Prometheus and business decisions remain independent."""

from src.core.debug_observation import observe

VERDICT_KINDS: frozenset[str] = frozenset(
    {
        "reasoning_coerced",
        "parameter_clamped",
        "history_repaired",
        "output_truncated",
        "output_refused",
        "capability_refused",
        "quota_refused",
    }
)


def note_verdict(kind: str, detail: str | None = None) -> None:
    """Offer a declared correction only to the current visible invocation.

    Args:
        kind: A closed technical correction code.
        detail: A bounded technical label, never a person's or a model's words.
    """
    if kind in VERDICT_KINDS:
        observe("snapshot", kind, lambda: {"detail": detail})
