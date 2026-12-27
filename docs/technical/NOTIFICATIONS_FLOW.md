# Notifications Flow - Technical Documentation

> Documentation technique détaillée des flux de notifications dans LIA

**Related ADRs**: ADR-051 (Reminder & Notification System), ADR-046 (Background Job Scheduling), ADR-312 (Broadcast Audience), ADR-391 (ntfy)

---

## Table of Contents

1. [Overview](#overview)
2. [Reminder Creation Flow](#reminder-creation-flow)
3. [Reminder Notification Flow](#reminder-notification-flow)
4. [FCM Push Notification Flow](#fcm-push-notification-flow)
5. [SSE Real-time Flow](#sse-real-time-flow)
6. [Admin Broadcast Flow](#admin-broadcast-flow)
6b. [ntfy Flow](#ntfy-flow)
7. [Error Handling Flow](#error-handling-flow)
8. [Concurrency Handling](#concurrency-handling)

---

## Overview

Le système de notifications LIA gère plusieurs types de notifications, livrées sur plusieurs canaux :

| Type | Trigger | Delivery | Use Case |
|------|---------|----------|----------|
| **Reminders** | Scheduled (trigger_at) | FCM + ntfy + SSE + Channels (Telegram) | "Rappelle-moi de..." |
| **Proactive** | Interest detection | FCM + ntfy + SSE + Channels (Telegram) | Actualités centres d'intérêt |
| **Scheduled actions** | Récurrence, condition ou webhook | FCM + ntfy + SSE + Channels (Telegram) | Voir [SCHEDULED_ACTIONS.md](SCHEDULED_ACTIONS.md) |
| **Admin broadcasts** | Un administrateur | FCM + ntfy + SSE | Annonce à tous ou à des comptes choisis — voir [Admin Broadcast Flow](#admin-broadcast-flow) |
| **Real-time** | Immediate | SSE only | Status updates, typing indicators |

### Règle transverse : le corps d'une notification est du texte brut

Toute surface de notification rend son texte **verbatim** — le service worker passe `body` tel quel à `showNotification()`, et le toast frontend rend sa description en enfants React échappés. Or les contenus produits par le pipeline sont riches (HTML `lia-response` en mode d'affichage `html`, cartes de données en mode `cards`, Markdown sinon).

Tout contenu poussé vers un push, un toast ou un canal externe passe donc par un aplatissement **avant** troncature :

| Couche | Helper | Rôle |
|--------|--------|------|
| Backend | `plain_text_for_notification()` (`apps/api/src/infrastructure/proactive/notification.py`) | HTML → texte, liens Markdown → `libellé (url)`, repli sur une ligne |
| Backend | `markdown_links_to_plain()` (même module) | Aplatissement des liens seuls, pour les surfaces déjà en texte |
| Frontend | `toPlainPreview()` (`apps/web/src/lib/notification-preview.ts`) | Même protection sur les descriptions de toast, pour les trois familles |

La détection HTML est partagée côté backend par le TTS et les notifications (`apps/api/src/domains/agents/display/plain_text.py`) : les deux surfaces ont la même contrainte — un moteur vocal qui lit `<div>` à voix haute et un écran de verrouillage qui l'affiche sont le même défaut.

**Les icônes sont retirées avec leur contenu.** Material Symbols rend `<span class="material-symbols-outlined">event</span>`, où `event` est un **nom de ligature** transformé en glyphe par la police — jamais de la prose. `html_to_text` conservant le texte des éléments, une carte de données ressortait en « *event* Déjeuner avec Marie 12:30 », et la voix prononçait « event » avant la phrase. Ces spans sont donc supprimés entiers en amont. La détection est ciblée sur le span : le mot « event » dans une vraie phrase est préservé.

**Les blocs `<head>`/`<style>`/`<script>` sont supprimés avec leur contenu, balise fermante ou non.** Leur corps est du CSS, du JS ou des métadonnées — jamais de la prose. Les deux moitiés du pipeline exigeaient auparavant une **paire complète** (`<style>…</style>`), ce qui est précisément ce que ces surfaces ne garantissent pas : elles tronquent. Un `<style>` coupé au milieu d'une règle ne conserve pas son `</style>`, le retrait de balises supprimait alors le marqueur, et le CSS ressortait en texte — une notification d'écran de verrouillage affichait `body{color:red;font-size:12px}`. La fermeture est donc optionnelle des deux côtés :

| Couche | Motif |
|--------|-------|
| Backend | `_BLOCK_ELEMENT_RE` (`apps/api/src/domains/agents/display/components/base.py`) |
| Frontend | `BLOCK_RE` (`apps/web/src/lib/notification-preview.ts`) |

Deux garde-fous rendent la fermeture optionnelle sans effet de bord :

- `(?<!/)` rejette un `<script src="x"/>` auto-fermant : sans lui, le corps paresseux ne trouverait aucune fermeture et **avalerait le reste du document** ;
- la rétro-référence `\1` empêche un `</script>` de fermer un `<style>`.

Les deux motifs doivent rester alignés : un aperçu peut être construit de chaque côté. Ce défaut n'était visible que côté frontend (`js/bad-tag-filter`) — la règle Python équivalente est exclue par `.github/codeql/codeql-config.yml`, et le pendant backend n'a été établi qu'en **exécutant** les deux implémentations sur les mêmes entrées.

Ce n'est pas une faille XSS : la sortie alimente des enfants React échappés, jamais `dangerouslySetInnerHTML` — c'est le contrat que le module documente et que ses trois appelants respectent. C'est un défaut de **lisibilité**, ce qui n'en fait pas un défaut mineur : la notification est la surface la plus exposée du produit.

L'ordre est contraignant : **tronquer d'abord couperait au milieu d'une balise** et gaspillerait le budget (`<div class="lia-response">` consomme à lui seul 26 des 150 caractères par défaut).

**La détection exige un vrai balisage, pas un simple `<`.** Le repli se termine par `re.sub(r"<[^>]+>", "", text)` : appliqué à tort, il détruit du texte. Or les noms de balises d'une lettre entrent en collision avec la prose ordinaire — `if x<a and b>c` devenait `if xc`, `count<b et total>i` devenait `counti`. Le balisage est donc reconnu sur trois signaux, dont un seul suffit :

1. une **paire appariée** — même nom de balise ouvert puis fermé ;
2. un **élément vide** (`<br>`, `<hr>`, `<img>`), qui ne se ferme jamais ;
3. une **balise portant un attribut** (`<div class="…">`), que la prose ne produit pas — c'est ce qui maintient la détection d'un document tronqué, tout en ouvrantes sans fermantes.

L'implémentation fait deux balayages complets et une intersection d'ensembles, et non une rétro-référence `<(tag)…>.*?</\1>` : cette dernière est super-linéaire sur une suite de balises non fermées (24 Ko de `<p>` coûtaient 448 ms), et ce code s'exécute sur la boucle d'événements.

### Architecture Overview

```mermaid
graph TB
    subgraph "USER INTERACTION"
        USER[User] -->|"rappelle-moi de..."| AGENT[Agent Graph]
        AGENT -->|create| REMINDER[(Reminders DB)]
    end

    subgraph "BACKGROUND PROCESSING"
        SCHEDULER[APScheduler<br/>@every minute] -->|process| JOB[reminder_notification.py]
        JOB -->|lock & fetch| REMINDER
        JOB -->|generate| LLM[LLM Message]
        LLM -->|dispatch| DISPATCH[NotificationDispatcher]
        DISPATCH -->|Step 1| FCM[FCM Service]
        FCM -->|push| DEVICES[Mobile/Web Devices]
        DISPATCH -->|Step 2| REDIS[Redis Pub/Sub]
        REDIS -->|stream| SSE[SSE Endpoint]
        SSE -->|real-time| WEB[Web Browser]
        DISPATCH -->|Step 3| CONV[ConversationService]
        DISPATCH -->|Step 4| CHANNELS[Channel Senders]
        CHANNELS -->|Telegram API| TELEGRAM[Telegram Bot]
    end

    style JOB fill:#4CAF50,stroke:#2E7D32,color:#fff
    style FCM fill:#FF9800,stroke:#F57C00,color:#fff
    style LLM fill:#2196F3,stroke:#1565C0,color:#fff
    style CHANNELS fill:#9C27B0,stroke:#7B1FA2,color:#fff
    style TELEGRAM fill:#0088cc,stroke:#006699,color:#fff
```

---

## Reminder Creation Flow

### Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant R as Router Node
    participant P as Planner Node
    participant A as Reminder Agent
    participant T as create_reminder_tool
    participant S as ReminderService
    participant DB as PostgreSQL

    U->>R: "Rappelle-moi d'appeler le médecin dans 2h"

    R->>R: SemanticDomainSelector.select_domains()
    Note right of R: domain="reminder" (score: 0.92)

    R->>P: route to planner_node

    P->>P: Generate ExecutionPlan
    Note right of P: step: create_reminder_tool<br/>params: content, trigger_datetime

    P->>A: Execute reminder_agent

    A->>T: create_reminder_tool(content, trigger_at, original_message)

    T->>T: Parse ISO datetime (local)
    T->>T: Get user timezone from context

    T->>S: create_reminder(user_id, data, timezone)

    S->>S: convert_to_utc(local_dt, timezone)
    Note right of S: 16:30 Paris → 15:30 UTC

    S->>DB: INSERT reminder<br/>(status=PENDING, trigger_at=UTC)

    DB-->>S: reminder created

    S-->>T: Reminder object

    T->>T: Format response
    Note right of T: "🔔 Rappel créé pour 16:30"

    T-->>A: StandardToolOutput

    A-->>P: agent_result

    P-->>R: plan completed

    R-->>U: "J'ai créé un rappel pour 16:30"
```

### Data Transformations

```
INPUT (User Local Time):
┌─────────────────────────────────────────────────────────┐
│ trigger_datetime: "2025-12-28T16:30:00"  (naive, local) │
│ user_timezone: "Europe/Paris"                           │
└─────────────────────────────────────────────────────────┘
                            │
                            ▼
                   convert_to_utc()
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│ trigger_at: "2025-12-28T15:30:00+00:00"  (UTC aware)    │
│ user_timezone: "Europe/Paris"  (stored for display)    │
└─────────────────────────────────────────────────────────┘
```

---

## Reminder Notification Flow

### Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant SCH as APScheduler
    participant JOB as process_pending_reminders
    participant REPO as ReminderRepository
    participant DB as PostgreSQL
    participant CTX as ContextLoader
    participant MEM as MemoryStore
    participant LLM as LLM Service
    participant FCM as FCM Service
    participant REDIS as Redis
    participant CONV as ConversationService

    SCH->>JOB: trigger @every minute

    JOB->>REPO: recover_stale_processing(timeout)
    Note right of REPO: Claims a crash abandoned<br/>go back to PENDING (updated_at)

    loop Up to 100 reminders, ONE claimed at a time (ADR-304)
        JOB->>REPO: claim_next_due()
        REPO->>DB: SELECT ... WHERE status='pending'<br/>AND trigger_at <= NOW()<br/>LIMIT 1 FOR UPDATE SKIP LOCKED
        REPO->>DB: UPDATE status='processing' + COMMIT
        Note over DB: The lock is released at once:<br/>PROCESSING is the claim, and no<br/>transaction waits on the model or FCM
        JOB->>JOB: usage-limit pre-check
        alt User blocked for LLM
            JOB->>REPO: UPDATE status='pending'
            Note right of REPO: Release the lease —<br/>the block is temporary,<br/>the reminder must survive it
        end

        JOB->>CTX: load_user_context(user_id)
        CTX-->>JOB: {timezone, language, personality}

        alt User not found
            JOB->>REPO: DELETE reminder
            Note right of REPO: Orphan: no recipient
        else User inactive
            JOB->>REPO: UPDATE status='pending'
            Note right of REPO: Deactivation is reversible;<br/>deletion is the purge's job
        end

        JOB->>MEM: asearch(user_id, reminder.content)
        MEM-->>JOB: relevant_memories[] (top 5, score >= 0.6)

        JOB->>LLM: generate_reminder_message(context, memories)
        Note right of LLM: Personalized message<br/>with elapsed time,<br/>personality, memories

        LLM-->>JOB: ReminderMessageResult{message, tokens}

        JOB->>FCM: send_reminder_notification(user_id, message)

        alt FCM Success
            FCM-->>JOB: {success_count: 1+}

            JOB->>CONV: archive_reminder_message(user_id, message)
            Note right of CONV: Store in conversation<br/>with token summary

            JOB->>REDIS: PUBLISH user_notifications:{user_id}
            Note right of REDIS: SSE real-time update

            JOB->>REPO: DELETE reminder
            Note right of REPO: One-shot behavior

        else FCM Failed / No Tokens
            JOB->>JOB: retry_count++

            alt retry_count >= MAX_RETRIES (3)
                JOB->>REPO: DELETE reminder
                JOB->>JOB: log error (permanent failure)
            else retry_count < MAX_RETRIES
                JOB->>REPO: UPDATE status='pending'
                Note right of REPO: Retry next minute
            end
        end
    end

    JOB->>JOB: Record Prometheus metrics
    Note right of JOB: background_job_duration_seconds<br/>background_job_errors_total
```

### State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING: create_reminder()

    PENDING --> PROCESSING: Scheduler picks up<br/>(FOR UPDATE SKIP LOCKED)

    PROCESSING --> [*]: SUCCESS<br/>(DELETE after notification)

    PROCESSING --> PENDING: RETRY<br/>(retry_count < 3)

    PROCESSING --> PENDING: DEFERRED<br/>(usage limit reached,<br/>or user deactivated)

    PROCESSING --> [*]: ORPHAN<br/>(user no longer exists, DELETE)

    PROCESSING --> [*]: PERMANENT_FAIL<br/>(retry_count >= 3, DELETE)

    PENDING --> CANCELLED: User cancels

    CANCELLED --> [*]: Cleanup

    note right of PROCESSING
        Atomic lock prevents
        duplicate notifications
    end note
```

`PROCESSING` is a **lease**, not a resting state: the selection query only ever
looks at `PENDING` rows, so a reminder left in `PROCESSING` is never picked up
again, never sent and never cleaned up. Every exit of the loop therefore either
finishes the work, deletes the row, or puts the status back to `PENDING` — the
two skip paths above (usage limit, deactivated user) are deferrals, not
terminations. `tests/unit/infrastructure/scheduler/test_reminder_processing_lease.py`
asserts the outcome of each exit.

The push title comes from the central proactive table
(`ProactiveMessages.notification_title("reminder", language)`), which normalizes
the language code before keying: `User.language` holds the backend-canonical
`zh-CN`, and a table keyed on the frontend spelling `zh` silently served English.

---

## FCM Push Notification Flow

### Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant SVC as FCMNotificationService
    participant REPO as FCMTokenRepository
    participant DB as PostgreSQL
    participant SDK as Firebase Admin SDK
    participant FCM as Firebase Cloud Messaging
    participant DEV as User Devices

    SVC->>REPO: get_active_tokens(user_id)

    REPO->>DB: SELECT * FROM user_fcm_tokens<br/>WHERE user_id = ? AND is_active = true

    DB-->>REPO: tokens[]

    alt No active tokens
        REPO-->>SVC: []
        SVC-->>SVC: return {success: 0, no_tokens: true}
    else Has tokens
        REPO-->>SVC: tokens[]

        loop For each token
            SVC->>SDK: messaging.Message(token, notification, data)

            Note right of SDK: Platform configs:<br/>- AndroidConfig<br/>- APNSConfig<br/>- WebpushConfig

            SDK->>FCM: send(message)

            alt Success
                FCM-->>SDK: message_id
                SDK-->>SVC: success
                SVC->>REPO: update last_used_at
            else Invalid Token
                FCM-->>SDK: UNREGISTERED / INVALID
                SDK-->>SVC: error
                SVC->>REPO: UPDATE is_active = false
                Note right of REPO: Deactivate bad token
            else Temporary Error
                FCM-->>SDK: UNAVAILABLE / QUOTA_EXCEEDED
                SDK-->>SVC: error (retriable)
                SVC->>SVC: Add to retry queue
            end
        end

        FCM->>DEV: Push notification
        Note right of DEV: Android: Notification channel<br/>iOS: APNs alert<br/>Web: Service Worker
    end

    SVC-->>SVC: return FCMBatchResult
```

### Platform-Specific Payloads

```json
// Android Notification
{
  "message": {
    "token": "device_token",
    "notification": {
      "title": "Rappel",
      "body": "N'oublie pas d'appeler le médecin !"
    },
    "android": {
      "priority": "high",
      "ttl": "<FCM_MESSAGE_TTL_SECONDS>s",
      "notification": {
        "click_action": "OPEN_CHAT",
        "channel_id": "reminders"
      }
    },
    "data": {
      "type": "reminder",
      "reminder_id": "550e8400-..."
    }
  }
}

// iOS (APNs) Notification
{
  "message": {
    "token": "device_token",
    "apns": {
      "headers": {
        "apns-expiration": "<now + FCM_MESSAGE_TTL_SECONDS, epoch seconds>"
      },
      "payload": {
        "aps": {
          "alert": {
            "title": "Rappel",
            "body": "N'oublie pas d'appeler le médecin !"
          },
          "sound": "default",
          "badge": 1
        }
      }
    }
  }
}

// Web Push Notification
{
  "message": {
    "token": "device_token",
    "webpush": {
      "headers": {
        "TTL": "<FCM_MESSAGE_TTL_SECONDS>"
      },
      "notification": {
        "title": "Rappel",
        "body": "N'oublie pas d'appeler le médecin !",
        "icon": "/icon-192.png",
        "requireInteraction": true
      }
    }
  }
}
```

**Every push carries one lifetime** (`FCM_MESSAGE_TTL_SECONDS`, `delivery_payload.push_lifetime`),
in the form each platform reads: a duration for Android, a `TTL` header for web push, an
absolute expiry for APNs (`0` = deliver now or never). Without one, Firebase keeps a push four
weeks for an offline device, and a phone switched on after a weekend shows reminders of
moments already past. Past the lifetime Firebase drops the push; what LIA archived in the
app (the thread, the broadcasts) stays there. The administrator's broadcast
(`build_broadcast_message`) carries the same lifetime.

A notification that names an instant ends with it (2026-12-08): `build_message(expires_at=…)`
shortens the lifetime to what is left before that instant — never lengthens it, and `0` once
it has passed — so « leave by 13:30 » does not light up a phone switched on at 19:00. A
notification the person should see now adds web push's `Urgency: high`. A proactive task says
both on its result (`ProactiveTaskResult.delivery`); the heartbeat derives them from what its
decision cites (`heartbeat/delivery.py`).

---

## SSE Real-time Flow

One Redis Pub/Sub channel per person — named by ONE function,
`infrastructure/cache/user_channel.user_notifications_channel`, shared by the
SSE route that subscribes and every publisher (ADR-320: five publishers and the
route used to spell it by hand) — forwarded by `GET /api/v1/notifications/stream`.

### Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant WEB as Web Browser
    participant API as FastAPI SSE Endpoint
    participant REDIS as Redis Pub/Sub
    participant SRC as Publisher (reminder job, archive commit…)

    WEB->>API: GET /api/v1/notifications/stream
    API->>REDIS: SUBSCRIBE user_notifications:{user_id}
    API-->>WEB: event: connected

    loop Every SSE polling timeout without a message
        API-->>WEB: ": keepalive" (SSE comment)
    end

    SRC->>REDIS: PUBLISH user_notifications:{user_id} {type: "reminder", …}
    REDIS-->>API: message
    API-->>WEB: event: notification — data: {type: "reminder", …}
    WEB->>WEB: toast + sync of the thread (merge, ADR-320)

    Note over SRC: A message archived anywhere is COMMITTED
    SRC->>REDIS: PUBLISH {type: "conversation_updated", conversation_id}
    API-->>WEB: event: notification — data: {type: "conversation_updated", …}
    WEB->>API: GET /conversations/me/messages (newest page)
    WEB->>WEB: merge into the thread — nothing remounts

    alt Stream dropped (network, deploy, reload)
        WEB->>WEB: retry after 3 s, 6 s, 9 s … capped at 60 s (tab visible)
        WEB->>API: GET /api/v1/notifications/stream
        WEB->>API: GET /conversations/me/messages (catch-up: Pub/Sub keeps nothing)
    end
```

### SSE Message Format

```
event: connected
data: {"status": "connected"}

event: notification
data: {"type": "reminder", "content": "N'oublie pas d'appeler le médecin !", "reminder_id": "550e8400-e29b-41d4-a716-446655440000", "title": "Rappel"}

event: notification
data: {"type": "conversation_updated", "conversation_id": "…"}

: keepalive

event: superseded
data: {"reason": "newer_stream"}

event: session_revoked
data: {"reason": "session_revoked"}
```

There is no `id:` and no `Last-Event-ID` resumption: Redis Pub/Sub keeps
nothing, so an event published while a tab was disconnected is lost. The client
therefore reads the newest page when it reconnects or returns to the
foreground (below). `superseded` is sent to a stream evicted by a newer one of
the same account (`sse_max_streams_per_user`, newest wins). `session_revoked`
closes the stream of a session signed out from « My devices » at the next
keepalive tick (ADR-144 amendment 2026-10-13): both web consumers close for good
and send the page to the login, where a reconnection would only meet a 401.
The checking deadline is independent of notification traffic: the remaining
poll timeout shrinks after each message, and the server checks revocation and
refreshes tracking before delivering a message once that deadline is reached.
Continuous notifications therefore cannot postpone the check indefinitely.

### Streaming through an HTTP proxy

`SecurityHeadersMiddleware` adds the canonical `no-transform` cache directive
to every `text/event-stream` response, preserving the route's `no-cache` or
`no-store` restrictions. This protects chat, run reattachment and notifications
through the same door. A proxy compressor can otherwise retain small events
until the response ends; an open notification stream may then appear silent.
The directive follows [RFC 9111 §5.2.2.6](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.6).
It does not replace authentication, periodic revocation checks or reconnection.

The 2026-10-15 disposable-install replay used the real Next.js proxy, API and
Redis Pub/Sub. With the client's usual compression negotiation, the corrected
stream delivered continuous synthetic notifications, then `session_revoked`,
and refused reopening with the old cookie. Unit tests also preserve non-stream
cache policies and verify that the first body chunk passes before completion.

### The conversation sync signal (ADR-320)

`ConversationService.archive_message` is the one door every message goes
through — the chat, a Telegram turn, a voice relay, a routine, a reminder, a
proactive notification, another device — so it ARMS a
`conversation_updated` signal (`domains/conversations/sync_signal.py`), and
`reset_conversation` arms `conversation_reset`. The signal leaves on the
session's `after_commit` (a rollback drops it; one signal per account per
transaction, a reset winning), carries no content, and every outcome is counted
(`conversation_sync_signals_total{kind,outcome}`, dashboard 09). A hidden row
(the synthetic question of an out-of-turn run) announces nothing.

### A notice the page cannot read is said

A notice's `type` is a member of `ChannelNotice`
(`apps/api/src/infrastructure/cache/user_channel.py`) or carries the proactive
prefix. The page validates it against a closed list of its own, held to that
vocabulary by `apps/api/tests/unit/test_web_closed_lists_guard.py`, and no
module types a member by hand, on the channel or in the push that carries the
same notice
(`apps/api/tests/unit/infrastructure/cache/test_user_channel_notices_guard.py`).

A notice the page still cannot read (a type it does not know, a field of
another shape) is refused whole: no toast is shown. The server published it and
saw nothing go wrong, so the page reports it as a refused answer of
`GET /notifications/stream`, counted by `product_answer_refusals_total` and
raised by the alert `WebAnswerRefused`
([runbook](../runbooks/alerts/WebAnswerRefused.md)). The signals the page routes
itself (news, SMS, the companion's weather, the banner, the inbox analysis, the
conversation sync) are matched by name before that reading. They are declared in
`ChannelSignal`, beside `ChannelNotice`: every spelling the server keeps and every
page constant that routes one are held equal to it by the same guard. One renamed on
a single side anyway reaches the notice reader and is refused the same way.

### Client Implementation

`hooks/useNotifications.ts` owns the `EventSource`:

- a notification is listed, counted and routed to its handler; the two sync
  signals are NOT notifications — they go to `onConversationEvent`;
- a dropped stream is never given up on: retries wait one more 3-second unit
  each time up to `RECONNECT_MAX_DELAY_MS`, pause while the tab is hidden
  (resumed on visibility) and restart at once on `online`; a reopened stream
  calls `onReconnected`.

`hooks/useChatServerSync.ts` wires the chat: a notification keeps its toast
and asks for a sync — its message reaches the thread as the row the server
archived, never as a bubble built client-side. `lib/chat-sync.ts` coalesces the
asks and defers them while the thread is busy (a turn streaming, a past page of
history on screen, older messages loading, a text selection or an open menu);
`lib/chat-merge.ts` merges the newest page into the thread by the ids each
bubble may carry (`message_db_id` included — the `done` chunk names both rows a
turn archived), keeping every unchanged bubble as the same object.

---

## Admin Broadcast Flow

An administrator's announcement (**Settings › Administration › Broadcast Message**,
`POST /notifications/admin/broadcast`) goes to every active account or to a
selection, and the row says which ([ADR-312](../architecture/ADR-312-A-Broadcast-Says-Who-It-Was-Addressed-To.md)):

1. **The audience is resolved BEFORE the row is written** — the addressed accounts
   grouped by language, and their FCM tokens, one query per language group, every
   read before any network call. A selection that addresses no active account is
   refused (400) rather than sent to everyone.
2. **The row carries its audience** — `admin_broadcasts.audience` (`all` |
   `selected`) and one `admin_broadcast_recipients` row per addressed account,
   committed before anything is sent (archive first). The unread listing
   (`GET /notifications/broadcasts/unread`) serves a targeted broadcast to its
   recipients alone, at send time as at their next sign-in.
3. **Delivery holds no transaction** (ADR-304) — the translations (one model call
   per target language, persisted so later reads cost nothing) and the SSE + FCM
   sends run after that commit; the delivery counters are written last.
4. **The history** (`GET /notifications/admin/broadcasts`) serves a page and its
   exact total, a bounded sample of the recipients with their exact count, the
   expiry instant and the chosen delay — four queries whatever the page size.

---

## ntfy Flow

Chaque notification d'une personne part aussi vers ses abonnements ntfy, par UNE porte
(`push_to_ntfy` / `deliver`, ADR-391) : la porte push (`send_to_user`, qui publie AVANT d'écrire
le statut des appareils), l'ouverture d'une discussion proactive, la boîte d'envoi durable des SMS
(destination `ntfy`) et la diffusion d'un administrateur. Les cibles sont lues dans une session
courte, détachées ; les publications partent sans transaction ouverte ; chaque issue est écrite
après, dans une autre session. Contenu minimal par défaut (l'avis générique), texte complet au
choix ; une publication acceptée par un serveur compte comme remise. Détails, routes, réglages et
limites mesurées : [NTFY.md](NTFY.md).

---

## Error Handling Flow

### Retry Flow Diagram

```mermaid
flowchart TD
    START[Process Reminder] --> LOAD[Load User Context]
    LOAD --> GEN[Generate LLM Message]
    GEN --> SEND[Send FCM Notification]

    SEND --> CHECK{Success?}

    CHECK -->|Yes| ARCHIVE[Archive in Conversation]
    ARCHIVE --> PUBLISH[Publish to Redis SSE]
    PUBLISH --> DELETE[DELETE Reminder]
    DELETE --> END_SUCCESS[✅ Done]

    CHECK -->|No| INC[retry_count++]
    INC --> MAX{retry_count >= 3?}

    MAX -->|Yes| LOG_FAIL[Log Permanent Failure]
    LOG_FAIL --> DELETE_FAIL[DELETE Reminder]
    DELETE_FAIL --> END_FAIL[❌ Permanent Failure]

    MAX -->|No| REVERT[status = PENDING]
    REVERT --> STORE_ERR[Store notification_error]
    STORE_ERR --> END_RETRY[🔄 Retry Next Minute]

    style END_SUCCESS fill:#4CAF50,stroke:#2E7D32,color:#fff
    style END_FAIL fill:#F44336,stroke:#C62828,color:#fff
    style END_RETRY fill:#FF9800,stroke:#F57C00,color:#fff
```

### Error Categories

| Category | Example | Action | Retry? |
|----------|---------|--------|--------|
| **User Error** | Invalid timezone | Log + Skip | No |
| **LLM Error** | Timeout, Rate limit | Use fallback message | Yes |
| **FCM Error - Permanent** | Invalid token | Deactivate token | No |
| **FCM Error - Transient** | Quota exceeded | Retry later | Yes |
| **DB Error** | Connection lost | Rollback + Retry | Yes |

### Fallback Message Generation

The written fallback (`ProactiveMessages.reminder_fallback_body`, six
languages) is used when the model call raised — **and**, since ADR-285, when
the call succeeded with an empty answer or an answer its provider did not finish,
cut or declined (`llm/answer_text`). In the last two cases the
spend that happened is kept (`tokens_from_response`, `model_name_of_response`)
and `reminder_message_empty` is logged with the reason and the reasoning token count. The call
itself is made through `short_answer_config`: no reasoning where the model can
stop, and the answer budget only there — a reasoning model bills its thinking
inside `max_tokens`, which is how a 150-token budget once produced « 🔔 » and
nothing else (see [REMINDERS.md](./REMINDERS.md#llm-message-generation)).

---

## Concurrency Handling

### Multi-Worker Scenario

```mermaid
sequenceDiagram
    participant W1 as Worker 1
    participant W2 as Worker 2
    participant DB as PostgreSQL

    Note over W1,W2: Both workers trigger at same minute

    par Worker 1 Query
        W1->>DB: SELECT ... FOR UPDATE SKIP LOCKED
        Note right of W1: Gets reminders 1, 2, 3
    and Worker 2 Query
        W2->>DB: SELECT ... FOR UPDATE SKIP LOCKED
        Note right of W2: Gets reminders 4, 5, 6<br/>(1,2,3 are locked → skipped)
    end

    Note over DB: No duplicates!<br/>Each reminder processed exactly once

    par Worker 1 Process
        W1->>W1: Process reminders 1, 2, 3
        W1->>DB: DELETE 1, 2, 3
    and Worker 2 Process
        W2->>W2: Process reminders 4, 5, 6
        W2->>DB: DELETE 4, 5, 6
    end
```

### SQL Locking Strategy

```sql
-- Atomic SELECT + LOCK
SELECT r.*
FROM reminders r
WHERE r.status = 'pending'
  AND r.trigger_at <= NOW()
ORDER BY r.trigger_at ASC
LIMIT 100
FOR UPDATE SKIP LOCKED;

-- Key behaviors:
-- 1. FOR UPDATE: Locks selected rows
-- 2. SKIP LOCKED: Skips already-locked rows (other workers)
-- 3. LIMIT 100: Batch processing for efficiency
-- 4. ORDER BY trigger_at: Oldest first (fairness)
```

### Transaction Isolation (ADR-304)

The claim is committed BEFORE the reminder is notified, one reminder at a
time. The former `get_and_lock_pending_reminders(limit=100)` only `flush`ed its
PROCESSING transition — the row locks, and one transaction, were held through
every model call and every push of the batch, while its comment said the lock
was released.

```python
async def claim_next_due(self) -> Reminder | None:
    stmt = (
        select(Reminder)
        .where(Reminder.status == ReminderStatus.PENDING.value)
        .where(Reminder.trigger_at <= datetime.now(UTC))
        .order_by(Reminder.trigger_at.asc(), Reminder.id.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    reminder = (await self.db.execute(stmt)).scalar_one_or_none()
    if reminder is not None:
        reminder.status = ReminderStatus.PROCESSING.value
        await self.db.flush()
    return reminder  # the caller's session commits at once
```

- The notification (message generation, FCM, channels, archive, SSE) runs
  with no transaction open, each read or write in a short session of its own.
- The settlement runs in its own transaction and only while the claim stands
  (`get_processing_for_update`): a reminder its owner deleted meanwhile is
  left alone.
- A claim older than `REMINDER_PROCESSING_STALE_TIMEOUT_MINUTES` was abandoned
  by a crash and is released on `updated_at` at the next tick — at-least-once
  delivery, as before.

---

## Prometheus Metrics

### Available Metrics

```python
# Job duration histogram
background_job_duration_seconds = Histogram(
    "background_job_duration_seconds",
    "Duration of background jobs",
    ["job_name"],
    buckets=[0.1, 0.5, 1, 2, 5, 10, 30, 60],
)

# Job error counter
background_job_errors_total = Counter(
    "background_job_errors_total",
    "Total background job errors",
    ["job_name"],
)

# Recommended additional metrics for reminders
# reminder_notifications_sent_total / reminder_fcm_delivery_total : PROPOSEES,
# jamais implementees (verifie 2026-07-20). Seule metrique rappels : reminders_count.
reminder_notifications_sent_total = Counter(
    "reminder_notifications_sent_total",
    "Total reminder notifications sent",
    ["status"],  # success, failed, no_tokens
)

reminder_llm_generation_seconds = Histogram(
    "reminder_llm_generation_seconds",
    "LLM message generation latency",
    buckets=[0.5, 1, 2, 5, 10],
)

reminder_fcm_delivery_total = Counter(
    "reminder_fcm_delivery_total",
    "FCM delivery results",
    ["platform", "status"],  # android/ios/web, success/failed
)
```

### Grafana Dashboard Queries

```promql
# Reminder notifications per hour
sum(increase(reminder_notifications_sent_total[1h])) by (status)

# Average notification latency
histogram_quantile(0.95, rate(background_job_duration_seconds_bucket{job_name="reminder_notification"}[5m]))

# FCM success rate
sum(rate(reminder_fcm_delivery_total{status="success"}[1h])) /
sum(rate(reminder_fcm_delivery_total[1h])) * 100

# Pending reminders (requires custom gauge)
reminder_pending_count
```

---

## Troubleshooting Guide

### Common Issues

| Symptom | Possible Cause | Resolution |
|---------|---------------|------------|
| Reminder not triggering | Scheduler not running | Check `scheduler_started` log |
| Duplicate notifications | Missing FOR UPDATE SKIP LOCKED | Verify SQL query |
| No FCM push | No active tokens | Check user_fcm_tokens table |
| Wrong trigger time | Timezone mismatch | Verify UTC conversion |
| LLM message empty | LLM timeout | Check fallback generation |

### Debug Commands

```bash
# Check scheduler status
docker logs api 2>&1 | grep -E "(scheduler|reminder_notification)"

# Check pending reminders
psql -c "SELECT id, trigger_at, status, retry_count FROM reminders WHERE status = 'pending';"

# Check FCM tokens
psql -c "SELECT user_id, device_type, is_active, last_error FROM user_fcm_tokens WHERE user_id = 'xxx';"

# Check Redis pub/sub
redis-cli SUBSCRIBE "user_notifications:*"

# Check Prometheus metrics
curl http://localhost:8000/metrics | grep reminder
```

---

## Multi-Channel Delivery (evolution F3)

> Depuis la phase evolution F3, le `NotificationDispatcher` envoie les notifications vers les canaux de messagerie externes liés par l'utilisateur (Telegram, etc.), en plus de FCM et SSE.

### Pipeline NotificationDispatcher

Le dispatcher suit un pipeline séquentiel en 4 étapes :

| Étape | Service | Description |
|-------|---------|-------------|
| **Step 1** | FCM Service | Push notifications vers tous les devices enregistrés |
| **Step 2** | Redis Pub/Sub | Publication SSE pour mise à jour temps-réel dans le navigateur |
| **Step 3** | ConversationService | Archivage du message dans la conversation |
| **Step 4** | Channel Senders | Envoi vers canaux externes actifs (Telegram) |

### Step 4 — Channel Delivery

```python
# infrastructure/proactive/notification.py — _send_channels()
async def _send_channels(self, user_id, title, body, language):
    bindings = await repo.get_active_for_user(user_id)
    for binding in bindings:
        sender = _get_sender(binding.channel_type)   # TelegramSender
        message = format_notification(title, body)    # HTML-safe
        await sender.send_message(binding.channel_user_id, message)
```

- **Fail-safe** : les erreurs d'envoi canal sont loguées mais ne bloquent pas les autres étapes
- **Formatage** : `strip_html_cards()` retire les composants HTML web avant envoi Telegram
- **Métriques** : `channel_messages_sent_total{channel_type="telegram", direction="outbound"}`

### Configuration

| Variable | Description |
|----------|-------------|
| `CHANNELS_ENABLED` | Active/désactive le module channels global |
| `TELEGRAM_BOT_TOKEN` | Token du bot Telegram |
| `TELEGRAM_WEBHOOK_SECRET` | Secret pour validation signature webhook |

> Voir [CHANNELS_INTEGRATION.md](./CHANNELS_INTEGRATION.md) pour la documentation complète du module channels.

---

## Related Documentation

### Filtered display readers (2026-11-09)

The native alerts hub keeps its received/upcoming rubrics and independent lazy
sections. Search and category selection affect histories and upcoming items;
habit proposals remain independent and appear below the search/filter toolbar.
Ordering defaults to each section's established
order, with explicit recent/oldest/name choices. Upcoming dates mean trigger/due
dates, not an invented creation date; missing/disabled routine dates sort last.

Every owning backend reader filters the full authorized set before pagination,
counts that same set and ends ordering on an identifier. Name/body search sees
only fields displayed to this account, including the correct side of peer messages
and visible discussion openings. Shared Unicode normalization is applied to streamed
thin projections; name ordering retains a bounded heap, not an entire content list.
Routines alone filter client-side because their endpoint returns the whole collection.

A source failure leaves its badge unknown. A folded filtered section has no count
until read; it does not decrypt SMS or resolve contacts merely to display a badge.
Account/filter lifetimes retire old requests and callbacks, retained rows keep their
own page label, and later pages carry the first server creation cut. This cut excludes
later inserts, not subsequent edits/deletes; refresh starts from the first page.
SMS uses its separately bounded [native reader](SMS_INGESTION.md#native-alert-search-2026-11-09).

- [ADR-051: Reminder & Notification System](../architecture/ADR-051-Reminder-Notification-System.md)
- [ADR-046: Background Job Scheduling](../architecture/ADR-046-Background-Job-Scheduling.md)
- [CHANNELS_INTEGRATION.md](./CHANNELS_INTEGRATION.md)
- [REMINDERS.md](./REMINDERS.md)
