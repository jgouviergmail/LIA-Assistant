# Workboard : couloirs « Idées » et « Bugs » confiés à l'administration — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** chaque compte dispose sur son Workboard de deux couloirs intégrés, « Idées » et « Bugs », dont les tickets sont confiés à l'administration et lus par chaque administrateur.

**Architecture:** un couloir intégré est une colonne du ticket (`feedback_lane`), pas une catégorie par compte : un administrateur lit ainsi un seul couloir « Bugs » pour toute l'instance, et rien n'est à créer ni à rattraper par compte. Un ticket d'un couloir intégré est porté par un troisième genre de porteur, l'administration. Le prédicat de visibilité unique du tableau gagne la clause des administrateurs ; les lecteurs qui décrivent la personne gardent l'ancien.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2 asynchrone, Alembic, PostgreSQL, Next.js 16, React 19, react-i18next.

**Spec:** [`docs/superpowers/specs/2026-12-22-resident-account-design.md`](../specs/2026-12-22-resident-account-design.md), section « Workboard: two lanes held by the administration ». Décisions du propriétaire du 22/12/2026 : couloirs « Idées » et « Bugs » non supprimables, tickets affectés aux comptes administrateurs ; confirmé le même jour : le couloir est une marque posée sur le ticket et non une catégorie de chaque compte, et les tickets des autres comptes restent hors du portrait, des discussions proactives et du heartbeat d'un administrateur.

## Global Constraints

- Aucune action git : chaque tâche se termine par la liste de ses fichiers neufs, remise au propriétaire.
- Commentaires, docstrings et documents neufs en anglais ; chaînes visibles dans les six langues, parité stricte.
- Les deux couloirs se nomment par traduction, jamais par un texte stocké.
- La colonne `assignee_kind` est un `String(10)` : le nouveau genre s'écrit `admin`.
- Aucun `CHECK` entre `feedback_lane` et `category_id` : l'invariant vit dans le service, prouvé sur PostgreSQL (ADR-276).
- Un administrateur a sur ces tickets les droits d'un porteur, jamais ceux du propriétaire : ni réécrire ses mots, ni supprimer, ni passer le ticket.
- LIA n'exécute jamais un ticket porté par l'administration.
- Ce que les tickets des autres comptes disent ne nourrit ni le portrait, ni les discussions proactives, ni le heartbeat d'un administrateur.
- Un vocabulaire d'état est un contrat : chaque membre ajouté est produit quelque part et lu ailleurs.
- Migration : skill `lia-migration`. Six langues : `lia-i18n`. Écrans : `lia-design`. Amendement d'ADR : `lia-adr`.
- Portes de fin de lot : `task lint`, `task test:backend:unit:fast`, `task test:frontend`.

## Review Focus

1. **Un administrateur perd son rôle** : les tickets des couloirs quittent son tableau à la lecture suivante, sans tâche de maintenance (tâche 3).
2. **Le propriétaire sort son ticket du couloir** : le ticket lui revient, et les administrateurs ne le voient plus (tâche 2).
3. **Deux administrateurs agissent sur le même ticket** : le dernier état écrit gagne sous le verrou de ligne existant, et chaque acte est dans le journal du ticket avec son auteur (tâche 4).
4. **Un compte sans administrateur actif sur l'instance** : le ticket se crée quand même, et aucune notification ne part dans le vide (tâche 5).
5. **Le tableau d'un administrateur avec beaucoup de tickets d'autres comptes** : les comptes par couloir restent exacts et la page reste paginée (tâche 3).

---

## Structure des fichiers

| Fichier | Changement |
|---|---|
| `apps/api/src/domains/workboard/constants.py` | `FeedbackLane`, `AssigneeKind.ADMIN`, `ActorKind.ADMIN`, deux codes de refus |
| `apps/api/src/domains/workboard/models.py` | colonnes `feedback_lane`, `created_run_id` |
| `apps/api/src/domains/workboard/board_queries.py` | `visible_predicate` étendu, `personal_predicate` neuf |
| `apps/api/src/domains/workboard/service.py`, `category_service.py`, `schemas.py` | règles du couloir, droits de l'administrateur, lignes de couloir |
| `apps/api/src/domains/workboard/notifications.py`, `assignment_notifications.py` | destinataires administrateurs |
| `apps/api/src/domains/agents/workboard/creation_manifest.py`, l'opération `workboard_ticket.create` et sa carte | paramètre `lane`, note de la carte, référence du tour |
| `apps/web/src/components/workboard/*` | couloirs intégrés, sélecteur, badge |
| `apps/api/scripts/workboard/pull_feedback.py`, `Taskfile.yml` | la commande d'extraction |

---

### Task 1: Le vocabulaire et les colonnes

**Files:**
- Modify: `apps/api/src/domains/workboard/constants.py`, `apps/api/src/domains/workboard/models.py`, une migration Alembic
- Test: `apps/api/tests/unit/domains/workboard/test_feedback_vocabulary.py`, `apps/api/tests/integration/domains/workboard/test_feedback_columns_pg.py`

**Interfaces:**
- Produces: `class FeedbackLane(StrEnum)` : `IDEAS = "ideas"`, `BUGS = "bugs"` ; `AssigneeKind.ADMIN = "admin"` ; `ActorKind.ADMIN = "admin"` ; `WorkboardError.LANE_UNKNOWN`, `WorkboardError.LANE_HOLDER_FIXED` ; sur `WorkboardTicket`, `feedback_lane: Mapped[str | None]` (`String(10)`, indexée) et `created_run_id: Mapped[str | None]` (`String(64)`).

- [ ] **Step 1: Write the failing tests**

```python
def test_the_new_kinds_fit_their_columns() -> None:
    assert len(AssigneeKind.ADMIN.value) <= 10 and len(ActorKind.ADMIN.value) <= 10
    assert {lane.value for lane in FeedbackLane} == {"ideas", "bugs"}


@pytest.mark.integration
async def test_deleting_a_category_leaves_a_lane_ticket_alone(db, owner, category) -> None:
    ticket = await make_ticket(db, owner, feedback_lane="bugs", assignee_kind="admin")
    await db.delete(category)
    await db.flush()
    assert (await db.get(WorkboardTicket, ticket.id)).feedback_lane == "bugs"
```

- [ ] **Step 2: Run** `cd apps/api && .venv/Scripts/pytest tests/unit/domains/workboard/test_feedback_vocabulary.py -v` — attendu : FAIL.
- [ ] **Step 3: Ajouter les membres et les deux colonnes**, créer la migration (`task db:migrate:create -- "workboard feedback lanes"`), `task db:migrate:replay-check`.
- [ ] **Step 4: Run** les tests et `.venv/Scripts/pytest tests/unit/domains/workboard -q` — attendu : PASS, aucun test existant modifié.

### Task 2: Les règles du couloir

**Files:**
- Modify: `apps/api/src/domains/workboard/service.py`, `category_service.py`, `schemas.py`
- Test: `apps/api/tests/integration/domains/workboard/test_feedback_rules_pg.py`

**Interfaces:**
- Produces: sur `TicketCreate` et `TicketUpdate`, `feedback_lane: FeedbackLane | None` ; la règle « un ticket d'un couloir intégré est porté par l'administration et n'a pas de catégorie », appliquée à la création et à chaque mise à jour.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_ticket_filed_in_a_lane_is_held_by_the_administration(service, owner) -> None:
    ticket = await service.create(owner, TicketCreate(title="x", feedback_lane="bugs"))
    assert (ticket.assignee_kind, ticket.assignee_user_id, ticket.category_id) == ("admin", None, None)


async def test_a_lane_ticket_cannot_be_handed_to_lia_or_a_peer(service, owner, lane_ticket) -> None:
    with pytest.raises(ValidationError, match=WorkboardError.LANE_HOLDER_FIXED.value):
        await service.update(owner, lane_ticket.id, TicketUpdate(assignee="lia"))


async def test_leaving_the_lane_hands_the_ticket_back_to_its_owner(service, owner, lane_ticket) -> None:
    ticket = await service.update(owner, lane_ticket.id, TicketUpdate(feedback_lane=None))
    assert (ticket.feedback_lane, ticket.assignee_kind, ticket.assignee_user_id) == (None, "human", None)


async def test_entering_a_lane_drops_the_category(service, owner, filed_ticket) -> None:
    ticket = await service.update(owner, filed_ticket.id, TicketUpdate(feedback_lane="ideas"))
    assert ticket.category_id is None and ticket.assignee_kind == "admin"
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** dans `_resolve_assignment` et les chemins de mise à jour : le couloir décide du porteur ; entrer dans un couloir ou en sortir écrit un événement `assigned` par `holder_fields`. Seul le propriétaire fait entrer ou sortir un ticket.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 3: Qui voit quoi

**Files:**
- Modify: `apps/api/src/domains/workboard/board_queries.py` et chacun des appelants de `visible_predicate`
- Test: `apps/api/tests/integration/domains/workboard/test_feedback_visibility_pg.py`

**Interfaces:**
- Produces: `visible_predicate(user_id)` rend vrai aussi pour un ticket porté par l'administration quand `user_id` est un administrateur actif, par une sous-requête `EXISTS` sur `users` lue à chaque requête ; `personal_predicate(user_id)` est l'ancien prédicat (propriétaire ou porteur).
- Appelants gardés sur `visible_predicate` : `repository.py`, `board_queries.py`, `detail_queries.py`, `mutation_fence.py`, `link_queries.py`, `category_repository.py`. Appelants passés à `personal_predicate` : `portrait_source.py`, `discussion_source.py`, et la source du heartbeat (`domains/heartbeat/context_sources.py`).

- [ ] **Step 1: Write the failing tests**

```python
async def test_every_administrator_reads_a_lane_ticket(repo, owner, admin_a, admin_b, lane_ticket) -> None:
    for admin in (admin_a, admin_b):
        assert lane_ticket.id in await repo.visible_ids(admin.id)


async def test_an_ordinary_account_never_reads_anothers_lane_ticket(repo, other, lane_ticket) -> None:
    assert lane_ticket.id not in await repo.visible_ids(other.id)


async def test_a_demoted_administrator_stops_reading_at_once(db, repo, admin_a, lane_ticket) -> None:
    admin_a.is_superuser = False
    await db.flush()
    assert lane_ticket.id not in await repo.visible_ids(admin_a.id)


async def test_lane_tickets_of_others_do_not_feed_an_administrators_portrait(admin_a, lane_ticket) -> None:
    assert lane_ticket.id not in await portrait_ticket_ids(admin_a.id)


async def test_lane_counts_stay_exact_across_accounts(category_service, admin_a, many_lane_tickets) -> None:
    lanes = {lane.feedback_lane: lane for lane in await category_service.lanes(admin_a, BoardFilters())}
    assert sum(lanes["bugs"].counts.values()) == many_lane_tickets["bugs"]
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Étendre `visible_predicate`**, ajouter `personal_predicate`, départager les appelants comme ci-dessus. Dans `apply_assignee`, « porté par quelqu'un d'autre » inclut l'administration pour le propriétaire ; « je le porte » l'inclut pour un administrateur.
- [ ] **Step 4: Les couloirs** : `LaneRow` gagne `feedback_lane: FeedbackLane | None` ; `CategoryService.lanes` rend les deux couloirs intégrés en tête, avec leur compte exact par colonne, pour tout lecteur ; un administrateur y lit les tickets de tous les comptes.
- [ ] **Step 5: Run** — attendu : PASS.

### Task 4: Ce qu'un administrateur peut faire

**Files:**
- Modify: `apps/api/src/domains/workboard/service.py`
- Test: `apps/api/tests/integration/domains/workboard/test_feedback_rights_pg.py`

**Interfaces:**
- Produces: sur un ticket porté par l'administration, un administrateur change le statut, la priorité et les dates, commente et suit ; ses actes s'écrivent sous `ActorKind.ADMIN`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_an_administrator_moves_and_comments(service, admin_a, lane_ticket) -> None:
    await service.update(admin_a, lane_ticket.id, TicketUpdate(status="done"))
    await service.comment(admin_a, lane_ticket.id, "corrigé dans la prochaine version")
    kinds = [event.actor_kind for event in await events_of(lane_ticket.id)]
    assert kinds.count("admin") == 2


@pytest.mark.parametrize("change", [{"title": "autre"}, {"description": "autre"}, {"feedback_lane": None}])
async def test_an_administrator_never_rewrites_or_refiles(service, admin_a, lane_ticket, change) -> None:
    with pytest.raises(ValidationError):
        await service.update(admin_a, lane_ticket.id, TicketUpdate(**change))


async def test_an_administrator_never_deletes(service, admin_a, lane_ticket) -> None:
    with pytest.raises(ValidationError):
        await service.delete(admin_a, lane_ticket.id)


async def test_the_runner_never_claims_an_administration_ticket(runner_claims, lane_ticket) -> None:
    assert lane_ticket.id not in await runner_claims()
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** en réutilisant la branche « porteur qui n'est pas le propriétaire » du service : un administrateur y entre par le genre `admin`, et ses refus sont ceux d'un porteur.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 5: Qui est prévenu

**Files:**
- Modify: `apps/api/src/domains/workboard/notifications.py`, `assignment_notifications.py`
- Test: `apps/api/tests/unit/domains/workboard/test_feedback_notifications.py`

**Interfaces:**
- Produces: `recipients_for` rend chaque administrateur actif, l'auteur de l'acte exclu, pour un ticket qui entre dans un couloir ; le propriétaire est prévenu d'un changement de statut ou d'un commentaire par les règles de suivi existantes, `follow_owner` étant vrai à la création dans un couloir.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_new_lane_ticket_notifies_every_active_administrator(owner, admins) -> None:
    assert recipients_of(new_lane_ticket(owner), admins=admins) == {admin.id for admin in admins}


def test_no_administrator_means_no_notification_and_no_failure(owner) -> None:
    assert recipients_of(new_lane_ticket(owner), admins=[]) == set()


def test_an_administrators_comment_reaches_the_owner_not_the_administrator(owner, admin_a, lane_ticket) -> None:
    assert recipients_of(comment_event(lane_ticket, by=admin_a), admins=[admin_a]) == {owner.id}
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** par l'événement de notification du Workboard, sans événement neuf.
- [ ] **Step 4: Run** ces tests et `.venv/Scripts/pytest tests/unit -k "notification_task_type or other_surfaces" -q` — attendu : PASS.

### Task 6: Depuis le chat

**Files:**
- Modify: `apps/api/src/domains/agents/workboard/creation_manifest.py`, les fichiers de l'opération `workboard_ticket.create` et `workboard_ticket.update` sous `apps/api/src/domains/agents/application/`, `application/cards/views_workboard.py`, les catalogues gettext
- Test: `apps/api/tests/unit/domains/agents/application/test_workboard_feedback_lane.py`

**Interfaces:**
- Produces: le paramètre `lane: Literal["ideas", "bugs"] | None` sur la création et la mise à jour d'un ticket par le chat ; sur la carte, la ligne « Couloir » et la note disant que les administrateurs liront le ticket ; `created_run_id` rempli du tour qui crée le ticket.

- [ ] **Step 1: Write the failing tests**

```python
async def test_the_card_says_who_will_read_the_ticket(prepare_creation) -> None:
    card = await prepare_creation(title="Le rappel n'est pas tracé", lane="bugs")
    assert "administrat" in card.note.lower() and card.row("Couloir") == "Bugs"


async def test_an_ordinary_ticket_card_is_unchanged(prepare_creation) -> None:
    assert draft_digest(await prepare_creation(title="Courses")) == ORDINARY_DIGEST


async def test_the_created_ticket_remembers_its_turn(confirm_creation, run_id) -> None:
    ticket = await confirm_creation(title="x", lane="ideas")
    assert ticket.created_run_id == run_id
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : le paramètre est publié avec son vocabulaire fermé dans le manifeste et dans le schéma de l'outil ; la carte suit sa déclaration de vue (ADR-410).
- [ ] **Step 4: Run** ces tests, `.venv/Scripts/pytest tests/unit/domains/agents/application -q` et `tests/unit -k gettext_catalog` — attendu : PASS.

### Task 7: À l'écran

**Files:**
- Modify: `apps/web/src/components/workboard/LaneBoard.tsx`, `Lane.tsx`, `CategorySelect.tsx`, `CategoryManager.tsx`, `HolderSelect.tsx`, `TicketForm.tsx`, `TicketCard.tsx`, `TicketDetailPanel.tsx`, `BoardFilters.tsx`, `useBoardCategories.tsx`, les types du Workboard, `apps/web/locales/*/translation.json`
- Test: `apps/web/src/components/workboard/__tests__/FeedbackLanes.test.tsx`, un parcours `apps/web/e2e/smoke/workboard-feedback-lanes.spec.ts`

- [ ] **Step 1: Write the failing tests** : les deux couloirs intégrés sont dessinés avec leur nom traduit ; ils n'offrent ni renommage ni suppression dans le gestionnaire de catégories ; le formulaire propose le couloir, et le choisir fixe le porteur à « l'administration » en le disant ; un ticket d'un couloir porte un badge « confié à l'administration » ; pour un administrateur, la carte d'un ticket d'un autre compte nomme son auteur ; le titre et la description y sont en lecture seule ; à 390 px de large, aucun défilement horizontal ; chaque contrôle a un nom accessible traduit.
- [ ] **Step 2: Run** `task test:frontend` — attendu : FAIL.
- [ ] **Step 3: Implémenter** avec les composants existants ; les schémas stricts du web suivent les modèles du serveur.
- [ ] **Step 4: Run** `task test:frontend`, `task lint:frontend`, le parcours, et `tests/unit -k "web_closed_lists or web_strict_objects"` — attendu : PASS. Regarder le tableau à l'image, téléphone d'abord, en tant que compte ordinaire puis en tant qu'administrateur.

### Task 8: La commande d'extraction

**Files:**
- Create: `apps/api/scripts/workboard/pull_feedback.py`, `apps/api/scripts/workboard/__init__.py`
- Modify: `Taskfile.yml`
- Test: `apps/api/tests/unit/scripts/test_pull_feedback.py`

**Interfaces:**
- Produces: `task workboard:feedback:pull -- --out <fichier>` ; le script lit, en lecture seule, les tickets ouverts des deux couloirs (identifiant, couloir, statut, priorité, date, titre, description, commentaires, identifiant du compte auteur, `created_run_id`) et les écrit en JSON, hors du dépôt.

- [ ] **Step 1: Write the failing tests**

```python
async def test_the_pull_keeps_open_tickets_of_both_lanes_only(pull, tickets) -> None:
    pulled = await pull()
    assert {row["lane"] for row in pulled} == {"ideas", "bugs"}
    assert all(row["status"] not in {"done", "cancelled"} for row in pulled)


def test_the_pull_refuses_a_target_inside_the_repository(tmp_path) -> None:
    with pytest.raises(SystemExit):
        check_target(REPOSITORY_ROOT / "retours.json")
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** : une transaction `READ ONLY`, aucun nom ni adresse de compte dans le fichier, seulement des identifiants ; la tâche du Taskfile appelle le script.
- [ ] **Step 4: Run** le test et `task lint:ci-parity` — attendu : PASS.
- [ ] **Step 5: Proposer au propriétaire** le skill local qui dit à une session comment traiter un ticket (rejouer le tour par `created_run_id`, vérifier, corriger, commenter et passer en terminé), par le skill `lia-automation`.

### Task 9: Documents et FAQ

**Files:**
- Modify: `docs/architecture/ADR-276-Workboard.md` (un amendement daté), `docs/technical/WORKBOARD.md` s'il existe, la réponse de FAQ « Comment signaler un problème ou faire une suggestion ? » dans les six fichiers de langue, les cartes vivantes si une entrée change

- [ ] **Step 1: Écrire l'amendement** par le skill `lia-adr` : la colonne plutôt que la catégorie, le troisième porteur, qui lit quoi.
- [ ] **Step 2: Réécrire la réponse de FAQ** dans les six langues : un problème ou une idée se dépose dans le couloir du Workboard, depuis le tableau ou en le demandant à LIA.
- [ ] **Step 3: Si le plan du résident est livré**, ajouter à son invite la phrase qui nomme les deux couloirs de son tableau.
- [ ] **Step 4: Run** `task lint:docs`, `task lint:i18n`, `task docs:maps` si une donnée de carte a changé — attendu : PASS.

---

## Auto-relecture

- **Couverture.** Chaque ligne de la section de la spécification a sa tâche : deux couloirs intégrés (1, 3, 7), le porteur « administration » (1, 2), les droits d'un porteur (4), la note de la carte (6), la notification des administrateurs (5), la référence du tour (6), le retour à l'auteur (5), la commande et le skill (8), la FAQ (9).
- **Choix laissé par la spécification et tranché ici** : le couloir est une colonne du ticket et non une catégorie par compte, pour qu'un administrateur lise un seul couloir par genre.
- **Cohérence des noms** : `FeedbackLane`, `feedback_lane`, `AssigneeKind.ADMIN`, `ActorKind.ADMIN`, `visible_predicate`, `personal_predicate`, `created_run_id` gardent le même nom partout.
