# Guide Pratique : Actions Planifiees (Scheduled Actions)

> Guide pratique pour les developpeurs souhaitant comprendre, configurer, etendre et debugger le systeme d'actions planifiees recurrentes de LIA.
> Version 1.1 - 2026-10-12

---

## Table des Matieres

- [1. Introduction](#1-introduction)
- [2. Architecture](#2-architecture)
- [3. Configuration](#3-configuration)
- [4. API Endpoints](#4-api-endpoints)
- [5. Types d'Actions](#5-types-dactions)
- [6. Timezone Handling](#6-timezone-handling)
- [7. Retry Logic](#7-retry-logic)
- [8. Notifications](#8-notifications)
- [9. Comparaison Reminders vs Scheduled Actions vs Heartbeat](#9-comparaison-reminders-vs-scheduled-actions-vs-heartbeat)
- [10. Testing](#10-testing)
- [11. Troubleshooting](#11-troubleshooting)

---

## 1. Introduction

### Qu'est-ce qu'une action planifiee ?

Les **Scheduled Actions** permettent aux utilisateurs de configurer des taches recurrentes executees automatiquement par l'assistant selon un calendrier defini. Chaque action consiste en :

- Un **titre** descriptif (ex: "Meteo du jour")
- Un **prompt d'instruction** envoye au pipeline d'agents (ex: "Recherche la meteo du jour")
- Un **calendrier** : jours de la semaine (ISO 1-7) + heure/minute en timezone locale
- Un **fuseau horaire** (herite du profil utilisateur)

Le resultat de chaque execution est automatiquement archive dans la conversation de l'utilisateur et notifie via FCM push et Redis SSE.

### Exemples concrets

| Titre | Jours | Heure | Prompt |
|-------|-------|-------|--------|
| Meteo du jour | Tous les jours | 08:00 | "Recherche la meteo du jour" |
| Veille IA | Lun, Mer, Ven | 19:30 | "Recherche les 5 dernieres actualites IA" |
| Synthese weekend | Sam, Dim | 09:00 | "Affiche mes taches, emails, rdv, rappels" |

### Difference avec les Reminders

Les **Reminders** sont des rappels crees via le langage naturel ("Rappelle-moi d'appeler le medecin dans 2 heures") ou depuis leur section de reglages. Depuis 2026-09-06 ils portent la meme `RecurrenceSpec` que les routines : un rappel ponctuel est une recurrence d'une seule occurrence, et une ligne est supprimee des qu'il ne lui reste plus rien a servir.

Les **Scheduled Actions** sont des routines configurées dans les réglages ou par une commande conversationnelle autorisée et confirmée. Elles persistent et se reprogramment automatiquement apres chaque execution.

### La page des routines (ADR-265)

Les cartes sont triees a l'affichage par heure de declenchement (heure, minute, titre en tri linguistique, id) et NUMEROTEES dans cet ordre ; l'ordre de l'API (`next_trigger_at`) n'est pas modifie, le hub, le briefing et l'outil d'automatisation en dependent. Une routine en pause garde son rang ; une creation ou un changement d'horaire renumerote. Au-dessus de la liste, une grille heures × jours (`ScheduledActionsTimeline`, une vraie `<table>`) place chaque routine a son heure murale sur ses jours, et colore chaque cellule de la semaine en cours depuis `GET /scheduled-actions/week` : blanc non executee, vert executee, rouge en erreur, ambre proposee en attente d'accord, gris en pause ; anneau pour une routine conditionnelle, pulsation pendant une execution. Une puce est un bouton nomme « rang, titre, heure, etat » qui amene et focalise la carte. Quand la lecture de la semaine echoue, la grille se dessine quand meme, toutes puces blanches, et le dit. Le spinner ne s'affiche qu'au PREMIER chargement (`initialLoading`) ; un sondage marque la region `aria-busy` sans demonter les cartes.

---

## 2. Architecture

### Schema global

```
[User Settings UI] --CRUD--> [Router/Service] --DB--> [scheduled_actions]
                    |                                          |
       [POST /execute] (test)                                 |
                    |                                          |
[APScheduler 60s] --poll--> [scheduled_action_executor.py]    |
       |                              |                        |
       |  1. Leader scheduler        |                        |
       |  2. recover_stale_executing  |                        |
       |  3. get_and_lock_due_actions (FOR UPDATE SKIP LOCKED) |
       |  4. COMMIT (release locks)                            |
       |  5. Pour chaque action :                              |
       |     a. Guard: HITL pending check                      |
       |     b. stream_chat_response(auto_approve_plan=True)   |
       |     c. FCM + SSE notification                         |
       |     d. rearm_after (core/recurrence)                  |
       |     e. mark_execution_success / failure               |
```

### Fichiers du domaine

| Fichier | Role |
|---------|------|
| `domains/scheduled_actions/models.py` | Modele SQLAlchemy `ScheduledAction` + enum `ScheduledActionStatus` |
| `domains/scheduled_actions/schemas.py` | Pydantic v2 : `ScheduledActionCreate`, `Update`, `Response`, `ListResponse` |
| `domains/scheduled_actions/repository.py` | `BaseRepository` + requetes scheduler (`FOR UPDATE SKIP LOCKED`, recovery) |
| `domains/scheduled_actions/service.py` | CRUD + toggle + recalcul timezone cascade |
| `domains/scheduled_actions/router.py` | 7 endpoints FastAPI (`/week` declare AVANT `/{action_id}`) |
| `core/recurrence/schedule.py` | `week_slots()` / `day_slots()` / `served_slot()` / `rearm_after()` / `latest_occurrence()` — les questions qu'une chose planifiee pose au moteur. Le module vivait dans ce domaine tant que seule une routine les posait ; les rappels l'ont refute, il est remonte dans `core` |
| `domains/scheduled_actions/run_repository.py` | Historique des executions `scheduled_action_runs` : insertion au resultat, lecture par semaine, purge par age (ADR-265) |
| `domains/scheduled_actions/runs.py` | `record_run()` : une ligne par sortie de l'executeur, dans un SAVEPOINT, jamais fatale |
| `domains/scheduled_actions/week.py` | Pliage pur de la semaine en cours : une cellule = le DERNIER run dont `slot_at` est EGAL a l'instant du creneau |
| `infrastructure/scheduler/scheduled_action_executor.py` | Job scheduler `process_scheduled_actions()` + `execute_single_action()` |

### Modele de donnees

```
scheduled_actions
+-- id (UUID, PK)
+-- user_id (UUID, FK users.id CASCADE)
+-- title (String 200)
+-- action_prompt (Text)
+-- recurrence (JSONB, nullable) -- RecurrenceSpec d'une routine time ; NULL pour une routine condition (ADR-322)
+-- trigger_kind (String 20: time|condition|webhook) -- UNE horloge : la recurrence, les verifications du systeme, ou l'appel signe d'un autre systeme (ADR-386)
+-- condition_config (JSONB, nullable) -- routine condition : {type, parametres, until}
+-- condition_state (JSONB, nullable) -- registre des faits deja vus
+-- user_timezone (String 50, default "Europe/Paris")
+-- next_trigger_at (DateTime TZ, UTC, nullable) -- Calcule ; NULL = plus rien apres
+-- is_enabled (Boolean, default true)
+-- status (String 20: active|executing|error)
+-- execution_token (UUID, nullable) -- identité de réservation
+-- last_executed_at (DateTime TZ, nullable)
+-- execution_count (Integer, default 0)
+-- consecutive_failures (Integer, default 0)
+-- last_error (Text, nullable)
+-- created_at, updated_at (DateTime TZ)
```

**Index partiel** (hot path du scheduler) : `ix_scheduled_actions_due` sur `next_trigger_at WHERE is_enabled=true AND status='active'`

```
scheduled_action_runs (ADR-265)
+-- id (UUID, PK)
+-- scheduled_action_id (UUID, FK scheduled_actions.id CASCADE)
+-- user_id (UUID, FK users.id CASCADE)
+-- slot_at (DateTime TZ, nullable) -- le creneau SERVI ; NULL = repetition (Tester avant l'heure)
+-- started_at, ended_at (DateTime TZ, UTC)
+-- outcome (VARCHAR 20 + CHECK reel : success|failure|skipped_condition|proposed|skipped_hitl|skipped_busy|skipped_quota|skipped_late)
+-- attempts (SmallInteger) -- 0 quand le pipeline n'a pas tourne
+-- manual (Boolean) -- lance par l'utilisateur
+-- error (Text, nullable, tronquee)
```

Une ligne par tick, ecrite AU RESULTAT dans la meme transaction que `mark_execution_success` / `mark_execution_failure`, jamais avant : un crash en cours de run ne laisse aucune ligne. Un run du est rattache a son instant du ; un « Tester » lance APRES le creneau du jour le sert (et le recolore), lance avant il ne sert rien. Retention bornee par `SCHEDULED_ACTIONS_RUNS_RETENTION_DAYS`, purgee a l'etape 0 de chaque tick de l'executeur, dans sa propre session.

### Statuts (`ScheduledActionStatus`)

| Statut | Description |
|--------|-------------|
| `active` | Prete pour execution au prochain declenchement |
| `executing` | En cours d'execution (verrouillee par le scheduler) |
| `error` | Auto-desactivee apres trop d'echecs consecutifs |

### Réservation d'une exécution manuelle

L'UI et les commandes applicatives passent par
`ScheduledActionService.reserve_manual_execution()` : la ligne appartenant au
compte est verrouillée et un lancement déjà `executing` est refusé. La
réservation porte un `execution_token` opaque. La récupération d'un état
ancien et le règlement d'un run libèrent ce token.

Une commande conversationnelle peut attendre la fin du tour actif. Sa reprise
conserve la configuration confirmée et son échéance, puis
`application/routine_execution_policy.py::authorize_reserved_routine()` relit
l'autorité, le token, le statut, le snapshot et l'expiration après les lectures
et avant l'inférence. Une réservation obsolète est annulée seulement si son
token correspond encore ; elle ne libère ni ne consomme une réservation plus
récente. Ce contrôle ne promet pas une transaction exactement une fois chez un
fournisseur externe. Voir [les commandes applicatives](../technical/APPLICATION_COMMANDS.md).

### Pipeline d'execution

L'exécuteur utilise `stream_chat_response()` avec `auto_approve_plan=True`, qui injecte `state["plan_approved"] = True` dans l'état LangGraph — un drapeau inerte : le routeur le remet à `None` au début de chaque tour, avant tout lecteur. Une routine en mode pipeline rencontre donc les clarifications du validateur comme un tour tapé (voir [SCHEDULED_ACTIONS.md](../technical/SCHEDULED_ACTIONS.md), « Pas de contournement HITL »).

Avant exécution, une **garde HITL** lit l'enregistrement de question en attente dans Redis (`conversation_has_pending_hitl`) — celui sur lequel le chat route la réponse de la personne, jamais le checkpoint du graphe. S'il en existe un, l'action est ignorée sans erreur et reprogrammée au prochain cycle.

> **Source automatisée** : l'exécuteur transmet `is_automated_source=True` dans `configurable`. `response_node` lit ce drapeau pour exclure les extractions post-réponse de mémoire, intérêts, journal et psyché. Le préfixe de `session_id` n'est pas ce contrôle.

---

## 3. Configuration

### Disponibilité

Il n'existe pas de réglage `SCHEDULED_ACTIONS_ENABLED`. Le routeur et le job sont
enregistrés par les étapes de startup ; chaque routine conserve son état
d'activation, ses droits, ses limites et sa garde HITL. Les réglages du scheduler
bornent délais, concurrence et reprise. Une variable `.env` non déclarée ne
désactive pas ce domaine.

### Constantes

Toutes les constantes sont definies dans `apps/api/src/core/constants.py` :

| Constante | Valeur | Description |
|-----------|--------|-------------|
| `SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS` | `60` | Intervalle du scheduler job (secondes) |
| `SCHEDULED_ACTIONS_MAX_PER_USER` | `20` | Limite d'actions par utilisateur |
| `SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS` | `300` | Budget d'une tentative (5 min), jamais sous les appels modèle d'un tour (ADR-221) |
| `SCHEDULED_ACTIONS_MAX_RETRIES` | `1` | Retries sur erreur transitoire (2 tentatives max) |
| `SCHEDULED_ACTIONS_RETRY_DELAY_SECONDS` | `30` | Delai entre retries (secondes) |
| `SCHEDULED_ACTIONS_STALE_TIMEOUT_MINUTES` | `10` | Seuil recovery pour actions bloquees en `executing` ; jamais applique sous le pire cas d'un run |
| `SCHEDULED_ACTIONS_MAX_CONSECUTIVE_FAILURES` | `5` | Seuil avant auto-disable |
| `SCHEDULED_ACTIONS_BATCH_SIZE` | `50` | Nombre max d'actions traitees par cycle |
| `SCHEDULED_ACTIONS_MIN_STEP_MINUTES` | `…_DEFAULT` | Pas minimal d'une routine a intervalle regulier (minutes) — ADR-268 amendement 2026-10-30 |
| `SCHEDULED_ACTIONS_MAX_TIMES_PER_DAY` | `…_DEFAULT` | Executions au plus par jour d'une routine a heures fixes ou a intervalle — ADR-268 amendement 2026-10-30 |
| `SCHEDULED_ACTIONS_CONDITION_CHECK_MINUTES` | `…_DEFAULT` | Cadence de verification d'une routine sur condition (courrier, taches, agenda, documents) — ADR-322 |
| `SCHEDULED_ACTIONS_WEATHER_CHECK_MINUTES` | `…_DEFAULT` | Cadence d'une routine meteo — ADR-322 |
| `SCHEDULED_ACTIONS_PAGE_CHECK_MINUTES` | `…_DEFAULT` | Cadence de lecture d'une page web surveillee (deux requetes l'une apres l'autre, sans modele) — ADR-387 |
| `SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS` | `…_DEFAULT` | Horizon d'une routine meteo (heures, l'heure en cours comprise) — ADR-322 amendement 2026-09-29 |
| `SCHEDULED_ACTIONS_WEATHER_MIN_PRECIPITATION_PERCENT` | `…_DEFAULT` | Seuil STRICT de probabilite de precipitations d'une routine meteo — ADR-322 amendement 2026-09-29 |
| `SCHEDULED_ACTIONS_QUOTA_NOTICE_COOLDOWN_HOURS` | `…_DEFAULT` | Fenêtre (heures) pendant laquelle un compte n'est pas reprévenu que sa limite d'utilisation écarte ses routines — ADR-265 amendement 2026-11-12 |
| `SCHEDULED_ACTIONS_CONDITION_MAX_FIRES_PER_DAY` | `…_DEFAULT` | Executions au plus par routine sur condition et par jour local — ADR-322 |
| `ROUTINE_WEBHOOKS_ENABLED` | `true` | Plafond de déploiement de la capacité `ROUTINE_WEBHOOKS` : une routine démarrée par l'appel signé d'un autre système — ADR-386 |
| `ROUTINE_WEBHOOK_MAX_BODY_BYTES` | `…_DEFAULT` | Corps le plus gros qu'accepte l'adresse d'une routine (413 au-delà) — ADR-386 |
| `ROUTINE_WEBHOOK_MAX_PENDING` | `…_DEFAULT` | Appels qu'une routine garde en attente (429 au-delà) — ADR-386 |
| `ROUTINE_WEBHOOK_RATE_PER_MINUTE` | `…_DEFAULT` | Appels par minute qu'accepte l'adresse d'une routine — ADR-386 |
| `ROUTINE_WEBHOOK_MAX_PER_RUN` | `…_DEFAULT` | Appels en attente servis par un run, les plus anciens d'abord — ADR-386 |

Le mécanisme de la troisième horloge, le côté de l'expéditeur et ses réponses : [ROUTINE_WEBHOOKS.md](../technical/ROUTINE_WEBHOOKS.md).

### Enregistrement du job scheduler

Le job est enregistré par `init_scheduler` (`apps/api/src/infrastructure/startup/schedulers.py`) au démarrage de l'application :

```python
scheduler.add_job(
    process_scheduled_actions,
    trigger="interval",
    seconds=SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS,
    id=SCHEDULER_JOB_SCHEDULED_ACTION_EXECUTOR,
    name="Process scheduled actions",
    replace_existing=True,
    max_instances=ticks_in_flight(),
    misfire_grace_time=30,
)
```

L'élection du leader et `FOR UPDATE SKIP LOCKED` coordonnent le scrutin. Aucun `SchedulerLock` Redis supplémentaire n'est pris. Les passes peuvent se chevaucher, autant qu'une exécution vivante en couvre, plus une (`ticks_in_flight`, `infrastructure/scheduler/scheduled_action_budget.py`) : chacune réclame ses propres routines, au plus autant que de places libres du worker (`reserve_places`) : une routine sans place reste due pour la passe suivante. Chaque exécution rend sa place en finissant, avec une session SQL distincte par routine (amendement 2026-12-26 d'ADR-265).

---

## 4. API Endpoints

Le router est monte sur le prefixe `/scheduled-actions` dans `apps/api/src/api/v1/routes.py`.

### Endpoints

| Methode | Path | Status | Description |
|---------|------|--------|-------------|
| `GET` | `/scheduled-actions` | `200` | Liste toutes les actions de l'utilisateur connecte |
| `POST` | `/scheduled-actions` | `201` | Creer une nouvelle action (verifie la limite par user) |
| `PATCH` | `/scheduled-actions/{id}` | `200` | Modifier une action (recalcule `next_trigger_at` si le schedule change) |
| `DELETE` | `/scheduled-actions/{id}` | `204` | Supprimer une action (hard delete) |
| `PATCH` | `/scheduled-actions/{id}/toggle` | `200` | Toggle `is_enabled` (re-enable reset les compteurs d'erreur) |
| `POST` | `/scheduled-actions/{id}/execute` | `202` | Execution immediate (fire-and-forget en background task) ; refusée (400) pour une routine démarrée par un appel, qui n'a rien à exécuter sans appel (ADR-386) |
| `POST` | `/scheduled-actions/{id}/webhook-secret` | `200` | Routine démarrée par un appel : tire un nouveau secret, rendu dans cette seule réponse ; l'ancien cesse aussitôt (ADR-386) |
| `POST` | `/hooks/routines/{key}` | `202` | Adresse publique d'une routine démarrée par un appel, sans session, authentifiée par sa signature HMAC-SHA256 (ADR-386) |
| `GET` | `/scheduled-actions/week` | `200` | La semaine en cours de chaque routine : ses instants (moteur cron du scheduler, depuis le lundi local de SON fuseau) et l'issue du run qui a servi chacun (ADR-265). Le navigateur ne recalcule rien : il peint. |

### Exemples de requetes

**Creer une action** :

```json
POST /api/v1/scheduled-actions
{
    "title": "Meteo du jour",
    "action_prompt": "Recherche la meteo du jour pour ma ville",
    "recurrence": {
        "freq": "daily",
        "interval": 1,
        "anchor_date": "2026-03-09",
        "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}]}
    }
}
```

**Reponse** :

```json
{
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "user_id": "...",
    "title": "Meteo du jour",
    "action_prompt": "Recherche la meteo du jour pour ma ville",
    "recurrence": {
        "freq": "daily",
        "interval": 1,
        "anchor_date": "2026-03-09",
        "byweekday": [],
        "bymonthday": [],
        "nth_weekday": null,
        "bymonth": [],
        "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}], "step_minutes": null, "start": null, "end": null},
        "end": {"kind": "never", "on_date": null, "after_count": null}
    },
    "times_of_day": ["08:00"],
    "runs_per_day": 1,
    "user_timezone": "Europe/Paris",
    "next_trigger_at": "2026-03-09T07:00:00Z",
    "is_enabled": true,
    "status": "active",
    "last_executed_at": null,
    "execution_count": 0,
    "consecutive_failures": 0,
    "last_error": null,
    "schedule_display": "Tous les jours a 08:00",
    "created_at": "2026-03-08T10:00:00Z",
    "updated_at": "2026-03-08T10:00:00Z"
}
```

**Modifier partiellement** :

```json
PATCH /api/v1/scheduled-actions/550e8400-...
{
    "recurrence": {
        "freq": "weekly",
        "interval": 1,
        "anchor_date": "2026-03-09",
        "byweekday": [1, 3, 5],
        "times": {"mode": "at", "at": [{"hour": 19, "minute": 30}]}
    }
}
```

`recurrence` se remplace en entier : une planification partielle ne veut rien
dire. Omettre le champ la laisse inchangee ; l'envoyer a `null` est refuse.

**Toggle enable/disable** :

```
PATCH /api/v1/scheduled-actions/550e8400-.../toggle
```

**Execution immediate** (pour tester) :

```
POST /api/v1/scheduled-actions/550e8400-.../execute
```

Retourne `202 Accepted` avec `{"status": "executing"}`. L'execution s'effectue en background. Le resultat apparait dans la conversation et en notification.

### Validation des donnees

- `title` : 1 a 200 caracteres
- `action_prompt` : 1 a 2000 caracteres
- `recurrence` : un `RecurrenceSpec` complet (`src/core/recurrence/spec.py`)
  - `freq` parmi `once`, `daily`, `weekly`, `monthly`, `yearly` ; `interval` >= 1
  - `anchor_date` obligatoire : c'est l'origine qui rend « une semaine sur
    deux » stable dans le temps, independamment de la date de lecture
  - `byweekday` : jours ISO 1 (Lundi) a 7 (Dimanche), sans doublons
  - `times` : soit des moments explicites (`mode: at`), soit un pas dans une
    fenetre (`mode: every`, `step_minutes` au moins `SCHEDULED_ACTIONS_MIN_STEP_MINUTES`
    pour une routine)
  - une date calendaire impossible est refusee (`bymonthday: [31]` avec
    `bymonth: [2]`), mais `bymonth: [2, 3]` + `bymonthday: [31]` passe : il
    suffit qu'un des mois porte ce quantieme
- Plafonds d'une routine : `SCHEDULED_ACTIONS_MAX_TIMES_PER_DAY` declenchements par
  jour et un pas minimal de `SCHEDULED_ACTIONS_MIN_STEP_MINUTES` minutes — reglages de
  l'operateur (defauts dans `core/constants.py`, ADR-268 amendement 2026-10-30) —, et
  `RECURRENCE_ROUTINE_MAX_SERIES_COUNT` occurrences de serie. Un seul lecteur,
  `scheduled_actions/recurrence_limits.py`, sert le schema, l'outil du chat, son
  manifeste et la liste (`recurrence_limits`), que le formulaire lit au lieu d'une copie.
  Ils bornent ce qui est ECRIT (une creation, un horaire modifie) : une routine stockee
  reste lisible, executable et modifiable si l'operateur les abaisse
- Limite : max `SCHEDULED_ACTIONS_MAX_PER_USER` (20) actions par utilisateur

### Ownership check

Tous les endpoints verifient que l'action appartient a l'utilisateur connecte via `get_with_ownership_check()`. Toute tentative d'acces a une action d'un autre utilisateur leve une `ResourceNotFoundError`.

---

## 5. Types d'Actions

Toute requete qui peut etre traitee par le pipeline d'agents peut etre planifiee. Le prompt `action_prompt` est envoye a `stream_chat_response()` exactement comme un message utilisateur.

### Exemples par domaine

| Domaine | Prompt exemple | Prerequis |
|---------|---------------|-----------|
| **Meteo** | "Recherche la meteo du jour" | Brave Search API key configuree |
| **Email** | "Affiche mes emails non lus" | Google OAuth connecte |
| **Calendrier** | "Affiche mes rendez-vous du jour" | Google OAuth connecte |
| **Taches** | "Liste mes taches en cours" | Google OAuth connecte |
| **Actualites** | "Recherche les 5 dernieres news IA" | Perplexity ou Brave API |
| **Web** | "Recherche le cours du Bitcoin" | web_search / web_fetch disponible |
| **Multi-domaine** | "Affiche mes emails, rdv et taches du jour" | Connexions requises configurees |
| **MCP** | Tout prompt utilisant des outils MCP | MCP servers configures |

### Limitations

- Une routine qui rencontre une **interaction HITL** (confirmation destructive, clarification) s'arrête sur la question — comptée en échec — et la question attend dans la conversation ; la garde HITL ne fait que reporter, sans erreur, les routines SUIVANTES tant que l'enregistrement de cette question vit.
- `auto_approve_plan=True` ne contourne rien : le routeur remet le drapeau à `None` au début du tour. Une clarification du validateur s'arrête sur une question comme dans un tour tapé ; un outil qui doit être confirmé ou rédigé en brouillon (`confirm`, `draft`) est refusé dans une routine, qui ne peut pas porter de brouillon (ADR-276).
- Une tentative dure au plus **5 minutes** (`SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS`), ou le temps des appels modèle d'un tour réglé dans admin-llm-config s'il est plus long (ADR-221). Les prompts très complexes ou lents peuvent échouer par timeout, et une routine longue retarde celles prévues derrière elle.

---

## 6. Timezone Handling

### Principe general

Les heures de declenchement sont stockees en **UTC** dans `next_trigger_at`, mais definies par l'utilisateur en heure locale.

```
CONFIGURATION (heure locale utilisateur)
    |
rearm_after(spec, user_timezone, due_at=...)   # core/recurrence
    |
STOCKAGE: next_trigger_at (UTC), NULL quand plus rien ne suit
    |
SCHEDULER: next_trigger_at <= NOW(UTC) ?
    |
AFFICHAGE: describe(spec, langue) -> schedule_display
```

### Calcul avec le moteur de recurrence

Le prochain declenchement vient de `core/recurrence`, qui enumere des JOURS
calendaires (`dateutil.rrule`) puis localise chaque moment en heure murale :

```python
from src.core.recurrence import RecurrenceSpec, rearm_after

spec = RecurrenceSpec.model_validate({
    "freq": "weekly",
    "interval": 1,
    "anchor_date": "2026-03-09",
    "byweekday": [1, 3, 5],
    "times": {"mode": "at", "at": [{"hour": 19, "minute": 30}]},
})
next_fire = rearm_after(spec, "Europe/Paris", due_at=None)  # UTC, ou None
```

`rearm_after` part de `max(due_at, now)` : un creneau manque est manque, jamais
rejoue. Il rend `None` quand la serie est finie — ce que l'appelant stocke tel
quel (une routine garde la ligne et s'affiche « terminee », un rappel se
supprime).

Une occurrence due n'est pas pour autant exécutée à n'importe quelle heure : `TriggerPlan.catch_up_deadline()` borne son retard (la moitié de l'écart avec l'occurrence suivante, plafonnée par `SCHEDULED_ACTIONS_CATCH_UP_MAX_MINUTES`), et `TriggerPlan.after_missed()` dit quoi armer une fois l'occurrence abandonnée — la plus récente si elle peut encore démarrer, trouvée par `latest_occurrence()` en remontant depuis maintenant, sinon la prochaine.

### Piege ferme par construction : l'heure murale qui n'existe pas

Ces deux sections decrivaient des pieges d'APScheduler. Le moteur cron a
disparu (lot 2A) : `core/recurrence/engine.py` enumere des JOURS calendaires
avec `dateutil.rrule`, puis localise chaque moment en heure murale avec
`fold=0`. Il ne demande donc jamais a un trigger « quel jour vient ensuite »,
et les deux defauts ci-dessous ne sont plus atteignables.

Ils sont gardes ici parce qu'ils sont la RAISON de cette conception :

- `CronTrigger.get_next_fire_time()` rendait un datetime dans le fuseau du
  trigger, pas en UTC : un `.astimezone(UTC)` oublie decalait tout.
- APScheduler 3.11 decalait d'une heure une heure murale inexistante (Paris
  02:30 le jour du passage a l'heure d'ete devenait 03:30) — sauf quand le trou
  s'ouvre a 00:00, ou il SAUTAIT la journee entiere. Mesure sur toutes les
  zones IANA et toutes les transitions 2026 : 2 112 creneaux decales, **72
  sautes**, tous dans l'heure 00:00-00:59 des six zones qui changent d'heure a
  minuit (Santiago, La Havane, Le Caire, Beyrouth). Soit 142 executions perdues
  par an sur 73 zones, `Europe/Paris` comprise.

`fold=0` sur une heure inexistante resout vers l'instant d'apres le trou, et
c'est le moteur — pas un correctif au-dessus d'un trigger — qui le fait.

---

## 7. Retry Logic

### Erreurs transitoires vs non-transitoires

| Type | Erreurs concernees | Comportement |
|------|-------------------|-------------|
| **Transitoire** | `TimeoutError`, `ConnectionError`, `OSError` | Retry automatique |
| **Non-transitoire** | `RuntimeError` (HITL interrupt), erreur logique | Arret immediat, pas de retry |

### Mecanisme de retry

1. Premiere tentative d'execution
2. En cas d'erreur transitoire : attente de `SCHEDULED_ACTIONS_RETRY_DELAY_SECONDS` (30s)
3. Deuxieme tentative (avec un `session_id` different pour eviter la reprise d'un checkpoint LangGraph corrompu)
4. Si la deuxieme tentative echoue : l'erreur est comptabilisee

Chaque tentative utilise un `session_id` unique (`scheduled_action_{id}` puis `scheduled_action_{id}_retry_{n}`) pour s'assurer que LangGraph demarre un nouveau graphe plutot que de reprendre un checkpoint partiel.

### Auto-disable apres echecs consecutifs

Le compteur `consecutive_failures` est incremente a chaque echec et remis a zero a chaque succes.

Quand `consecutive_failures >= SCHEDULED_ACTIONS_MAX_CONSECUTIVE_FAILURES` (5) :
- `is_enabled` passe a `False`
- `status` passe a `error`
- L'action ne sera plus executee tant qu'elle n'est pas reactivee

**Reactivation** : l'endpoint `PATCH .../toggle` remet `consecutive_failures` a 0, `status` a `active`, et recalcule `next_trigger_at`.

**La personne est prévenue** (ADR-265, amendement 2026-11-12) : un avis au premier échec de la série, un autre à la mise en pause ; les échecs intermédiaires se taisent. Une exécution lancée à la main dit toujours qu'elle a échoué.

### Limite d'utilisation atteinte

Une limite d'utilisation atteinte n'est pas un échec (ADR-272) : la routine est réarmée, `consecutive_failures` ne bouge pas, et le motif s'écrit — `skipped_quota` sur le créneau d'une routine `time`, `last_check_error = quota_blocked` sur le registre d'une routine `condition`. Le compte reçoit UN avis par fenêtre (`SCHEDULED_ACTIONS_QUOTA_NOTICE_COOLDOWN_HOURS`), pas un par routine.

### Occurrence manquée, compte occupé

Une occurrence atteinte après sa fenêtre de rattrapage n'est pas exécutée : son créneau porte `skipped_late`, `consecutive_failures` ne bouge pas, aucun avis ne part, et la routine est réarmée sur l'occurrence la plus récente encore dans sa fenêtre, sinon sur la prochaine. Un compte occupé par un autre tour ne coûte plus l'occurrence : elle reste armée sur le même instant, sans ligne, et chaque passage du planificateur la retente jusqu'à la fin de la fenêtre — `skipped_busy` n'est écrit qu'alors.

### Ne prévenir que s'il y a du nouveau

Avec `notify_only_when_new`, la routine s'exécute et répond dans le chat comme toujours ; seule la notification est retenue quand le modèle qui a répondu déclare n'avoir rien trouvé de nouveau (balise `<lia_nothing_new/>`, retirée de la réponse). Sans déclaration complète, et pour tout échec, la personne est prévenue. L'option est refusée avec `requires_approval` (`schemas.delivery_refusal`). Pour ajouter une déclaration de fin de réponse : un module qui l'analyse et la retire, une entrée dans `MACHINE_TAGS`, et un appel dans `services/answer_annotations.py` — jamais une ligne de plus dans le nœud de réponse.

### Crash recovery

Si le processus crashe pendant l'execution (status `executing`), la methode `recover_stale_executing()` est appelee au debut de chaque cycle du scheduler. Toute action dont la reservation n'a pas ete renouvelee depuis le seuil est remise en `active`. Ce seuil est le plus grand de `SCHEDULED_ACTIONS_STALE_TIMEOUT_MINUTES` et du pire cas d'un run : toutes les tentatives a leur borne, plus les pauses entre elles (`worst_case_run_seconds`). Un run vivant renouvelle sa reservation juste avant d'appeler le modele. Si un autre tick a repris la reservation entre-temps, la cloture ne marque pas la routine ; elle ecrit seulement la ligne d'historique du run, qui a bien eu lieu (ADR-276, amendement 2026-10-13 b).

---

## 8. Notifications

### Canaux de notification

Apres execution reussie, le resultat est notifie via (`scheduled_action_notices.notify_result`) :

| Canal | Condition | Detail |
|-------|-----------|--------|
| **Archive conversation** | Toujours | Automatique via `stream_chat_response()` |
| **FCM Push** | `FCM_NOTIFICATIONS_ENABLED=true` + tokens actifs | Titre localisé (6 langues) + texte aplati puis borné par `proactive_notification_max_length` |
| **Redis SSE** | Redis disponible | Publie sur `user_notifications:{user_id}` |

### Format FCM

```python
title = f"{localized_title}: {action.title}"
# Exemples: "Action planifiee: Meteo du jour" (fr)
#           "Scheduled Action: Daily Weather" (en)
from src.infrastructure.proactive.notification import plain_text_for_notification
from src.infrastructure.scheduler.scheduled_action_notices import _truncate

# Exemple du chemin interne : texte aplati, puis plafond configuré.
body = _truncate(plain_text_for_notification(response_content))
data = {"type": "scheduled_action", "action_id": str(action_id)}
```

Les titres sont localises dans les 6 langues supportees (fr, en, es, de, it, zh) par `ProactiveMessages.notification_title("scheduled_action", langue)` (`core/i18n_proactive.py`).

### Format SSE

```json
{
    "type": "scheduled_action",
    "content": "...",
    "action_id": "550e8400-...",
    "title": "Meteo du jour"
}
```

Le contenu SSE est tronque a 500 caracteres.

### Gestion des erreurs de notification

Les erreurs FCM et SSE sont loguees mais ne bloquent pas l'execution. L'action est marquee comme reussie meme si la notification echoue. Le resultat reste accessible dans l'archive de conversation.

### Avis d'une routine qui ne s'exécute pas

Quand une routine ne s'exécute pas comme prévu, son propriétaire reçoit un avis par `NotificationDispatcher` (archive dans la conversation, push, SSE, canaux externes actifs) :

| Avis (`RoutineNotice`) | Quand | Fréquence |
|------|-------|-----------|
| `failed` | Une exécution échoue | Au premier échec d'une série ; toujours pour une exécution lancée à la main |
| `disabled` | Les échecs consécutifs mettent la routine en pause | Une fois, à la mise en pause |
| `quota` | La limite d'utilisation écarte la routine | Une fois par compte et par fenêtre (`SCHEDULED_ACTIONS_QUOTA_NOTICE_COOLDOWN_HOURS`) ; toujours pour une exécution lancée à la main |

Les textes vivent dans `ProactiveMessages._ROUTINE_NOTICE_BODIES` (six langues) et renvoient vers la section des routines des réglages. Un avis qui échoue ne défait jamais le tick : il est journalisé (`scheduled_action_message_dispatch_failed`), et l'envoi réussi journalise s'il a atteint un canal durable (`scheduled_action_message_dispatched`).

---

## 9. Comparaison Reminders vs Scheduled Actions vs Heartbeat

| Critere | Reminders | Scheduled Actions | Heartbeat |
|---------|-----------|-------------------|-----------|
| **Declencheur** | Récurrence partagée, ponctuelle ou répétée | Récurrence partagée ou condition système | Decision LLM periodique |
| **Creation** | Langage naturel ("rappelle-moi...") | Réglages ou commande conversationnelle confirmée | Automatique (scheduler) |
| **Persistence** | Supprimé quand plus aucune occurrence ne reste | Persiste, recalcule `next_trigger_at` | Pas de persistence action |
| **Contenu** | Message personnalise par LLM | Resultat du pipeline d'agents | Notification proactive contextuelle |
| **HITL** | N/A | Clarification et politiques de mutation conservées ; garde HITL | N/A |
| **Feature flag** | `FCM_NOTIFICATIONS_ENABLED` | Aucun interrupteur de domaine | `HEARTBEAT_ENABLED` |
| **Retry** | 3 tentatives, DELETE apres echec | 2 tentatives, auto-disable apres 5 echecs | Pas de retry |
| **Timezone** | Conversion locale -> UTC au create | Heure murale localisee par le moteur | Plage horaire configurable |
| **Notification** | FCM + SSE + archive | FCM + SSE + archive | FCM + SSE + Telegram + archive |
| **Scheduler** | `reminder_notification` (60s) | `scheduled_action_executor` (60s) | `heartbeat_notification` (configurable) |
| **Donnees** | Table `reminders` | Table `scheduled_actions` | Table `heartbeat_notifications` |
| **Use case** | "Rappelle-moi dans 2h" | "Tous les matins a 8h, donne-moi la meteo" | "Il va pleuvoir cet apres-midi" |

---

## 10. Testing

### Fichiers de tests existants

| Fichier | Couverture |
|---------|-----------|
| `tests/unit/domains/scheduled_actions/test_schedule_helpers.py` | `week_slots()` / `day_slots()` / `served_slot()` / `rearm_after()` : la semaine servie, le creneau qu'un tick sert, ce qu'on arme apres |
| `tests/unit/domains/scheduled_actions/test_schemas.py` | validation `Create`/`Update` schemas |
| `tests/unit/domains/scheduled_actions/test_occurrences.py` | les prochaines executions, dedoublonnees par jour local |
| `tests/unit/domains/scheduled_actions/test_runs.py`, `test_run_repository.py`, `test_week.py`, `test_router_week.py`, `test_service.py` | ADR-265 : `record_run` (savepoint, jamais fatale), le repository des runs, le pliage de la semaine, la route `/week` et son ordre, le recalcul de fuseau qui couvre les routines en pause |
| `tests/unit/infrastructure/scheduler/test_scheduled_action_executor.py` | l'executeur : une ligne d'historique par sortie, AVANT le commit ; la purge a l'etape 0 |
| `tests/integration/domains/scheduled_actions/test_runs_pg.py` | contre PostgreSQL : CHECK reel sur `outcome`, cascades, lecture par semaine, purge |

### Lancer les tests

```bash
# Depuis la racine du projet
task test:backend:unit:fast

# Ou directement les tests du domaine
cd apps/api
.venv/Scripts/pytest tests/unit/domains/scheduled_actions/ -v
```

### Ecrire un test pour `rearm_after`

Le reamorcage part de `max(due_at, now)`, jamais de `due_at` seul : mesure du
2026-09-06 sur une routine toutes les 30 minutes, un reamorcage depuis
l'instant du : 145 executions a la suite au retour d'une panne de trois jours ;
depuis le maximum : exactement une. Un creneau manque est manque.

```python
from datetime import UTC, datetime
from src.core.recurrence import RecurrenceSpec
from src.core.recurrence import rearm_after

WEEKLY_MONDAY_8H = RecurrenceSpec.model_validate({
    "freq": "weekly",
    "interval": 1,
    "anchor_date": "2026-03-09",
    "byweekday": [1],  # Lundi
    "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}]},
})

def test_rearm_respects_the_user_timezone():
    """L'heure est murale : 08:00 a Paris vaut 07:00 UTC l'hiver, 06:00 l'ete."""
    result = rearm_after(
        WEEKLY_MONDAY_8H,
        "Europe/Paris",
        due_at=None,
        now=datetime(2026, 3, 9, 12, 0, tzinfo=UTC),
    )
    assert result is not None
    assert result.tzinfo is not None
    assert result.hour in (6, 7)

def test_a_missed_slot_is_never_replayed():
    """Trois jours de panne ne rejouent pas trois jours de pipelines."""
    result = rearm_after(
        WEEKLY_MONDAY_8H,
        "Europe/Paris",
        due_at=datetime(2026, 3, 9, 7, 0, tzinfo=UTC),   # du, depasse
        now=datetime(2026, 3, 12, 9, 0, tzinfo=UTC),      # trois jours plus tard
    )
    # Le lundi suivant, pas celui qui a ete manque.
    assert result == datetime(2026, 3, 16, 7, 0, tzinfo=UTC)
```

### Ecrire un test pour les schemas

```python
import pytest
from src.domains.scheduled_actions.schemas import ScheduledActionCreate

def test_create_schema_rejects_invalid_day():
    """Les jours ISO vont de 1 (Lundi) a 7 (Dimanche)."""
    with pytest.raises(ValueError, match="weekday must be 1"):
        ScheduledActionCreate(
            title="Test",
            action_prompt="test prompt",
            recurrence={
                "freq": "weekly",
                "interval": 1,
                "anchor_date": "2026-03-09",
                "byweekday": [0, 8],  # Invalide
                "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}]},
            },
        )

def test_a_duplicate_weekday_is_repaired_not_refused():
    """Un selecteur est un ENSEMBLE : [1, 1, 3] ne porte aucune ambiguite
    d'intention, donc il est replie plutot que refuse (doctrine ADR-184).
    Sans ce repli, la phrase affichee disait « le lundi, lundi et mercredi »."""
    created = ScheduledActionCreate(
        title="Test",
        action_prompt="test prompt",
        recurrence={
            "freq": "weekly",
            "interval": 1,
            "anchor_date": "2026-03-09",
            "byweekday": [3, 1, 1],
            "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}]},
        },
    )
    assert created.recurrence.byweekday == (1, 3)
```

### Tester l'execution manuellement

L'endpoint `POST /scheduled-actions/{id}/execute` permet de declencher une action immediatement sans attendre le scheduler. C'est la methode recommandee pour tester en developpement.

```bash
# Via curl (avec cookie de session)
curl -X POST http://localhost:8000/api/v1/scheduled-actions/{action_id}/execute \
  -H "Cookie: session=..." \
  -v
# Reponse: 202 Accepted {"status": "executing"}
```

Le resultat apparaitra dans la conversation SSE et/ou en notification push.

---

## 11. Troubleshooting

### Les actions ne se declenchent pas

1. **Verifier que le scheduler tourne** :
   ```bash
   docker logs api 2>&1 | grep "scheduled_action_executor_job_scheduled"
   ```

2. **Verifier les actions dues en base** :
   ```sql
   SELECT id, title, status, is_enabled, next_trigger_at, consecutive_failures
   FROM scheduled_actions
   WHERE is_enabled = true AND status = 'active'
   ORDER BY next_trigger_at;
   ```

3. **Verifier les logs du job** :
   ```bash
   docker logs api 2>&1 | grep "scheduled_action"
   ```

4. **Verifier le lock Redis** : si un autre worker detient le lock, le job sera skip.
   ```bash
   task shell:redis
   > KEYS scheduler_lock:*
   ```

### L'action est en statut `executing` depuis longtemps

C'est un signe de crash pendant l'execution. Le mecanisme `recover_stale_executing` remettra l'action en `active` une fois le seuil de recovery depasse (voir « Crash recovery »). Pour forcer la recovery :

```sql
UPDATE scheduled_actions
SET status = 'active'
WHERE status = 'executing'
  AND updated_at < NOW() - INTERVAL '30 minutes'; -- au-delà du pire cas d'un run (ADR-221)
```

### L'action est auto-desactivee (`status = 'error'`)

Verifier la cause :

```sql
SELECT id, title, consecutive_failures, last_error
FROM scheduled_actions
WHERE status = 'error';
```

Pour reactiver, utiliser l'endpoint toggle ou directement en SQL :

```sql
UPDATE scheduled_actions
SET is_enabled = true,
    status = 'active',
    consecutive_failures = 0,
    last_error = NULL,
    next_trigger_at = NOW()  -- Sera recalcule proprement via l'API
WHERE id = '<action_id>';
```

La methode recommandee est d'utiliser l'endpoint `PATCH /scheduled-actions/{id}/toggle` qui recalcule correctement `next_trigger_at`.

### L'action est skip a cause du HITL

Le log `scheduled_action_skipped_hitl_pending` indique qu'un interrupt HITL est en attente sur la conversation de l'utilisateur. L'action sera replanifiee au prochain cycle, sans compter d'execution ; une routine sur condition garde ses faits neufs et reessaie a sa verification suivante (ADR-322).

Pour debloquer : repondre a l'interrupt HITL dans le chat, ou resumer le graphe LangGraph.

### L'action est ignorée à cause de la limite d'utilisation

La semaine affiche « ignorée, la limite d'utilisation était atteinte » (`skipped_quota`), ou la carte d'une routine sur condition affiche ce motif pour sa dernière vérification (`quota_blocked`). Le log `scheduled_action_executor_user_usage_blocked` porte la limite dépassée. Rien n'est à réparer sur la routine : elle reprend d'elle-même à sa prochaine échéance une fois la limite levée (celle du compte, ou le budget quotidien de l'instance).

### Une exécution est marquée « manquée »

La semaine affiche « manquée, son heure était passée depuis trop longtemps » (`skipped_late`) : le planificateur a atteint l'occurrence après sa fenêtre de rattrapage — serveur arrêté, planificateur bloqué. Le log `scheduled_action_occurrence_missed` porte le retard en secondes et l'instant réarmé. Rien n'est à réparer sur la routine. Si des occurrences sont manquées alors que le serveur tournait, le plafond `SCHEDULED_ACTIONS_CATCH_UP_MAX_MINUTES` est trop bas pour la charge du planificateur, ou ses passages durent trop longtemps (`background_job_duration_seconds`).

### Pas de notification FCM

1. Verifier `FCM_NOTIFICATIONS_ENABLED=true` dans `.env`
2. Verifier que l'utilisateur a des tokens FCM actifs :
   ```sql
   SELECT * FROM user_fcm_tokens WHERE user_id = '...' AND is_active = true;
   ```
3. Verifier les logs FCM :
   ```bash
   docker logs api 2>&1 | grep "scheduled_action_fcm_failed"
   ```

### Decalage horaire dans le declenchement

Verifier la timezone de l'utilisateur et le calcul :

```sql
SELECT id, title, recurrence, user_timezone, next_trigger_at
FROM scheduled_actions
WHERE user_id = '...';
```

Si `user_timezone` est incorrecte apres un changement de timezone, relancer le recalcul via la mise a jour du profil utilisateur.

### Metriques Prometheus

Pour monitorer la sante du job en production :

- `background_job_duration_seconds{job_name="scheduled_action_executor"}` : duree du job
- `background_job_errors_total{job_name="scheduled_action_executor"}` : compteur d'erreurs

---

## Documentation associee

- [SCHEDULED_ACTIONS.md](../technical/SCHEDULED_ACTIONS.md) - Documentation technique de reference
- [REMINDERS.md](../technical/REMINDERS.md) - Systeme de rappels (Reminders)
- [HEARTBEAT_AUTONOME.md](../technical/HEARTBEAT_AUTONOME.md) - Heartbeat autonome
- [GUIDE_DEBUGGING.md](GUIDE_DEBUGGING.md) - Guide de debugging general
- [GUIDE_TESTING.md](GUIDE_TESTING.md) - Guide de testing general
