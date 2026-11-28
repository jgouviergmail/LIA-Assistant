"""Per-account windows of the SMS sending routes (spec 2026-11-18, § 5.4).

A person reads, sets up, types and sends by hand; a script replaying a session would otherwise
spend the person's mailbox. The windows are the ones the person's own tools already keep for
the same kinds of act (the Tools' read, write and send windows; « Send by e-mail »'s typing
window), counted apart. The account is read through the route's own door — a session of its
own, closed before the mailbox is called (ADR-304) — so a limiter pins no request session.
"""

from src.core.config import settings
from src.core.session_dependencies import get_current_active_session_for_stream
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

rate_limit_sms_read = create_user_rate_limiter(
    "sms_sending_read",
    max_calls=settings.workbench_read_rate_limit_calls,
    window_seconds=settings.workbench_read_rate_limit_window_seconds,
    authenticate=get_current_active_session_for_stream,
)
rate_limit_sms_write = create_user_rate_limiter(
    "sms_sending_write",
    max_calls=settings.workbench_write_rate_limit_calls,
    window_seconds=settings.workbench_write_rate_limit_window_seconds,
    authenticate=get_current_active_session_for_stream,
)
rate_limit_sms_send = create_user_rate_limiter(
    "sms_send",
    max_calls=settings.workbench_send_rate_limit_calls,
    window_seconds=settings.workbench_send_rate_limit_window_seconds,
    authenticate=get_current_active_session_for_stream,
)
rate_limit_sms_suggestions = create_user_rate_limiter(
    "sms_recipients",
    max_calls=settings.email_share_suggest_rate_limit_calls,
    window_seconds=settings.email_share_suggest_rate_limit_window_seconds,
    authenticate=get_current_active_session_for_stream,
)
