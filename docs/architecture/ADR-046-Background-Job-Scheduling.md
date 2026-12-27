# ADR-046: Background Job Scheduling

**Status**: ✅ IMPLEMENTED (2025-12-28)
**Deciders**: Équipe architecture LIA
**Technical Story**: APScheduler integration for background tasks with async support
**Related ADRs**: ADR-039, ADR-045, ADR-051

---

> **Amendé par ADR-304 (2026-09-22)** : les rappels ne sont plus verrouillés par lot. Un rappel est réclamé seul (`claim_next_due`, PROCESSING committé aussitôt), notifié sans transaction ouverte, réglé sous condition de sa réclamation, et une réclamation abandonnée est libérée sur `updated_at`. Le code ci-dessous (`get_and_lock_pending_reminders`) est historique. Voir [ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md).
>
> **Amendé le 2026-10-13** : un leader qui perd son bail met ses jobs en pause et attend de nouveau le bail, et l'arrêt ne démarre plus aucun job. Voir [l'amendement en fin de document](#amendement-2026-10-13--un-leader-qui-perd-son-bail-sefface-un-arrêt-ne-démarre-plus-rien).

## Context and Problem Statement

L'application nécessitait des tâches de fond planifiées :

1. **Currency Sync** : Mise à jour quotidienne des taux de change USD→EUR
2. **Memory Cleanup** : Purge des souvenirs obsolètes avec algorithme de rétention
3. **Memory Extraction** : Extraction asynchrone après chaque réponse
4. **Reminder Notification** : Envoi des rappels à l'heure programmée
5. **Graceful Lifecycle** : Démarrage/arrêt propre avec la lifespan FastAPI

**Question** : Comment implémenter un système de jobs background robuste compatible avec async Python ?

---

## Decision Drivers

### Must-Have (Non-Negotiable):

1. **Async Support** : Compatible avec asyncio et FastAPI
2. **Cron Scheduling** : Expressions cron pour jobs récurrents
3. **Graceful Shutdown** : Arrêt propre lors du shutdown de l'app
4. **Metrics & Logging** : Observabilité des jobs

### Nice-to-Have:

- Fire-and-forget pattern pour extraction mémoire
- Configuration externalisée
- Retry logic

---

## Decision Outcome

**Chosen option**: "**APScheduler AsyncIOScheduler + Fire-and-Forget Pattern**"

### Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         FastAPI Application                              │
│                         (main.py lifespan)                               │
└────────────────────────────┬────────────────────────────────────────────┘
                             │
              ┌──────────────┴──────────────┐
              │                             │
         STARTUP                        SHUTDOWN
              │                             │
              ▼                             ▼
        ┌──────────────┐              Stop Scheduler
        │ APScheduler  │
        │  (start)     │
        └──────┬───────┘
               │
    ┌──────────┼──────────────────────┐
    │          │                      │
    ▼          ▼                      ▼
┌─────────┐ ┌──────────────┐ ┌─────────────────────┐
│ Job 1   │ │ Job 2        │ │ Job 3               │
│ USD→EUR │ │ Memory       │ │ Reminder            │
│ @3AM    │ │ Cleanup @4AM │ │ Notification @1min  │
└─────────┘ └──────────────┘ └─────────────────────┘
                                      │
                    ┌─────────────────┼─────────────────┐
                    ▼                 ▼                 ▼
              ┌──────────┐     ┌───────────┐    ┌────────────┐
              │   LLM    │     │    FCM    │    │   Redis    │
              │ Message  │     │   Push    │    │  Pub/Sub   │
              │ Generate │     │  Notify   │    │   (SSE)    │
              └──────────┘     └───────────┘    └────────────┘
```

### APScheduler Integration

```python
# apps/api/src/main.py

from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Global scheduler instance
scheduler = AsyncIOScheduler()

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan context manager."""

    # === STARTUP ===

    # 1. Initialize infrastructure
    await get_redis_cache()
    checkpointer = await get_checkpointer()
    store = await get_tool_context_store()

    # 2. Sync currency rates on startup
    try:
        logger.info("currency_rates_startup_sync_starting")
        await sync_currency_rates()
        logger.info("currency_rates_startup_sync_completed")
    except Exception as exc:
        logger.error(
            "currency_rates_startup_sync_failed",
            error=str(exc),
            remediation="Token cost tracking may fail until rates are synced",
        )

    # 3. Register scheduled jobs
    scheduler.add_job(
        sync_currency_rates,
        trigger="cron",
        hour=CURRENCY_SYNC_HOUR,
        minute=CURRENCY_SYNC_MINUTE,
        id=SCHEDULER_JOB_CURRENCY_SYNC,
        name="Sync USD→EUR rates from API to DB",
        replace_existing=True,
    )

    if settings.memory_enabled:
        scheduler.add_job(
            cleanup_memories,
            trigger="cron",
            hour=settings.memory_cleanup_hour,
            minute=settings.memory_cleanup_minute,
            id=SCHEDULER_JOB_MEMORY_CLEANUP,
            name="Cleanup old unused memories (hybrid retention algorithm)",
            replace_existing=True,
        )
        logger.info(
            "memory_cleanup_job_scheduled",
            hour=settings.memory_cleanup_hour,
            minute=settings.memory_cleanup_minute,
        )

    # Reminder Notification Job (@every minute)
    scheduler.add_job(
        process_pending_reminders,
        trigger="interval",
        minutes=1,
        id=SCHEDULER_JOB_REMINDER_NOTIFICATION,
        name="Process pending reminders and send notifications",
        replace_existing=True,
    )
    logger.info("reminder_notification_job_scheduled", interval_minutes=1)

    # 4. Leader election + start scheduler
    # SchedulerLeaderElector handles:
    # - SETNX-based leader election (one scheduler per multi-worker deployment)
    # - Non-blocking background re-election if stale lock exists
    # - Lock renewal (every 30s, TTL 120s)
    # - Graceful shutdown with lock release
    leader_elector = SchedulerLeaderElector(
        await get_redis_cache(), scheduler, on_elected=_on_scheduler_elected,
    )
    await leader_elector.start()
    logger.info("scheduler_started")

    yield  # APP RUNNING

    # === SHUTDOWN ===
    await leader_elector.shutdown()

    # Cleanup resources
    await close_redis()
    await close_db()
```

### Currency Sync Job

```python
# apps/api/src/infrastructure/scheduler/currency_sync.py

async def sync_currency_rates() -> None:
    """
    Sync USD->EUR rate daily at 3:00 AM UTC.

    Creates new active entry and deactivates previous for audit trail.
    """
    start_time = time.perf_counter()
    job_name = "currency_sync"

    async with get_db_context() as db:
        try:
            # Fetch live rate from external API
            api = CurrencyRateService()
            rate = await api.get_rate(_CURRENCY_USD, _CURRENCY_EUR)

            if not rate:
                logger.error("currency_sync_failed_api_unavailable")
                background_job_errors_total.labels(job_name=job_name).inc()
                return

            # Deactivate previous active rate
            stmt = (
                update(CurrencyExchangeRate)
                .where(
                    CurrencyExchangeRate.from_currency == _CURRENCY_USD,
                    CurrencyExchangeRate.to_currency == _CURRENCY_EUR,
                    CurrencyExchangeRate.is_active,
                )
                .values(is_active=False)
            )
            await db.execute(stmt)

            # Insert new active rate
            new_rate = CurrencyExchangeRate(
                from_currency=_CURRENCY_USD,
                to_currency=_CURRENCY_EUR,
                rate=rate,
                effective_from=datetime.now(UTC),
                is_active=True,
            )
            db.add(new_rate)

            duration = time.perf_counter() - start_time
            background_job_duration_seconds.labels(job_name=job_name).observe(duration)

            logger.info(
                "currency_rate_synced",
                from_currency=_CURRENCY_USD,
                to_currency=_CURRENCY_EUR,
                rate=float(rate),
                duration_seconds=round(duration, 3),
            )

        except Exception as e:
            background_job_errors_total.labels(job_name=job_name).inc()
            logger.error("currency_sync_failed", error=str(e))
            raise
```

### Memory Cleanup Job

```python
# apps/api/src/infrastructure/scheduler/memory_cleanup.py

async def cleanup_memories() -> dict:
    """
    Daily memory cleanup job (rewritten 2026-12-10, ADR-415).

    Two steps, each one statement over every account:
    1. the supersession trail is purged of the rows that left the active set more
       than MEMORY_INVALIDATED_RETENTION_DAYS ago (ADR-235);
    2. every passing fact (unpinned, no directive) nothing recalled for ITS owner's
       count of days (users.memory_passing_retention_days) fades: it leaves the
       active set, marked `forgotten`, and stays restorable while the trail keeps it.

    A pinned memory and a directive never fade, nothing fades for an account whose
    memory is switched off, and no score of use or importance decides anything.
    """
    trail_purged = await _purge_invalidated_trail()
    async with get_db_context() as db:
        forgotten = await forget_passing_facts(db)   # memories/forgetting.py
    return {"forgotten": len(forgotten), "trail_purged": trail_purged, ...}
```

The retention score this section described until 2026-12-10 (a weighted sum of
importance and recency, a penalty for a memory never used, a purge under a threshold)
is gone: deciding and writing are one statement, so a pin or a recall committed while
it waits on a row is read again before that row is written
([ADR-415](ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md)).

### Reminder Notification Job

```python
# apps/api/src/infrastructure/scheduler/reminder_notification.py

async def process_pending_reminders() -> dict:
    """
    Process pending reminders and send notifications.

    Runs every minute. For each due reminder:
    1. Lock with FOR UPDATE SKIP LOCKED (concurrency-safe)
    2. Set status = PROCESSING
    3. Load user context (timezone, language, personality)
    4. Search relevant memories (semantic)
    5. Generate personalized message via LLM
    6. Send FCM push notification
    7. Archive in conversation history
    8. Publish to Redis for SSE real-time
    9. DELETE reminder (one-shot behavior)

    Retry logic: 3 attempts, then permanent delete.
    """
    start_time = time.perf_counter()
    job_name = "reminder_notification"

    stats = {
        "processed": 0,
        "notified": 0,
        "failed": 0,
        "no_tokens": 0,
    }

    async with get_db_context() as db:
        reminder_repo = ReminderRepository(db)

        # Get and lock pending reminders atomically
        reminders = await reminder_repo.get_and_lock_pending_reminders(limit=100)

        for reminder in reminders:
            try:
                stats["processed"] += 1

                # Load user context
                user = await user_repo.get_by_id(reminder.user_id)
                personality = await get_personality_for_user(reminder.user_id)
                memories = await get_relevant_memories(
                    str(reminder.user_id),
                    reminder.content
                )

                # Generate personalized message via LLM
                result = await generate_reminder_message(
                    original_message=reminder.original_message,
                    reminder_content=reminder.content,
                    created_at=reminder.created_at,
                    user_timezone=reminder.user_timezone,
                    personality=personality,
                    memories=memories,
                    language=user.language or "fr",
                )

                # Send FCM push notification
                fcm_service = FCMNotificationService(db)
                fcm_result = await fcm_service.send_reminder_notification(
                    user_id=reminder.user_id,
                    title="Rappel",
                    body=result.message,
                    reminder_id=str(reminder.id),
                )

                if fcm_result.success_count > 0:
                    stats["notified"] += 1
                else:
                    stats["no_tokens"] += 1

                # Archive in conversation history
                await archive_reminder_message(
                    user_id=reminder.user_id,
                    message=result.message,
                    reminder=reminder,
                    token_usage=result,
                )

                # Publish to Redis for SSE real-time
                redis = await get_redis_cache()
                if redis:
                    channel = f"user_notifications:{reminder.user_id}"
                    await redis.publish(channel, json.dumps({
                        "type": "reminder",
                        "content": result.message,
                        "reminder_id": str(reminder.id),
                    }))

                # DELETE reminder (one-shot behavior)
                await reminder_repo.delete(reminder)

            except Exception as e:
                stats["failed"] += 1
                reminder.retry_count += 1

                if reminder.retry_count >= MAX_RETRIES:
                    # Permanent failure after max retries
                    await reminder_repo.delete(reminder)
                    logger.error("reminder_failed_permanently", ...)
                else:
                    # Retry next minute
                    reminder.status = ReminderStatus.PENDING.value
                    reminder.notification_error = str(e)

    duration = time.perf_counter() - start_time
    background_job_duration_seconds.labels(job_name=job_name).observe(duration)

    if stats["failed"] > 0:
        background_job_errors_total.labels(job_name=job_name).inc(stats["failed"])

    logger.info("reminder_notification_completed", **stats, duration=duration)
    return stats
```

### Concurrency Safety

#### Option 1: FOR UPDATE SKIP LOCKED (Queue Processing)

Pour les jobs qui traitent une **queue d'items** avec traitement court (reminders, emails).

```python
# apps/api/src/domains/reminders/repository.py

async def get_and_lock_pending_reminders(self, limit: int = 100) -> list[Reminder]:
    """
    Get pending reminders due for notification AND lock them atomically.

    Uses FOR UPDATE SKIP LOCKED to prevent concurrent processing:
    - Locks selected rows
    - Skips rows already locked by another transaction
    - Prevents duplicate notifications in multi-worker deployments
    """
    now = datetime.now(UTC)

    stmt = (
        select(Reminder)
        .where(Reminder.status == ReminderStatus.PENDING.value)
        .where(Reminder.trigger_at <= now)
        .order_by(Reminder.trigger_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)  # Critical!
    )

    result = await self.db.execute(stmt)
    reminders = list(result.scalars().all())

    # Immediately transition to PROCESSING
    for reminder in reminders:
        reminder.status = ReminderStatus.PROCESSING.value

    await self.db.flush()
    return reminders
```

#### Option 2: max_instances + Cooldowns (User Batch Processing)

Pour les jobs avec **traitement long** (10+ secondes) qui font des sous-transactions,
`FOR UPDATE` peut causer des deadlocks. Alternative recommandee :

```python
# Configuration APScheduler
scheduler.add_job(
    interest_notification_job,
    trigger=IntervalTrigger(minutes=5),
    id="interest_notification",
    max_instances=1,  # Un seul job a la fois
    replace_existing=True,
)

# Query SANS FOR UPDATE - cooldowns protegent contre doublons
query = (
    select(User)
    .where(User.is_verified == True)
    .limit(batch_size)
)
```

**Protection** : `max_instances=1` + cooldowns metier (2h global, 24h/topic)

> Voir [ProactiveTaskRunner](../../apps/api/src/infrastructure/proactive/runner.py)

#### Option 3: SchedulerLock (Redis Distributed Lock)

Pour les jobs qui ne sont ni queue ni batch, `SchedulerLock` est un lock Redis SETNX non-bloquant
qui skip silencieusement si le lock est deja pris :

```python
from src.infrastructure.locks import SchedulerLock

async def my_job():
    redis = await get_redis_cache()
    async with SchedulerLock(redis, "my_job_id") as lock:
        if not lock.acquired:
            return  # Another worker executing — skip
        await do_work()
```

> Voir [SchedulerLock](../../apps/api/src/infrastructure/locks/scheduler_lock.py)

#### Option 4: SchedulerLeaderElector (Single Scheduler Instance)

Garantit qu'un seul worker demarre APScheduler. Les autres restent en standby avec re-election
automatique si le leader est tue (Docker restart, SIGKILL). Resout le probleme de locks
fantomes qui empechaient le scheduler de redemarrer.

```python
from src.infrastructure.scheduler.leader_elector import SchedulerLeaderElector

leader_elector = SchedulerLeaderElector(redis, scheduler, on_elected=callback)
await leader_elector.start()     # Non-blocking: SETNX + background re-election
await leader_elector.shutdown()  # Release lock, stop scheduler
```

> Voir [SchedulerLeaderElector](../../apps/api/src/infrastructure/scheduler/leader_elector.py)

### Fire-and-Forget Pattern

```python
# apps/api/src/infrastructure/async_utils.py

_background_tasks: set[asyncio.Task] = set()

def safe_fire_and_forget(
    coro: Coroutine[Any, Any, Any],
    name: str | None = None
) -> asyncio.Task:
    """
    Launch a coroutine in the background safely.

    Avoids FastAPI garbage collection issue where asyncio.create_task()
    can be GC'd if the HTTP request terminates before task completes.
    """
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)  # Keep strong reference

    def _on_task_done(t: asyncio.Task) -> None:
        _background_tasks.discard(t)
        if t.exception():
            logger.error("background_task_failed", error=str(t.exception()))

    task.add_done_callback(_on_task_done)
    logger.debug("background_task_started", task_name=name or "unnamed")

    return task

# Usage in response_node
safe_fire_and_forget(
    extract_memories_background(store, user_id, messages, session_id),
    name="memory_extraction"
)
```

### Memory Extraction (Background)

```python
# apps/api/src/domains/agents/services/memory_extractor.py

async def extract_memories_background(
    store: BaseStore,
    user_id: str,
    messages: list[BaseMessage],
    session_id: str,
    personality_instruction: str | None = None,
) -> int:
    """
    Background psychoanalytical extraction from conversation.

    OPTIMIZED: Only analyzes the LAST user message.
    """
    if not settings.memory_extraction_enabled:
        return 0

    # Find last human message
    last_human_message = None
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], HumanMessage):
            last_human_message = messages[i]
            break

    if not last_human_message:
        return 0

    # Semantic search for deduplication
    existing_results = await store.asearch(
        namespace.to_tuple(),
        query=message_content[:500],
        limit=10,
    )

    # Extract using LLM
    extraction_config = LLMAgentConfig(
        model=settings.memory_extraction_llm_model,
        temperature=settings.memory_extraction_llm_temperature,
        max_tokens=settings.memory_extraction_max_tokens,
    )

    llm = get_llm("response", config_override=extraction_config)
    result = await invoke_with_instrumentation(
        llm=llm,
        llm_type="memory_extraction",
        messages=prompt,
    )

    # Parse and persist
    new_memories = _parse_extraction_result(result.content)
    stored_count = 0

    for memory in new_memories:
        memory_key = _generate_memory_key()
        await store.aput(
            namespace.to_tuple(),
            key=memory_key,
            value=memory.model_dump(),
        )
        stored_count += 1

    logger.info(
        "memory_extraction_completed",
        user_id=user_id,
        extracted_count=len(new_memories),
        stored_count=stored_count,
    )

    return stored_count
```

### Job Configuration

```python
# apps/api/src/core/constants.py

# Currency sync schedule
CURRENCY_SYNC_HOUR = 3  # 3:00 AM UTC
CURRENCY_SYNC_MINUTE = 0

# Job IDs
SCHEDULER_JOB_CURRENCY_SYNC = "sync_currency_rates"
SCHEDULER_JOB_MEMORY_CLEANUP = "memory_cleanup"
SCHEDULER_JOB_REMINDER_NOTIFICATION = "reminder_notification"
```

### Job Summary Table

| Job ID | Trigger | Schedule | Description |
|--------|---------|----------|-------------|
| `sync_currency_rates` | Cron | 3:00 AM UTC | Sync USD→EUR exchange rates |
| `memory_cleanup` | Cron | 4:00 AM UTC | Purge old unused memories |
| `memory_consolidation` | Cron | 5:00 AM UTC | Merge near-duplicate memories (daily) |
| `reminder_notification` | Interval | Every 1 minute | Process pending reminders |

```python
# apps/api/src/core/config/agents.py

memory_min_age_for_cleanup_days: int = Field(
    default=7,
    description="Grace period (days) before a memory becomes purge-eligible",
)
memory_recency_decay_days: int = Field(
    default=45,
    description="Horizon (days) over which recency_factor decays from 1.0 to 0.0",
)
memory_usage_penalty_age_days: int = Field(
    default=30,
    description="Age threshold beyond which usage_count==0 triggers a score penalty",
)
memory_usage_penalty_factor: float = Field(
    default=0.5,
    description="Multiplier applied to score when usage_count==0 past penalty age",
)
memory_retention_weight_importance: float = Field(
    default=0.7,
    description="Weight for importance in retention score (dominant signal)",
)
memory_retention_weight_recency: float = Field(
    default=0.3,
    description="Weight for recency_factor in retention score",
)
memory_purge_threshold: float = Field(
    default=0.5,
    description="Retention score threshold (0-1) below which memories are purged",
)
memory_cleanup_hour: int = Field(
    default=4,
    description="Hour (UTC) for daily cleanup",
)
memory_cleanup_minute: int = Field(
    default=0,
)
```

### Prometheus Metrics

```python
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)

# In job functions
background_job_duration_seconds.labels(job_name="currency_sync").observe(duration)
background_job_errors_total.labels(job_name="currency_sync").inc()
```

### Consequences

**Positive**:
- ✅ **Async Native** : AsyncIOScheduler compatible avec FastAPI
- ✅ **Cron Scheduling** : Expressions cron pour jobs récurrents
- ✅ **Interval Scheduling** : Jobs à intervalle fixe (reminders)
- ✅ **Graceful Lifecycle** : Start/shutdown avec lifespan
- ✅ **Fire-and-Forget** : Extraction mémoire non-bloquante
- ✅ **Concurrency-Safe** : FOR UPDATE SKIP LOCKED (reminders)
- ✅ **Metrics** : Observabilité via Prometheus
- ✅ **Retention Algorithm** : Purge intelligente des mémoires
- ✅ **Personalized Notifications** : LLM + personality + memories

**Negative**:
- ⚠️ Single-process seulement (pas distribué)
- ⚠️ Jobs perdus si crash avant exécution
- ⚠️ LLM cost per reminder (~150 tokens)

---

## Validation

**Acceptance Criteria**:
- [x] ✅ APScheduler AsyncIOScheduler configuré
- [x] ✅ Currency sync job @3AM UTC
- [x] ✅ Memory cleanup job @4AM UTC
- [x] ✅ Reminder notification job @every minute
- [x] ✅ FOR UPDATE SKIP LOCKED for concurrency
- [x] ✅ Fire-and-forget pattern GC-safe
- [x] ✅ Prometheus metrics pour jobs
- [x] ✅ Graceful shutdown via lifespan
- [x] ✅ FCM push notification integration
- [x] ✅ LLM personalized message generation

---

## Amendement 2026-10-13 — un leader qui perd son bail s'efface, un arrêt ne démarre plus rien

Prouvé à l'exécution, jamais survenu en production : un worker qui perdait son bail le
journalisait (`scheduler_leader_lease_lost`) mais gardait TOUS ses jobs en marche — deux
planificateurs — et ne relançait jamais la réélection, créée au seul démarrage. Mesuré sur les
journaux dev, trente jours : le renouvellement du bail a été sauté sept fois, chaque fois 1 à
2,6 s en retard, car APScheduler saute par défaut une exécution en retard de plus d'une seconde.

1. **Le renouvellement tolère un intervalle de retard** (`misfire_grace_time` égal à
   l'intervalle de renouvellement).
2. **Bail perdu ou non vérifiable : le worker s'efface** (`SchedulerLeaderElector._step_down`).
   Une erreur Redis au renouvellement ne confirme pas que le bail lui appartient encore ;
   elle impose la même pause et une nouvelle élection avant de lancer d'autres jobs.
   Son planificateur
   est mis en pause — un job en cours se termine, aucun ne démarre, le renouvellement compris —
   et la réélection en arrière-plan reprend comme au démarrage. Réélu, il reprend (`resume()`) :
   `running` est vrai en pause dans APScheduler 3.x, si bien qu'un `start()` gardé par
   `running` ne l'aurait jamais relancé. À la reprise, APScheduler applique ses règles de
   retard : un job échu pendant la pause s'exécute une fois s'il est encore dans sa tolérance
   (`misfire_grace_time`, coalescé), même s'il a tourné entre-temps sur l'autre leader.
3. **Arrêt** : `pause_jobs()` ouvre la séquence d'arrêt — aucun job ne démarre pendant le
   drainage — et `shutdown()` arrête le planificateur juste après le drainage, avant tout ce dont
   ses jobs ont besoin (ordre dans [l'amendement 2026-10-13 d'ADR-123](ADR-123-Lifespan-Startup-Decomposition.md#amendment-2026-10-13--the-shutdown-starts-nothing-new-and-stops-the-scheduler-before-its-jobs-needs)).
   `AsyncIOScheduler.shutdown()` ne fait que programmer l'arrêt au tour de boucle suivant :
   `shutdown()` cède ce tour, si bien que les jobs encore en cours sont annulés avant son retour.
   Un worker qui s'arrête n'attend plus le bail, et un bail gagné pendant l'arrêt est rendu
   aussitôt (`scheduler_leader_lease_returned_at_shutdown`) : c'est un worker vivant qui doit
   prendre les jobs. Le bail est rendu par le script de propriété quel que soit le drapeau
   local : une réélection annulée en plein `SET NX` peut le détenir à son insu, et le bail d'un
   autre worker n'est jamais touché.

Gardes : `TestALostLeaseStopsTheJobs` et `TestAShutdownStartsNothing`
(`tests/unit/infrastructure/scheduler/test_leader_elector.py`, sur un vrai `AsyncIOScheduler`).
Prouvé sur le Redis de dev : élu, bail volé (pause, aucun tick, réélection), réélu (reprise),
`pause_jobs` (aucun tick), `shutdown` (arrêté, bail rendu).

## Amendment 2026-12-04 — the jobs' agenda: what runs, how often, and when next

Owner request, 2026-12-04: the administrators see the crons and internal jobs, their intervals
and schedules, so they know when and how often each one runs.

- **Only the leader knows when a job runs next.** Every worker registers every job, but only the
  leader's scheduler STARTS: a job on any other worker is « pending » and carries no next run,
  and an interval counts from the moment the leader's scheduler started, with the jitter it
  drew. Asking whichever worker answers the request would show the schedule one time in four
  (production runs four workers) and nothing the rest.
- **So the leader publishes the agenda** (`infrastructure/scheduler/agenda.py`, job
  `scheduler_agenda_publish` registered by `infrastructure/startup/scheduler_agenda.py`): every
  job's cadence as its trigger declares it (period and jitter, cron fields in the scheduler's
  timezone, a one-off's instant) and its next run, into ONE Redis key (`scheduler:agenda`, the
  GLOBAL `scheduler` family), at once when its scheduler starts (a first run due at
  registration, no misfire window: a newly elected leader replaces the last agenda within
  seconds) and then every `SCHEDULER_AGENDA_PUBLISH_INTERVAL_SECONDS` (60).
- **A snapshot outlives three publications** (`SCHEDULER_AGENDA_TTL_PUBLICATIONS`): past them
  nobody writes, which means no worker holds the lease and no job runs, and the screen says
  so rather than showing a schedule that no longer holds. A snapshot in a shape the release
  cannot read is no agenda.
- **The read** is `GET /admin/scheduler/agenda` (superuser, read-only), in the HTTP layer
  (`src/api/v1/admin_scheduler.py`) since no domain owns the process's scheduler: the agenda,
  or null, with the publication interval.
- **The screen** (Settings › Administration › Job agenda, `AdminSchedulerAgendaSection`) lists
  every job soonest first, by its label in six languages; its cadence in words (an interval in
  its largest whole unit, a daily or weekly cron at its time in the scheduler's zone, any other
  cron by its own expression, never an approximate sentence); its next run in the reader's
  zone. A paused job comes last, said paused. Read-only: a schedule is the code's and the
  settings', never a click.
- **A job is labelled where it is registered**: `test_scheduler_agenda_labels_guard.py` reads
  every `add_job(..., id=...)` of the API (constants resolved, feature-gated jobs included) and
  holds them equal to `settings.admin.scheduler.jobs.*`. A new job without its label, or a
  label left behind by a removed job, fails the build.
- The job summary table above dates from 2025 and drifts; the agenda is the living list.

Measured (2026-12-04, dev API, the leader of its one worker): 50 jobs published every minute
(41 interval, 9 cron), each with its next run, scheduler timezone `Etc/UTC`. In a browser
(`apps/web/e2e/smoke/admin-scheduler-agenda.spec.ts`, mocked API): the order, the words, a
paused job, no horizontal scroll at 390 px, axe clean, and the « nothing published » state.

## Amendment 2026-12-26 — the stop pauses the jobs at once, and a new leader runs what was due

**Measured** in production on 2026-12-26.

- During a deployment, a worker already stopping won the lease and started jobs. The pause of
  point 3 of the amendment 2026-10-13 ran in the lifespan's shutdown, which uvicorn reaches only
  after it has waited for the open connections.
- Every worker registers the jobs at boot, some with a first run `next_run_time = now + delay`,
  and starts its scheduler only when it wins the lease. A worker elected hours later found those
  first runs hours old, and APScheduler skipped every one older than its grace time: « was missed
  by 5:53:26 » for the renewal of the push channels, which then waited a whole interval.

**Decision.**

1. **The pause runs when the stop is decided**, through the door of
   [ADR-117](ADR-117-Background-Chat-Runs.md)'s amendment 2026-12-26
   (`on_draining(leader_elector.pause_jobs)` in `infrastructure/startup/schedulers.py`): from the
   stop signal on, no job starts, the re-election is cancelled, and a lease won anyway is handed
   back at once (`scheduler_leader_lease_returned_at_shutdown`), as point 3 already wrote.
2. **A new leader runs what was due, once.** Before its scheduler FIRST starts, the worker that
   wins the lease moves every run time already past to now
   (`SchedulerLeaderElector._rearm_overdue_runs`, logged `scheduler_leader_overdue_runs_rearmed`
   with the job ids): one run per job, never a backlog, as at a boot elected at once. A
   scheduler resumed after a lost lease keeps the misfire rules of point 2 of the amendment
   2026-10-13: the other leader may have run those jobs meanwhile, and a daily job would run
   twice.
3. **A job whose ticks may outlive its interval says how many may overlap**: the routines'
   executor ([ADR-265](ADR-265-Routine-Week-Timeline-And-Run-History.md), amendment 2026-12-26)
   and the News model work ([ADR-402](ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md),
   amendment (u)). « Maximum number of running instances reached » is then an anomaly again,
   never the ordinary cost of a slow batch.

**Guards.** `TestANewLeaderRunsWhatWasDue`
(`tests/unit/infrastructure/scheduler/test_leader_elector.py`, on a real `AsyncIOScheduler`), and
`TestTheWiring` (`tests/unit/infrastructure/startup/test_draining.py`), which holds the pause
registered on the door.

---

## Related Decisions

- [ADR-039: Cost Optimization & Token Management](ADR-039-Cost-Optimization-Token-Management.md) - Token tracking for reminders
- Memory system ADRs ([ADR-013](ADR-013-LangMem-Long-Term-Memory.md), [ADR-037](ADR-037-Semantic-Memory-Store.md), [ADR-066](ADR-066-Memory-PostgreSQL-Migration.md)) - Memory cleanup algorithm
- [ADR-051: Reminder & Notification System](ADR-051-Reminder-Notification-System.md) - Full reminder system details

---

## References

### Source Code
- **Main Lifespan**: `apps/api/src/main.py`
- **Currency Sync**: `apps/api/src/infrastructure/scheduler/currency_sync.py`
- **Memory Cleanup**: `apps/api/src/infrastructure/scheduler/memory_cleanup.py`
- **Reminder Notification**: `apps/api/src/infrastructure/scheduler/reminder_notification.py`
- **Reminder Repository**: `apps/api/src/domains/reminders/repository.py`
- **FCM Service**: `apps/api/src/domains/notifications/service.py`
- **Async Utils**: `apps/api/src/infrastructure/async_utils.py`
- **Memory Extractor**: `apps/api/src/domains/agents/services/memory_extractor.py`
- **Constants**: `apps/api/src/core/constants.py`

### Documentation
- [GUIDE_BACKGROUND_JOBS_APSCHEDULER.md](../guides/GUIDE_BACKGROUND_JOBS_APSCHEDULER.md) - Guide complet APScheduler

---

**Fin de ADR-046** - Background Job Scheduling Decision Record.
