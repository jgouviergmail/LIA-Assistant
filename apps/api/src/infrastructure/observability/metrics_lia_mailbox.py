"""Prometheus metrics of LIA's own mailbox (spec 2026-12-23, §12).

Labels are closed vocabularies — an outcome, a verdict, a reason code — never a person,
an address or a word of an e-mail.

The sweep:

- ``lia_mailbox_sweep_passes_total{outcome}``: each tick of the sweep, by how it ended —
  ``completed`` (it ran to its end, whatever it found), ``off`` (the capability is switched
  off: nobody was served, or no one after the switch) or ``failed`` (it broke on a defect).
  A sweep that stalls counts neither ``completed`` nor ``off``: the alert reads that.
- ``lia_mailbox_sweeps_total{outcome}``: each mailbox a sweep served, by what came of it —
  ``read`` (an arrival recorded or moved), ``idle`` (nothing new), ``unavailable`` (no
  active connector, or its token refused: the connector waits for its reconnection),
  ``unverified`` (the account has no verified address: nobody to answer), ``no_position``
  (the connector holds no readable position: reconnect it), ``failed`` (the provider
  refused the read, or a defect: read the sweep's logs).
- ``lia_mailbox_arrivals_total{verdict, reason}``: each e-mail recorded, by whose it is
  (``person``, ``other_sender``, ``unproven``, ``automatic``) and why it runs no turn
  (``none`` for the person's own). One ``no_google_block``, ``unknown_block_header`` or
  ``unreadable_stamp`` means the provider wrote its verdict another way than measured.
- ``lia_mailbox_reads_total{outcome}``: each read of one arrival — ``read``, ``gone``
  (deleted since it was listed) or ``failed`` (left for the next sweep).
- ``lia_mailbox_trash_total{outcome}``: each e-mail set aside that a sweep went to move —
  ``moved``, ``gone`` (deleted for good meanwhile) or ``failed`` (tried again).

A pass's duration is the scheduler's own, like every job's:
``background_job_duration_seconds{job_name}`` and ``background_job_errors_total{job_name}``.

The answers:

- ``lia_mailbox_settled_total{status, reason}``: each e-mail of the person's the answering
  step closed, by its row's status (``answered``, ``asked``, ``refused``, ``failed``,
  ``discarded``) and why (``none`` for a reply that left). The row keeps an engine's own
  error code; the counter files every such code under ``turn_failed``.
- ``lia_mailbox_answer_delay_seconds``: from an e-mail's arrival in the mailbox to LIA's
  reply leaving — an answer or a question. The five-minute target is this measure.

What leaves:

- ``lia_mailbox_sent_total{kind, result}``: each send the one door decided, by why LIA
  wrote (``answer``, ``question``, ``notification``, ``tool``, ``notice``) and what came of
  it — ``sent``, or the door's refusal (``switched_off``, ``not_connected``,
  ``owner_address_unverified``, ``same_address``, ``daily_cap``, ``provider``, ``unknown``:
  it may have left).
"""

from __future__ import annotations

from typing import Final

from prometheus_client import Counter, Histogram

#: What an arrival that is the person's own, or an e-mail that was answered, carries as
#: its reason.
REASON_NONE: Final[str] = "none"
#: What the counter files a turn's own failure under, whatever code its engine gave.
REASON_TURN_FAILED: Final[str] = "turn_failed"
#: What the counter files an e-mail that left under.
RESULT_SENT: Final[str] = "sent"

READ: Final[str] = "read"
GONE: Final[str] = "gone"
FAILED: Final[str] = "failed"
MOVED: Final[str] = "moved"

lia_mailbox_sweep_passes_total = Counter(
    "lia_mailbox_sweep_passes_total",
    "Ticks of the sweep of LIA's own mailbox, by how they ended.",
    ["outcome"],
)

lia_mailbox_sweeps_total = Counter(
    "lia_mailbox_sweeps_total",
    "Mailboxes a sweep of LIA's own mailbox served, by what came of it.",
    ["outcome"],
)

lia_mailbox_arrivals_total = Counter(
    "lia_mailbox_arrivals_total",
    "E-mails recorded from LIA's own mailbox, by whose they are and why they run no turn.",
    ["verdict", "reason"],
)

lia_mailbox_reads_total = Counter(
    "lia_mailbox_reads_total",
    "Reads of one arrival of LIA's own mailbox, by outcome.",
    ["outcome"],
)

lia_mailbox_trash_total = Counter(
    "lia_mailbox_trash_total",
    "E-mails set aside that a sweep went to move to the mailbox's trash, by outcome.",
    ["outcome"],
)

lia_mailbox_settled_total = Counter(
    "lia_mailbox_settled_total",
    "E-mails of the person's the answering step closed, by status and reason.",
    ["status", "reason"],
)

# From seconds to a day: an e-mail waits for the next sweep, then for its turn — and, past
# the hour's ceiling or behind a busy account, for much longer.
lia_mailbox_answer_delay_seconds = Histogram(
    "lia_mailbox_answer_delay_seconds",
    "From an e-mail's arrival in LIA's own mailbox to LIA's reply leaving, in seconds.",
    buckets=[30, 60, 120, 180, 300, 450, 600, 900, 1800, 3600, 7200, 21600, 86400],
)

lia_mailbox_sent_total = Counter(
    "lia_mailbox_sent_total",
    "Sends the one door of LIA's own mailbox decided, by kind and result.",
    ["kind", "result"],
)
