# ExternalAccessAuthRefusalsHigh - Runbook

**Severity**: Warning
**Component**: Auth
**Impact**: A device of a person keeps calling with a key that no longer opens anything — or someone is trying keys against `/api/v1/assistant`
**SLA Impact**: None by itself — every refused call reads nothing and runs nothing

---

## 📊 Alert Definition

**Alert Name**: `ExternalAccessAuthRefusalsHigh` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
round(sum(increase(external_access_refusals_total{code="external_access_key_refused"}[1h])))
  >= ALERT_CORE_EXTERNAL_ACCESS_KEY_REFUSED_PER_HOUR
```

Fires at once (`for: 0m`). A person's own device (an iPhone Shortcut started by Siri, an
Android automation, an ESP32, a website's server) calls `/api/v1/assistant` with a personal key
(`lak_…`). The door (`domains/external_access/authentication.py`) answers ONE 401 for every key
that opens nothing — missing, malformed, unknown, revoked, or belonging to an account that is gone
or inactive — so the refusal says nothing a stranger could use; each is counted on
`external_access_refusals_total{code="external_access_key_refused"}`.

A device whose key was revoked or rotated keeps refusing until its owner pastes the new key: a
few calls an hour. A run of them is either a device stuck in a loop or someone trying keys.

---

## 🔍 Diagnosis

1. **Read the refusals** — the API log's `external_access_refused` lines (refusal
   `external_access_key_refused`) carry no key and no address; the edge's access log carries the
   client address of each `POST /api/v1/assistant/messages` answered 401. Count them by address
   over the hour.
   - **One address, steady rhythm** (every few seconds or minutes): a device whose key was revoked
     or rotated, still calling. Its owner sees the 401 sentence (« This key is not valid, or it
     was revoked »).
   - **Many addresses, or one address with bursts**: keys are being tried. The secret is 256 bits
     of randomness behind a prefix, so guessing is hopeless; the concern is a LEAKED key.

2. **Check the keys' last use** — Settings › External access lists each key's last use; an
   administrator reads it in the database, never a secret:
   ```sql
   SELECT user_id, id, access_level, last_used_at, revoked_at
   FROM external_access_grants
   ORDER BY last_used_at DESC NULLS LAST
   LIMIT 20;
   ```

---

## 🛠 Resolution

- **A stuck device**: tell its owner; the fix is on the device (paste the new key, or delete the
  automation). Nothing to do server-side.
- **Keys being tried**: the global per-address limit (300 requests/minute) and the scan
  protection still apply; no key is exposed by a refusal. If a key is suspected leaked, its owner
  revokes it in Settings › External access (immediate), or the operator closes the capability
  (Administration › Platform capabilities › External access): every device is refused at its next
  call, the keys stay listed and revocable (ADR-280).

---

## 🔗 Related

- Spec: `docs/superpowers/specs/2026-11-29-external-access-design.md` (§4.4, §12)
- Code: `apps/api/src/domains/external_access/authentication.py`
- Threshold: `infrastructure/observability/prometheus/thresholds/*.env`
  (`ALERT_CORE_EXTERNAL_ACCESS_KEY_REFUSED_PER_HOUR`)
