# AlertingHeartbeat - Runbook

**Severity**: None — this alert always fires, by design
**Component**: Observability
**Impact**: None while it fires. When it STOPS, nothing on the host can tell you anything any more
**SLA Impact**: Indirect — it is the only signal of a host that is off

---

## Alert Definition

**Alert Name**: `AlertingHeartbeat` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

**Prometheus Expression**:
```promql
vector(1)
```

Every other rule needs the host, Prometheus and Alertmanager to be alive in order to say
that something is not. This one always fires; Alertmanager forwards it every 5 minutes to a
monitor OUTSIDE the host, and that monitor writes to you when the pings stop.

- `severity: none` keeps it out of the e-mails, of the incidents LIA opens and of the daily
  report. No other rule may carry it (`test_alerts_core_guard`).
- Alertmanager lists it for ever in its interface and in Grafana: that is normal.
- The ping carries a fixed body (`{"status": "alive"}`): no host name, no rule, no address.
- **With `ALERTMANAGER_HEARTBEAT_URL` empty, nothing leaves**: the protection does not exist
  until the monitor below is created.

---

## Setting the outside monitor up (once)

1. Create a check with a service that waits for pings (Healthchecks.io, Cronitor, Dead Man's
   Snitch…): **period 5 minutes, grace 10 minutes**. Have it write to an address or a phone
   that does not depend on this host.
2. Put its ping URL in `.env.prod`, as `ALERTMANAGER_HEARTBEAT_URL`. The URL is a secret:
   whoever holds it can fake the heartbeat.
3. Recreate Alertmanager (it reads its environment at start) and check its banner, which says
   the state and never the URL:
   ```bash
   docker logs lia-alertmanager-prod 2>&1 | grep -i heartbeat
   ```
4. The monitor shows a first ping within a few minutes, then one every 5 minutes.
5. Prove it: `docker stop lia-prometheus-prod`. The monitor must write to you within about
   20 minutes: Alertmanager keeps for a few minutes an alert it no longer receives (measured
   on 2026-12-26: a last ping two minutes after the stop, none after), then the period and the
   grace run. Then `docker start lia-prometheus-prod`.

One check per deployment: two that share a URL hide each other's silence.

---

## When the monitor writes

Something between the host and the internet stopped. In this order:

| Check | If it fails |
|---|---|
| Does LIA answer from outside? | The host is off or offline: power, network, disk |
| `ssh <prod-host>` | The same: go to the machine |
| `docker ps --filter name=prometheus --filter name=alertmanager` | `docker logs` of the missing one, then start it |
| `docker logs --since 1h lia-alertmanager-prod \| grep -i webhook` | The outbound route is broken, or the monitor refuses the URL |

LIA answering while the monitor writes means that people are served and that **no alert can
reach you**: treat it as urgent all the same.

---

## What it does not prove

That an e-mail leaves. The ping and the mail take different roads: a refused SMTP password is
[AlertNotificationsFailing](AlertNotificationsFailing.md)'s, which only the daily report and
the in-app incident can then carry.

---

## Related

- [AlertmanagerDown](AlertmanagerDown.md) — seen from Prometheus, and unable to mail
- [PrometheusDegraded](PrometheusDegraded.md) — alive, and not doing its job
- [ALERTING](../../technical/ALERTING.md) — the whole chain
