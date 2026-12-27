"""``export_at_zero`` creates every series of a vocabulary product, and only that."""

from __future__ import annotations

import pytest
from prometheus_client import CollectorRegistry, Counter, Histogram

from src.infrastructure.observability.series_at_zero import export_at_zero


def _series(registry: CollectorRegistry, name: str) -> dict[tuple[tuple[str, str], ...], float]:
    return {
        tuple(sorted(sample.labels.items())): sample.value
        for family in registry.collect()
        for sample in family.samples
        if sample.name == name
    }


@pytest.fixture
def registry() -> CollectorRegistry:
    return CollectorRegistry()


def test_every_pair_of_the_product_exists_at_zero(registry: CollectorRegistry) -> None:
    counter = Counter("probe_total", "probe", ["step", "outcome"], registry=registry)

    export_at_zero(counter, step=("sort", "brief"), outcome=("failed", "succeeded"))

    assert _series(registry, "probe_total") == {
        (("outcome", "failed"), ("step", "sort")): 0.0,
        (("outcome", "succeeded"), ("step", "sort")): 0.0,
        (("outcome", "failed"), ("step", "brief")): 0.0,
        (("outcome", "succeeded"), ("step", "brief")): 0.0,
    }


def test_an_existing_series_keeps_its_value(registry: CollectorRegistry) -> None:
    """A producer exporting each time it meets a label never resets a count."""
    counter = Counter("probe_total", "probe", ["outcome"], registry=registry)
    counter.labels(outcome="failed").inc(3)

    export_at_zero(counter, outcome=("failed", "succeeded"))

    assert _series(registry, "probe_total") == {
        (("outcome", "failed"),): 3.0,
        (("outcome", "succeeded"),): 0.0,
    }


def test_a_generator_vocabulary_is_read_once_per_product(registry: CollectorRegistry) -> None:
    """An iterator is materialised, so the second label still sees every value."""
    counter = Counter("probe_total", "probe", ["a", "b"], registry=registry)

    export_at_zero(counter, a=(v for v in ("x", "y")), b=(v for v in ("1", "2")))

    assert len(_series(registry, "probe_total")) == 4


def test_a_missing_label_is_refused_by_the_counter(registry: CollectorRegistry) -> None:
    """The counter's own contract stands: a vocabulary must name every label."""
    counter = Counter("probe_total", "probe", ["a", "b"], registry=registry)

    with pytest.raises(ValueError):
        export_at_zero(counter, a=("x",))


def test_a_histogram_exports_its_count_at_zero(registry: CollectorRegistry) -> None:
    """A rule dividing by a histogram's count needs that count before the first run."""
    histogram = Histogram("probe_seconds", "probe", ["job"], registry=registry, buckets=[1.0])

    export_at_zero(histogram, job=("sweep",))

    assert _series(registry, "probe_seconds_count") == {(("job", "sweep"),): 0.0}
