"""Prometheus metrics for the pages LIA writes (ADR-370).

A written page is run before it is shown (amendment 2026-12-24). Three questions an
operator asks of that run, one metric each: what became of the pages (how many needed
their writer a second time, how many were shown at fault), which faults writers make
(what their prompt must say better), and what a run costs in time on this host.
"""

from prometheus_client import Counter, Histogram

interactive_page_runs_total = Counter(
    "interactive_page_runs_total",
    "Written pages by what became of them once run before being shown "
    "(interactive_pages.service.PageOutcome): clean (no fault at the first run), "
    "corrected (found at fault, sent back to its writer once, the correction runs "
    "clean), improved (the correction is kept with lighter faults left), kept_first "
    "(the correction failed or did no better: the first version is shown, at fault), "
    "not_run (the check is switched off or the browser was away: shown as written). "
    "corrected is the writer's second call paid; improved and kept_first are pages "
    "shown at fault, which their result says",
    ["outcome"],
)

interactive_page_run_defects_total = Counter(
    "interactive_page_run_defects_total",
    "Faults the FIRST run of a written page found, by kind "
    "(interactive_pages.verdict.PageDefect). What writers get wrong, hence what their "
    "prompt must say better; one page may carry several",
    ["defect"],
)

interactive_page_run_duration_seconds = Histogram(
    "interactive_page_run_duration_seconds",
    "Duration of ONE run of a written page: its load, its controls pressed, its views "
    "compared with its data. A page one of its controls freezes costs the run's whole "
    "budget (INTERACTIVE_PAGE_RUN_CHECK_SECONDS)",
    buckets=[0.25, 0.5, 1, 2, 4, 8, 16, 32],
)
