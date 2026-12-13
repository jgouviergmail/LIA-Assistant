"""Diagnostics queries of the account doors: sign-up, sign-in, reset, bot check.

Each door counts what it refused and why, never who (ADR-363, ADR-364): read
together, the outcomes say whether a burst aims at one account, whether
Cloudflare answers, and whether OAuth callbacks come back with a state the API
holds — the three account alerts and ``OAuthCallbacksRefused`` read them.
"""

from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery

ACCOUNT_QUERIES: tuple[NamedQuery, ...] = (
    NamedQuery(
        query_id="password_reset_outcomes",
        title="Password-reset requests and link uses by outcome (ADR-363)",
        promql_template=(
            "label_replace(sum by (outcome) (increase("
            "password_reset_requests_total[{window_minutes}m])),"
            ' "side", "request", "", "")'
            " or "
            "label_replace(sum by (outcome) (increase("
            "password_reset_confirmations_total[{window_minutes}m])),"
            ' "side", "use", "", "")'
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("password_reset_requests_total", "password_reset_confirmations_total"),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="turnstile_outcomes",
        title="Turnstile bot checks by door and outcome (ADR-364)",
        promql_template=(
            "sum by (action, outcome) (increase("
            "turnstile_verifications_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("turnstile_verifications_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="account_registrations",
        title="Accounts created, password and Google sign-ups (ADR-363)",
        promql_template=(
            'label_replace(sum(increase(user_registrations_total{status="success"}'
            '[{window_minutes}m])), "route", "password", "", "")'
            " or "
            "label_replace(sum(increase(oauth_user_creation_total[{window_minutes}m])),"
            ' "route", "google", "", "")'
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("user_registrations_total", "oauth_user_creation_total"),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="oauth_callback_validations",
        title="OAuth callbacks by provider, check (state, PKCE verifier) and result",
        promql_template=(
            "label_replace(sum by (provider, result) (increase("
            "oauth_state_validation_total[{window_minutes}m])),"
            ' "check", "state", "", "")'
            " or "
            "label_replace(sum by (provider, result) (increase("
            "oauth_pkce_validation_total[{window_minutes}m])),"
            ' "check", "pkce", "", "")'
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("oauth_state_validation_total", "oauth_pkce_validation_total"),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="external_access_refusals_by_code",
        title="External-access requests refused at the device door, by code",
        promql_template=(
            "sum by (code) (increase(external_access_refusals_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("external_access_refusals_total",),
        external_metrics=(),
    ),
    NamedQuery(
        query_id="external_access_requests_by_status",
        title="External-access requests by route and the status they were answered",
        promql_template=(
            "sum by (route, status) "
            "(increase(external_access_requests_total[{window_minutes}m]))"
        ),
        params=(_WINDOW,),
        unit="count",
        lia_metrics=("external_access_requests_total",),
        external_metrics=(),
    ),
)
