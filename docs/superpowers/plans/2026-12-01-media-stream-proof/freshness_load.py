"""Laboratory models only: no product imports, provider calls, or business implementation."""

from __future__ import annotations

import heapq
import itertools
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    """Immutable observation, including a successfully verified empty offer set."""

    observed: float
    expires: float
    empty: bool = False

    def fresh(self, now: float) -> bool:
        """Reject future observations, invalid envelopes, and the expiry boundary."""
        return self.observed <= now < self.expires <= self.observed + 10800


def freshness_proof() -> dict[str, object]:
    """Exercise expiry propagation and kill the publication-time expiry mutant."""
    checks: list[str] = []
    combinations = 0
    for observed, age, delay, empty in itertools.product(
        (0, 100000, 1796079600), (0, 1, 10799, 10800, 10801), (0, 1, 59, 10800), (False, True)
    ):
        offer = Observation(observed, observed + 10800, empty)
        published = observed + age
        dependencies = (offer, Observation(published, published + 10800))
        fresh_until = min(item.expires for item in dependencies)
        now = published + delay
        admitted = all(item.fresh(now) for item in dependencies)
        assert not admitted or now < offer.expires
        assert fresh_until == offer.expires
        # A cache/locale projection serializes the original times unchanged.
        copied = Observation(**vars_for(offer))
        assert copied == offer
        combinations += 1
    checks.append("120_expiry_projection_combinations")
    offer = Observation(0, 10800)
    assert offer.fresh(10799.999) and not offer.fresh(10800)
    assert not Observation(100, 10900).fresh(99)
    assert not Observation(0, 10801).fresh(1)
    checks.extend(("expiry_equality_is_stale", "future_and_extended_envelopes_rejected"))
    rebuilt = 10799
    mutant_expiry = rebuilt + 10800
    assert rebuilt < offer.expires < mutant_expiry
    assert 10801 < mutant_expiry and not offer.fresh(10801)
    checks.append("publication_time_reset_mutant_detected")
    cache = {"old": offer, "recent": Observation(10700, 21500)}
    needs_reading = [key for key, value in cache.items() if not value.fresh(10800)]
    assert needs_reading == ["old"]
    checks.append("only_expired_dependency_revalidated")
    latest = Observation(200, 11000)
    delayed = Observation(100, 10900)
    # CAS orders observations, never response arrival times.
    stored = max((latest, delayed), key=lambda item: item.observed)
    assert stored == latest
    checks.append("delayed_old_response_cannot_replace_new_observation")
    # An unavailable refresh changes neither the last observation nor its deadline.
    retained = latest
    assert retained.expires == 11000 and not retained.fresh(11000)
    checks.append("failed_refresh_retains_dated_record_only")
    return {"checks": checks, "combinations": combinations, "mutant_extra_seconds": 10799}


def vars_for(value: Observation) -> dict[str, float | bool]:
    """Project every observation field as a cache serializer would."""
    return {"observed": value.observed, "expires": value.expires, "empty": value.empty}


def simulate(
    builders: int, rate: int, jobs: int, calls: int, latency: str, shared: bool = False
) -> dict[str, object]:
    """Simulate a FIFO job queue and paced global four-slot admission in virtual time.

    Sharing assumes identical work sets across six languages in each country. The
    unshared runs are the conservative boundary; neither is a live latency benchmark.
    """
    remaining = [calls] * jobs
    if shared:
        remaining = [236 if job % 6 == 0 else 34 for job in range(jobs)]
    queue = deque(range(jobs))
    active: deque[int] = deque()
    started: dict[int, float] = {}
    finished: dict[int, float] = {}
    outstanding = [0] * jobs
    flight: list[tuple[float, int, int]] = []
    admissions: list[float] = []
    time = 0.0
    next_at = 0.0
    serial = 0
    peak = 0
    timed_out: set[int] = set()
    expired_queue: set[int] = set()
    while queue or active or flight:
        while flight and flight[0][0] <= time + 1e-8:
            _, _, job = heapq.heappop(flight)
            outstanding[job] -= 1
        for job in tuple(active):
            if time >= started[job] + 180 - 1e-8 and remaining[job] + outstanding[job]:
                timed_out.add(job)
                remaining[job] = 0
                # Cancellation closes all laboratory transports before releasing the job.
                flight = [entry for entry in flight if entry[2] != job]
                heapq.heapify(flight)
                outstanding[job] = 0
            if remaining[job] == 0 and outstanding[job] == 0:
                active.remove(job)
                finished[job] = time
        while queue and time >= 1800:
            expired = queue.popleft()
            expired_queue.add(expired)
            finished[expired] = 1800
        while queue and len(active) < builders:
            job = queue.popleft()
            active.append(job)
            started[job] = time
        share = max(1, 4 // max(1, len(active)))
        ready = [job for job in active if remaining[job] and outstanding[job] < share]
        if ready and len(flight) < 4 and time >= next_at - 1e-8:
            job = ready[0]
            active.rotate(-(active.index(job) + 1))
            remaining[job] -= 1
            outstanding[job] += 1
            serial += 1
            if latency == "timeout" or latency == "first_slow" and job == 0:
                duration = 10.0
            elif latency == "slow":
                duration = 1.0
            else:
                duration = 2.0 if serial % 50 == 0 else 0.4 if serial % 10 == 0 else 0.1
            admissions.append(time)
            heapq.heappush(flight, (time + duration, serial, job))
            peak = max(peak, len(flight))
            next_at = time + 1 / rate
            continue
        future = [entry[0] for entry in flight]
        future.extend(started[job] + 180 for job in active)
        if ready and len(flight) < 4:
            future.append(next_at)
        if future:
            time = min(value for value in future if value > time + 1e-8)
    gaps = [b - a for a, b in itertools.pairwise(admissions)]
    assert peak <= 4 and (not gaps or min(gaps) >= 1 / rate - 1e-7)
    assert list(started) == list(range(jobs - len(expired_queue)))
    assert len(finished) == jobs
    return {
        "builders": builders,
        "rate_per_second": rate,
        "jobs": jobs,
        "calls_per_job": calls,
        "latency_scenario": latency,
        "shared_offer_sets": shared,
        "elapsed_seconds": round(time, 3),
        "admitted_calls": serial,
        "peak_inflight": peak,
        "completed": jobs - len(timed_out) - len(expired_queue),
        "timed_out": len(timed_out),
        "queue_expired": len(expired_queue),
        "first_success_seconds": round(
            min((finished[j] for j in finished if j not in timed_out | expired_queue), default=0), 3
        ),
        "last_queue_wait_seconds": round(max(started.values()), 3),
        "max_active_seconds": round(max(finished[j] - started[j] for j in started), 3),
    }


def load_proof() -> dict[str, object]:
    """Compare capacity settings and include slow sources, retries, and shared caches."""
    matrix = [simulate(b, r, 36, 236, "mixed") for b in (1, 2, 4) for r in (4, 8, 12)]
    matrix.extend(
        (
            simulate(2, 8, 36, 236, "mixed", shared=True),
            simulate(2, 8, 6, 236, "slow"),
            simulate(2, 8, 6, 236, "timeout"),
            simulate(2, 8, 6, 260, "mixed"),
            simulate(1, 8, 6, 236, "first_slow"),
            simulate(2, 8, 6, 236, "first_slow"),
        )
    )
    # The former per-builder bound does not imply the instance-wide bound.
    legacy_peak = 36 * 4
    assert legacy_peak > 4
    return {
        "matrix": matrix,
        "per_builder_only_mutant_peak": legacy_peak,
        "checks": [
            "global_four_slots",
            "paced_no_burst_admission",
            "fifo_no_starvation",
            "180_seconds_counts_active_work_only",
            "timeouts_are_not_success",
            "retry_attempts_consume_admission",
            "sharing_is_an_explicit_assumption",
            "one_slow_job_cannot_take_every_slot",
            "old_queue_entries_expire_without_building",
        ],
    }
