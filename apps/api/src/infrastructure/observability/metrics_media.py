"""Prometheus metrics of the Media section (2026-11-26).

- ``media_tv_refreshes_total{country, outcome}``: each TV guide refresh, by
  country and how it ended (``domains/media/tv_ingestion.RefreshOutcome``:
  updated, not_modified, busy, download_failed, too_large, unreadable, empty,
  lost_claim, failed, cancelled). A rise of anything but ``updated`` /
  ``not_modified`` / ``busy`` / ``cancelled`` (a shutdown or a timeout during a
  refresh, released through) is a source the guide is no longer refreshed
  from; its last good generation keeps serving meanwhile.
- ``media_tmdb_requests_total{endpoint, outcome}``: each TMDB request, by its
  endpoint family (``movie``, ``discover``, ``genre``, ``search``,
  ``configuration``) and outcome (``ok``, ``unauthorized``, ``not_found``,
  ``rate_limited``, ``unavailable``, ``refused``, ``unreadable``, ``transport``).
  ``unauthorized`` is a missing or revoked instance key; ``rate_limited`` past the
  client's two waits is TMDB's backpressure reaching the cinema.
- ``media_tv_title_matches_total{outcome}``: each TV film the matching pass
  decided (``matched``, ``unmatched``), each pass stopped by a TMDB failure
  (``failed``, the titles left are tried at the next tick) and each tick the
  instance's TMDB connector did not serve (``skipped``: no key, or switched off).
- ``media_image_fetches_total{kind, outcome}``: each image the proxy fetched, by
  kind (``tmdb``, ``tv``; ``unknown`` for a reference it never issued) and outcome
  (``ok``, ``refused``, ``not_found``, ``too_large``, ``not_an_image``, ``failed``).
- ``media_ai_requests_total{feature, outcome}``: each click of the section's AI (lot H), by
  feature (``tonight``, ``search``, ``why``, ``translate``: ``media/ai/door.MediaAIFeature``)
  and outcome (``ok``: a model answered; ``held``: an answer already kept was served, nothing
  spent; ``empty``: nothing to ask about, no model asked; ``quota`` / ``paused``: the account's
  ceiling or the instance's day, no model asked; ``refused``: the request was refused before or
  without an answer; ``failed``: the model was asked and gave nothing usable; ``error``:
  something the click needed failed before any model was asked — a read, the store;
  ``abandoned``: the person left). A rise of ``failed`` is a slot letting the person down; a
  rise of ``error`` is the guide, TMDB or the database, never the slot.
- ``media_airing_alert_people_total{outcome}``: each opted-in account a tick of the airing
  alert served (lot I), by outcome (``served``: its kept films were read; ``outside_hours``:
  not its hours, looked at again later; ``nothing_kept``; ``guide_unread``: its country's guide
  could not be read; ``not_exact``: some of the guide's films are not identified yet, so
  nothing is told; ``switched_off``: the section is; ``opted_out``: the person turned the alert
  off since the page was listed; ``inactive``; ``error``). A guide never read or never exact
  shows here, never as silence.
- ``media_airing_alerts_total{outcome}``: each airing the alert set out to tell, by outcome
  (``delivered``: a channel the person finds later accepted it; ``failed``: claimed, none
  did — never sent again; ``claim_lost``: already told, or the person turned the alert off
  meanwhile).
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge

media_ai_receipt_rows = Gauge(
    "media_ai_receipt_rows",
    "Estimated retained Media AI receipt rows (exact before ANALYZE).",
    multiprocess_mode="mostrecent",
)
media_ai_receipt_bytes = Gauge(
    "media_ai_receipt_bytes",
    "Media AI receipt table and index bytes.",
    multiprocess_mode="mostrecent",
)

media_tv_refreshes_total = Counter(
    "media_tv_refreshes_total",
    "TV guide refreshes, by country and outcome.",
    ["country", "outcome"],
)

media_tmdb_requests_total = Counter(
    "media_tmdb_requests_total",
    "TMDB requests of the Media section, by endpoint family and outcome.",
    ["endpoint", "outcome"],
)

media_stream_jobs_total = Counter(
    "media_stream_jobs_total", "Owned Stream jobs by kind and final outcome.", ["kind", "outcome"]
)
media_stream_http_admissions_total = Counter(
    "media_stream_http_admissions_total",
    "Acknowledged global Stream HTTP attempt grants.",
    ["kind"],
)

media_tv_title_matches_total = Counter(
    "media_tv_title_matches_total",
    "TV films matched to a TMDB film, by outcome.",
    ["outcome"],
)

media_image_fetches_total = Counter(
    "media_image_fetches_total",
    "Images the Media proxy fetched, by kind and outcome.",
    ["kind", "outcome"],
)

media_ai_requests_total = Counter(
    "media_ai_requests_total",
    "Clicks of the Media section's AI, by feature and outcome.",
    ["feature", "outcome"],
)

media_airing_alert_people_total = Counter(
    "media_airing_alert_people_total",
    "Opted-in accounts a tick of the airing alert served, by outcome.",
    ["outcome"],
)

media_airing_alerts_total = Counter(
    "media_airing_alerts_total",
    "Airings of kept films the airing alert set out to tell, by outcome.",
    ["outcome"],
)
