# Compte habité par un modèle (le résident) — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** un administrateur déclare un compte ordinaire comme habité par un modèle, qui vit par séances qu'il rythme lui-même, parle à LIA par la porte du chat, répond aux cartes, tient un carnet, et dont la dépense est celle du compte.

**Architecture:** un domaine neuf `domains/resident/` (état, séances, carnet, réveil) qui ne connaît pas `agents` ; il atteint le tour par un port injecté au démarrage, sur le patron des canaux. Le tour est le vrai tour du chat (`internal_turn`, `stream_chat_response`, décision structurée). Un balayage du planificateur, sur le leader, réclame les comptes dus et lance leurs séances.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2 asynchrone, Alembic, LangGraph 1.x (`ReactSubAgentRunner`), APScheduler, PostgreSQL, Next.js 16, React 19, react-i18next.

**Spec:** [`docs/superpowers/specs/2026-12-22-resident-account-design.md`](../specs/2026-12-22-resident-account-design.md)

**Périmètre.** La spécification couvre trois sous-systèmes indépendants. Ce plan porte le résident (lots 1 à 5 et 8 à 10 de la spécification). Les couloirs « Idées » et « Bugs » du Workboard (lot 6) et l'installation depuis le chat d'un skill proposé (lot 7) ont chacun leur plan : [couloirs du Workboard](2026-12-22-workboard-feedback-lanes-plan.md) et [skill proposé installé depuis le chat](2026-12-22-skill-proposal-install-plan.md). Ils servent tous les comptes et peuvent partir d'abord.

## Global Constraints

- Aucune action git : chaque tâche se termine par la liste de ses fichiers neufs, remise au propriétaire qui indexe et commite lui-même.
- Commentaires, docstrings et documents neufs en anglais ; chaînes visibles par l'utilisateur dans les six langues (`en`, `fr`, `de`, `es`, `it`, `zh`), parité stricte des clés.
- Toute valeur réglable est un réglage lu de l'environnement, sa valeur par défaut une constante de `src/core/constants.py` ; les gabarits d'environnement suivent.
- Aucune session, transaction ni verrou autour d'un appel réseau ou d'un appel de modèle (ADR-304).
- Une réclamation durable porte un jeton de propriétaire et son boot ; elle ne se libère que par `dead_boots` (ADR-378).
- Un tour dont l'issue est inconnue n'est jamais relancé (ADR-221).
- Aucun contenu au-dessus de DEBUG dans les logs (ADR-317) ; chaque métrique a un lecteur.
- Le domaine `resident` n'importe pas `agents`, et `agents` n'importe pas `resident`.
- Le texte d'invite vit dans `src/domains/agents/prompts/v1/`, en anglais technique ; chaque `{placeholder}` est produit par le module qui charge le fichier.
- Aucun paramètre, champ ni constante ne prend une langue par défaut (ADR-323).
- Migration ou modèle : invoquer le skill `lia-migration`. ADR : `lia-adr`. Six langues : `lia-i18n`. Écrans : `lia-design`.
- Portes de fin de lot : `task lint`, `task test:backend:unit:fast`, `task test:frontend` pour un lot qui touche le web ; les tests d'intégration tournent sur l'hôte, jamais dans le conteneur de l'API.
- Fichiers partagés avec le plan [boîte e-mail de LIA](2026-12-23-lia-mailbox-plan.md), dont l'exécution a commencé le 23/12, après l'écriture de ce plan : `infrastructure/scheduler/out_of_turn_run.py` (il y ajoute `StreamRequest.attachment_ids` et `RunResult.made_files`), `domains/agents/api/run_origin.py`, `domains/agents/prompts/answer_surface.py` et `answer_surface_lines.txt` (il y ajoute `AnswerSurface.EMAIL`, sa ligne et son contexte de tour), `core/field_names.py`, `core/constants.py`, `core/config/__init__.py`, `domains/feature_switches/registry.py`, `api/v1/routes.py`, `infrastructure/startup/schedulers.py`, les six fichiers de langue. Les tâches 5 et 6 décrivent ces fichiers tels qu'ils étaient le 22/12 : les lire tels qu'ils sont. Le lecteur du flux se déplace avec tout ce que la boîte e-mail y a ajouté, sa surface et sa ligne restent intactes, et un test qu'elle a écrit sur un nom déplacé suit le déplacement (seule exception à « aucun test existant modifié »). Ne jamais écrire dans ces fichiers tant que sa session y écrit encore : le lui demander par message.

## Review Focus

Les cinq situations que la spécification implique et qu'un utilisateur rencontrera le plus sûrement ; chacune a son test dans la tâche qui en porte le code.

1. **Un message de LIA arrive pendant une séance** : il doit être lu au réveil suivant, puisque la lecture part de la dernière lecture et non de la fin de séance (tâche 12).
2. **L'opérateur écrit dans le chat du résident pendant une séance** : le compte est occupé, le geste répond « occupé », rien n'est relancé (tâche 14).
3. **Une carte a expiré ou a déjà été répondue** quand il y répond : le code de décision périmée lui revient, rien ne s'exécute (tâche 7).
4. **Le worker s'arrête en pleine séance** : la réclamation se clôt « abandonnée », et une réclamation d'un boot mort est reprise au balayage suivant (tâche 16).
5. **Le compte atteint son plafond entre deux pas** : la séance s'arrête `quota_blocked` sans appel de modèle de plus, et le balayage ne la relance pas (tâches 14 et 16).

---

## Structure des fichiers

Neufs, côté serveur (`apps/api/src/`) :

| Fichier | Rôle |
|---|---|
| `core/config/resident.py` | `ResidentSettings` |
| `domains/resident/models.py` | `Resident`, `ResidentSession`, `ResidentNote` |
| `domains/resident/vocabulary.py` | `WakeTrigger`, `SessionEnd`, `ResidentState` |
| `domains/resident/authority.py` | la seule porte « ce compte est-il habité » |
| `domains/resident/repository.py` | lectures, réclamation, transitions |
| `domains/resident/admin_service.py`, `admin_router.py`, `schemas.py` | actes et vues de l'administration |
| `domains/resident/notebook.py`, `notebook_router.py` | le carnet et sa page |
| `domains/resident/rest.py` | bornes du repos et prédicat « dû », purs |
| `domains/resident/wake_packet.py` | ce qu'il lit au réveil |
| `domains/resident/gestures.py` | ses sept gestes |
| `domains/resident/session.py` | une séance, de la réclamation à sa fin |
| `domains/resident/charter.py` | chargement de l'invite et de ses placeholders |
| `infrastructure/resident/assistant_gateway.py` | le port vers le tour |
| `infrastructure/scheduler/turn_stream_reader.py` | le lecteur du flux d'un tour, extrait |
| `infrastructure/scheduler/resident_sweep.py` | le balayage |
| `infrastructure/startup/scheduler_resident.py` | l'enregistrement du job |
| `infrastructure/observability/metrics_resident.py` | ses métriques |
| `domains/agents/api/resident_gateway.py` | l'implémentation du port |
| `domains/agents/authority/disclosure.py` | la mention par type de brouillon |
| `domains/agents/prompts/v1/resident_charter.txt`, `resident_gesture_lines.txt` | l'invite et les gestes |

Les tests suivent la même arborescence sous `apps/api/tests/unit/` et `apps/api/tests/integration/`.

---

## Lot 1 — Fondations

### Task 1: Réglages, drapeau et capacité

**Files:**
- Create: `apps/api/src/core/config/resident.py`
- Modify: `apps/api/src/core/constants.py`, `apps/api/src/core/config/__init__.py`, `apps/api/src/domains/feature_switches/registry.py`, `.env.example`, `.env.prod.example`
- Test: `apps/api/tests/unit/core/config/test_resident_settings.py`

**Interfaces:**
- Produces: `settings.resident_enabled` (faux), `resident_sweep_interval_seconds` (60), `resident_max_concurrent_sessions` (1), `resident_max_steps_per_session` (12, au moins 4), `resident_min_rest_seconds` (900), `resident_max_rest_seconds` (604 800), `resident_notebook_max_chars` (6 000), `resident_result_max_chars` (6 000), `resident_arrivals_shown` (5), `resident_turn_timeout_seconds` (600) ; `PlatformCapability.RESIDENT = "resident"`.

- [ ] **Step 1: Write the failing test**

```python
def test_resident_is_off_and_bounded_by_default() -> None:
    settings = Settings()
    assert settings.resident_enabled is False
    assert settings.resident_max_steps_per_session >= 12
    assert settings.resident_min_rest_seconds < settings.resident_max_rest_seconds


def test_a_minimal_rest_above_the_maximal_one_is_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(resident_min_rest_seconds=10, resident_max_rest_seconds=5)
```

- [ ] **Step 2: Run** `cd apps/api && .venv/Scripts/pytest tests/unit/core/config/test_resident_settings.py -v` — attendu : FAIL, attribut inconnu.
- [ ] **Step 3: Implement `ResidentSettings(BaseSettings)`** sur le patron de `core/config/external_access.py` : un `Field` décrit par réglage, sa valeur par défaut dans `core/constants.py` (`RESIDENT_*_DEFAULT`), un `model_validator` qui refuse un repos minimal supérieur au maximal. L'ajouter à l'héritage de `Settings`.
- [ ] **Step 4: Déclarer la capacité** : `PlatformCapability.RESIDENT` et son `CapabilitySpec` (`family="work"`, `env_flag="resident_enabled"`, `setting_key=SystemSettingKey.CAPABILITY_RESIDENT_ENABLED`, `route_enforced=True`, `service_enforced=True`), sur le patron de `EXTERNAL_ACCESS`.
- [ ] **Step 5: Gabarits d'environnement** : chaque clé `RESIDENT_*` avec sa valeur par défaut, puis `.venv/Scripts/pytest tests/unit -k "env_template_parity or capability" -v` — attendu : PASS.
- [ ] **Step 6: Run** le test de l'étape 1 — attendu : PASS. Noter les fichiers neufs.

### Task 2: Tables, migration et sort des données du compte

**Files:**
- Create: `apps/api/src/domains/resident/__init__.py`, `models.py`, `vocabulary.py`, une migration Alembic
- Modify: `apps/api/src/infrastructure/database/registry.py`, `apps/api/src/domains/users/user_data_map.py`, `apps/api/src/domains/users/account_deletion_service.py`, `apps/api/src/domains/account_export/builder.py`
- Test: `apps/api/tests/unit/domains/resident/test_models.py`, `apps/api/tests/integration/domains/resident/test_tables_pg.py`

**Interfaces:**
- Produces:
  - `Resident` (`residents`) : `user_id` (unique, `ON DELETE CASCADE`), `enabled: bool`, `paused_at: datetime | None`, `pause_note_encrypted: str | None`, `born_at: datetime | None`, `next_wake_at: datetime | None` (indexé), `last_read_at: datetime`, `rest_asked_seconds: int | None`, `rest_line_encrypted: str | None`, `last_end: str | None`, `failures_in_a_row: int`, `claim_token: UUID | None`, `claim_boot: UUID | None`, `claimed_at: datetime | None`.
  - `ResidentSession` (`resident_sessions`) : `user_id`, `trigger: str`, `started_at`, `ended_at | None`, `end: str | None`, `steps: int`, `turns: int`, `cards: int`, `run_id: str`.
  - `ResidentNote` (`resident_notes`) : `user_id`, `position: int`, `text_encrypted: str` ; unique sur `(user_id, position)`.
  - `WakeTrigger(StrEnum)` : `BIRTH`, `CLOCK`, `ARRIVAL`, `MAIL`, `MANUAL`. `SessionEnd(StrEnum)` : `RESTED`, `STEP_CAP`, `NO_GESTURE`, `QUOTA_BLOCKED`, `REFUSED`, `TRUNCATED`, `FAILED`, `STOPPED`, `ABANDONED`.

- [ ] **Step 1: Write the failing tests**

```python
def test_every_session_end_is_a_bounded_word() -> None:
    assert {end.value for end in SessionEnd} == {
        "rested", "step_cap", "no_gesture", "quota_blocked", "refused",
        "truncated", "failed", "stopped", "abandoned",
    }


@pytest.mark.integration
async def test_the_tables_leave_with_the_account(db: AsyncSession, user: User) -> None:
    db.add(Resident(user_id=user.id, enabled=True, last_read_at=datetime.now(UTC)))
    db.add(ResidentNote(user_id=user.id, position=0, text_encrypted=encrypt_data("x")))
    await db.flush()
    await db.delete(user)
    await db.flush()
    assert await db.scalar(select(func.count()).select_from(Resident)) == 0
    assert await db.scalar(select(func.count()).select_from(ResidentNote)) == 0
```

- [ ] **Step 2: Run** les deux — attendu : FAIL, module inconnu.
- [ ] **Step 3: Écrire les modèles** sur le patron de `domains/external_access/models.py` (`BaseModel`, `Mapped`, horodatages avec fuseau, un `comment` par colonne), les enregistrer dans `import_all_models`.
- [ ] **Step 4: Créer la migration** par `task db:migrate:create -- "resident tables"`, la relire, puis `task db:migrate:replay-check`.
- [ ] **Step 5: Déclarer le sort des trois tables** : purge complète dans `user_data_map.py`, suppression par compte dans `account_deletion_service.py`, colonnes chiffrées dans `account_export/builder.py` (l'export porte le carnet et les séances).
- [ ] **Step 6: Run** les tests de l'étape 1 et `.venv/Scripts/pytest tests/unit -k "user_data_map or account_export" -v` — attendu : PASS. Noter les fichiers neufs.

### Task 3: La porte d'autorité et les actes de l'administration

**Files:**
- Create: `apps/api/src/domains/resident/authority.py`, `repository.py`, `admin_service.py`
- Test: `apps/api/tests/unit/domains/resident/test_authority.py`, `apps/api/tests/integration/domains/resident/test_admin_service_pg.py`

**Interfaces:**
- Produces:
  - `async def lived_in(db: AsyncSession, user_id: UUID) -> bool` : vrai seulement si la ligne est `enabled`, le compte actif, non supprimé et non administrateur.
  - `class ResidentAdminService(db)` : `async def set_enabled(self, admin: User, user_id: UUID, enabled: bool) -> Resident` ; `async def pause(self, admin: User, user_id: UUID, note: str | None) -> Resident` ; `async def resume(self, admin: User, user_id: UUID) -> Resident` ; `async def wake_now(self, admin: User, user_id: UUID) -> Resident`.
  - Refus par les leveurs d'exceptions centralisés ; chaque acte écrit une ligne d'`AdminAuditLog`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_an_administrator_account_is_never_lived_in(db, superuser) -> None:
    db.add(Resident(user_id=superuser.id, enabled=True, last_read_at=datetime.now(UTC)))
    await db.flush()
    assert await lived_in(db, superuser.id) is False


async def test_enabling_an_administrator_account_is_refused(db, admin, superuser) -> None:
    with pytest.raises(ValidationError):
        await ResidentAdminService(db).set_enabled(admin, superuser.id, True)


async def test_enabling_sets_the_first_wake_and_is_audited(db, admin, user) -> None:
    resident = await ResidentAdminService(db).set_enabled(admin, user.id, True)
    assert resident.enabled and resident.next_wake_at is not None
    assert await db.scalar(select(func.count()).select_from(AdminAuditLog)) == 1


async def test_a_paused_account_is_not_due(db, admin, user) -> None:
    service = ResidentAdminService(db)
    await service.set_enabled(admin, user.id, True)
    await service.pause(admin, user.id, None)
    assert await ResidentRepository(db).due(datetime.now(UTC) + timedelta(days=1)) == []
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** `authority.py` (une requête, aucune mise en cache), `ResidentRepository` (`get`, `due(now)`, `sessions_page`), `ResidentAdminService`. Activer pose `born_at` s'il est nul et `next_wake_at = now` ; désactiver garde la ligne et le carnet.
- [ ] **Step 4: Run** — attendu : PASS. Noter les fichiers neufs.

### Task 4: Routes d'administration

**Files:**
- Create: `apps/api/src/domains/resident/schemas.py`, `admin_router.py`
- Modify: `apps/api/src/api/v1/routes.py`
- Test: `apps/api/tests/unit/domains/resident/test_admin_router.py`

**Interfaces:**
- Consumes: `ResidentAdminService`, `get_current_superuser_session`.
- Produces, sous le préfixe `/residents` :
  - `GET /admin` → `ResidentAdminList` (`items`, `total`) ; chaque `ResidentAdminRow` porte `user_id`, `email`, `full_name`, `enabled`, `state` (`asleep` | `in_session` | `paused` | `blocked`), `next_wake_at`, `sessions_today`, `last_end`, `cycle_cost_eur`, `own_model_cost_eur`.
  - `PUT /admin/{user_id}` (`{"enabled": bool}`), `POST /admin/{user_id}/pause` (`{"note": str | None}`), `POST /admin/{user_id}/resume`, `POST /admin/{user_id}/wake`.
  - `GET /admin/{user_id}/sessions?page=&page_size=` → `ResidentSessionPage` (`items`, `total`, `page`, `page_size`).

- [ ] **Step 1: Write the failing tests**

```python
async def test_an_ordinary_account_cannot_list_residents(client_as_user) -> None:
    assert (await client_as_user.get("/api/v1/residents/admin")).status_code == 403


async def test_the_list_counts_todays_sessions_exactly(client_as_admin, resident_with_sessions) -> None:
    row = (await client_as_admin.get("/api/v1/residents/admin")).json()["items"][0]
    assert row["sessions_today"] == 3 and row["state"] == "asleep"
```

- [ ] **Step 2: Run** — attendu : FAIL, 404.
- [ ] **Step 3: Implémenter** les schémas (un `Field` décrit par champ, requête et réponse séparées) et le routeur ; l'inclure dans `routes.py` sous `if getattr(settings, "resident_enabled", False)`, sur le patron de l'accès externe. `sessions_today` est un `COUNT(*)` borné au jour du compte dans son fuseau ; les deux coûts sont des agrégats de `token_usage_logs` sur le cycle, le second filtré sur `llm_type = 'resident_mind'`.
- [ ] **Step 4: Run** — attendu : PASS. Noter les fichiers neufs.

---

## Lot 2 — La porte

### Task 5: Un seul lecteur du flux d'un tour

**Files:**
- Create: `apps/api/src/infrastructure/scheduler/turn_stream_reader.py`
- Modify: `apps/api/src/infrastructure/scheduler/out_of_turn_run.py`
- Test: `apps/api/tests/unit/infrastructure/scheduler/test_turn_stream_reader.py`

**Interfaces:**
- Produces: `class TurnStreamReader` (`feed(chunk) -> None`, propriétés `answer: str`, `interrupt: TurnInterrupt | None`, `failure: StreamFailure | None`) et `TurnInterrupt`, `StreamFailure` déplacés avec lui ; `TurnInterrupt` gagne `question_id: str` (la clé `message_id` des métadonnées de l'interruption).
- `out_of_turn_run.py` importe le lecteur et ne garde aucune copie de sa lecture.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_replacement_is_the_answer_not_the_deltas() -> None:
    reader = TurnStreamReader()
    reader.feed(chunk("token", "brouillon"))
    reader.feed(chunk("content_replacement", "réponse finale"))
    assert reader.answer == "réponse finale"


def test_a_question_carries_its_id_and_its_drafts() -> None:
    reader = TurnStreamReader()
    reader.feed(chunk("hitl_interrupt_metadata", metadata={
        "message_id": "q-1",
        "action_requests": [{"type": "draft_critique", "draft_type": "reminder_delete",
                             "draft_content": {"id": "r1"}}],
    }))
    reader.feed(chunk("hitl_interrupt_complete", metadata={"generated_question": "Supprimer ?"}))
    assert reader.interrupt.question_id == "q-1"
    assert reader.interrupt.kind == "draft_critique"
    assert reader.interrupt.drafts[0].draft_type == "reminder_delete"
```

- [ ] **Step 2: Run** — attendu : FAIL, module inconnu.
- [ ] **Step 3: Déplacer `_StreamReader`, `_interrupt_of`, `TurnInterrupt` et `StreamFailure`** dans le module neuf, sans changer ce qu'ils lisent ; ajouter `question_id`. Le fichier `out_of_turn_run.py` doit rétrécir.
- [ ] **Step 4: Run** le test neuf, puis `.venv/Scripts/pytest tests/unit/infrastructure/scheduler tests/unit/domains/external_access tests/unit/domains/scheduled_actions -q` — attendu : PASS, aucun test existant modifié.

### Task 6: La surface du résident

**Files:**
- Modify: `apps/api/src/domains/agents/api/run_origin.py`, `apps/api/src/domains/agents/prompts/answer_surface.py`, `apps/api/src/domains/agents/prompts/v1/answer_surface_lines.txt`
- Test: `apps/api/tests/unit/domains/agents/prompts/test_answer_surface.py`

**Interfaces:**
- Produces: `AnswerSurface.RESIDENT = "resident"` ; la ligne `resident|The account's holder reads this as plain text, with no card and no markup: state every fact a card would have shown.` ; dans le même module, `resident_turn_ctx: ContextVar[UUID | None]` (la séance qui a lancé le tour) et `current_resident_session() -> UUID | None`.

- [ ] **Step 1: Write the failing test**

```python
def test_the_resident_surface_has_its_own_line() -> None:
    token = answer_surface_ctx.set(AnswerSurface.RESIDENT)
    try:
        assert "plain text" in answer_surface_line()
        assert "device" not in answer_surface_line()
    finally:
        answer_surface_ctx.reset(token)
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Ajouter le membre et sa ligne** ; `answer_surface_line()` choisit la clé par surface (une table de la surface vers sa clé, complète sur l'énumération), le canal Telegram restant sans ligne.
- [ ] **Step 4: Run** ce test et `.venv/Scripts/pytest tests/unit -k "answer_surface or prompt_placeholders" -q` — attendu : PASS.

### Task 7: Le port et son implémentation

**Files:**
- Create: `apps/api/src/infrastructure/resident/__init__.py`, `assistant_gateway.py`, `apps/api/src/domains/agents/api/resident_gateway.py`
- Modify: `apps/api/src/infrastructure/startup/agents.py`, `apps/api/src/infrastructure/startup/shutdown.py`
- Test: `apps/api/tests/unit/domains/agents/api/test_resident_gateway.py`, `apps/api/tests/integration/domains/resident/test_door_flow.py`

**Interfaces:**
- Consumes: `internal_turn`, `AgentService.stream_chat_response`, `TurnStreamReader`, `AnswerSurface.RESIDENT`, `markdown_to_plain_text`.
- Produces, dans `infrastructure/resident/assistant_gateway.py` :

```python
class TurnOutcome(StrEnum):
    ANSWERED = "answered"
    ASKED = "asked"
    FAILED = "failed"
    BUSY = "busy"
    STALE = "stale"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class WaitingCard:
    conversation_id: UUID
    question_id: str
    kind: str
    question: str
    drafts: tuple[AskedDraft, ...]


@dataclass(frozen=True, slots=True)
class TurnReading:
    outcome: TurnOutcome
    text: str
    card: WaitingCard | None
    run_id: str | None
    error_code: str | None


@dataclass(frozen=True, slots=True)
class ResidentTurn:
    user_id: UUID
    session_id: UUID
    conversation_id: UUID
    conversation_revision: int
    text: str
    decision: Mapping[str, str | int] | None


@dataclass(frozen=True)
class ResidentAssistantGateway:
    speak: Callable[[ResidentTurn], Awaitable[TurnReading]]
    waiting: Callable[[UUID], Awaitable[tuple[WaitingCard, ...]]]


def configure_resident_gateway(gateway: ResidentAssistantGateway | None) -> None: ...
def get_resident_gateway() -> ResidentAssistantGateway: ...
```

- [ ] **Step 1: Write the failing tests** (unitaires, `stream_chat_response` remplacé par un générateur scripté)

```python
async def test_an_answer_reaches_the_resident_as_plain_text(gateway, turn) -> None:
    reading = await gateway.speak(turn(stream=[chunk("content_replacement", "**Fait**<br/>ok")]))
    assert reading.outcome is TurnOutcome.ANSWERED
    assert "<br" not in reading.text and "**" not in reading.text


async def test_a_card_comes_back_with_its_id(gateway, turn) -> None:
    reading = await gateway.speak(turn(stream=card_stream("q-1", "draft_critique")))
    assert reading.outcome is TurnOutcome.ASKED and reading.card.question_id == "q-1"


async def test_a_stale_decision_runs_nothing(gateway, turn) -> None:
    reading = await gateway.speak(turn(decision={"message_id": "q-0", "action": "confirm"},
                                       stream=[error_chunk("hitl_decision_stale")]))
    assert reading.outcome is TurnOutcome.STALE


async def test_a_busy_account_is_said_not_retried(gateway, turn, busy_account) -> None:
    reading = await gateway.speak(turn())
    assert reading.outcome is TurnOutcome.BUSY and busy_account.attempts == 1
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter `agents/api/resident_gateway.py`** sur le patron de `channel_gateway._stream`. Le tour est joué dans une tâche à part (`asyncio.create_task` avec un contexte neuf), jointe avant le retour ; c'est cette tâche qui pose `AnswerSurface.RESIDENT` et `resident_turn_ctx`, admet par `internal_turn` avec la sélection explicite et `answer_pending=True`, passe la décision à `stream_chat_response`, lit par `TurnStreamReader`, déclare la fin du run et met le texte à plat. Aucune nouvelle tentative : un compte occupé, une sélection périmée, une décision périmée sont des issues.
- [ ] **Step 4: `waiting(user_id)`** lit la question en attente de chaque discussion active du compte par le magasin des interruptions, comme `channel_gateway._pending`.
- [ ] **Step 5: Câbler** `configure_resident_gateway(build_resident_gateway())` dans `startup/agents.py` sous le drapeau, et sa remise à `None` dans `shutdown.py`.
- [ ] **Step 6: Test d'intégration** `test_door_flow.py` (PostgreSQL, Redis, modèle simulé) : dire, recevoir une carte de suppression de rappel, confirmer, vérifier l'effet ; annuler ; modifier ; deux brouillons en séquence.
- [ ] **Step 7: Run** — attendu : PASS. Noter les fichiers neufs.

### Task 8: Le tampon d'archive et le genre d'approbation

**Files:**
- Modify: `apps/api/src/core/field_names.py`, `apps/api/src/domains/agents/api/run_origin.py`, `apps/api/src/domains/agents/effects/draft_approval.py`, `apps/api/src/domains/agents/services/draft_executor.py`, `apps/web/locales/*/translation.json`
- Test: `apps/api/tests/unit/domains/agents/api/test_resident_stamp.py`, `apps/api/tests/unit/domains/agents/effects/test_resident_approval_kind.py`

**Interfaces:**
- Consumes: `resident_turn_ctx`, `current_resident_session()` (tâche 6).
- Produces: `FIELD_RESIDENT = "resident"` ; `RESIDENT_CONFIRMATION_KIND: Final[str] = "resident_confirmation"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_residents_rows_are_stamped_with_the_session() -> None:
    session = uuid4()
    token = resident_turn_ctx.set(session)
    try:
        assert with_origin_stamp({})[FIELD_RESIDENT] == {"session_id": str(session)}
    finally:
        resident_turn_ctx.reset(token)


def test_a_persons_rows_carry_no_stamp() -> None:
    assert FIELD_RESIDENT not in with_origin_stamp({})


def test_a_card_the_resident_answers_is_filed_as_its_own_kind() -> None:
    token = resident_turn_ctx.set(uuid4())
    try:
        assert approval_fields({}, "d-1")["approval_kind"] == RESIDENT_CONFIRMATION_KIND
    finally:
        resident_turn_ctx.reset(token)


def test_a_card_a_person_answers_keeps_its_kind() -> None:
    assert approval_fields({}, "d-1")["approval_kind"] == DRAFT_CRITIQUE_KIND
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** le tampon dans `with_origin_stamp`, et le genre dans la fonction de `draft_executor.py` qui rend `approval_kind` et `approval_ref` (la nommer `approval_fields` si elle est privée, sans changer ses appelants). Une approbation donnée sans carte (`_ANSWERED_WITHOUT_ITS_CARD`) garde son genre.
- [ ] **Step 4: Libellé** `resident_confirmation` dans le groupe `approval` du journal des actions des six fichiers de langue, à côté de `external_key_authorization`.
- [ ] **Step 5: Run** ces tests, `.venv/Scripts/pytest tests/unit -k "approval or archive_metadata or vocabulary" -q` et `task lint:i18n` — attendu : PASS.

---

## Lot 3 — La séance

### Task 9: Le carnet

**Files:**
- Create: `apps/api/src/domains/resident/notebook.py`
- Test: `apps/api/tests/unit/domains/resident/test_notebook.py`

**Interfaces:**
- Produces: `class Notebook(db, user_id)` : `async def notes(self) -> list[str]` ; `async def write(self, text: str) -> NoteOutcome` ; `async def rewrite(self, number: int, text: str) -> NoteOutcome` ; `async def drop(self, number: int) -> NoteOutcome`. `NoteOutcome` (`ok: bool`, `code: str`, `size: int`, `limit: int`), codes `kept`, `rewritten`, `dropped`, `over_limit`, `no_such_note`. Les notes sont numérotées à partir de 1, dans l'ordre de `position`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_write_over_the_bound_is_refused_and_says_the_bound(notebook) -> None:
    limit = settings.resident_notebook_max_chars
    outcome = await notebook.write("x" * (limit + 1))
    assert (outcome.ok, outcome.code, outcome.limit) == (False, "over_limit", limit)
    assert await notebook.notes() == []


async def test_dropping_a_note_closes_the_gap(notebook) -> None:
    for text in ("a", "b", "c"):
        await notebook.write(text)
    await notebook.drop(2)
    assert await notebook.notes() == ["a", "c"]
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : texte chiffré par `encrypt_data`, borne lue de `settings.resident_notebook_max_chars` à chaque écriture, positions denses réécrites dans la transaction.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 10: Le créneau et ses registres

**Files:**
- Modify: `apps/api/src/domains/llm_config/constants.py`, `apps/api/src/infrastructure/llm/spend_roads.py`, `apps/api/src/infrastructure/llm/identity_roads.py`, `apps/api/src/domains/agents/effects/decision_filers.py`, `apps/api/src/domains/agents/effects/user_data_readers.py`, `apps/web/locales/*/translation.json`
- Test: les gardes existants

**Interfaces:**
- Produces: le créneau `resident_mind` (`required_capabilities=["tools"]`, `power_tier=POWER_TIER_HIGH`, rangé dans `CATEGORY_PLATFORM`, défaut copié de celui de `react_agent`) ; `domains/resident/session.py` déclaré `SpendRoad.ACCOUNTED`, `STATED` dans les routes d'identité, filé par l'entonnoir hors tour ; la surface `resident` déclarée « pas une consultation » avec sa raison (le titulaire lit son propre fil).

- [ ] **Step 1: Run** `.venv/Scripts/pytest tests/unit -k "llm_types or spend_road or identity_road or decision_filer or user_data_reader" -q` — relever l'état de départ : PASS.
- [ ] **Step 2: Ajouter les déclarations** ci-dessus et la clé `settings.admin.llmConfig.types.resident_mind` dans les six langues.
- [ ] **Step 3: Run** la même commande et `task lint:i18n` — attendu : PASS. Les gardes de route refuseront `session.py` tant qu'il n'existe pas : les déclarations de module se finissent à la tâche 14.

### Task 11: L'invite et les gestes écrits

**Files:**
- Create: `apps/api/src/domains/agents/prompts/v1/resident_charter.txt`, `resident_gesture_lines.txt`, `apps/api/src/domains/resident/charter.py`
- Modify: la liste `PromptName` du chargeur d'invites
- Test: `apps/api/tests/unit/domains/resident/test_charter.py`

**Interfaces:**
- Produces: `def charter() -> str`, qui produit chaque placeholder : `{max_steps}`, `{min_rest_seconds}`, `{max_rest_seconds}`, `{notebook_max_chars}`. `def gesture_descriptions() -> dict[str, str]`, lu par `parse_prompt_sections`.
- Le texte suit la spécification, section « The charter » : la vérité de sa situation, les deux temps, ses écrits dans LIA, ses limites, ses gestes. Il ne demande aucun raisonnement écrit. La phrase sur les deux couloirs du Workboard y figure, telle que la spécification la donne (« Defects and ideas may go to the two lanes of its task board. Testing LIA is not what it is there for. ») : les couloirs existent depuis le 24/12, le plan du Workboard est exécuté et sa tâche 9 a laissé cette phrase à ce plan-ci. Elle ne répète aucune valeur que l'outil de tickets publie déjà dans son manifeste (le rangement dans un couloir intégré).

- [ ] **Step 1: Write the failing tests**

```python
def test_the_charter_publishes_the_bounds_the_code_holds() -> None:
    text = charter()
    assert str(settings.resident_max_steps_per_session) in text
    assert str(settings.resident_min_rest_seconds) in text
    assert str(settings.resident_notebook_max_chars) in text
    assert "{" not in text


def test_the_charter_imposes_no_persona_and_asks_for_no_written_reasoning() -> None:
    text = charter().lower()
    assert "your name is" not in text and "<thought>" not in text


def test_every_gesture_has_its_description() -> None:
    assert set(gesture_descriptions()) == {
        "say", "answer_card", "read_discussion", "write_note", "rewrite_note",
        "drop_note", "rest",
    }
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Écrire les deux fichiers et `charter.py`** ; le fichier d'invite est rendu par `.format()`.
- [ ] **Step 4: Run** ces tests et `.venv/Scripts/pytest tests/unit -k "prompt_placeholders or prompt_version" -q` — attendu : PASS.

### Task 12: Le paquet de réveil

**Files:**
- Create: `apps/api/src/domains/resident/wake_packet.py`
- Modify: `apps/api/src/domains/conversations/message_readers.py`
- Test: `apps/api/tests/unit/domains/resident/test_wake_packet.py`, `apps/api/tests/integration/domains/resident/test_arrivals_pg.py`

**Interfaces:**
- Consumes: `Notebook`, `get_resident_gateway().waiting`, `ConversationCatalogueService.list_owned`, la porte d'identité du titulaire.
- Produces: `async def arrivals(db, user_id: UUID, since: datetime) -> Arrivals` (`total: int`, `shown: tuple[Arrival, ...]`, chaque `Arrival` avec `conversation_id`, `kind` (`message` | `notice`), `written_at`, `text`) ; `async def build_wake_packet(user_id: UUID, trigger: WakeTrigger, now: datetime) -> str` ; `async def mark_read(db, user_id: UUID, read_at: datetime) -> None`.
- Le module est déclaré dans `MESSAGE_READERS` comme lecteur du visible seul.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_what_arrived_during_a_session_is_read_at_the_next_wake(db, resident, main) -> None:
    read_at = datetime.now(UTC)
    await mark_read(db, resident.user_id, read_at)
    await archive_assistant_message(db, main, "Rappel : arroser", at=read_at + timedelta(seconds=30))
    found = await arrivals(db, resident.user_id, since=read_at)
    assert found.total == 1 and found.shown[0].text == "Rappel : arroser"


@pytest.mark.integration
async def test_the_residents_own_turns_are_no_arrival(db, resident, main) -> None:
    read_at = datetime.now(UTC)
    await mark_read(db, resident.user_id, read_at)
    await archive_assistant_message(db, main, "réponse", at=read_at + timedelta(seconds=5),
                                    metadata={FIELD_RESIDENT: {"session_id": str(uuid4())}})
    assert (await arrivals(db, resident.user_id, since=read_at)).total == 0


async def test_the_cut_is_stated_with_the_exact_total(packet_with_arrivals) -> None:
    text = await packet_with_arrivals(count=9)
    assert "9" in text and str(settings.resident_arrivals_shown) in text
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : les arrivées sont les messages d'assistant visibles de toutes les discussions du compte, sans le tampon du résident, et les avis de `notification_notices`, datés après `since` ; le total est un `COUNT(*)`, les premiers sont lus dans l'ordre et l'identifiant primaire. `mark_read` n'avance `last_read_at` que depuis ce module.
- [ ] **Step 4: Le paquet** : l'instant présent dans le fuseau du compte, la raison du réveil, la fin de la séance précédente, sa ligne, les arrivées, les cartes en attente par discussion, la liste de ses discussions avec leur identifiant, son carnet, ses bornes.
- [ ] **Step 5: Run** — attendu : PASS.

### Task 13: Les gestes

**Files:**
- Create: `apps/api/src/domains/resident/gestures.py`
- Test: `apps/api/tests/unit/domains/resident/test_gestures.py`

**Interfaces:**
- Consumes: `get_resident_gateway()`, `Notebook`, `ConversationCatalogueService`, `gesture_descriptions()`.
- Produces: `def build_gestures(session: SessionContext) -> list[BaseTool]` ; `SessionContext` (`user_id`, `session_id`, `counters: SessionCounters`, `rest: RestRequest | None`). Chaque outil rend un texte borné à `settings.resident_result_max_chars`, la coupe dite.
- `say(text: str, discussion: str = "main")` : `main`, l'identifiant d'une discussion du paquet, ou `new: <titre>` ; refuse tant qu'une carte de confirmation attend dans cette discussion. `answer_card(discussion: str, action: Literal["confirm", "cancel", "edit", "select"], instructions: str | None, option: int | None)`. `read_discussion(discussion: str, last: int)`. `rest(seconds: int, line: str)`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_message_is_refused_while_a_confirmation_waits(gestures, waiting_card) -> None:
    waiting_card(kind="draft_critique")
    assert "answer" in (await gestures["say"].ainvoke({"text": "autre chose"})).lower()
    assert gestures.gateway.spoken == []


async def test_an_edit_needs_its_instructions(gestures, waiting_card) -> None:
    waiting_card(kind="draft_critique")
    result = await gestures["answer_card"].ainvoke({"discussion": "main", "action": "edit"})
    assert "instructions" in result and gestures.gateway.spoken == []


async def test_a_long_answer_is_cut_and_says_so(gestures) -> None:
    gestures.gateway.next_answer("x" * 20_000)
    result = await gestures["say"].ainvoke({"text": "bonjour"})
    assert len(result) < 7_000 and "cut" in result


async def test_rest_records_the_request_without_waiting(gestures) -> None:
    await gestures["rest"].ainvoke({"seconds": 30, "line": "voir le rappel"})
    assert gestures.session.rest.seconds == 30
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : outils LangChain dont la description vient du fichier de lignes ; chaque geste compte ce qu'il fait (`turns`, `cards`) dans `SessionCounters`.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 14: La séance

**Files:**
- Create: `apps/api/src/domains/resident/session.py`
- Modify: les déclarations de module de la tâche 10
- Test: `apps/api/tests/unit/domains/resident/test_session.py`, `apps/api/tests/integration/domains/resident/test_session_flow.py`

**Interfaces:**
- Consumes: `ReactSubAgentRunner("resident_mind", "resident_charter")`, `build_gestures`, `build_wake_packet`, `mark_read`, `out_of_turn_spend`, `track_proactive_tokens`, le verdict des plafonds.
- Produces: `async def run_session(user_id: UUID, trigger: WakeTrigger, claim_token: UUID) -> SessionEnd`. Elle écrit la ligne `resident_sessions`, pose `next_wake_at` par `rest.next_wake` (tâche 15) et rend la réclamation.

- [ ] **Step 1: Les trois preuves, avant tout code** (un test chacune, modèle scripté) : les appels du lanceur sont facturés au compte sans tour parent ; une séance qui appelle `rest` s'arrête, son texte de clôture n'étant lu par personne ; chaque `outcome` du lanceur se projette sur un `SessionEnd`. Si l'une échoue, écrire à la place une boucle bornée dans ce module, qui passe par les mêmes portes pour une réponse déclinée, coupée ou illisible, et le dire au propriétaire.
- [ ] **Step 2: Write the failing tests**

```python
async def test_a_session_that_rests_ends_rested_and_keeps_the_line(session_run) -> None:
    end = await session_run(model=script(call("rest", seconds=120, line="suite")))
    assert end is SessionEnd.RESTED
    assert (await resident()).rest_asked_seconds == 120


async def test_the_step_cap_ends_the_session_and_says_so_next_time(session_run) -> None:
    end = await session_run(model=script(*[call("write_note", text="x")] * 50))
    assert end is SessionEnd.STEP_CAP and (await resident()).last_end == "step_cap"


async def test_a_ceiling_between_two_steps_stops_without_another_call(session_run, ceiling) -> None:
    ceiling.reached_after(calls=1)
    end = await session_run(model=script(call("say", text="a"), call("say", text="b")))
    assert end is SessionEnd.QUOTA_BLOCKED and ceiling.model_calls == 1


async def test_a_busy_account_is_told_and_nothing_is_replayed(session_run, gateway) -> None:
    gateway.busy()
    await session_run(model=script(call("say", text="a"), call("rest", seconds=60, line="")))
    assert gateway.attempts == 1


async def test_a_cancelled_session_closes_its_claim_abandoned(session_run) -> None:
    with pytest.raises(asyncio.CancelledError):
        await session_run(model=script(hang()), cancel_after=0.05)
    assert (await last_session()).end == "abandoned" and (await resident()).claim_token is None
```

- [ ] **Step 3: Run** — attendu : FAIL.
- [ ] **Step 4: Implémenter `run_session`** : lit le paquet, marque la lecture, joue la boucle sous `out_of_turn_spend` avec `recursion_limit` dérivé de `settings.resident_max_steps_per_session`, demande le verdict des plafonds avant chaque appel de modèle, ferme la ligne de séance depuis une issue explicite, écrit à travers l'annulation (`write_through_cancellation`). Une séance file une ligne au registre des décisions, source `user`, par `record_decision_once`.
- [ ] **Step 5: Test d'intégration** `test_session_flow.py` : une séance entière avec modèle simulé, une carte confirmée classée `resident_confirmation`, la dépense du créneau `resident_mind` dans `token_usage_logs` sous le compte et hors du compteur de messages.
- [ ] **Step 6: Run** les tests, puis les gardes de la tâche 10 — attendu : PASS.

---

## Lot 4 — Le réveil

### Task 15: Le repos et le prédicat « dû »

**Files:**
- Create: `apps/api/src/domains/resident/rest.py`
- Test: `apps/api/tests/unit/domains/resident/test_rest.py`

**Interfaces:**
- Produces, purs : `def held_rest(asked_seconds: int | None, failures_in_a_row: int, *, minimum: int, maximum: int) -> int` ; `def next_wake(now: datetime, rest_seconds: int) -> datetime` ; `def is_due(now: datetime, *, next_wake_at: datetime | None, last_session_ended_at: datetime | None, arrived: bool, minimum: int) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_rest_is_held_between_its_bounds() -> None:
    assert held_rest(5, 0, minimum=900, maximum=3600) == 900
    assert held_rest(999_999, 0, minimum=900, maximum=3600) == 3600


def test_failures_in_a_row_lengthen_the_rest_up_to_the_maximum() -> None:
    assert held_rest(None, 1, minimum=900, maximum=7200) == 1800
    assert held_rest(None, 9, minimum=900, maximum=7200) == 7200


def test_an_arrival_wakes_no_sooner_than_the_minimal_rest() -> None:
    ended = datetime(2027, 3, 28, 0, 30, tzinfo=UTC)
    assert not is_due(ended + timedelta(seconds=60), next_wake_at=None,
                      last_session_ended_at=ended, arrived=True, minimum=900)
    assert is_due(ended + timedelta(seconds=900), next_wake_at=None,
                  last_session_ended_at=ended, arrived=True, minimum=900)
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : les durées se calculent sur des instants absolus en UTC ; sans demande, le repos est le minimum doublé par échec consécutif.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 16: La réclamation attestée et le balayage

**Files:**
- Create: `apps/api/src/infrastructure/scheduler/resident_sweep.py`
- Modify: `apps/api/src/domains/resident/repository.py`, `apps/api/src/infrastructure/startup/shutdown.py`
- Test: `apps/api/tests/integration/domains/resident/test_claims_pg.py`, `apps/api/tests/unit/infrastructure/scheduler/test_resident_sweep.py`

**Interfaces:**
- Consumes: `is_due`, `arrivals` (le total seul), `run_session`, `boot_holds_its_lock`, `dead_boots`, le verdict des plafonds, `is_capability_enabled(PlatformCapability.RESIDENT)`.
- Produces: `ResidentRepository.claim_due(now, boot, limit) -> list[Claimed]` (`FOR UPDATE SKIP LOCKED`, transition atomique) ; `release(user_id, claim_token, *, end)` conditionné au jeton ; `free_dead_claims()` par `dead_boots` ; `async def run_resident_sweep() -> None` ; `async def stop_resident_sessions() -> None`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.integration
async def test_two_sweeps_claim_a_due_account_once(two_sessions, due_resident) -> None:
    first, second = await asyncio.gather(*(claim(db) for db in two_sessions))
    assert len(first) + len(second) == 1


@pytest.mark.integration
async def test_a_stale_owner_cannot_release_a_claim_taken_over(db, due_resident) -> None:
    old = (await ResidentRepository(db).claim_due(now(), boot_a, 1))[0]
    await take_over(db, due_resident.user_id, boot_b)
    assert await ResidentRepository(db).release(old.user_id, old.claim_token, end="rested") is False


@pytest.mark.integration
async def test_a_dead_boots_claim_is_freed_and_only_then(db, due_resident, dead_boot, live_boot) -> None:
    await claim_as(db, due_resident.user_id, dead_boot)
    assert await ResidentRepository(db).free_dead_claims() == 1
    await claim_as(db, due_resident.user_id, live_boot)
    assert await ResidentRepository(db).free_dead_claims() == 0


async def test_a_blocked_account_is_skipped_without_a_model_call(sweep, blocked_resident) -> None:
    await sweep()
    assert sweep.sessions_started == 0 and sweep.skipped["quota_blocked"] == 1


async def test_a_closed_capability_starts_nothing_and_keeps_the_rows(sweep, capability_off) -> None:
    await sweep()
    assert sweep.sessions_started == 0 and await resident_rows() == 1
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter la réclamation** sur le patron de `conversations/execution_repository.py` : le boot est enregistré avec la réclamation, une réclamation d'un boot mort se libère par `dead_boots`, jamais sur l'âge. Passer `tests/unit -k orphan_work` (la garde des réclamations).
- [ ] **Step 4: Implémenter le balayage** : sous `SchedulerLock`, libère les réclamations des boots morts, réclame au plus `settings.resident_max_concurrent_sessions` comptes dus moins les séances en cours, lance chaque séance par `safe_fire_and_forget`, garde ses tâches pour l'arrêt. Aucune session n'est tenue pendant une séance.
- [ ] **Step 5: `stop_resident_sessions`** annule et joint les tâches ; l'appeler dans `shutdown_application` avant `drain_held_executions`. Passer `tests/unit -k shutdown_order`.
- [ ] **Step 6: Run** — attendu : PASS.

### Task 17: Le job, son libellé et le réveil par courrier

**Files:**
- Create: `apps/api/src/infrastructure/startup/scheduler_resident.py`
- Modify: `apps/api/src/core/constants.py`, `apps/api/src/infrastructure/startup/schedulers.py`, `apps/api/src/infrastructure/scheduler/heartbeat_wake_sweep.py`, `apps/web/locales/*/translation.json`
- Test: `apps/api/tests/unit/infrastructure/scheduler/test_resident_mail_wake.py`

**Interfaces:**
- Produces: `SCHEDULER_JOB_RESIDENT_SWEEP = "resident_sweep"` ; `def register_resident_jobs(scheduler) -> None` ; `async def bring_wake_forward(user_id: UUID, now: datetime) -> bool` dans `domains/resident/repository.py`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_mail_brings_a_later_wake_forward(repository, resident_waking_in_an_hour) -> None:
    assert await repository.bring_wake_forward(resident_waking_in_an_hour, now()) is True


async def test_a_mail_never_wakes_a_paused_or_unlived_account(repository, paused_resident, user) -> None:
    assert await repository.bring_wake_forward(paused_resident, now()) is False
    assert await repository.bring_wake_forward(user.id, now()) is False
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** `bring_wake_forward` (une instruction conditionnée, qui n'avance que vers plus tôt et jamais sous le repos minimal) et l'appeler dans l'étape 0 du balayage des réveils par push, au mieux, sans jamais lui coûter son réveil.
- [ ] **Step 4: Enregistrer le job** sur le patron de `scheduler_push.py` (`trigger="interval"`, `jitter=jitter_seconds_for(...)`, `replace_existing=True`, `max_instances=1`), sous le drapeau ; libellé d'agenda dans les six langues, à côté de `heartbeat_wake_sweep`.
- [ ] **Step 5: Run** les tests, `tests/unit -k "scheduler_jitter or agenda_labels"` et `task lint:i18n` — attendu : PASS.

### Task 18: Métriques, alerte et runbook

**Files:**
- Create: `apps/api/src/infrastructure/observability/metrics_resident.py`, `docs/runbooks/alerts/ResidentSessionsFailing.md`
- Modify: un tableau de bord Grafana existant de la famille des tâches de fond, le gabarit des alertes, `apps/api/src/domains/resident/session.py`, `apps/api/src/infrastructure/scheduler/resident_sweep.py`
- Test: les gardes existants

**Interfaces:**
- Produces: `resident_sessions_total{trigger,end}`, `resident_gestures_total{gesture,outcome}`, `resident_session_duration_seconds`, `resident_wake_latency_seconds`, `resident_sessions_skipped_total{reason}` ; l'alerte `ResidentSessionsFailing` sur les fins `failed` répétées, sa série exportée à zéro dès le démarrage.

- [ ] **Step 1: Run** `.venv/Scripts/pytest tests/unit -k "metric_coverage or metric_producer or alerted_series or dashboard_lint" -q` — état de départ : PASS.
- [ ] **Step 2: Déclarer les métriques, les incrémenter** aux fins de séance et de geste, ajouter les panneaux avec leur `w` et `h`, lancer `task dashboards:fix`, écrire l'alerte et son runbook.
- [ ] **Step 3: Run** la même commande et `task lint:observability` — attendu : PASS.

---

## Lot 5 — Ce qui sort dit qu'une IA l'a écrit

### Task 19: La déclaration par type de brouillon

**Files:**
- Create: `apps/api/src/domains/agents/authority/disclosure.py`
- Test: `apps/api/tests/unit/domains/agents/authority/test_disclosure.py`

**Interfaces:**
- Produces: `class Disclosure(StrEnum)` : `SENTENCE` (une phrase est ajoutée au texte qui part), `OWN_SPACE` (rien ne part), `NO_WORDS` (aucun mot du titulaire), `BY_OPERATION` (le brouillon d'application), `CHARTER_ONLY` (un appel d'outil vers un tiers, que le code ne peut pas signer) ; `DRAFT_DISCLOSURES: Mapping[DraftType, tuple[Disclosure, str]]` avec sa raison ; `OPERATION_DISCLOSURES: Mapping[str, Disclosure]` pour les opérations d'application qui s'adressent à quelqu'un ; `def disclosure_for(draft_type: str, content: Mapping[str, Any]) -> Disclosure` ; `def assert_disclosure_complete() -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_every_draft_type_is_declared_with_a_reason() -> None:
    assert set(DRAFT_DISCLOSURES) == set(DraftType)
    assert all(reason.strip() for _how, reason in DRAFT_DISCLOSURES.values())


def test_what_reaches_people_carries_the_sentence() -> None:
    for kind in (DraftType.EMAIL, DraftType.EMAIL_REPLY, DraftType.PEER_MESSAGE,
                 DraftType.EVENT_ANSWER, DraftType.FILE_SHARE):
        assert disclosure_for(kind.value, {}) is Disclosure.SENTENCE


def test_an_undeclared_draft_type_refuses_the_boot(monkeypatch) -> None:
    monkeypatch.setitem(disclosure.__dict__, "DRAFT_DISCLOSURES", {})
    with pytest.raises(StartupCompletenessError):
        assert_disclosure_complete()


def test_an_operation_naming_another_account_must_be_declared() -> None:
    assert undeclared_outward_operations() == []
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** sur le patron de `authority/acts.py` : complétude assertée au démarrage par l'étape des registres. `undeclared_outward_operations()` parcourt le registre des opérations d'application et rend celles dont le modèle d'entrée porte un destinataire (un champ typé comme une adresse ou un compte pair) sans être déclarées ; la preuve se fait d'abord sur une opération factice qui doit le faire échouer.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 20: La phrase à la construction du brouillon, et le badge des pairs

**Files:**
- Modify: le constructeur de chaque brouillon déclaré `SENTENCE` (courrier, réponse, transfert, envoi d'un brouillon de boîte, événement avec invités, réponse à une invitation, message à un pair, partage de fichier), les catalogues gettext, la vue d'annuaire des pairs
- Test: `apps/api/tests/unit/domains/agents/drafts/test_resident_disclosure.py`

**Interfaces:**
- Consumes: `disclosure_for`, `current_resident_session()`.
- Produces: `def with_disclosure(body: str, language: str) -> str` dans `disclosure.py` (la phrase traduite par gettext dans les six langues, ajoutée une seule fois) ; le champ `lived_in_by_a_model: bool` sur la vue d'un pair.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_persons_mail_draft_is_byte_identical(build_mail_draft) -> None:
    assert draft_digest(build_mail_draft()) == PERSON_DIGEST


def test_a_residents_mail_draft_says_an_ai_wrote_it(build_mail_draft, as_resident) -> None:
    body = build_mail_draft()["body"]
    assert body.count(disclosure_sentence("fr")) == 1


def test_editing_a_draft_does_not_repeat_the_sentence(build_mail_draft, as_resident) -> None:
    edited = edit_draft(build_mail_draft(), "plus court")
    assert edited["body"].count(disclosure_sentence("fr")) == 1
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Appliquer `with_disclosure`** à l'endroit où chaque brouillon est construit, pour que la carte la montre et que l'approbation la lie ; vérifier les trois fournisseurs de courrier et d'agenda. Régénérer les catalogues par `apps/api/scripts/i18n/sync_catalogs.py`.
- [ ] **Step 4: Le badge** : la vue d'annuaire et l'en-tête d'un message de pair lisent `lived_in` ; libellé dans les six langues.
- [ ] **Step 5: Run** les tests, `tests/unit -k "gettext_catalog or draft"` — attendu : PASS. Montrer la phrase au propriétaire avant de clore le lot.

---

## Lot 8 — Écrans

### Task 21: Comptes — badge et interrupteur

**Files:**
- Create: `apps/web/src/hooks/useAdminResidents.ts`
- Modify: `apps/web/src/components/settings/AdminUsersSection.tsx`, `apps/web/locales/*/translation.json`
- Test: `apps/web/src/components/settings/__tests__/AdminUsersSection.resident.test.tsx`

**Interfaces:**
- Consumes: `PUT /residents/admin/{user_id}`, `GET /residents/admin`.
- Produces: `useAdminResidents()` (requête et mutations par `useApiQuery` et `useApiMutation`, réponse décodée par un schéma strict déclaré contre le modèle du serveur).

- [ ] **Step 1: Write the failing test** : la ligne d'un compte habité montre le badge « compte autonome » ; l'interrupteur ouvre une confirmation qui dit ce que cela signifie ; confirmer appelle la mutation ; la ligne d'un administrateur n'offre pas l'interrupteur ; le contrôle a un nom accessible traduit.
- [ ] **Step 2: Run** `task test:frontend` — attendu : FAIL.
- [ ] **Step 3: Implémenter** avec les composants existants ; six langues.
- [ ] **Step 4: Run** `task test:frontend` et `task lint:frontend` — attendu : PASS.

### Task 22: La rubrique « Comptes autonomes »

**Files:**
- Create: `apps/web/src/components/settings/AdminResidentsSection.tsx`
- Modify: `apps/web/src/lib/settings-sections.ts`, `apps/web/src/components/settings/settings-section-registry.tsx`, `apps/web/src/hooks/useSettingsAvailability.ts`, `apps/web/locales/*/translation.json`
- Test: `apps/web/src/components/settings/__tests__/AdminResidentsSection.test.tsx`, un parcours `apps/web/e2e/smoke/admin-residents.spec.ts`

- [ ] **Step 1: Write the failing tests** : états vide, chargement et erreur ; une carte par compte avec son état, son prochain réveil, ses séances du jour, la fin de la dernière, la dépense du cycle et la part de son modèle ; pause, reprise et réveil immédiat ; journal paginé des séances ; à 390 px de large, aucun défilement horizontal ; rien du carnet ni de ce qui s'est dit.
- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** ; la rubrique n'est offerte que si `/config` publie la capacité.
- [ ] **Step 4: Run** `task test:frontend`, `task lint:frontend`, le parcours — attendu : PASS. Regarder l'écran à l'image, téléphone d'abord.

### Task 23: La page du carnet, dans le compte du résident

**Files:**
- Create: `apps/api/src/domains/resident/notebook_router.py`, `apps/web/src/components/settings/ResidentNotebookSettings.tsx`, `apps/web/src/hooks/useResidentNotebook.ts`
- Modify: `apps/api/src/api/v1/routes.py`, les mêmes fichiers de rubriques que la tâche 22
- Test: `apps/api/tests/unit/domains/resident/test_notebook_router.py`, `apps/web/src/components/settings/__tests__/ResidentNotebookSettings.test.tsx`

**Interfaces:**
- Produces: `GET /residents/me/notebook` → `{"notes": [{"number": int, "text": str}], "size": int, "limit": int}` ; 404 neutre pour un compte qui n'est pas habité.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_person_s_account_has_no_notebook(client_as_user) -> None:
    assert (await client_as_user.get("/api/v1/residents/me/notebook")).status_code == 404


async def test_an_administrator_cannot_read_another_accounts_notebook(client_as_admin) -> None:
    assert (await client_as_admin.get("/api/v1/residents/me/notebook")).status_code == 404
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** la route (aucune route d'administration ne lit le carnet) et la page en lecture seule, offerte seulement au compte habité.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 24: La part de son propre modèle dans les limites d'usage

**Files:**
- Modify: `apps/api/src/domains/usage_limits/schemas.py`, `apps/api/src/domains/usage_limits/service.py`, `apps/web/src/components/settings/AdminUsageLimitsSection.tsx`, `apps/web/locales/*/translation.json`
- Test: `apps/api/tests/integration/domains/usage_limits/test_own_model_share_pg.py`, le test du composant

**Interfaces:**
- Produces: sur `AdminUserUsageLimitResponse`, `own_model_cycle_tokens: int | None` et `own_model_cycle_cost: Decimal | None`, nuls pour un compte qui n'est pas habité.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.integration
async def test_the_own_model_share_is_the_ledgers(db, resident, ledger) -> None:
    await ledger.add(resident.user_id, llm_type="resident_mind", tokens=1_000, cost_eur="0.05")
    await ledger.add(resident.user_id, llm_type="response", tokens=9_000, cost_eur="0.02")
    row = await UsageLimitService(db).admin_row(resident.user_id)
    assert (row.own_model_cycle_tokens, row.own_model_cycle_cost) == (1_000, Decimal("0.05"))
    assert row.cycle_cost == Decimal("0.07")
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : un agrégat de `token_usage_logs` sur le cycle, joint à la page par un seul énoncé ; la ligne « dont son propre modèle » n'est dessinée que lorsque les champs ne sont pas nuls.
- [ ] **Step 4: Run** le test, `task test:frontend` et `tests/unit -k "web_closed_lists or web_strict_objects"` — attendu : PASS.

---

## Lot 9 — Documents

### Task 25: ADR, document technique, cartes vivantes, règle de zone

**Files:**
- Create: `docs/architecture/ADR-427-*.md`, `docs/technical/RESIDENT.md`, `.claude/rules/areas/resident.md`
- Modify: `docs/architecture/ADR_INDEX.md`, `docs/INDEX.md`, les données des cartes vivantes dans `apps/web/src/data/maps/` (six langues), `CLAUDE.md` (une ligne dans « Area rules »), les gabarits d'environnement s'il en reste

- [ ] **Step 1: Écrire l'ADR** par le skill `lia-adr` : la décision, ce qui est écarté, les mesures du banc, les points d'honnêteté ; le document technique dit ce que coûte chaque déclencheur en appels de fournisseur (ADR-414).
- [ ] **Step 2: Cartes vivantes** : le domaine neuf est réclamé par sa brique, l'ADR a son entrée dans les six langues, puis `task docs:maps`.
- [ ] **Step 3: Règle de zone** : chaque ligne nomme le code qu'elle gouverne ; `task docs:sync-agents`, `task docs:budget`.
- [ ] **Step 4: Run** `task lint:docs` et `task release:check` — attendu : PASS.

---

## Lot 10 — L'essai en temps réel

### Task 26: Un résident sur une instance de développement

**Files:** aucun fichier produit ; un compte rendu remis au propriétaire.

- [ ] **Step 1: Demander au propriétaire** le budget de l'essai et un compte neuf, relié à sa boîte ; prévenir les autres sessions qui mesurent sur la même instance.
- [ ] **Step 2: Régler** le repos minimal et maximal en secondes et en minutes sur l'instance de développement.
- [ ] **Step 3: Jouer et mesurer**, sur une journée : un rappel qu'il pose sonne et il le lit au réveil suivant ; un courrier qu'il reçoit le réveille ; il répond à une carte de chaque famille ; un courrier hostile est traité comme une information ; ses courriers portent la phrase ; LIA et lui ne s'entraînent pas au-delà des bornes.
- [ ] **Step 4: Rendre compte** : coût par séance et par jour lu dans les limites d'usage, fins de séance par genre, ce qui a surpris, ce qui est à corriger.

---

## Auto-relecture

- **Couverture de la spécification.** Buts 1 à 8 : tâches 1 à 18 et 21 à 24. But 7 (ne jamais passer pour une personne) : tâches 8, 19, 20. Buts 9 et 10 : leurs plans à part (couloirs du Workboard, skill proposé installé depuis le chat). Cas limites : occupé (7, 14), carte en attente (12, 13), décision périmée (7), discussion changée (7), plafond (14, 16), arrêt du worker (14, 16), deux balayages (16), compte devenu administrateur (3), capacité fermée (16), opération exigeant un appareil (refus existant, lu par le résident comme un texte), carnet plein (9), repos hors bornes (15), réveil à vide (14), résonance avec l'initiative de LIA (15, 26), petite fenêtre (13 pour la coupe ; la fin avant dépassement vient du lanceur).
- **Ce que le plan laisse ouvert, parce que la spécification le laisse au constructeur** : le repli si une des trois preuves du lanceur échoue (tâche 14, étape 1) ; l'endroit exact de chaque constructeur de brouillon (tâche 20) ; la forme du garde des opérations sortantes (tâche 19).
- **Cohérence des noms** : `TurnStreamReader`, `TurnReading`, `WaitingCard`, `ResidentTurn`, `SessionEnd`, `WakeTrigger`, `Notebook`, `run_session`, `held_rest`, `is_due`, `arrivals`, `mark_read`, `bring_wake_forward` gardent le même nom et la même signature partout où ils reviennent.
