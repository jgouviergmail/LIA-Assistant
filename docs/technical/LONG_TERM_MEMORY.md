# Long-Term Memory - Architecture PostgreSQL + pgvector

> Système de mémoire long terme pour la construction de profils psychologiques utilisateurs
>
> **Version**: 2.0
> **Date**: 2026-03-30
> **Updated**: 2026-10-12 — PostgreSQL ownership, centralized embeddings and consent-revision fencing

Les échanges de Principale et des annexes alimentent la même mémoire du compte. Une extraction différée vérifie le consentement et la génération de sa discussion avant d'écrire. Une réinitialisation laisse les mémoires déjà enregistrées disponibles. Voir le [contrat des discussions](SECONDARY_CONVERSATIONS.md#target-and-storage).

## Table des Matières

- [Vue d'Ensemble](#vue-densemble)
- [Architecture](#architecture)
- [Schéma de Mémoire](#schéma-de-mémoire)
- [Composants Backend](#composants-backend)
- [Composants Frontend](#composants-frontend)
- [Configuration](#configuration)
- [API Endpoints](#api-endpoints)
- [Flux de Données](#flux-de-données)
- [Optimisations](#optimisations)
- [Recherche Hybride](#recherche-hybride)
- [Sécurité et RGPD](#sécurité-et-rgpd)
- [Métriques](#métriques)
- [Dépannage](#dépannage)

---

## Vue d'Ensemble

Le système de Long-Term Memory de LIA permet à l'assistant de **se souvenir des informations utilisateur** à travers les sessions, construisant un **profil psychologique** pour personnaliser les interactions.

### Philosophie

> **Objectif** : Pas une base de données de faits, mais une **accumulation de munitions psychologiques** pour une expérience utilisateur unique.

| Principe | Implémentation |
|----------|----------------|
| **PostgreSQL + pgvector** | Dedicated Memory table with HNSW cosine distance index |
| **Profil psychologique** | Schéma enrichi avec poids émotionnel et nuances d'usage |
| **Create/Update/Delete** | LLM can create, update, or delete memories (micro-consolidation) |
| **Centralized embeddings** | Single embedding per turn, shared across injection + extraction |
| **Personnalité-aware** | Extraction adaptée à la personnalité de l'assistant |

### Caractéristiques

- **Extraction automatique** : Psychoanalyse en background avec create/update/delete (micro-consolidation)
- **Injection contextuelle** : Mémoires pertinentes injectées via pgvector semantic search (pre-computed embedding)
- **Triviality filter** : Messages triviaux ("ok", "merci") skip extraction (0 LLM calls)
- **Épingle et durée de vie** : une mémoire épinglée dure ; non épinglée, c'est un fait ponctuel, qui s'efface quand rien ne l'a rappelé pendant le nombre de jours du compte. L'épingle protège de l'oubli seulement, l'entretien (correction, retrait, fusion des doublons) s'applique toujours (ADR-405, ADR-415)
- **Consignes toujours lues** : les règles et directives sont toujours épinglées, et lues en entier à chaque tour (ADR-415)
- **Ce qui s'est dit, gardé à part** : les mots des discussions, de la personne et de LIA, sont gardés dans l'historique des échanges, une autre mémoire que celle des faits (ADR-416, [EXCHANGE_HISTORY.md](EXCHANGE_HISTORY.md))
- **Indicateur émotionnel** : Feedback visuel de l'état émotionnel (comfort/danger/neutral)
- **Édition manuelle** : Modification des champs émotionnels/importance via l'UI
- **Contrôles de données personnelles** : export, édition, suppression et consentement ; la conformité dépend aussi de l’exploitation de l’instance
- **i18n complet** : Interface en 6 langues (fr, en, es, de, it, zh)

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    MEMORY STORAGE (PostgreSQL + pgvector)                 │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  Memory model (SQLAlchemy) + HNSW index (pgvector cosine distance)      │
│  Embeddings Gemini configurés + index HNSW du modèle SQL                  │
│                                                                          │
│  OWNERSHIP SQL:                                                          │
│  ├── memories.user_id               → propriétaire du souvenir            │
│  ├── RAG Spaces                     → domaine documentaire distinct       │
│  └── Contexte du tour               → observations distinctes             │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│                    FLUX MÉMOIRE + PERSONNALITÉ                           │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  User Message                                                            │
│       │                                                                  │
│       ▼                                                                  │
│  ┌─────────┐                                                            │
│  │ Router  │                                                            │
│  └────┬────┘                                                            │
│       │                                                                  │
│       ▼                                                                  │
│  ┌────────────────────────────────────────────────────┐                 │
│  │ Memory Injection (Middleware)                       │                 │
│  │ → Récupère mémoires pertinentes via semantic search│                 │
│  │ → Construit PROFIL PSYCHOLOGIQUE ACTIF             │                 │
│  │ → Injecte dans system prompt avec personnalité     │                 │
│  │ → Calcule emotional_state (comfort/danger/neutral) │                 │
│  └────────────────────────────────────────────────────┘                 │
│       │                                                                  │
│       ▼                                                                  │
│  ┌─────────────────┐                                                    │
│  │ Planner/Agents  │ ← Contexte enrichi + profil psycho                 │
│  └────────┬────────┘                                                    │
│           │                                                              │
│           ▼                                                              │
│  ┌─────────────────┐                                                    │
│  │    Response     │ → Retourne emotional_state au frontend             │
│  └────────┬────────┘                                                    │
│           │                                                              │
│           ├──────────────────────────┐                                  │
│           ▼                          ▼                                  │
│  ┌──────────────┐    ┌─────────────────────────────────────┐           │
│  │     END      │    │ Background Psychoanalysis Extractor │ (async)   │
│  └──────────────┘    │ → Analyse DERNIER message user      │           │
│                      │ → Contexte minimal (4 messages)     │           │
│                      │ → Dedup par semantic search         │           │
│                      │ → MemoryService : SQL + révision    │           │
│                      │                                     │           │
│                      │ ⚠ Skipped pour sources automatisées │           │
│                      │   (scheduled actions, etc.)         │           │
│                      └─────────────────────────────────────┘           │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

> **Sources automatisées exclues.** Le skip illustré ci-dessus est appliqué en amont, dans `response_node`, via le drapeau `is_automated_source` (propagé par `configurable`, positionné à `True` par l'exécuteur d'actions planifiées et `False` par défaut pour toute entrée directe). Le même drapeau garde aussi l'extraction des centres d'intérêt, du journal et de la psyché.

---

## Schéma de Mémoire

### ExtractedMemory (Pydantic)

C'est le schéma que l'extraction valide réellement, dans
`apps/api/src/domains/memories/schemas.py` :

```python
class ExtractedMemory(BaseModel):
    """Une opération de mémoire proposée par le LLM d'extraction."""

    action: Literal["create", "update", "delete"]
    memory_id: str | None          # requis pour update/delete

    # Contenu
    content: str | None            # Le fait en une phrase concise, borné (voir ci-dessous)

    # Classification — vocabulaire de MemoryCategory (voir ci-dessous)
    category: MemoryCategoryType | None

    # Dimension émotionnelle
    emotional_weight: int | None   # -10 (trauma) à +10 (joie), 0 = neutre

    # Contexte d'activation
    trigger_topic: str | None      # Mot-clé activateur (ex: "voiture", "père")

    # Nuance d'usage (pour personnalité)
    usage_nuance: str | None       # Comment utiliser l'info selon la personnalité

    # Importance
    importance: float | None       # 0.0-1.0 pour prioritisation
```

### Le vocabulaire des catégories

L'autorité est l'énumération `MemoryCategory`
(`apps/api/src/domains/memories/models.py`), celle que stocke la colonne :
`preference`, `personal`, `relationship`, `event`, `pattern`, `sensitivity` et
`procedural` (les « règles et directives », ADR-236).

Trois surfaces la restatent parce qu'aucune ne peut la dériver — les deux
`Literal` (MyPy exige des valeurs littérales) et le catalogue publié par
`GET /memories/categories`. Les trois sont donc vérifiées au démarrage par
`assert_category_vocabulary_completeness` (doctrine ADR-085) : une catégorie
présente dans l'énumération et absente d'une restatement disparaît du produit
en silence. C'est exactement ce qui est arrivé à `procedural` jusqu'au
2026-08-28 — le parseur rejetait la catégorie que le prompt d'extraction
demandait, et l'échec était journalisé en `debug`.

### Les bornes du texte d'une mémoire (2026-11-06)

Les bornes ne sont déclarées qu'une fois : le réglage `memory_content_max_chars`
(`content` est une colonne `Text`), et dans `core/constants.py`
`MEMORY_CONTENT_MIN_CHARS`, `MEMORY_TRIGGER_TOPIC_MAX_CHARS` et
`MEMORY_USAGE_NUANCE_MAX_CHARS` (ces deux dernières sont la largeur de leur
colonne : les déplacer demande une migration).

| Qui | Ce qu'il en fait |
|---|---|
| `MemoryCreate`, `MemoryUpdate`, `ExtractedMemory` | Refusent tout texte nouveau hors bornes |
| `GET /memories` (champ `limits`) | Les publie au formulaire |
| Prompt d'extraction | Les reçoit en placeholders |
| `MemoryFormFields.tsx` | Compte, nomme le dépassement et retient l'envoi |
| `MemoryStored` (`MemoryResponse`, aperçu d'une modification) | N'applique pas celles de `content` |

- **Une borne d'écriture ne refuse jamais une lecture.** `MemoryStored` porte chaque
  ligne de la liste, de l'export et des aperçus de l'assistant : une seule ligne
  refusée, et l'écran entier répond 500. Une telle ligne peut exister, il suffit de
  baisser `MEMORY_CONTENT_MAX_CHARS`. Elle reste lisible, et le formulaire comme
  l'assistant peuvent la raccourcir.
- **Seul un texte qui serait stocké peut refuser une action.** Un `delete` ne lit que
  son id, et un `update` au contenu vide garde son texte.
- **Le formulaire compte ce que l'API compte** : un caractère par point de code.
  `String.length` compte un emoji deux fois et bloquerait un texte que l'API accepte.
  S'il n'a pas pu lire les bornes, le refus de l'API se dit quand même
  (`memories.text_refused`), et le message reste stable pendant la frappe : une
  alerte se ré-annonce à chaque changement de son texte.
- **Un texte n'est jamais coupé.** Le formulaire n'utilise pas `maxLength`, qui
  tronquerait un collage sans rien dire, et l'extraction refuse le fait trop long
  au lieu de le tronquer : `memory_item_validation_failed` le dit
  (`content:string_too_long`), et le prompt demande de le décomposer.
- **Ce que l'extraction n'écrit pas se dit.** Une création sans catégorie ou sans texte
  ne peut pas être écrite : `memory_item_missing_required_fields` nomme le champ absent,
  jamais ce que le fait disait. Une extraction qui ne retient rien laisse
  `memory_extraction_kept_nothing` et ses seuls comptes : « rien ne méritait d'être
  retenu » ne se confond plus avec « rien n'a tourné ».
- **Un refus laisse une ligne.** Un 422 est répondu avant tout gestionnaire et
  `request_completed` reste sous le niveau de production :
  `request_validation_failed` dit le type d'erreur, le champ quand le code a écrit
  son nom (`<withheld>` sinon, une position dans un JSON mal formé comprise) et le
  nombre d'erreurs, jamais la valeur. `validation_errors_total` porte les mêmes noms :
  un libellé reste une série toute la rétention. Les routes d'entrée privée gardent
  leur seul compteur.

### L'épingle ne protège que de l'oubli (2026-12-07, ADR-405)

Ce que la personne crée elle-même naît **épinglé**, quelle que soit sa catégorie : le
formulaire des réglages, la carte de création qu'elle confirme dans le chat, un
import qui ne dit rien de l'épingle. Une seule constante
(`memories/protection.PINNED_AT_CREATION`) est lue par le seul constructeur d'une
mémoire (`MemoryService.create_memory`) et par la carte de création de l'assistant.
Un fait que l'extraction apprend naît avec la durée lue de lui, et épinglé quand
personne ne s'est prononcé (section suivante). La personne désépingle un fait pour le
laisser s'effacer.

L'épingle protège de l'**oubli** (l'effacement des faits ponctuels) et de rien
d'autre : l'**entretien** atteint toute mémoire, épinglée ou non, consigne comprise.
La protection propre aux consignes (arbitrage du 2026-09-10) et le sens
« verrouillée » de l'épingle ont disparu. Depuis l'ADR-415 la catégorie décide de
nouveau de l'épingle, jamais de l'entretien : une consigne est toujours épinglée.

| Chemin | Une mémoire épinglée | Une mémoire désépinglée |
|---|---|---|
| Oubli | jamais effacée | effacée quand rien ne l'a rappelée pendant le nombre de jours du compte, restaurable tant que la piste la garde (ADR-415) |
| Correction de l'extracteur (`supersede_with_update`) | appliquée ; le successeur reste épinglé | appliquée ; le successeur reste désépinglé, sauf s'il dit désormais quelque chose de durable |
| Retrait de l'extracteur (`invalidate_memory`) | appliqué ; une consigne seulement sur révocation explicite | appliqué ; une consigne seulement sur révocation explicite |
| Fusion des doublons (consolidation) | fusionnée ; la mémoire qui reste est épinglée | fusionnée ; la mémoire qui reste est épinglée si l'autre l'était |
| La personne qui la modifie ou la supprime | autorisé — c'est son acte | autorisé |

Une exception ponctuelle (« pas cette fois ») ne retire jamais une consigne : le
prompt d'extraction réserve le `delete` d'une consigne à une révocation explicite,
et un changement de règle est un `update`. Le retrait est doux : la version
précédente reste dans la piste de supersession le temps de sa rétention.

La migration `77a522764a21` a épinglé toutes les consignes actives : leur catégorie
était leur seule protection contre la purge, et aucune ne change de comportement
face à l'oubli. Les autres mémoires existantes gardent leur état.

### Un fait dure ou passe, et les consignes sont toujours lues (2026-12-10, ADR-415)

Une mémoire a deux durées de vie, et son épingle dit laquelle : épinglée, elle dure ;
non épinglée, c'est un **fait ponctuel**, qui s'efface quand rien ne l'a rappelé.

**La durée d'un fait appris** (`agents/services/memory_pin_judgement.py`).
L'extraction décide QUOI retenir et dit, pour chaque fait, s'il dure ou passe
(`ExtractedMemory.lifetime`). Un jugement natif (`JevUsage.MEMORY_PIN`, créneau
`jev_memory_pin`, question versionnée `jev_memory_pin_question`) se prononce à son
tour, une décision par fait distinct, demandée avant la transaction d'écriture
(ADR-304). Ce qu'il a décidé l'emporte. Quand il n'a rien décidé (usage coupé, créneau
non prêt, échec, dépense refusée, réponse incertaine), ce que l'extraction a dit
tient ; quand personne ne s'est prononcé, le fait naît épinglé
(`protection.pin_at_birth`). Une consigne n'est jamais jugée. La porte `lasting` est
une probabilité que l'administrateur règle.

**Une correction peut donner une épingle, jamais en retirer une**
(`protection.pin_after_correction`). « J'ai mon permis », écrit par-dessus « je passe
le permis en décembre », dure. La correction d'un fait ponctuel est donc jugée comme
une naissance ; celle d'un fait qui dure ne l'est pas. Un fait que la personne a rendu
ponctuel redevient ainsi durable si elle dit plus tard quelque chose de durable à son
sujet.

**Un fait ponctuel dit quand, et se lit à sa date.** Son texte porte sa date ou sa
période, année comprise ; ce qui est à venir est placé après le jour où la personne
parle. Dans le profil, la date entre parenthèses est le jour où le souvenir a été noté :
le prompt demande de comparer et de parler au passé de ce qui est fini. Une chose qui
vient de se terminer mérite une question, jamais un récit, et un projet abandonné est
retiré sans rien écrire à sa place.

**LIA ne dit rien de ce qui sera retenu.** La réponse s'écrit avant que l'extraction
tourne : le modèle qui répond n'en connaît pas l'issue. `<DataAuthority>`
(`response_system_prompt_base.txt`) lui interdit de dire que quelque chose est noté ou
sera retenu, comme de dire que cela ne le sera pas, sauf quand les données du tour
montrent un acte qui l'a fait.

**Les consignes, toujours épinglées et lues en entier** (`memories/directives.py`).
Chaque porte d'écriture épingle une consigne (`protection.pin_for`), et la porte de
l'épingle refuse de la lui retirer. À chaque tour, le profil lit TOUTES les consignes
actives du compte, au lieu de ne retrouver que celles qui ressemblent au message ; la
recherche choisit alors parmi les faits seuls (`FACT_CATEGORIES`). Elles sont lues en
entier tant que leurs textes tiennent ensemble sous `MEMORY_DIRECTIVES_MAX_CHARS`.
Au-delà rien n'est coupé en silence : la recherche choisit de nouveau parmi toutes
les familles, l'écran le dit à la personne et le journal l'écrit
(`memory_directives_over_budget`). L'extraction reçoit elle aussi toutes les consignes
(`with_standing_directives`) : une révocation qui ne partage aucun mot avec sa règle
la trouve toujours.

**L'effacement d'un fait ponctuel** (`memories/forgetting.py`). Un fait non épinglé
s'efface quand rien ne l'a rappelé pendant le nombre de jours de SON compte
(`users.memory_passing_retention_days`, borné par un CHECK), compté depuis son dernier
rappel, ou depuis sa création. Un rappel est un fait donné au modèle par une recherche
(score au-dessus de `UNRANKED_SCORE`) ; le repli par récence n'en est pas un. Une seule
règle a deux lecteurs qui doivent s'accorder : le jour que l'écran affiche (`fades_at`)
et l'instruction nocturne (`forget_passing_facts`). Celle-ci décide et écrit en UNE
instruction : une épingle ou un rappel validé pendant qu'elle attend la ligne est relu
avant l'écriture. Le temps écoulé se compte en heures sur des instants absolus
(ADR-318), à l'horloge de l'application.

- L'effacement passe par la piste de supersession (ADR-235) : le fait quitte les actifs
  (`invalidated_at`) avec la marque `forgotten`, et la personne le restaure tant que la
  piste le garde (`MEMORY_INVALIDATED_RETENTION_DAYS`). Restaurer relance son compte.
- Rien ne s'efface pour un compte dont la mémoire est coupée ; la rallumer relance le
  compte de chaque fait ponctuel (`restart_passing_counts`).
- Raccourcir la durée efface, à la nuit suivante, les faits qui la dépassent déjà ;
  chacun reste restaurable.
- La formule de rétention, ses huit réglages, le seuil de pertinence qui comptait un
  usage et le badge de risque ont disparu : l'écran montre le jour où un fait s'efface.

Le travail nocturne (`infrastructure/scheduler/memory_cleanup.py`) purge d'abord la
piste, puis efface, et rend `forgotten`, `by_category`, `accounts` et `trail_purged`.
La frise d'activité montre ce que LIA a retenu et ce qu'elle a laissé s'effacer
(`memory_learned`, `memory_forgotten`).

Preuves : `tests/integration/domains/memories/test_forgetting_db.py`,
`tests/integration/test_memory_cleanup_pin_race.py` (deux connexions),
`tests/integration/domains/memories/test_lifetime_routes.py`,
`tests/integration/test_memory_lifetimes_migration.py` et
`tests/integration/domains/memories/test_directives_db.py`.

### La consolidation compare ce qui a changé (2026-12-07, ADR-405)

Une mémoire épinglée ne s'efface pas d'elle-même : le stock ne fait que croître, et une
consolidation qui comparait chaque paire d'un compte coûtait le carré du stock.
`memories.consolidation_checked_at` marque quand une mémoire a été comparée à ses
voisines ; NULL signifie « à comparer » (créée, importée, successeur, ou modifiée
depuis).

- Une passe lit, compte par compte et dans une transaction par compte, les
  mémoires non comparées, de la plus ancienne à la plus récente.
- Chacune est comparée à ses quasi-doublons EXACTS : une jointure SQL sur sa propre
  ligne, jamais l'ordre approximatif de l'index HNSW (vérifié par `EXPLAIN`).
- **La proximité de sens trouve les candidates, les mots décident** (amendement du
  2026-12-21, `memories/restatement.py`). Deux voyages ou deux allergies sont aussi
  proches l'un de l'autre que deux formulations d'un même fait : aucun seuil ne les
  sépare. Une mémoire n'est donc remplacée que par une plus récente qui dit tous ses
  mots, dans leur ordre. Les règles de catégorie et d'écart émotionnel sont inchangées.
- Celle qui reste prend l'épingle, la plus grande importance et le dernier rappel des
  deux : une fusion ne perd ni un détail, ni une date, ni un jour de vie.
- Une mémoire est marquée une fois toutes ses paires examinées et aucune de ses
  fusions retirée par un changement concurrent. Le marquage réécrit `updated_at` tel
  qu'il était : il ne passe pas pour une modification.
- Modifier le contenu, la catégorie ou le poids émotionnel efface la marque.
- `MEMORY_CONSOLIDATION_MAX_PAIRS_PER_USER` borne les paires qui peuvent fusionner, par
  compte et par passe ; une mémoire dont une paire attend reste à comparer. Une paire
  dont aucune ne remplace l'autre (`skipped_distinct`) reste pour de bon et ne consomme
  rien de cette borne.

### Exemples de Mémoires

| Contenu | Category | Weight | Trigger | Nuance |
|---------|----------|--------|---------|--------|
| "Déteste les réunions longues" | preference | -5 | réunion | Sujet irritant, éviter de proposer des meetings longs |
| "Son père Robert est décédé en 2020" | sensitivity | -9 | père, famille | Sujet très sensible, aborder avec grande délicatesse |
| "Passionné de voile" | preference | +7 | voile, bateau | Source de joie, peut être utilisé pour créer du lien |
| "Travaille chez Google depuis 5 ans" | personal | 0 | travail, Google | Information factuelle |

---

## Composants Backend

### 1. Stockage sémantique

Les souvenirs sont des lignes du modèle
`apps/api/src/domains/memories/models.py::Memory`, détenues par `user_id`.
`MemoryService` valide les écritures et `MemoryRepository` porte les requêtes SQL
et la recherche multi-vecteurs pgvector. Aucun namespace LangGraph Store n'est
utilisé pour ces souvenirs. La porte de recherche active est décrite ci-dessous;
les paramètres d'embedding sont configurés par l'infrastructure LLM.

### 2. Memory Injection Middleware

**Fichier** : `apps/api/src/domains/agents/middleware/memory_injection.py`

Fonctions principales :
- `build_psychological_profile()` : Construit le profil à injecter
- `compute_emotional_state()` : Calcule l'état émotionnel agrégé
- `build_profile_for_lookup()` : Le profil d'une recherche ciblée, sans les consignes
- `track_memory_usage()` : Compte un rappel pour chaque fait donné au modèle par une recherche

**Les personnes que le tour désigne (amendement ADR-313 du 2026-12-07).** Le profil
n'est pas classé sur le seul message : un long message sur autre chose atteint rarement
le seuil de similarité de ce que l'on sait des gens qu'il nomme. `memory_subjects`
(`analysis/resolved_references.py`) dit qui le tour désigne — les mots de chaque
référence que le résolveur de mémoire a résolue (« mon frère »), puis chaque nom de
personne résolu — et `build_psychological_profile(..., subjects=...)` cherche chacun par
la porte unique (`search_memories`), sous les bornes du profil (`MEMORY_MAX_RESULTS`,
`MEMORY_MIN_SEARCH_SCORE`), après le consentement et une fois la session du profil
fermée. Le résolveur trouvait déjà ces souvenirs pour nommer la personne, puis les
jetait. Les deux modes passent les mêmes sujets : la préparation ReAct d'emblée, le nœud
de réponse en complétant le profil préchargé à l'entrée du routeur (`profile_for_turn`).
Un souvenir montré plusieurs fois dans un même tour ne compte qu'une fois dans le
compteur d'usage affiché (`LiaRuntimeContext.counted_memory_ids`).

**Les consignes sont lues en entier (ADR-415).** Le profil lit d'abord toutes les
consignes actives par la porte `memories/directives.read_standing_directives`, puis
laisse la recherche choisir parmi les faits. Une recherche active (un outil, une
personne que le tour désigne) répond à sa question et ne les ajoute pas.

**Les faits qu'un juge retient (amendement ADR-313 du 2026-12-22).** Mesurée sur les tours
réels d'un compte, la recherche par ressemblance ne sert un fait nécessaire que pour 19 à
31 % des messages qui en appellent un. Pour la réponse d'un tour, et pour elle seule —
`build_psychological_profile(..., judged=True)`, demandé par `fetch_memory_profile` et
`build_memory_profile_block` — un juge de mémoire lit le message et les faits les plus
proches de lui, et AJOUTE ceux qu'il retient à ce que les recherches servent ; il ne retire
rien. Un usage JEV le porte, livré éteint : `memory_selection` ; son fonctionnement et ce
qu'il compte de son travail sont décrits dans [JEV — intégration](JEV_INTEGRATION.md).
Ses candidats passent par la porte unique
(`memories/search.nearest_facts` : faits seuls, sans plancher, session courte à elle) ; il
est interrogé une fois par tour (`LiaRuntimeContext.memory_judgement`), session du profil
fermée, avant le retour anticipé du constructeur. Un fait ajouté compte comme rappelé et
pèse sur l'état émotionnel ; toute panne rend le profil des recherches. Le client vit dans
`apps/api/src/domains/agents/services/memory_selection.py`.

### 2 bis. Recherche active (ADR-313)

**Fichiers** : `apps/api/src/domains/memories/search.py` (la porte unique),
`apps/api/src/domains/agents/tools/memory_search_tools.py` (l'outil).

Le profil injecté est classé sur le MESSAGE de la personne. Pour un sujet que le
tour découvre en chemin (l'expéditeur d'un e-mail lu, un lieu, une consigne), le
planificateur et la boucle ReAct disposent du domaine routable `memory` et de
`search_memories_tool` (`memory_agent`, lecture seule, sans OAuth ni HITL) :

- `embed_lookup` vectorise une question comme une CLÉ (`is_conversational=False`) ;
  `search_memories` sert les souvenirs vivants au-dessus de `MEMORY_MIN_SEARCH_SCORE`,
  catégories en option ; le vecteur est calculé avant l'ouverture de session ;
- tous les appelants passent par cette porte : faits mémoire du planificateur, de
  l'initiative et de la résolution de références, rappel 360° d'une personne,
  recherches du téléphone (`build_profile_for_lookup` — qui cherchait jusque-là les
  dix souvenirs les plus récents quelle que soit la question) ;
- les bornes publiées sont celles que l'outil applique (catégories =
  `MemoryCategoryType`, plafond = `MEMORY_MAX_RESULTS`) ; la préférence
  `memory_enabled` refuse la recherche comme l'injection ; un souvenir sensible revient
  avec sa nuance d'usage comme obligation ; un échec n'est jamais lu comme « rien en
  mémoire ».

### 2 ter. Ce qui a été dit, mot pour mot (ADR-378, amendement du 2026-11-13 ; ADR-417)

**Fichiers** : `apps/api/src/domains/conversations/discussion_search.py` (la porte,
partagée avec le champ de recherche de l'historique),
`apps/api/src/domains/agents/tools/conversation_search_tools.py` (l'outil).

La mémoire tient ce que LIA a DISTILLÉ ; `search_conversations_tool` (même
`memory_agent`, lecture seule, sans OAuth ni HITL, sans appel de modèle) rend ce qui a
été DIT, mot pour mot, dans toutes les discussions actives du compte et, depuis
l'ADR-417, dans ce que l'historique des échanges a gardé d'une discussion remise à zéro
ou supprimée depuis :

- la lecture est celle du champ de recherche : casse et accents ignorés, jokers
  littéraux, seulement ce que le chat montre (lignes masquées et réponses vides
  exclues), du plus récent au plus ancien ; chaque message une seule fois, là où le chat
  le montre encore, sinon tel que l'historique l'a gardé ; quand l'historique du compte
  est coupé, l'outil le dit à côté du résultat ;
- chaque passage dit sa discussion (`main`, le titre de l'annexe, ou `deleted
  discussion`), qui a parlé (`person` / `assistant`), quand (dans le fuseau de la
  personne), un extrait de `CONVERSATION_SEARCH_EXCERPT_CHARS` caractères autour des
  mots et sa poignée (`ref`) ; l'instruction d'une routine rejouée par le planificateur
  est marquée (`routine_instruction`) ;
- les mots sont facultatifs : une période (`start_date`, `end_date`) ou un auteur
  (`said_by`) suffisent à lister ce qui s'est dit ; `older_than` reprend la recherche
  après la dernière poignée servie ; `around`, demandé seul, lit ce qui s'est dit juste
  avant et juste après un passage, dans sa discussion, du plus ancien au plus récent ;
- le plafond publié au planificateur est celui que l'outil applique
  (`CONVERSATION_SEARCH_TOOL_MAX_RESULTS`) ; des mots hors des bornes
  `CONVERSATION_SEARCH_MIN_LENGTH` / `CONVERSATION_SEARCH_MAX_LENGTH`, une date illisible,
  une poignée qui n'en est pas une reçoivent un refus typé, rien n'est cherché ;
  « d'autres, plus anciens, existent » est dit quand la page est pleine ;
- la question du tour n'est pas sa propre réponse : archivée avant le tour
  (ADR-117), elle est écartée par son `run_id` ;
- la préférence `memory_enabled` ne coupe pas cette lecture : ce sont les mots de la
  personne, lus à sa demande, et rien n'en est distillé ni stocké. L'isolation des
  discussions (ADR-378) reste celle des runtimes : rien d'une autre discussion
  n'entre dans un tour sans cette demande.

### 2 quater. Ce qui s'est dit, gardé au-delà de sa discussion (ADR-416, ADR-417)

Depuis le 10 décembre 2026, la porte qui archive un message garde aussi ses mots dans
l'historique des échanges du compte, sans lien avec la discussion : une remise à zéro ou
une suppression ne l'atteint pas. C'est la mémoire faible des quatre : tout ce qui s'est
dit, daté, avec son auteur, jamais un fait. Elle a son interrupteur, sa durée (le nombre
de jours de la personne) et son effacement sur l'écran de la mémoire.

Elle est lue de deux façons (ADR-417). La recherche ci-dessus la lit avec les
discussions, par une seule requête. Et chaque tour rappelle les échanges anciens les
plus proches du message de la personne, par le vecteur que le tour calcule déjà : au
plus `EXCHANGE_RECALL_MAX_EXCHANGES`, datés, attribués, dans l'ordre où ils ont été dits,
présentés au modèle comme « ce qui s'est dit » (section `past_exchanges` du prompt de
réponse, et le même bloc au départ de la boucle ReAct). Aucun appel de modèle. Table,
porte, routes, purge, recherche et rappel : [EXCHANGE_HISTORY.md](EXCHANGE_HISTORY.md).

### 3. Background Extractor

**Fichier** : `apps/api/src/domains/agents/services/memory_extractor.py`

```python
async def extract_memories_background(
    user_id: str,
    messages: list[BaseMessage],
    session_id: str,
    personality_instruction: str | None = None,
    conversation_id: str | None = None,
    parent_run_id: str | None = None,
    query_embedding: list[float] | None = None,
) -> int:
    """
    Extraction psychoanalytique asynchrone post-conversation.

    OPTIMISÉ: Analyse uniquement le DERNIER message utilisateur
    avec contexte minimal (4 messages) pour éviter:
    - Retraitement des messages déjà analysés
    - Extraction de doublons
    - Coûts API inutiles
    """
```

### Consentement et règlement des écritures

`users.extraction_revision` borne les tâches d'apprentissage déjà parties.
`users/extraction_consent.py` lit le compte actif, le consentement mémoire et la
révision attendue au début de l'extraction, avant une nouvelle phase payante et
avant le règlement SQL. Les modifications explicites de consentement ou de
données personnelles avancent cette révision sous verrou du compte.

Les embeddings sont préparés avant le verrou d'écriture. La transaction finale
relit le consentement et la révision avec `lock=True`, puis applique les actions
validées par `MemoryService` (une épingle n'en retient aucune, ADR-405). Un changement
survenu entre-temps abandonne l'ancien travail ; il ne suffit pas que le modèle
ait déjà proposé une action. Une attente fournisseur ne conserve pas ce verrou.
Les sources automatisées restent exclues du déclenchement post-réponse.

Une création ou une modification depuis l'écran (`POST /memories`,
`PATCH /memories/{id}`) ne garde rien non plus pendant l'appel au fournisseur : la
route valide d'abord ce que l'authentification a lu. La création calcule ses vecteurs
avant sa première écriture ; la modification les prépare (`prepare_update_embeddings`),
puis écrit dans une transaction à part. Les textes qu'une modification vectorise sont
décidés par une seule règle, `embedding_texts`, que le service lit aussi (ADR-304).

### 4. Prompts Externalisés

**Fichiers** :
- `apps/api/src/domains/agents/prompts/v1/memory_extraction_prompt.txt`
- `apps/api/src/domains/agents/prompts/v1/memory_extraction_personality_addon.txt`

Le prompt principal inclut 7 règles obligatoires :
1. **First person** — écrire comme l'utilisateur parle ("I like X")
2. **Facts exact, affect interpretable** — les faits tels qu'ils sont dits ; seule l'intensité émotionnelle se déduit
3. **Atomic** — un fait par mémoire, et jamais ce qui dure avec ce qui passe
4. **Full names** — résoudre les relations connues en noms complets
5. **Absolute dates** — toute date relative ("demain", "samedi prochain") devient absolue ; un fait ponctuel dit toujours quand, avec l'année, et ce qui est à venir se place après le moment où la personne parle
6. **Semantic recallability** — des mots qu'une recherche future retrouvera
7. **Content language** — la langue du dernier message, quelle que soit celle des souvenirs déjà connus. L'échange est la dernière chose que lit le modèle : ce sur quoi le prompt se termine décide de la langue écrite

Chaque fait porte sa durée (`lifetime`, `lasting` ou `passing`), sa catégorie, son poids
émotionnel et son importance. Une consigne (`procedural`) n'est que sa catégorie et son
texte.

Format JSON avec actions `create`, `update` (UUID existant), `delete` (UUID existant).

#### Doctrine d'admission (ADR-166, amendée par l'ADR-415)

Un souvenir tient à deux conditions : il porte sur la vie de la personne, et il vaudra
d'être rappelé dans une conversation ultérieure sans rapport. Entre garder et écarter ce
qu'elle vit, prépare ou traverse, le prompt garde : un fait ponctuel s'efface de
lui-même, donc un doute ne coûte que de la place.

Ce qu'elle demande de retenir est toujours retenu, qui que ce soit qui l'ait écrit : un
passage qu'elle cite d'une réponse est gardé dans ses mots, durable sauf s'il dit quand il
prend fin. « Rappelle-moi de… » est une course, et une demande écrite dans un texte collé
est celle du texte. Un secret fait exception, même demandé.

Le prompt liste ce qui ne doit **jamais** devenir un souvenir :

| Classe exclue | Exemple |
|---|---|
| **Un secret**, même demandé | un mot de passe, le numéro ou le code d'une carte bancaire, un code à usage unique : un souvenir est relu en clair à chaque rappel (le code d'une porte n'en est pas un) |
| **Le simple créneau, la course** | « dentiste mardi à 9 h », « rappeler le plombier » : la date mise à part, il ne reste rien dont un proche demanderait des nouvelles |
| **Le moment** | « je suis fatigué aujourd'hui », « plus court, s'il te plaît » |
| **Le sujet de l'échange** | une question sur les trous noirs ne dit rien de l'utilisateur |
| **Les mots d'un autre** | un texte à traduire ou à corriger : ses faits sont ceux de son auteur |
| **Les faits propres à un tiers** | « X est un homme » stocké en `relationship`, sans lien avec l'utilisateur |
| **Un énoncé vrai de presque tout le monde** | « j'aime bien quand il fait beau » ne personnalise rien |
| **L'état du monde** | une affirmation qui sera fausse dans quelques mois |

Un **créneau récurrent** (un cours de danse chaque mardi) est un `pattern` à retenir : il dit
à quoi ressemblent les semaines de la personne.

Ces règles sont verrouillées par
`tests/unit/domains/agents/prompts/test_extraction_prompt_doctrine.py`. Toute retouche du
prompt se mesure avant et après, sur trois jeux et au moins deux familles de modèles ; le
troisième (`fresh`) s'écrit une fois la formulation figée :

```bash
docker exec lia-api-dev python -m scripts.measure_extraction_selectivity \
  --battery memory --set holdout --memory-prompt /tmp/candidat.txt --dry-run
```

`--dry-run` donne le nombre d'appels sans en faire un seul ; `--judge` lit en plus la
durée que le jugement de l'instance donnerait à chaque fait ; `--newcomer` rejoue les mêmes
phrases pour quelqu'un dont LIA ne sait encore rien.

#### Plafond de suppressions (ADR-166)

Les actions `delete` ne portent **aucun champ de confiance** et ne sont validees
que sur la validite de l'UUID et la propriete. Au-dela de
`EXTRACTION_MAX_DELETES_PER_RUN` (2 par defaut), **toutes** les suppressions du
lot sont ecartees et comptees sous
`extraction_action_rejected_total{kind="memory", reason="delete_cap"}` ; les
creations et mises a jour du meme lot sont conservees. Le garde est partage avec
l'extracteur de centres d'interet
(`src/domains/agents/utils/extraction_guards.py`) : c'est la que 19 suppressions
en un seul tour ont ete observees.

### 5. API Router

**Fichiers** : `apps/api/src/domains/memories/router.py`,
`apps/api/src/domains/memories/lifetime_router.py` (monté avant `/{memory_id}`)

Endpoints :
- `GET /api/v1/memories` : une page des mémoires, les plus fortes d'abord (consignes, faits
  pérennes, faits ponctuels, chacun du plus récent au plus ancien), avec les comptes exacts
  de tout l'ensemble : `total`, `by_category` et `parts` (`directives`, `lasting`,
  `passing`), tirés d'UN agrégat (`MemoryRepository.count_live`). La page est bornée par
  `MEMORY_LIST_MAX_ITEMS` ; ce qu'une coupe laisse de côté, ce sont les faits ponctuels les
  plus anciens, jamais une consigne (ADR-415, amendement du 2026-12-10). `?category=`
  réduit la page à une catégorie déclarée (du plus récent au plus ancien, `total` étant
  alors celui de la catégorie) ; une valeur hors du vocabulaire est refusée (422)
- `GET /api/v1/memories/settings` : Durée de vie des faits ponctuels, état des consignes (ADR-415)
- `PATCH /api/v1/memories/settings` : Changer la durée de vie
- `GET /api/v1/memories/forgotten` : Faits effacés encore restaurables
- `POST /api/v1/memories/{id}/restore` : Restaurer un fait effacé
- `GET /api/v1/memories/categories` : Liste des catégories
- `PATCH /api/v1/memories/{id}` : Modifier une mémoire
- `DELETE /api/v1/memories/{id}` : Supprimer une mémoire
- `DELETE /api/v1/memories` : Supprimer toutes (RGPD)
- `GET /api/v1/memories/export` : Export CSV (défaut) ou JSON (RGPD)
- `POST /api/v1/memories/import` : Import d'un export, CSV ou JSON

### 6. Commandes applicatives

Les lectures et opérations de gestion conversationnelles passent par les
[commandes applicatives](APPLICATION_COMMANDS.md) et les services du domaine.
Elles conservent le propriétaire, les confirmations, la version courante et
l'épingle de chaque souvenir. Les opérations explicites de gestion
invalident les tâches automatiques concernées via la révision d'extraction.

---

## Composants Frontend

### 1. MemorySettings Component

**Fichier** : `apps/web/src/components/settings/MemorySettings.tsx`

L'écran présente la mémoire en **quatre parties, de la plus forte à la plus faible**
(ADR-415 et ADR-416, amendements du 2026-12-10). Chaque partie est une entrée d'index :
repliée, elle dit sa taille exacte, celle que l'API a comptée sur tout l'ensemble, et sa
durée quand elle en a une (mémoire à long terme désactivée, la partie des faits ponctuels
dit que rien ne s'efface pendant ce temps, jamais un nombre de jours qui ne court pas).

1. **Règles et directives** (`MemoryParts.tsx`) : le texte de chaque consigne et sa date,
   modifiable et supprimable. Ni poids émotionnel, ni importance, ni nuance, ni sujet
   déclencheur, ni épingle à retirer ; l'état des consignes (`MemoryDirectivesNote.tsx`)
   les précède.
2. **Faits pérennes** : les faits épinglés, sous leur catégorie, avec tout ce qui les
   qualifie et les pondère, et l'acte « rendre ponctuel ».
3. **Faits ponctuels** : les faits non épinglés, sous leur catégorie, avec le jour où
   chacun s'effacera (`MemoryRow.tsx`) et l'acte « rendre pérenne » ; le nombre de jours
   du compte (`MemoryLifetimeField.tsx`) et les faits effacés à restaurer
   (`ForgottenMemories.tsx`) s'y tiennent, lus par
   `apps/web/src/hooks/useMemoryLifetimes.ts`.
4. **Historique des échanges** (`ExchangeHistorySettings.tsx`, `ExchangeList.tsx`) :
   l'interrupteur, le nombre de jours, le total exact, le vidage, puis la liste datée de ce
   qui s'est dit avec son auteur et sa recherche
   ([EXCHANGE_HISTORY.md](EXCHANGE_HISTORY.md)). Les deux champs de durée partagent
   `DaysCountField.tsx`.

Autres fonctionnalités :
- Dans une partie de faits, **catégories repliées** et **tri par date décroissante** ; le
  compte d'une catégorie n'est affiché que si la page liste toute la partie, et une partie
  coupée le dit avec ses deux chiffres
- **Horodatage internationalisé** avec `Intl.DateTimeFormat`
- Indicateurs émotionnels visuels (🔴🟠⚪🟢💚) sur les faits
- Actions de la section : ajouter, exporter, importer un export, tout effacer (avec
  confirmation)
- Un fait dont la durée de vie change quitte sa partie : le clavier le suit, reste sur le
  fait qui prend sa place, ou revient au titre de la partie quittée (`useFocusKeeper`)

#### Dialog d'Édition

Les dialogues de création et de modification partagent
`apps/web/src/components/settings/MemoryFormFields.tsx`. Chaque texte borné affiche
son compteur, un dépassement est dit sous le champ, et `isMemoryTextSavable`
(`apps/web/src/lib/memories/text-bounds.ts`) retient le bouton d'envoi.

Champs éditables :
- **Contenu** : Textarea
- **Catégorie** : Select du vocabulaire de catégories déclaré
- **Nuance d'usage** : Input texte
- **Sujet déclencheur** : Input texte
- **Poids émotionnel** : Slider -10 à +10 avec indicateur emoji
- **Importance** : Slider 0% à 100%

Tant que la catégorie est celle des règles et directives, le formulaire ne demande que le
contenu et la catégorie, et l'enregistrement n'envoie que ces deux-là
(`memoryFormPayload`) : une consigne est son texte. Ce que la ligne porte des quatre autres
champs reste tel que l'API le détient ; une valeur que le formulaire ne montre pas n'est ni
jugée ni envoyée (`isMemoryFormSavable`), et revient à l'écran avec une autre catégorie.

### 2. Slider Component

**Fichier** : `apps/web/src/components/ui/slider.tsx`

Composant Radix UI pour les champs numériques.

### 3. useMemories Hook

**Fichier** : `apps/web/src/hooks/useMemories.ts`

```typescript
interface Memory {
  id: string;
  content: string;
  category: MemoryCategory;
  emotional_weight: number;
  trigger_topic: string;
  usage_nuance: string;
  importance: number;
  created_at?: string;
  updated_at?: string;
}

function useMemories() {
  return {
    memories,           // La page des mémoires, les plus fortes d'abord
    total,              // Nombre exact de tout l'ensemble
    byCategory,         // Compte exact par catégorie
    parts,              // Taille exacte de chaque partie de l'écran
    limits,             // Bornes publiées avec la liste
    categories,         // Info catégories
    loading, deleting,  // États de chargement
    updating,           // État mise à jour
    deleteMemory,       // Supprimer une mémoire
    updateMemory,       // Modifier une mémoire
    deleteAllMemories,  // Supprimer toutes
  };
}
```

### 4. Internationalisation (i18n)

**Fichiers** : `apps/web/locales/{fr,en,es,de,it,zh}/translation.json`

Clés i18n pour les mémoires :

| Clé | FR | EN |
|-----|----|----|
| `memories.all_categories` | Toutes | All |
| `memories.field_trigger_topic` | Sujet déclencheur | Trigger topic |
| `memories.field_emotional_weight` | Poids émotionnel | Emotional weight |
| `memories.field_importance` | Importance | Importance |
| `memories.emotional_negative` | Négatif | Negative |
| `memories.emotional_positive` | Positif | Positive |
| `memories.importance_low` | Faible | Low |
| `memories.importance_high` | Haute | High |

---

## Configuration

### Réglages et consentement

`core/config/agents.py` déclare les paramètres de recherche et d'extraction,
dont `memory_extraction_enabled`, `memory_max_results`,
`memory_content_max_chars`, `memory_import_max_memories`,
`memory_import_max_file_kb`, `memory_min_search_score`,
`memory_dedup_search_limit` et `memory_dedup_min_score`. Les valeurs par défaut appartiennent à la
configuration et à ses constantes ; elles ne sont pas répétées ici.

Le consentement personnel (`users.memory_enabled`) est indépendant du réglage
global d'extraction. Les chemins d'injection et d'extraction contrôlent ce
consentement avec l'état du compte. `MEMORY_ENABLED` et
`MEMORY_INJECTION_ENABLED` ne sont pas des interrupteurs de configuration
déclarés.

### Modèle d'extraction et embeddings

Le slot `memory_extraction` passe par `get_llm()` et
`get_llm_config_for_agent()` : fournisseur, modèle, raisonnement, budget et délai
proviennent de la [configuration LLM centrale](LLM_CONFIG_ADMIN.md). Les anciens
exemples `.env` ne décrivent pas l'autorité du modèle exécuté sur une instance.

`infrastructure/llm/memory_embeddings.py::get_memory_embeddings()` construit les
embeddings Gemini à partir de `memory_embedding_model` et
`memory_embedding_dimensions`. Le rôle `RETRIEVAL_QUERY` est utilisé pour la
recherche, `RETRIEVAL_DOCUMENT` pour les passages stockés. La dimension doit
rester compatible avec les colonnes vectorielles et les données de l'instance ;
changer un nom de modèle n'est pas une migration de ses vecteurs.

---

## API Endpoints

### GET /api/v1/memories

Liste les mémoires de l'utilisateur authentifié.

**Query Parameters** :
- `category` (optional) : Filtrer par catégorie

**Response** :
```json
{
  "items": [
    {
      "id": "mem_abc123",
      "content": "Déteste les réunions longues",
      "category": "preference",
      "emotional_weight": -5,
      "trigger_topic": "réunion",
      "usage_nuance": "Éviter de proposer des meetings longs",
      "importance": 0.7,
      "created_at": "2025-01-15T10:30:00Z",
      "updated_at": "2025-01-15T10:30:00Z"
    }
  ],
  "total": 15,
  "by_category": {
    "preference": 5,
    "personal": 3,
    "relationship": 4,
    "sensitivity": 3
  },
  "limits": { "...": "les bornes du texte, voir ci-dessous" }
}
```

`limits` porte `content_min_chars`, `content_max_chars`,
`trigger_topic_max_chars` et `usage_nuance_max_chars` : voir
[Les bornes du texte d'une mémoire](#les-bornes-du-texte-dune-mémoire-2026-11-06).
`search_min_chars` et `search_max_chars` sont les bornes des mots de la recherche ci-dessous
(celles de la recherche du chat).

### GET /api/v1/memories/search

Une recherche sur toutes les mémoires à la fois (demande du propriétaire du 2026-12-12,
[ADR-415, amendement du 2026-12-12](../architecture/ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md)) :
règles et directives, faits pérennes, faits ponctuels, historique des échanges et journal de
LIA. Les mots (`q`) sont lus comme toute recherche sur les données de la personne
(`core.sql_search.containing` : casse et accents indifférents, jokers littéraux) ; un souvenir
est trouvé par ce que sa ligne montre (texte, nuance, sujet), une entrée de journal par son
titre ou son contenu, un échange par ses mots (un long texte listé par le morceau qui les
entoure). Chaque partie répond une page de ses résultats, les plus récents d'abord (`limit`),
et leur nombre EXACT ; une partie se lit plus loin seule : `GET /memories/search/{directives|lasting|passing}`,
`/search/exchanges`, `/search/journal`, avec `offset`. Ensemble lu : celui de l'écran (un fait
oublié est dans la trace, pas parmi les souvenirs ; une entrée archivée du journal est rendue et
le dit). Aucun modèle ni vecteur : le coût d'une recherche est celui de ses requêtes.

### PATCH /api/v1/memories/{memory_id}

Modifie une mémoire spécifique. Un champ absent reste inchangé, une chaîne vide
efface `usage_nuance` ou `trigger_topic`, et un texte hors bornes répond 422.

**Body** :
```json
{
  "content": "Nouveau contenu",
  "category": "preference",
  "emotional_weight": -3,
  "trigger_topic": "nouveau trigger",
  "usage_nuance": "Nouvelle nuance",
  "importance": 0.8
}
```

### Durées de vie (ADR-415)

- `GET /api/v1/memories/settings` rend `passing_retention_days`, ses bornes
  (`passing_retention_days_min`, `passing_retention_days_max`), la rétention de la piste
  (`forgotten_retention_days`) et l'état des consignes (`directives` : `count`,
  `total_chars`, `max_chars`, `read_whole`).
- `PATCH /api/v1/memories/settings` écrit `passing_retention_days` : un entier strict,
  borné ; hors bornes, 422.
- `GET /api/v1/memories/forgotten?limit=` rend les faits effacés, du plus récent au plus
  ancien (`forgotten_at`, `restorable_until`), avec leur total exact (ADR-185).
- `POST /api/v1/memories/{memory_id}/restore` remet un fait effacé parmi les actifs ;
  404 quand il n'est pas restaurable.

Chaque mémoire d'une liste porte `fades_at` : l'instant où elle s'effacera si rien ne la
rappelle, `null` pour une mémoire qui dure (épinglée, ou consigne).

### DELETE /api/v1/memories/{memory_id}

Supprime une mémoire spécifique.

### DELETE /api/v1/memories

Supprime toutes les mémoires (RGPD - droit à l'oubli).

### GET /api/v1/memories/export

Exporte toutes les mémoires (RGPD - portabilité) : en CSV par défaut — c'est ce que télécharge l'écran — ou en JSON avec `?format=json`.

### POST /api/v1/memories/import

Ramène dans un compte les mémoires d'un export : le même compte après un effacement, ou un autre. Le fichier est celui qu'écrit l'export, CSV ou JSON ; son format est décidé par son CONTENU, jamais par son nom ni par un type déclaré.

- **Lecture** (`memories/import_file.py`, pure) : chaque entrée est tenue au schéma d'écriture de toute création (`MemoryCreate`). Seuls les champs d'une création sont lus ; l'identifiant, les dates et les compteurs d'usage décrivent la mémoire exportée, celle qu'on importe est neuve. L'épingle est le choix de la personne : elle voyage avec la mémoire, dans les deux sens. Une cellule de texte que l'export CSV avait protégée d'un tableur est relue sans sa marque (`spreadsheet_cell_text`, l'inverse de `spreadsheet_safe_cell`, à côté d'elle) ; un seul texte n'est pas restitué par le CSV, celui qui commençait déjà par une apostrophe suivie d'un signe de formule — le JSON, lui, est sans perte.
- **Ce qui n'est pas importé est compté, jamais tu** (ADR-185) : `already_present` (le compte contient déjà ce contenu, comparé à l'identique), `duplicates` (le fichier le contenait déjà ; le premier lu est gardé), `invalid` (le schéma d'écriture le refuse : un export lit toute ligne quelle que soit sa longueur, une écriture garde sa borne). `total = imported + already_present + duplicates + invalid`.
- **Un fichier refusé l'est en entier** : ce qui n'est pas un export (400), ce qui contient plus de mémoires que `MEMORY_IMPORT_MAX_MEMORIES` (400, le nombre trouvé et la limite nommés) ou dépasse `MEMORY_IMPORT_MAX_FILE_KB` (413, lu par morceaux, refusé avant d'être tenu en mémoire). Les deux bornes sont publiées à l'écran par `MemoryListResponse.limits` (ADR-184).
- **Aussi depuis le chat** (2026-11-14) : l'opération `memories.import` (`agents/application/memory_import.py`, outil `import_lia_memories_tool`, confirmation exacte ADR-339). Le modèle nomme le fichier tel que la discussion l'affiche, jamais par un identifiant : le serveur le cherche parmi les fichiers que la personne a joints DANS cette discussion (`ConversationAttachmentUsage`, téléversement à elle, prêt, non expiré, JSON ou CSV) et en scelle l'identifiant. La proposition montre le nom et les comptes exacts, jamais les mots ; une empreinte du fichier est comparée à la confirmation, puis l'import passe par la même porte que la route.
- **Tout ce qui est neuf, ou rien** (`memories/import_commands.py`) : lecture de ce que le compte contient, vecteurs de ce qui est neuf, puis verrou du compte, relecture (un autre écrivain a pu passer entre-temps) et une seule validation. Aucune transaction n'est ouverte pendant l'appel au fournisseur (ADR-304).
- **Coût** : chaque mémoire neuve est plongée sur la clé de la plateforme, par lots (`prepare_memory_import_embeddings`, `MEMORY_IMPORT_EMBEDDING_BATCH_SIZE` textes par appel, chaque texte distinct une seule fois). La barrière du compte et les deux plafonds d'usage sont interrogés avant CHAQUE appel payant, la dépense est imputée au compte sous une seule identité d'import, et une mémoire que le compte contient déjà ne coûte rien. À la différence d'une création isolée, un appel qui échoue fait échouer l'import : plusieurs centaines de mémoires sans vecteur seraient un import qui a l'air fait et qu'aucune recherche ne retrouve.

Preuves : `tests/unit/domains/memories/test_import_file.py` (aller-retour sur le VRAI exporteur, dans les deux formats), `test_import_embeddings.py`, et `tests/integration/test_memory_management_import.py` sur PostgreSQL.

---

## Flux de Données

### 1. Extraction (Background)

```text
Réponse à une entrée humaine
    → safe_fire_and_forget(extract_memories_background(...))
    → compte actif + consentement + extraction_revision
    → dernier message humain et contexte admissible
    → recherche SQL pour déduplication et appel du slot memory_extraction
    → parsing et actions validées (une épingle n'en retient aucune, ADR-405)
    → embeddings préparés hors verrou d'écriture
    → consentement/révision relus sous verrou du compte
    → MemoryService : écritures SQL + provenance
```

### 2. Injection (Synchrone)

`build_psychological_profile(user_id, query, query_embedding=..., subjects=...)` lit
les souvenirs vivants autorisés proches du message et ceux des personnes que le tour
désigne, les classe et compose le profil psychologique avec leurs nuances d'usage. `compute_emotional_state()` calcule l'état agrégé ; le
texte et cet état suivent ensuite le chemin de réponse. Pour la réponse d'un tour, un juge
de mémoire peut y ajouter des faits qu'aucune recherche n'a servis (`judged=True`, usages
JEV éteints à la livraison). Pour une recherche
active distincte d'une ligne de conversation, `search_memories()` calcule le
vecteur avant d'ouvrir sa session SQL et distingue recherche vide et indisponible.

---

## Optimisations

### 1. Extraction Ciblée

**Avant** : Analyse des 20 derniers messages à chaque réponse
**Après** : Analyse uniquement du **dernier message utilisateur** avec contexte minimal (4 messages)

Bénéfices :
- Moins de contexte et d’appels pour les messages écartés ; le gain dépend du tour
- Évite le retraitement des messages déjà analysés
- Évite les extractions de doublons
- Ignore les messages assistant (pas d'info utilisateur)

### 2. Déduplication Sémantique

L'extracteur réutilise le vecteur du message lorsqu'il est disponible et lit les
souvenirs pertinents via `MemoryRepository.search_by_relevance()`. Les limites
et scores viennent de la configuration. Le modèle reçoit les passages
sélectionnés avec leurs identités ; il ne charge pas tout le compte. La validation
métier conserve l'autorité sur les créations, mises à jour et suppressions.
Ce filtrage réduit le contexte à traiter sans garantir un gain fixe sur chaque tour.

### 3. Prompts Externalisés

**Fichiers** :
- `prompts/v1/memory_extraction_prompt.txt`
- `prompts/v1/memory_extraction_personality_addon.txt`

Bénéfices :
- Modification sans redéploiement
- Versioning des prompts
- Cohérence avec les autres prompts système

---

## Recherche Hybride

Les mémoires utilisent la recherche sémantique multi-vecteurs du dépôt
PostgreSQL ; l'ancien `search_hybrid(store, namespace, ...)` n'est pas une API
actuelle de ce domaine. Le BM25 actif des espaces documentaires appartient aux
RAG Spaces et à leurs propres contrats. Voir [HYBRID_SEARCH.md](HYBRID_SEARCH.md)
pour ce mécanisme distinct et [la recherche active](#2-bis-recherche-active-adr-313)
pour la porte mémoire.

---

## Sécurité et RGPD

### Isolation des Données

- **Propriétaire SQL** : lectures et écritures sont filtrées par `Memory.user_id`, avec contrôle du compte actif et des permissions
- **Authentification** : Tous les endpoints vérifient `current_user`
- **Transport et stockage** : TLS dépend de la configuration de déploiement. Le contenu des souvenirs est du contenu applicatif dans PostgreSQL ; ce n’est pas un coffre à chiffrement de bout en bout. Les clés de connecteurs suivent leur chiffrement propre.

### Fonctions relatives aux données personnelles

| Droit | Implémentation |
|-------|----------------|
| **Accès** | GET /api/v1/memories |
| **Portabilité** | GET /api/v1/memories/export, POST /api/v1/memories/import |
| **Effacement** | DELETE /api/v1/memories |
| **Rectification** | PATCH /api/v1/memories/{id} |

### Directive Comportementale Dynamique (v1.9.3)

Le profil injecté inclut une **directive comportementale dynamique** basée sur l'état émotionnel détecté :

**État DANGER** (au moins une mémoire avec `emotional_weight ≤ -5`) :
- `⛔ DIRECTIVE DE SÉCURITÉ ÉMOTIONNELLE` avec 4 interdictions absolues :
  - Jamais de blague/ironie/sarcasme sur les sujets TRAUMA/NÉGATIF
  - Jamais de référence désinvolte ou banalisante
  - Jamais de minimisation
  - Jamais de projection/comparaison
- Les `usage_nuance` des mémoires sensibles sont formatées en `⚠ OBLIGATION :` (impératif, pas informatif)

**État NEUTRAL/COMFORT** (pas de mémoire sensible activée) :
```
1. Tâche technique → Ignore les émotions, garde le style
2. Tâche conversationnelle → Utilise les leviers pour personnaliser
3. Ne force jamais l'utilisation d'une mémoire non pertinente
```

---

## Métriques

### Prometheus

Les définitions actives appartiennent à
`apps/api/src/infrastructure/observability/`. Les garde-fous partagés peuvent
compter des refus, par exemple `extraction_action_rejected_total` ; l'extracteur
ne publie pas pour autant chaque nombre ou durée sous un nom propre à la mémoire.

Les anciennes propositions `memory_extraction_duration_seconds`,
`memory_extraction_count`, `memory_injection_count`,
`memory_search_latency_seconds` et `emotional_state_distribution` ne sont pas
des séries exportées. Les métriques de l'ancien chemin hybride ont également
disparu avec ce chemin. Vérifier la déclaration et son lecteur avant de bâtir
un panneau Grafana ; un nom simplement présent dans une documentation peut
donner un panneau vide sans erreur.

### Logs Structurés

```python
logger.info(
    "psychological_profile_built",
    user_id=user_id,
    memory_count=len(results),
    categories=list(by_category.keys()),
    emotional_state=emotional_state.value,
)

logger.info(
    "memory_extraction_completed",
    user_id=user_id,
    session_id=session_id,
    extracted_count=len(new_memories),
    stored_count=stored_count,
)

logger.debug(
    "memory_dedup_semantic_search",
    user_id=user_id,
    query_length=len(message_content),
    similar_memories_found=len(existing_texts),
)
```

---

## Dépannage

### Problèmes Courants

#### Aucune mémoire extraite

1. Vérifier `MEMORY_EXTRACTION_ENABLED=true`
2. Vérifier que la conversation a ≥ 1 message utilisateur
3. Consulter les logs pour `memory_extraction_*`
4. Vérifier les logs `extraction_json_parse_failed` pour problèmes de parsing

#### Mémoires non injectées

1. Vérifier le consentement `memory_enabled` du compte actif
2. Vérifier `MEMORY_MIN_SEARCH_SCORE` (trop haut = moins de résultats)
3. Vérifier les lignes `memories` du propriétaire et son consentement courant
4. Utiliser le **Debug Panel > Memory Injection** pour visualiser les mémoires injectées avec leurs scores de similarité, catégories, et poids émotionnels. Affiche aussi les settings actifs (`min_score`, `max_results`) pour faciliter le tuning.
5. Utiliser le **Debug Panel > Memory Detection** pour visualiser les mémoires extraites et stockées en mémoire long-terme depuis le message courant. Affiche les mémoires nouvellement créées (catégorie, poids émotionnel, importance, statut de stockage), les mémoires similaires trouvées lors de la déduplication, et les métadonnées LLM (modèle, tokens).

#### Erreurs de semantic search

1. Vérifier la clé Gemini et les paramètres du service d'embeddings de l'instance
2. Vérifier que pgvector est installé dans PostgreSQL
3. Consulter les logs pour `semantic_search_config_failed`

#### Doublons de mémoires

1. Vérifier que l'extraction n'est pas déclenchée plusieurs fois
2. Consulter `memory_dedup_semantic_search` dans les logs
3. Examiner `memory_dedup_min_score` et `memory_dedup_search_limit` avant de modifier la sélection

### Commandes Utiles

```sql
-- Exemples de diagnostic sur un compte contrôlé ; ne pas publier le contenu.
SELECT id, category, importance, created_at FROM memories WHERE user_id = :user_id;
SELECT category, count(*) FROM memories WHERE user_id = :user_id GROUP BY category;
```

Ces paramètres sont à lier dans le client SQL utilisé. Les références LangMem et
LangGraph ci-dessous décrivent l'origine du design ; la table `memories` et les
services du domaine portent l'implémentation courante.

---

## Références

- [LangMem Official](https://langchain-ai.github.io/langmem/)
- [LangGraph Semantic Search](https://blog.langchain.com/semantic-search-for-langgraph-memory/)
- [Memory Tools API](https://langchain-ai.github.io/langmem/reference/tools/)
- [ADR-013: LangMem Long-Term Memory](../architecture/ADR-013-LangMem-Long-Term-Memory.md)
- [ADR-037: Semantic Memory Store](../architecture/ADR-037-Semantic-Memory-Store.md)
