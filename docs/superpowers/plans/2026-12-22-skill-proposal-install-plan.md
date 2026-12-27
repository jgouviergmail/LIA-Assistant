# Installer depuis le chat un skill que LIA a proposé — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** une personne installe un skill que LIA vient de lui proposer en le demandant dans la conversation, là où le bouton de la carte n'existe pas : Telegram, un appareil relié par une clé, un compte habité par un modèle.

**Architecture:** écrire un skill dans le chat existe déjà : l'outil `import_user_skill` valide le paquet, n'écrit rien et met une carte en file, dont le bouton installe (`skills/proposal_service.py`, ADR-327). Ce plan ajoute deux opérations d'application sur le patron des opérations de skill existantes : lire les propositions en attente du compte, et installer l'une d'elles par son identifiant, avec la confirmation ordinaire d'une action d'application. L'installation reste celle de `proposal_service.install`.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2 asynchrone, Redis, LangGraph 1.x.

**Spec:** [`docs/superpowers/specs/2026-12-22-resident-account-design.md`](../specs/2026-12-22-resident-account-design.md), section « A proposed skill installed from the chat ».

## Global Constraints

- Aucune action git : chaque tâche se termine par la liste de ses fichiers neufs, remise au propriétaire.
- Commentaires et docstrings en anglais ; mots de la carte dans les six langues.
- La personne approuve exactement le paquet que la proposition décrit : l'approbation est liée à l'empreinte du paquet, et une proposition qui a changé ou expiré depuis demande une nouvelle carte.
- Une installation exécutée produit une seule ligne d'effet : l'installation existante s'enregistre déjà comme un acte de la personne (`shared/action_sink`), l'opération rejoint cette réclamation au lieu d'en écrire une seconde.
- Aucune session de base n'est tenue pendant un appel à Redis (ADR-304).
- Le contenu des fichiers d'un paquet n'entre ni dans les logs ni dans la projection de lecture : noms, tailles et empreinte seulement.
- Les deux opérations exigent les capacités `SKILLS` et le réglage `skills_chat_import_enabled`.
- Portes de fin de lot : `task lint`, `task test:backend:unit:fast`.

## Review Focus

1. **La proposition a expiré** entre la carte et la confirmation : refus dit, rien n'est installé (tâche 3).
2. **Le skill qu'elle remplace a changé** depuis la proposition : refus `stale`, comme pour le bouton (tâche 3).
3. **Deux confirmations de la même proposition** (le bouton dans l'application et le chat ailleurs) : une seule installation, la seconde répond « déjà installé » (tâche 3).
4. **Plusieurs propositions en attente du même nom** : la lecture les rend toutes avec leur date, et l'installation en nomme une par son identifiant (tâche 2).
5. **Une issue inconnue** (l'installation a été réclamée puis le résultat s'est perdu) : dite comme inconnue, jamais rejouée (tâche 3).

---

### Task 1: Lister les propositions en attente d'un compte

**Files:**
- Modify: `apps/api/src/domains/skills/proposals.py`, `apps/api/src/domains/skills/proposal_service.py`
- Test: `apps/api/tests/unit/domains/skills/test_proposal_listing.py`

**Interfaces:**
- Produces: `ProposalStore.pending(owner_id: str) -> list[SkillProposal]` (par l'index du compte, les propositions `pending` non expirées, de la plus récente à la plus ancienne) ; `async def pending(owner_id: UUID, *, redis: Any = None) -> list[SkillProposal]` dans `proposal_service.py`, qui lève `ProposalRefusal(UNAVAILABLE)` quand le cache ne répond pas.

- [ ] **Step 1: Write the failing tests**

```python
async def test_only_pending_proposals_of_the_account_are_listed(store, owner, other) -> None:
    await store.save(proposal(owner, "notes", status="pending"))
    await store.save(proposal(owner, "ancien", status="installed"))
    await store.save(proposal(other, "ailleurs", status="pending"))
    assert [p.name for p in await store.pending(str(owner))] == ["notes"]


async def test_an_unreadable_cache_is_said_not_read_as_none(failing_redis, owner) -> None:
    with pytest.raises(ProposalRefusal) as refusal:
        await proposal_service.pending(owner, redis=failing_redis)
    assert refusal.value.code == UNAVAILABLE
```

- [ ] **Step 2: Run** `cd apps/api && .venv/Scripts/pytest tests/unit/domains/skills/test_proposal_listing.py -v` — attendu : FAIL.
- [ ] **Step 3: Implémenter** par `index_key(owner_id)` ; une entrée de l'index dont la proposition a expiré est ignorée.
- [ ] **Step 4: Run** — attendu : PASS.

### Task 2: L'opération de lecture

**Files:**
- Create: `apps/api/src/domains/agents/application/skill_proposal_read.py`, `skill_proposal_read_schemas.py`, `skill_proposal_read_spec.py`
- Modify: `apps/api/src/domains/agents/application/registry.py`
- Test: `apps/api/tests/unit/domains/agents/application/test_skill_proposal_read.py`

**Interfaces:**
- Consumes: `proposal_service.pending`.
- Produces: `SKILL_PROPOSAL_READ_OPERATION` (`operation_id="skill_proposal.read"`, `tool_name="get_lia_skill_proposals_tool"`, `sections=("skills",)`, `kind=OperationKind.READ`, `required_capabilities=(PlatformCapability.SKILLS,)`) ; la projection `SkillProposalReadProjection` (`items: list[SkillProposalReadItem]`, `total: int`), chaque item portant `proposal_id`, `name`, `description`, `created_at`, `expires_at`, `replaces_installed: bool`, `files: list[{"path": str, "size_bytes": int}]`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_the_reading_names_each_proposal_and_its_files_without_their_text(read, owner) -> None:
    await propose_for(owner, name="notes", files={"SKILL.md": "---\nname: notes\n---\nsecret"})
    item = (await read(owner)).items[0]
    assert item.name == "notes" and item.files[0].path == "SKILL.md"
    assert "secret" not in item.model_dump_json()


async def test_two_proposals_of_one_name_are_both_listed(read, owner) -> None:
    for _ in range(2):
        await propose_for(owner, name="notes")
    reading = await read(owner)
    assert reading.total == 2 and len({item.proposal_id for item in reading.items}) == 2
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** sur le patron de `skill_library_read*.py` ; enregistrer l'opération dans `registry.py`.
- [ ] **Step 4: Run** ce test et `.venv/Scripts/pytest tests/unit/domains/agents/application -q` — attendu : PASS.

### Task 3: L'opération d'installation

**Files:**
- Create: `apps/api/src/domains/agents/application/skill_proposal_install.py`, `skill_proposal_install_schemas.py`, `skill_proposal_install_spec.py`, `skill_proposal_install_manifest.py`, `skill_proposal_install_editing.py`
- Modify: `apps/api/src/domains/agents/application/registry.py`, `apps/api/src/domains/agents/application/cards/views_skills.py`, `apps/api/src/domains/skills/proposal_service.py`, les catalogues gettext
- Test: `apps/api/tests/unit/domains/agents/application/test_skill_proposal_install.py`, `apps/api/tests/integration/domains/skills/test_proposal_install_from_chat.py`

**Interfaces:**
- Consumes: `proposal_service.read`, `proposal_service.install`, `package_fingerprint`.
- Produces: `SKILL_PROPOSAL_INSTALL_OPERATION` (`operation_id="skill_proposal.install"`, `tool_name="install_lia_skill_proposal_tool"`, `sections=("skills",)`, `kind=OperationKind.ACTION`, `required_capabilities=(PlatformCapability.SKILLS,)`) ; l'entrée `SkillProposalInstallInput` (`proposal_id: str`) ; l'instantané approuvé `SkillProposalInstallSnapshot` (`proposal_id`, `name`, `description`, `files` avec leurs tailles, `changes`, `package_digest`) ; la vue de carte `"skill_proposal.install"` dans `views_skills.py`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_the_card_describes_the_package_it_will_install(prepare, owner) -> None:
    proposal = await propose_for(owner, name="notes")
    card = await prepare(owner, proposal_id=proposal.id)
    assert card.row("Nom") == "notes" and card.rows_named("Fichier")


async def test_a_confirmed_proposal_is_installed_once(confirm, owner) -> None:
    proposal = await propose_for(owner, name="notes")
    outcome = await confirm(owner, proposal_id=proposal.id)
    assert outcome.committed and await skill_names(owner) == {"notes"}
    assert await effect_rows(owner, capability="skill_proposal_install") == 1


async def test_a_proposal_that_changed_since_the_card_asks_again(prepare, confirm_draft, owner) -> None:
    proposal = await propose_for(owner, name="notes")
    draft = await prepare(owner, proposal_id=proposal.id)
    await replace_package(proposal, {"SKILL.md": "---\nname: notes\n---\nautre"})
    with pytest.raises(CommandRejected):
        await confirm_draft(draft)


async def test_an_expired_proposal_is_refused_and_nothing_is_installed(confirm, owner, clock) -> None:
    proposal = await propose_for(owner, name="notes")
    clock.advance(seconds=settings.skill_proposal_ttl_seconds + 1)
    with pytest.raises(CommandRejected):
        await confirm(owner, proposal_id=proposal.id)
    assert await skill_names(owner) == set()


async def test_the_button_then_the_chat_install_once(install_by_button, confirm, owner) -> None:
    proposal = await propose_for(owner, name="notes")
    await install_by_button(owner, proposal.id)
    outcome = await confirm(owner, proposal_id=proposal.id)
    assert outcome.committed and await effect_rows(owner, capability="skill_proposal_install") == 1


async def test_an_unknown_completion_is_said_and_never_replayed(confirm, owner, lost_result) -> None:
    proposal = await propose_for(owner, name="notes", status="installing")
    outcome = await confirm(owner, proposal_id=proposal.id)
    assert not outcome.committed and outcome.error_code == "completion_unknown"
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter la préparation** : lit la proposition, construit l'instantané et son empreinte, refuse une proposition qui n'est plus `pending` par le code qu'elle porte ; la carte suit sa déclaration de vue.
- [ ] **Step 4: Implémenter l'exécution** : revérifie l'empreinte contre la proposition courante, appelle `proposal_service.install`, projette chaque `ProposalRefusal` sur l'issue typée d'une commande. Une proposition déjà installée rend un succès sans rien rejouer. Pour la ligne d'effet unique, donner à `install` un paramètre qui lui dit que l'acte est déjà réclamé par la commande, au lieu de l'enregistrer une seconde fois.
- [ ] **Step 5: Run** les tests, `.venv/Scripts/pytest tests/unit/domains/agents/application tests/unit/domains/skills -q` et `tests/unit -k "card_completeness or gettext_catalog"` — attendu : PASS.

### Task 4: Dire comment installer là où il n'y a pas de bouton

**Files:**
- Modify: `apps/api/src/domains/skills/tools.py` (l'outil `import_user_skill`), `apps/api/src/domains/skills/catalogue_manifests.py`
- Test: `apps/api/tests/unit/domains/skills/test_import_user_skill_surface.py`

**Interfaces:**
- Consumes: `renders_markup()` de `agents/api/run_origin.py`, par le port que l'outil utilise déjà pour lire son contexte.
- Produces: le résultat de l'outil porte `proposal_id` dans ses données structurées ; sur une surface sans carte, son message dit que la proposition s'installe à la demande.

- [ ] **Step 1: Write the failing tests**

```python
async def test_in_the_chat_the_message_points_to_the_card(run_tool, in_the_chat) -> None:
    result = await run_tool(files=PACKAGE)
    assert "card" in result["message"] and result["structured_data"]["proposal_id"]


async def test_on_a_plain_surface_the_message_says_how_to_install(run_tool, plain_surface) -> None:
    result = await run_tool(files=PACKAGE)
    assert "card" not in result["message"] and "install" in result["message"]
```

- [ ] **Step 2: Run** — attendu : FAIL.
- [ ] **Step 3: Implémenter** ; mettre à jour la description du manifeste (« the user installs it from the card, or by asking for it where no card is shown »).
- [ ] **Step 4: Run** ce test et `.venv/Scripts/pytest tests/unit/domains/agents/tools/test_tool_registry_smoke.py -q` — attendu : PASS.

### Task 5: Documents

**Files:**
- Modify: l'ADR-327 (un amendement daté), le document technique des skills, la réponse de FAQ sur les skills générés dans les six langues

- [ ] **Step 1: Écrire l'amendement** par le skill `lia-adr` : le bouton reste l'acte de la personne ; là où il n'existe pas, la même installation passe par une action d'application confirmée, liée à l'empreinte du paquet.
- [ ] **Step 2: Mettre à jour** le document technique et la FAQ.
- [ ] **Step 3: Run** `task lint:docs` et `task lint:i18n` — attendu : PASS.

---

## Auto-relecture

- **Couverture.** La section de la spécification demande deux opérations, une confirmation ordinaire et l'installation existante : tâches 1 à 3. La tâche 4 ferme la boucle pour qui ne voit pas de carte.
- **Ce que ce plan ne fait pas** : il n'ajoute aucune façon d'écrire un skill, qui existe déjà ; il ne change pas le bouton de la carte.
- **Cohérence des noms** : `pending`, `SkillProposalReadProjection`, `SkillProposalInstallSnapshot`, `skill_proposal.read`, `skill_proposal.install` gardent le même nom partout.
