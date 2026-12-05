# OAuthCallbacksRefused - Runbook

**Severity**: Warning
**Component**: Auth
**Impact**: Google sign-in and connector authorisations of the provider may be failing for everyone — or someone is replaying callbacks
**SLA Impact**: Partial — signing in with a provider and connecting a service

---

## 📊 Alert Definition

**Alert Name**: `OAuthCallbacksRefused` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
round(sum by (provider) (increase(oauth_state_validation_total{result="failed"}[1h])))
  >= ALERT_CORE_OAUTH_STATE_REFUSED_PER_HOUR
or
round(sum by (provider) (increase(oauth_pkce_validation_total{result="failed"}[1h]))) > 0
```

Fires at once (`for: 0m`), one alert per provider (`google`, `microsoft`, `hue`). Every OAuth
flow — signing in with Google, connecting Gmail, Outlook or a Hue bridge — stores a single-use
state in Redis with its PKCE verifier when it starts, for five minutes, and the callback must
bring it back (`core/oauth/flow_handler.py`). A callback is refused before any token is
exchanged when:

- the API does not hold its state: expired, already spent, forged, or issued for another
  provider (`oauth_invalid_state`, `oauth_provider_mismatch`) — counted on
  `oauth_state_validation_total{result="failed"}`;
- the state was stored without its verifier (`oauth_missing_code_verifier`) — counted on
  `oauth_pkce_validation_total{result="failed"}`. That is never a person: a flow stored its
  state without it, so one is enough.

One refused state is a person who lingered on the consent screen past five minutes, or who
pressed « back » and replayed the callback. Several in an hour are either everyone failing —
the states lost with Redis, a redirect URI reaching another instance — or someone replaying
callbacks. Every provider's series exist at zero from boot, so the first refusal after a
restart counts.

**Threshold**: `ALERT_CORE_OAUTH_STATE_REFUSED_PER_HOUR`
(`infrastructure/observability/prometheus/thresholds/`).

**Production baseline** (7 days to 2026-12-04): 27 callbacks validated, none refused; the API
log holds no `oauth_invalid_state`, `oauth_provider_mismatch` or `oauth_missing_code_verifier`
line either.

**Labels**:
- `provider`: google | microsoft | hue
- `severity`: warning
- `component`: auth
- `tier`: core

---

## 🔍 Symptoms

- « Sign in with Google » returns to the sign-in page with an error; connecting a service
  returns to the settings with an error.
- Dashboard 10 (OAuth, Connectors & MCP): « State Validation Success Rate » or « PKCE
  Validation Success Rate » falling.

---

## 🎯 Possible Causes

### Redis lost the states
A Redis restart or flush between a flow's start and its callback loses every state in flight:
each callback of that window is refused. [RedisDown](RedisDown.md) or a recent restart of the
Redis container says so.

### The callback reaches another instance or an old URL
A redirect URI registered with the provider that points at another deployment (the
demonstrator, a staging copy) brings back states this instance never issued. Every callback
of that provider fails, from every person.

### Someone replays callbacks
Requests to the callback routes carrying states nobody issued, from addresses no person uses.
The lines carry a fingerprint of the state, never the state; the per-IP limiter's lines carry
the source.

### A flow that stores no verifier (PKCE)
A code path started a flow without generating its verifier: a defect, to fix where the flow
starts.

---

## 🔧 Diagnosis

1. Which check and which provider — the diagnostics evidence pack collects
   `oauth_callback_validations` (state and PKCE, by provider and result), or Loki:
   ```logql
   {container="lia-api-prod"} |~ "oauth_invalid_state|oauth_provider_mismatch|oauth_missing_code_verifier" | json | line_format "{{.event}} {{.provider}} {{.state_fp}}"
   ```
   The same `state_fp` refused twice is a replay of one callback; all different, from one
   person, is someone retrying.
2. Whether Redis restarted within the window: dashboard 03, Redis row, or the container's
   start time.
3. Whether flows still succeed beside the refusals: dashboard 10 « Callbacks
   (success/failure) ». None succeeding is the first or the second cause.

---

## 🛠️ Resolution

- Redis restarted: nothing to repair; the people concerned start their sign-in again.
- A redirect URI pointing elsewhere: correct it in the provider's console (Google Cloud, Azure,
  Hue developer portal) and in the instance's settings, which must name this instance's
  public URL.
- Replays: block the source at the edge if it persists. No token was exchanged: the refusal is
  the protection working.
- A missing verifier: fix the flow that stored the state; until then every callback of that
  flow is refused.

---

## 🔗 Related

- [RedisDown](RedisDown.md) — where the states live
- [PasswordResetAbuse](PasswordResetAbuse.md), [RegistrationBurst](RegistrationBurst.md) — the other account doors
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04 (b)
