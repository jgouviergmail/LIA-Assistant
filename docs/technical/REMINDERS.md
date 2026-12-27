# Reminder & Notification System

## Overview

Le système de rappels permet aux utilisateurs de créer des rappels vocaux ou textuels, livrés à l'heure programmée dans la conversation, sur les appareils Firebase, les abonnements [ntfy](NTFY.md) et les canaux externes actifs. Les messages sont personnalisés via LLM en utilisant la personnalité de l'utilisateur et ses mémoires pertinentes. L'occurrence enregistrée permet ensuite de reporter ce qui a sonné ou d'arrêter sa série.

**ADR associé**: [ADR-051-Reminder-Notification-System](../architecture/ADR-051-Reminder-Notification-System.md)

---

## Quick Start

### Exemples d'utilisation

```
User: "Rappelle-moi d'appeler le médecin dans 2 heures"
Bot: "🔔 Rappel créé pour samedi 28 décembre 2025 à 16:30"

User: "Mes rappels"
Bot: "🔔 Tes rappels en attente :
      1. appeler le médecin - 28/12 à 16:30"

User: "Annule le prochain rappel"
Bot: "🔔 Rappel annulé : appeler le médecin"
```

---

## Recurrence et surface de gestion (2026-09-06)

Un rappel portait UN instant (`trigger_at`) et etait supprime apres
notification. Il porte desormais une `RecurrenceSpec` (`src/core/recurrence`),
la meme que les routines, et **le comportement historique est devenu un cas
particulier de la regle generale** :

```
next_arming(reminder) is None  ->  DELETE
sinon                          ->  trigger_at = l'instant rendu, status = pending
```

Une occurrence unique consommee rend `None` — donc « supprime apres
notification » et « reamorce » sont la meme ligne de code, sans branche qui
demanderait « ce rappel se repete-t-il ? ».

Trois consequences :

- **`trigger_at` reste NOT NULL.** Contrairement au `next_trigger_at` d'une
  routine, un rappel sans avenir n'existe pas : il est supprime. Arbitrage du
  proprietaire, 2026-09-06.
- **`retry_count` est remis a zero apres chaque notification reussie.** Il ne
  l'etait jamais, parce que la ligne mourait a cet endroit ; sans cela un
  rappel quotidien accumulait trois echecs sur des mois et se supprimait.
- **Un echec repete abandonne l'OCCURRENCE, pas la serie.** Trois echecs
  coutent un matin, pas tout le calendrier.

### Une seule autorite pour l'heure de declenchement

`POST /reminders` accepte **soit** un `trigger_at` (une occurrence unique)
**soit** une `recurrence`, jamais les deux. Envoyer les deux etait accepte et
l'instant de l'appelant gagnait : la carte annoncait « tous les jours a 08:00 »
et la notification arrivait a 23:00, jusqu'au premier reamorçage. Quand une
recurrence est fournie, l'instant arme en est **derive**.

De meme, `PATCH` refuse un `trigger_at` seul sur un rappel recurrent : le
reamorçage suivant relit la regle et jetterait l'instant manuel, donc la
modification semblerait s'annuler d'elle-meme.

### Le message n'est plus le meme selon l'occurrence

Le prompt ordonnait « Mention when the request was made » sans condition. Pour
un rappel quotidien cree il y a trois mois, le modele disait « tu m'as demande
il y a 3 mois » **chaque matin**. Deux fragments versionnes remplacent cette
ligne (`reminder_origin_once.txt`, `reminder_origin_recurring.txt`) : le second
interdit explicitement de citer la date de mise en place et cite la
planification a la place.

### Le fuseau suit le lecteur

Un changement de fuseau recalcule **tous** les rappels, ponctuels compris
(arbitrage du proprietaire) : une heure murale suit la personne. C'est un
changement de comportement — l'instant etait fige a la creation — assume pour
n'avoir qu'une seule regle. La composition vit dans
`infrastructure/scheduler/timezone_propagation.py`, avec les routines : un
second point d'appel serait un second endroit a ne pas oublier.

### La surface de gestion

| Route | Role |
|---|---|
| `GET /reminders` | Le hub : ce qui arrive, trois champs |
| `GET /reminders/detail` | L'ecran de reglages : recurrence, phrase, prochains instants |
| `POST /reminders` | Creation |
| `PATCH /reminders/{id}` | Modification (recurrence remplacee EN ENTIER) |
| `DELETE /reminders/{id}` | Suppression |
| `GET /reminders/firings/{firing_id}` | Ce qu'offre la bulle d'un rappel qui a sonné (2026-11-16) |
| `POST /reminders/firings/{firing_id}/snooze` | Reporter cette occurrence (`short`, `long`, `morning`) |
| `POST /reminders/firings/{firing_id}/stop` | Arrêter la série dont elle vient |

Le domaine refusait cette surface par conception jusqu'au 2026-09-06 ; le
proprietaire a renverse la decision. **Ce que le renversement ne change pas :
la liste n'est jamais un historique.** Une ligne est supprimee des qu'il ne lui
reste rien, donc il n'y a rien derriere elle a lister.

## Reporter un rappel qui a sonné (2026-11-16)

ADR-268 refusait le report : un appui ne pouvait pas dire QUELLE occurrence il
déplace (un rappel ponctuel est supprimé dès qu'il sonne, une série est déjà
réarmée). Chaque occurrence qui sonne est désormais enregistrée
(`reminder_firings`), et un appui nomme cette ligne, jamais le rappel.

| Surface | Ce qu'elle offre |
|---|---|
| Bulle du chat | Dans 10 min, Dans 1 h, Demain matin ; « Arrêter ce rappel » (confirmé) quand il a un avenir |
| Toast de la page ouverte | Le délai court |
| Appareil du « monde » | La rangée de la bulle |
| Telegram | Les mêmes boutons, réponse au-dessus de la conversation |
| Push web | Deux actions (le maximum d'un navigateur) ; le service worker poste avec la session et ouvre le chat si l'appui n'aboutit pas |

- **Une seule fois** : la copie et la marque s'écrivent dans une transaction, sous le
  verrou de la ligne de l'occurrence. Un second appui (autre appareil) lit le verdict
  du premier (`already_snoozed`).
- **La copie est un rappel ponctuel ordinaire** qui porte `first_asked_at` : son
  message dit qu'il REVIENT comme convenu (`reminder_origin_postponed.txt`).
- **« Demain matin »** se lit sur l'horloge du compte (`WallTime`), à
  `REMINDER_SNOOZE_MORNING_HOUR` ; appuyé avant 05:00, c'est le matin qui vient.
- **Refus nommés** : `expired` après `REMINDER_SNOOZE_WINDOW_HOURS`, `collides` quand
  la série revient avant l'instant demandé (les boutons restent, un délai plus court
  marche).
- **Jamais une porte** : une occurrence qu'on n'a pas pu écrire sonne quand même, sans
  bouton, et c'est compté (`reminder_firings_unrecorded_total`, panneau « Reminders »
  du tableau de bord proactif).
- **Aucun modèle, aucune ligne de registre** : un appui est un geste de la personne.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           REMINDER SYSTEM                                │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                     USER INTERACTION LAYER                        │  │
│  │                                                                   │  │
│  │  User ──► reminder_agent ──► reminder_tools ──► ReminderService  │  │
│  │                                                       │          │  │
│  │                                                       ▼          │  │
│  │                                              ┌───────────────┐   │  │
│  │                                              │  PostgreSQL   │   │  │
│  │                                              │   reminders   │   │  │
│  │                                              │   table       │   │  │
│  │                                              └───────────────┘   │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                   BACKGROUND PROCESSING LAYER                     │  │
│  │                                                                   │  │
│  │  APScheduler (@minute) ──► reminder_notification.py               │  │
│  │                                    │                              │  │
│  │                    ┌───────────────┼───────────────┐              │  │
│  │                    ▼               ▼               ▼              │  │
│  │            ┌───────────┐   ┌────────────┐   ┌───────────┐        │  │
│  │            │   User    │   │ Personality│   │  Memories │        │  │
│  │            │  Context  │   │   Context  │   │  (Vector) │        │  │
│  │            └─────┬─────┘   └─────┬──────┘   └─────┬─────┘        │  │
│  │                  └───────────────┼───────────────┘              │  │
│  │                                  ▼                              │  │
│  │                         ┌───────────────┐                       │  │
│  │                         │  LLM Message  │                       │  │
│  │                         │  Generation   │                       │  │
│  │                         └───────┬───────┘                       │  │
│  │                                 │                               │  │
│  │                    ┌────────────┼────────────┐                  │  │
│  │                    ▼            ▼            ▼                  │  │
│  │             ┌───────────┐ ┌──────────┐ ┌───────────┐           │  │
│  │             │    FCM    │ │  Redis   │ │Conversation│          │  │
│  │             │   Push    │ │  Pub/Sub │ │  Archive   │          │  │
│  │             └─────┬─────┘ └────┬─────┘ └───────────┘           │  │
│  │                   ▼            ▼                               │  │
│  │             ┌───────────┐ ┌──────────┐                         │  │
│  │             │  Mobile   │ │   SSE    │                         │  │
│  │             │   Apps    │ │  Stream  │                         │  │
│  │             └───────────┘ └──────────┘                         │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Components

### Domain Layer

| Component | Path | Description |
|-----------|------|-------------|
| **Models** | `src/domains/reminders/models.py` | Reminder, ReminderStatus |
| **Schemas** | `src/domains/reminders/schemas.py` | Pydantic schemas |
| **Service** | `src/domains/reminders/service.py` | Business logic + timezone conversion |
| **Repository** | `src/domains/reminders/repository.py` | DB operations + FOR UPDATE SKIP LOCKED |

### Agent Layer

| Component | Path | Description |
|-----------|------|-------------|
| **Tools** | `src/domains/agents/tools/reminder_tools.py` | 3 tools: create/list/cancel |
| **Manifests** | `src/domains/agents/reminders/catalogue_manifests.py` | Agent + tool manifests |
| **Domain Config** | `src/domains/agents/registry/domain_taxonomy.py` | Domain "reminder" definition |

### Infrastructure Layer

| Component | Path | Description |
|-----------|------|-------------|
| **Scheduler Job** | `src/infrastructure/scheduler/reminder_notification.py` | Background processing |
| **FCM Service** | `src/domains/notifications/service.py` | Push notification sending |
| **FCM Models** | `src/domains/notifications/models.py` | UserFCMToken model |

---

## Data Model

### Reminder Table

```sql
CREATE TABLE reminders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content TEXT NOT NULL,             -- "appeler le médecin"
    original_message TEXT NOT NULL,    -- "rappelle-moi d'appeler..."
    trigger_at TIMESTAMPTZ NOT NULL,   -- ALWAYS UTC
    user_timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Paris',
    status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- pending/processing/cancelled
    retry_count INTEGER NOT NULL DEFAULT 0,
    notification_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indexes for scheduler performance
CREATE INDEX ix_reminders_user_id ON reminders(user_id);
CREATE INDEX ix_reminders_trigger_at ON reminders(trigger_at);
CREATE INDEX ix_reminders_status ON reminders(status);
```

### UserFCMToken Table

```sql
CREATE TABLE user_fcm_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token TEXT NOT NULL UNIQUE,        -- FCM token (very long)
    device_type VARCHAR(20) NOT NULL,  -- 'android', 'ios', 'web'
    device_name VARCHAR(100),          -- "iPhone de Jean"
    is_active BOOLEAN NOT NULL DEFAULT true,
    last_used_at TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ix_user_fcm_tokens_user_id ON user_fcm_tokens(user_id);
```

---

## Tools Reference

### create_reminder_tool

Crée un rappel pour l'utilisateur.

**Trois façons de dire QUAND, mutuellement exclusives.** En envoyer deux est
refusé plutôt qu'arbitré : elles peuvent se contredire, et le rappel
annoncerait une heure pour arriver à une autre.

| Name | Type | Required | Description |
|------|------|----------|-------------|
| `content` | string | ✅ | Ce dont l'utilisateur veut être rappelé (résumé) |
| `original_message` | string | ✅ | Message original complet de l'utilisateur |
| `trigger_datetime` | string | — | **(1)** Une occurrence unique, ISO en heure LOCALE |
| `relative_trigger` | string | — | **(2)** FOR_EACH : `ISO\|OFFSET\|@TIME`, relatif à un événement |
| `repeat` | string | — | **(3)** `once`, `daily`, `weekly`, `monthly`, `yearly` |
| `times` | array | — | Heures `HH:MM` ; plusieurs valeurs = plusieurs déclenchements le MÊME jour |
| `repeat_every` | int | — | Une période sur N (2 = une semaine sur deux) |
| `weekdays` | array | — | Jours ISO 1=Lundi..7=Dimanche |
| `month_days` | array | — | Quantièmes 1..31, ou -1 pour le dernier jour |
| `months` | array | — | Mois 1..12 |
| `nth_weekday` | string | — | `<nième>:<jour>`, `2:2` = le 2e mardi |
| `every_minutes` | int | — | Un pas dans une fenêtre, au lieu de `times` |
| `window_start` / `window_end` | string | — | Bornes de cette fenêtre |
| `until_date` | string | — | Dernier jour servi (pas avec `max_occurrences`) |
| `max_occurrences` | int | — | Nombre de DÉCLENCHEMENTS (pas de jours) |
| `starting_on` | string | — | Début de série, et PHASE quand `repeat_every` > 1 |

Dans `relative_trigger`, `-1d` garde l'heure affichée ; `-2h` et `-30m` comptent le
temps qui passe, même la nuit où les horloges changent (ADR-318). L'instant est rendu
avec son décalage : une heure affichée deux fois en nomme deux.

Le vocabulaire est déclaré une seule fois
(`registry/recurrence_parameters.py`), traduit une seule fois
(`core/recurrence/dictation.py`), et chaque outil publie **ses propres**
bornes : 48 déclenchements par jour pour un rappel, 12 pour une routine.

**Output** — une planification est confirmée COMME une planification :
```json
{
    "success": true,
    "reminder_id": "550e8400-e29b-41d4-a716-446655440000",
    "message": "🔔 Rappel récurrent créé : Tous les jours à 08:00",
    "content": "prendre les vitamines",
    "trigger_at_formatted": "lundi 7 septembre 2026 à 08:00",
    "schedule_human": "Tous les jours à 08:00"
}
```

**Rate Limit**: `RATE_LIMIT_DEFAULT_WRITE_CALLS` par compte et par fenêtre (`RATE_LIMIT_DEFAULT_WRITE_WINDOW`)

---

### list_reminders_tool

Liste les rappels en attente de l'utilisateur, ou tous ceux qui sonnent un jour donné.

**Parameters**:
- `on_day` (optionnel) : une date ou un instant ISO 8601. Seuls les rappels qui sonnent
  ce jour-là, dans le fuseau de la personne, sont rendus ; un instant (l'échéance d'un
  ticket, le début d'un événement) vaut le jour local où il tombe
  (`core/date_contract.local_day_bounds`). Une valeur illisible est refusée
  (`INVALID_INPUT`, le format et la date du jour), jamais remplacée par « tous les
  rappels » (ADR-310). Le texte est UN : le manifeste et le schéma `@tool` lisent
  `ON_DAY_DESCRIPTION`. Il vaut pour UN jour : pour une période de plusieurs jours,
  le paramètre est omis et la page des rappels en attente vient la plus proche
  d'abord (E05 : « les trois prochains jours » découpés en un appel par jour,
  aujourd'hui et les deux suivants, laissaient le rappel du troisième jour non lu).

« Sonne ce jour-là » se lit sur la récurrence, par le moteur unique (ADR-268) : un
rappel garde seulement sa PROCHAINE échéance dans `trigger_at`, et un rappel quotidien
dû demain sonne aussi le surlendemain. `reminders/service.fires_within` interroge
`slots_between` à partir de la prochaine échéance, pour tout rappel (un rappel unique
est `freq='once'`). Une récurrence stockée illisible se replie sur `trigger_at`. La
fenêtre lit TOUS les rappels dus avant sa fin, page par page : la page bornée des agents
n'est pas une limite sur les rappels d'un jour (ADR-185). Né de la qualification du
mode automatique (ADR-390, E08) : sans jour, le plan listait tout et laissait la réponse
comparer les dates, et elle répondait « aucun rappel ce jour-là » au-dessus du rappel
de ce jour.

**Output**:
```json
{
    "success": true,
    "reminders": [
        {
            "id": "550e8400-e29b-41d4-a716-446655440000",
            "content": "appeler le médecin",
            "trigger_at": "2025-12-29T09:00:00Z",
            "trigger_at_formatted": "29/12 à 10:00"
        }
    ],
    "total": 1,
    "message": "🔔 Tes rappels en attente :\n  1. appeler le médecin - 29/12 à 10:00"
}
```

**Rate Limit**: `RATE_LIMIT_DEFAULT_READ_CALLS` par compte et par fenêtre (`RATE_LIMIT_DEFAULT_READ_WINDOW`)

---

### cancel_reminder_tool

Annule un rappel en attente.

**Parameters**:
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `reminder_identifier` | string | ✅ | UUID ou référence naturelle |

**Supported identifiers**:
- UUID direct: `"550e8400-e29b-41d4-a716-446655440000"`
- Natural references: `"next"`, `"le prochain"`, `"prochain"`, `"first"`, `"premier"`
- Last reminder: `"last"`, `"le dernier"`
- Numeric index: `"1"`, `"2"`, `"3"` (from list)
- Content match: `"médecin"` → matches "appeler le médecin"

**Output**:
```json
{
    "success": true,
    "reminder_id": "550e8400-e29b-41d4-a716-446655440000",
    "content": "appeler le médecin",
    "message": "🔔 Rappel annulé : appeler le médecin"
}
```

**Rate Limit**: `RATE_LIMIT_DEFAULT_WRITE_CALLS` par compte et par fenêtre (`RATE_LIMIT_DEFAULT_WRITE_WINDOW`)

---

## Background Job

### Configuration

```python
# apps/api/src/core/constants.py
SCHEDULER_JOB_REMINDER_NOTIFICATION = "reminder_notification"

# apps/api/src/main.py
scheduler.add_job(
    process_pending_reminders,
    trigger="interval",
    minutes=1,  # Every minute
    id=SCHEDULER_JOB_REMINDER_NOTIFICATION,
    name="Process pending reminders and send notifications",
    replace_existing=True,
)
```

### Processing Flow

```
1. SELECT reminders WHERE status='pending' AND trigger_at <= NOW()
   FOR UPDATE SKIP LOCKED  -- Concurrency safety

2. For each reminder:
   a. Set status = 'processing' (atomic)
   b. Load user context (timezone, language)
   c. Load personality (optional)
   d. Search relevant memories (semantic, top 5 with score >= 0.6)
   e. Generate personalized message via LLM
   f. Record the occurrence that rings (reminder_firings) — never a gate
   g. Send FCM push notification to all user devices (+ Telegram buttons)
   h. Archive message in conversation history
   i. Publish to Redis for SSE real-time
   j. Re-arm from the recurrence, or DELETE when nothing follows

   After the batch, each tick purges a batch of occurrences whose snooze window
   closed, in a session of its own: a failed purge never stops a reminder.

3. On failure:
   - retry_count++
   - If retry_count >= 3: abandon THIS occurrence — re-arm the next one, or
     DELETE when there is none
   - Else: status = 'pending' (retry next minute)
```

**`processing` is a lease, not a terminal state.** Step 1 only ever selects
`pending` rows, so the flip at 2.a is what stops two concurrent passes from
firing the same reminder twice. It follows that **every early exit must put the
row back to `pending`**, or the reminder becomes unselectable forever — no
error, no log, no notification. Two exits do so:

| Early exit | Why the lease is released |
|---|---|
| User blocked by a usage limit (checked before any DB/LLM work) | The block is a **budget window**, therefore temporary — the reminder must fire on a later tick |
| User is inactive (deactivated account) | Deactivation is **reversible**; deleting would destroy a reminder the user may still want. Hard deletion belongs to the account purge (`user_data_map`) and to the FK cascade |

An orphan reminder (user row gone) is the one early exit that *deletes* rather
than releasing: there is nobody left to notify.

---

## LLM Message Generation

### Input Context

```python
# Context provided to LLM for message generation:
{
    "persona_prompt": "Tu es un assistant amical...",  # From personality
    "original_message": "rappelle-moi d'appeler le médecin demain",
    "reminder_content": "appeler le médecin",
    "elapsed_text": "il y a 2 heures",  # Since creation
    "created_at_text": "le 27/12 à 15:30",
    "trigger_text": "17:30",  # Current time in user timezone
    "memory_section": "MÉMOIRES PERTINENTES:\n- Préfère les rappels courts...",
    "user_language": "fr",
}
```

### Token Tracking

```python
# Token usage is tracked per reminder:
run_id = f"reminder_{reminder.id}_{uuid.uuid4().hex[:8]}"

await chat_repo.create_or_update_token_summary(
    run_id=run_id,
    summary_data={
        FIELD_TOKENS_IN: result.tokens_in,    # ~200-300 tokens
        FIELD_TOKENS_OUT: result.tokens_out,  # ~50-100 tokens
        FIELD_TOKENS_CACHE: result.tokens_cache,
        FIELD_COST_EUR: cost_eur,
    },
)
```

### What the call asks for (ADR-285)

The message is two sentences, so the call **declares no reasoning** rather than
a small budget: `short_answer_config("response", max_tokens=REMINDER_MESSAGE_MAX_TOKENS, temperature=0.7)`
(`core/llm_config_helper.py`) takes the slot's own configuration, resolves its
reasoning profile through the ADR-245 seam and, where the model can stop
reasoning (`can_disable`, known family), stores `ReasoningIntent(level="none")`
and the answer budget. Where reasoning is mandatory or the family unknown, the
slot's budget stays — a cap that includes the thinking is not a cap on the
answer. Measured 2026-09-12 on production before this rule: `max_tokens=150`
on a model that thinks by default bought 150 tokens of hidden chain of thought
and an empty answer, three times out of three; after it, 35-48 output tokens
and a message every time.

### Fallback

The written sentence (`ProactiveMessages.reminder_fallback_body`, six
languages) goes out in three cases, never « 🔔 » alone:

| Case | Spend accounted |
|---|---|
| The model call raised (timeout, rate limit, provider error) | no call, nothing |
| The answer came back **empty** | yes — the call happened |
| The provider did not finish the answer: **cut** or **declined** (`llm/answer_text`, ADR-285) | yes |

The last two log `reminder_message_empty` with the model, the reason
(`unanswered_reason`) and the reasoning token count (`reasoning_tokens_of`). Usage is read
through the ONE reader (`usage_metadata.py`: `tokens_from_response`,
`model_name_of_response`) — the local copy this replaced billed every reminder
to an unnamed model at zero.

---

## FCM Integration

### Requirements

1. **Firebase Project**: Create project at https://console.firebase.google.com/
2. **Service Account**: Download credentials JSON
3. **Environment Variable**:
   ```bash
   FIREBASE_CREDENTIALS_PATH=/path/to/firebase-credentials.json
   ```

### Token Registration (Client)

```javascript
// Flutter/React Native example
const token = await messaging.getToken();
await api.post('/users/me/fcm-tokens', {
    token: token,
    device_type: 'android',  // 'ios', 'web'
    device_name: 'Pixel 8 Pro'
});
```

### Platform-Specific Configuration

```python
# Android
android=messaging.AndroidConfig(
    priority="high",
    notification=messaging.AndroidNotification(
        click_action="OPEN_CHAT",
        channel_id="reminders",
    ),
),

# iOS (APNs)
apns=messaging.APNSConfig(
    payload=messaging.APNSPayload(
        aps=messaging.Aps(
            alert=messaging.ApsAlert(title=title, body=body),
            sound="default",
            badge=1,
        ),
    ),
),

# Web Push
webpush=messaging.WebpushConfig(
    notification=messaging.WebpushNotification(
        title=title,
        body=body,
        icon="/icon-192x192.png",
        require_interaction=True,
    ),
),
```

---

## Real-time Updates (SSE)

### Redis Pub/Sub

```python
# On notification send
channel = f"user_notifications:{reminder.user_id}"
await redis.publish(
    channel,
    json.dumps({
        "type": "reminder",
        "content": message,
        "reminder_id": str(reminder.id),
        "title": title,
        # When the occurrence was recorded (ADR-268 amendment 2026-11-16):
        "firing_id": str(offer.firing_id),
        "snooze_short_minutes": settings.reminder_snooze_short_minutes,
    }, ensure_ascii=False),
)
```

### Client Subscription

```javascript
// SSE client example
const eventSource = new EventSource('/api/v1/notifications/stream');
eventSource.addEventListener('notification', (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'reminder') {
        showNotification(data.title, data.content);
    }
});
```

---

## Timezone Handling

### Conversion Logic

```
USER INPUT (local time)
    ↓
convert_to_utc(local_dt, user_timezone)
    ↓
STORAGE (UTC)
    ↓
trigger_at <= NOW(UTC)
    ↓
DISPLAY (convert back to user timezone)
```

### Example

```python
# User in Paris (UTC+1) says: "rappelle-moi à 10h"
# Current time: 9:00 local (08:00 UTC)

# Input: 2025-12-28T10:00:00 (local, naive)
# Stored: 2025-12-28T09:00:00+00:00 (UTC)
# Displayed: "10:00" (converted to Europe/Paris)
```

---

## Prometheus Metrics

```python
# Job duration
background_job_duration_seconds.labels(job_name="reminder_notification").observe(duration)

# Job errors
background_job_errors_total.labels(job_name="reminder_notification").inc()

# Reminder-specific metrics (recommended additions)
# reminder_notifications_sent_total{status="success"|"failed"}
# reminder_generation_latency_seconds
# reminder_fcm_delivery_total{status="success"|"failed"|"no_tokens"}
```

---

## Error Handling

### Common Errors

| Error | Cause | Resolution |
|-------|-------|------------|
| `ResourceNotFoundError` | Reminder not found or wrong user | Return user-friendly message |
| `ResourceConflictError` | Reminder not in pending state | Cannot cancel non-pending |
| `FCM InvalidToken` | Token expired or invalid | Deactivate token, retry on other devices |
| `LLM Timeout` | LLM generation failed | Use fallback message |

### Retry Policy

- **MAX_RETRIES**: 3
- **Retry on**: FCM errors, LLM errors, DB errors
- **No retry on**: User errors, validation errors
- **After max retries**: DELETE reminder + log error

---

## Testing

### Unit Tests

```python
# tests/domains/reminders/test_reminder_service.py

async def test_create_reminder_converts_timezone():
    """Test that local time is converted to UTC."""
    service = ReminderService(db)

    reminder = await service.create_reminder(
        user_id=user_id,
        data=ReminderCreate(
            content="test",
            trigger_at=datetime(2025, 12, 28, 10, 0),  # 10:00 local
            original_message="test message",
        ),
        user_timezone="Europe/Paris",
    )

    # Paris is UTC+1, so 10:00 Paris = 09:00 UTC
    assert reminder.trigger_at.hour == 9
    assert reminder.trigger_at.tzinfo is not None


async def test_cancel_by_natural_reference():
    """Test canceling with 'next' reference."""
    service = ReminderService(db)

    # Create two reminders
    r1 = await service.create_reminder(...)  # trigger_at: now + 1h
    r2 = await service.create_reminder(...)  # trigger_at: now + 2h

    # Cancel "next" should cancel r1
    cancelled = await service.resolve_and_cancel(user_id, "next")
    assert cancelled.id == r1.id
```

### Integration Tests

```python
# tests/integration/test_reminder_notification.py

async def test_reminder_notification_flow():
    """Test full reminder notification flow."""
    # 1. Create reminder
    reminder = await create_reminder(trigger_at=now - timedelta(minutes=1))

    # 2. Run scheduler job
    stats = await process_pending_reminders()

    # 3. Verify results
    assert stats["processed"] == 1
    assert stats["notified"] == 1

    # 4. Verify reminder deleted
    deleted = await reminder_repo.get_by_id(reminder.id)
    assert deleted is None

    # 5. Verify archived in conversation
    messages = await conv_service.get_messages(user_id)
    assert any("🔔" in m.content for m in messages)
```

---

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `FIREBASE_CREDENTIALS_PATH` | - | Path to Firebase service account JSON |
| `MEMORY_ENABLED` | `true` | Enable memory search for personalization |
| `MEMORY_MIN_SCORE` | `0.6` | Minimum score for relevant memories |

### Constants

```python
# apps/api/src/core/constants.py
SCHEDULER_JOB_REMINDER_NOTIFICATION = "reminder_notification"

# apps/api/src/infrastructure/scheduler/reminder_notification.py
MAX_RETRIES = 3
```

---

## Troubleshooting

### Reminders not triggering

1. Check scheduler is running:
   ```bash
   docker logs api 2>&1 | grep "reminder_notification_job_scheduled"
   ```

2. Check for pending reminders:
   ```sql
   SELECT * FROM reminders
   WHERE status = 'pending' AND trigger_at <= NOW()
   ORDER BY trigger_at;
   ```

3. Check job errors:
   ```bash
   docker logs api 2>&1 | grep "reminder_notification_failed"
   ```

4. Check for reminders stuck holding a lease — a row left in `processing` is
   invisible to the selection query and will never fire again:
   ```sql
   SELECT id, user_id, trigger_at, retry_count FROM reminders
   WHERE status = 'processing' AND trigger_at < NOW() - INTERVAL '5 minutes';
   ```
   The loop releases the lease on every early exit, so a non-empty result means
   the process died mid-pass (before the transaction committed) or a new exit
   path forgot to release. Set the rows back to `pending` to recover them.

### No FCM notifications

1. Check Firebase credentials:
   ```bash
   ls -la $FIREBASE_CREDENTIALS_PATH
   ```

2. Check user has active tokens:
   ```sql
   SELECT * FROM user_fcm_tokens
   WHERE user_id = 'xxx' AND is_active = true;
   ```

3. Check FCM logs:
   ```bash
   docker logs api 2>&1 | grep "fcm_"
   ```

### Message not personalized

1. Check memory enabled:
   ```bash
   echo $MEMORY_ENABLED
   ```

2. Check memories exist:
   ```python
   store = await get_tool_context_store()
   results = await store.asearch((user_id, "memories"), query=content)
   ```

3. Check LLM logs:
   ```bash
   docker logs api 2>&1 | grep "reminder_message_generation"
   ```

---

## Distinction : Reminders vs Scheduled Actions vs Heartbeat

LIA possede 3 systemes de notifications qui servent des cas d'usage differents :

| Critere | Reminders | Scheduled Actions | Heartbeat Autonome |
|---------|-----------|-------------------|-------------------|
| **Declencheur** | Utilisateur (ex: "rappelle-moi...") | Utilisateur (action planifiee recurrente) | LLM (decision autonome) |
| **Frequence** | Ponctuelle ou recurrente (`RecurrenceSpec`) | Recurrente (`RecurrenceSpec`) | Periodique (scheduler) |
| **Contenu** | Message LLM personnalise | Resultat d'execution d'action | Message LLM contextuel |
| **Suppression apres envoi** | Quand plus rien ne suit (DELETE) | Non (la ligne s'affiche « terminee ») | Non (audit trail) |
| **Intelligence** | LLM pour message uniquement | Execution d'action LangGraph | LLM pour decision ET message |
| **Sources de contexte** | Memoires + personnalite | Parametres de l'action | Calendar + Weather + Tasks + Interests + Memories + Activity |
| **Feature flag** | Aucun (toujours actif) | Aucun (toujours cable) | `HEARTBEAT_ENABLED` |
| **Canaux de delivery** | FCM + SSE | FCM + SSE + Telegram | FCM + SSE + Telegram |

### Quand utiliser quoi ?

- **Reminders** : L'utilisateur veut etre rappele d'une chose precise a un moment precis
  - "Rappelle-moi d'appeler Marie demain a 9h"
  - One-shot, supprime apres envoi

- **Scheduled Actions** : L'utilisateur veut automatiser une action recurrente
  - "Envoie-moi un resume de mes emails chaque lundi a 8h"
  - Recurrent, execute une action complete du pipeline agent

- **Heartbeat Autonome** : LIA prend l'initiative de notifier quand c'est pertinent
  - "Il va pleuvoir dans 2h, pense a prendre ton parapluie"
  - Autonome, base sur l'agregation multi-sources

---

## Related Documentation

- [ADR-051: Reminder & Notification System](../architecture/ADR-051-Reminder-Notification-System.md)
- [ADR-046: Background Job Scheduling](../architecture/ADR-046-Background-Job-Scheduling.md)
- [ADR-019: Agent Manifest Catalogue System](../architecture/ADR-019-Agent-Manifest-Catalogue-System.md)
- [ADR-037: Semantic Memory Store](../architecture/ADR-037-Semantic-Memory-Store.md)
- [SCHEDULED_ACTIONS.md](../technical/SCHEDULED_ACTIONS.md) — Documentation technique Actions Planifiees
- [HEARTBEAT_AUTONOME.md](../technical/HEARTBEAT_AUTONOME.md) — Documentation technique Heartbeat Autonome
- [GUIDE_SCHEDULED_ACTIONS.md](../guides/GUIDE_SCHEDULED_ACTIONS.md) — Guide pratique Actions Planifiees
- [GUIDE_HEARTBEAT_PROACTIVE_NOTIFICATIONS.md](../guides/GUIDE_HEARTBEAT_PROACTIVE_NOTIFICATIONS.md) — Guide pratique Heartbeat
