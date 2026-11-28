"""Content-free SMS sending metrics (spec 2026-11-18): bounded labels, no owner, no number."""

from prometheus_client import Counter

#: One increment per settled hand-off: ``author`` is ``person`` or ``assistant``,
#: ``outcome`` is ``emailed``, ``failed`` or ``unknown`` (never « sent »: LIA cannot know).
sms_send_outcomes_total = Counter(
    "sms_send_outcomes_total",
    "SMS hand-offs to the person's iPhone, by author and settled outcome.",
    ["author", "outcome"],
)

#: The book reads behind the SMS recipient suggestions, by outcome: ``live`` (a provider was
#: read), ``cached``, ``no_connector``, ``failed``, ``timeout``.
sms_recipient_directory_reads_total = Counter(
    "sms_recipient_directory_reads_total",
    "Address-book reads behind the SMS recipient suggestions, by outcome.",
    ["outcome"],
)
