# Routines : bandeaux de section et discussion cible (« Où elle s'exécute ») — analyse

Date : 2026-12-18. Statut : **analyse**, aucun code métier écrit. Exécution inline, sans sous-agent.
Chaque fait ci-dessous a été lu dans le code ou mesuré (base de dev, lecture seule, agrégats seuls).

---

## 0. Le besoin, tel qu'exprimé puis précisé par le propriétaire

1. Écran de création/modification d'une tâche planifiée (routine) : **chaque titre de section porte un
   bandeau**, pour que les sections se distinguent nettement.
2. **Discussion cible** : nouvelle section « **Où elle s'exécute** », après « Quand elle s'exécute ».
   - On choisit une discussion **existante** (liste) ou on **définit une nouvelle** discussion, **créée à la
     première exécution**.
   - Discussion supprimée entre-temps → **recréée automatiquement**.
   - Discussion renommée entre-temps → **aucun impact** (résilience exigée).
   - **Lancement à la main → la discussion courante** (décision du propriétaire, 18/12, 22 h 37).

Intention métier : donner à une routine un **foyer** (une veille, un suivi, un rapport) au lieu de tout
déverser dans Principale, sans que la vie de la discussion (renommage, suppression) casse la routine.

---

## 1. Synthèse d'alignement fonctionnel et technique

### 1.1 Périmètre cible et valeur

- **Écran** : les 4 à 5 sections du formulaire de routine prennent un bandeau ; une section nouvelle
  « Où elle s'exécute » propose Principale, chaque discussion existante, ou « Nouvelle discussion… » + un nom.
- **Serveur** : une routine mémorise sa discussion **par identité** (survit au renommage et à la
  réinitialisation), **plus le nom** qui permet de la créer ou de la recréer.
- **Exécution** : un passage planifié, une proposition (« proposer d'abord ») et « Tester » depuis les réglages
  s'exécutent dans la discussion de la routine, créée ou recréée au besoin ; un lancement demandé dans le chat
  s'exécute dans la discussion où il est demandé (règle du 14/11 conservée).
- **Assistant** : il crée, modifie et lit ce réglage (règle de parité), sa carte de confirmation le montre.
- Valeur : les résultats d'une routine se rassemblent dans leur propre fil (historique, coût, contexte
  isolés), Principale n'est plus encombrée, et le contexte d'une routine dédiée est plus court donc ses
  exécutions moins chères.

### 1.2 Faits vérifiés dans le code (hypothèse → preuve → verdict)

| # | Hypothèse | Preuve | Verdict |
|---|---|---|---|
| F1 | Aujourd'hui, un passage planifié s'exécute dans Principale | `scheduled_action_executor.py:447` (`origin_target` → `None` sans origine) puis `:585-586` (sélection vide = Principale) ; ADR-378 amendement 2026-11-14 | **Vrai — c'est une décision écrite que la demande modifie** |
| F2 | Un lancement demandé dans le chat revient dans la discussion de la demande | `agents/application/routine_execution.py:105` (`origin=current_origin()`), `:126-134` | Vrai, conservé |
| F3 | « Tester » (réglages) n'a pas d'origine | `scheduled_actions/router.py:327-334` (pas d'`origin`) | Vrai : aujourd'hui → Principale |
| F4 | Une discussion supprimée reste en base mais **perd son titre** | `conversations/lifecycle.py:214-216` (`deleted_at`, titre remplacé par `retired`) ; dev : 114 annexes supprimées sur 115 portent `retired` | **Vrai : la routine doit garder sa propre copie du nom** |
| F5 | Renommage et réinitialisation gardent l'identifiant | `catalogue_service.rename_secondary` (titre seul) ; `lifecycle.py:210-212` (révision + runtime tournent, `id` reste) | Vrai : viser par `id` suffit à la résilience |
| F6 | Une sélection explicite exige l'id ET la révision | `core/conversation_selection.py:24-29`, `catalogue_service._require_revision:60-70` | Vrai : la révision se lit à chaque passage |
| F7 | Une annexe supprimée ou réinitialisée entre résolution et admission fait échouer le tour | `internal_admission.py:48-53` → `require_owned` (404) / `_require_revision` (409) → `out_of_turn_run.py:532-545` (`FAILED`, tentative 0) | Vrai : **course à traiter** (§ 5, R3) |
| F8 | La révision courante d'une annexe vivante a déjà sa porte | `publication_repository.live_annex_revision:172-182` | Vrai : réutiliser |
| F9 | La création d'annexe commite elle-même et compte un « retour d'utilisateur » | `catalogue_service.create_secondary:242-313` (commit, `user_return_rate_total`) ; métrique « Users returning » (`metrics_business.py:96-102`) | Vrai : **extraire un cœur sans commit**, ne pas compter un retour pour une création par routine |
| F10 | La création est coupable par l'instance | `catalogue_service.py:269` (`secondary_conversations_enabled`), publié par `/config` (`routes.py:654`) | Vrai : prévoir le mode dégradé |
| F11 | Les avis de routine savent déjà viser une annexe | `scheduled_action_notices.py:142-195` (`origin`), `:376-433` (`discussion` → push + toast) | Vrai : réutiliser |
| F12 | La proposition « proposer d'abord » part toujours vers Principale, même lancée à la main depuis une annexe | `scheduled_action_notices.py:196-225` (ni origine ni discussion ; lien `?intent=` seul) | **Vrai — écart existant, corrigé au passage** |
| F13 | La création par l'assistant hérite du schéma de l'écran | `routine_create_schemas.py:14-18`, `routine_update_schemas.py:15` ; schémas JSON publiés au modèle (`routine_catalogue.py`) | Vrai : parité quasi gratuite |
| F14 | Un garde-fou force à revoir l'empreinte de configuration quand un champ s'ajoute | `routine_operations.py:33-50` (`_CONFIGURATION_FIELDS` ≠ champs → refus) | Vrai : à mettre à jour sciemment |
| F15 | La carte de confirmation de l'assistant est déclarée champ par champ | `cards/views_routines.py:116+` | Vrai : ajouter le fait « Discussion » |
| F16 | L'export de compte prend la ligne entière | `account_export/builder.py:105` (seuls `webhook_key`/`webhook_secret` retenus) | Vrai : rien à faire, à vérifier par son garde |
| F17 | La suppression de compte efface `conversations` AVANT `scheduled_actions` | `account_deletion_service.py:252` puis `:279` | Vrai : une clé étrangère `ON DELETE SET NULL` est requise (pas `RESTRICT`) |
| F18 | Précédent d'une colonne de domaine visant une discussion | `infrastructure/database/conversation_origin.py:33-45` (FK `SET NULL`, indexée, pas de `CHECK` croisé) | Vrai : imiter |
| F19 | Précédent : la transition de suppression écrit dans la table d'un autre domaine | `infrastructure/discussion_invalidation.py:141-147` (métadonnées de table, aucun import de domaine) | Vrai : imiter pour recopier le nom |
| F20 | L'exécuteur est proche du plafond de taille | mesure (`measure_sloc.code_lines`) : **587** lignes logiques, plafond 600 | **Vrai : la logique nouvelle va dans un module neuf** |
| F21 | Le formulaire n'a aucune fonction de complexité ≥ 15 | `.cc-baseline.json` (fichier absent) | Vrai : le diff des cibles va dans un helper |
| F22 | Le titre de section est un composant partagé, aussi monté par l'éditeur générique | `ui/form-section.tsx` ; `RecurrenceEditor.tsx:94` ; `RoutineWebhookFields.tsx:34` ; garde de généricité (`recurrence/__tests__/genericity-boundary.guard.test.ts`) | Vrai : le bandeau passe par un **contexte** du primitif, l'éditeur générique n'apprend rien |
| F23 | Un bandeau mesuré existe déjà | rail des Réglages `SettingsRail.tsx:68-77` (`bg-primary/15`), paire « primary on primary/15 » mesurée par `design-contrast.guard.test.ts:139-144` ; la boîte de dialogue est sur `--color-background` (`lia-overlays.css:3-8`) | Vrai : même paire, même fond |
| F24 | La validation d'un titre de discussion existe des deux côtés | serveur `catalogue_schemas._TitleGrammar:18-36` ; web `ConversationCreateDialog.tsx:47-57` (`titleError`, non exportée) | Vrai : **réutiliser** (extraire, ne pas réécrire) |
| F25 | Le chat sait ouvrir une discussion et y envoyer une intention | `?conversation=` (`chat-location.ts`), `?intent=` envoyé une fois l'historique de la discussion chargé (`ChatWorkspace.tsx:550-563`, `ready: historySettled`) | Probable par lecture ; **à prouver par un test** (lot 5) |
| F26 | Un toast nomme la discussion d'une notification, ou dit « une autre discussion » s'il ne la connaît pas | `useChatServerSync.ts:236-262` | Vrai : dégradation propre pour une annexe tout juste créée |
| F27 | Aucun cycle d'import nouveau | cycles gelés : `scheduled_actions<->users`, `conversations<->users`, `agents<->conversations` ; `conversations` n'importe pas `scheduled_actions` | Vrai : `scheduled_actions → conversations` est sans cycle |

Mesures sur la base de dev (agrégats) : 6 routines (1 compte ; 4 horaires, 1 condition, 1 webhook, 0
« proposer d'abord ») ; 19 annexes actives, 115 supprimées ; au plus 18 annexes actives par compte ; titre
actif le plus long 46 caractères (plafond 500) ; **3 groupes de titres identiques** parmi les annexes
actives. Base de tests : 242 tests unitaires des routines et du retour en discussion passent (22 h 49).

### 1.3 Arbitrages retenus

| A | Arbitrage | Justification |
|---|---|---|
| A1 | La routine tient sa discussion par **identité** ; le **nom** n'est qu'une copie pour créer ou recréer | F5, F6 : seul l'identifiant survit au renommage et à la réinitialisation |
| A2 | **Aucune recherche par nom à l'exécution** : une routine en attente crée sa discussion, une routine dont la discussion a été supprimée la recrée | 3 groupes de titres en double en dev : un nom n'est pas une identité ; rattacher à l'exécution une annexe homonyme inconnue serait une surprise |
| A3 | Un nom n'est résolu qu'à l'**enregistrement** (formulaire ou carte de l'assistant, donc sous les yeux d'une personne) : une seule discussion porte exactement ce nom → la routine s'y rattache ; aucune → création à la première exécution ; plusieurs → refus « choisis-la dans la liste » | Évite un doublon quand « Nouvelle discussion » reprend un nom existant ; indispensable à l'assistant, qui ne connaît que des noms. Le formulaire l'annonce avant d'enregistrer |
| A4 | **Convergence sans doublon** : la création (première ou après suppression) rattache, dans la même transaction et sous le verrou du compte, toutes les routines qui attendaient le même nom ou visaient la même discussion supprimée | Deux routines échues à la même minute ne créent jamais deux « Veille » |
| A5 | La suppression d'une annexe **recopie son dernier nom** dans les routines qui la visent, dans sa propre transaction, avant que le titre ne soit effacé | F4, F19 : le nom recréé est exactement le dernier, même après un renommage suivi d'une suppression |
| A6 | Lancement à la main : depuis le chat → la discussion de la demande (règle du 14/11, inchangée) ; « Tester » depuis les réglages → **la discussion de la routine** | Décision du propriétaire ; les réglages n'affichent aucune discussion (`chatDiscussionOnScreen` = rien hors du chat), la seule cible lisible est celle de la routine |
| A7 | Ce qui accompagne une exécution (résultat, proposition, avis d'échec ou de pause) va là où l'exécution a eu lieu ; un avis **sans exécution** (plafond d'usage) va dans Principale — **un avis ne crée jamais de discussion**. *Révisé au lot 5 : l'avis de plafond est celui du COMPTE, réclamé une fois par fenêtre quelle que soit la routine qui l'a rencontré ; il n'a donc pas de discussion de routine à suivre.* | « Première exécution » = un passage, une proposition, une condition remplie ; jamais une vérification vide ni un avis |
| A8 | Création coupée par l'instance : l'option « Nouvelle discussion » disparaît ; une routine qui devrait créer ou recréer s'exécute dans Principale, garde sa cible, et sa carte le dit ; journalisé | Règle « un interrupteur retire la capacité, jamais l'enregistrement » ; la coupure est une opération de déploiement, rare et temporaire |
| A9 | Principale = colonnes vides ; l'identifiant de Principale n'est jamais stocké | Principale est permanente et adressée par omission (ADR-378) |
| A10 | Bandeau = la paire déjà mesurée du rail (accent à 15 %), posée par un **contexte** du primitif `FormSection`, activé par ce seul formulaire | F22, F23 ; les rappels (même éditeur de planning) restent inchangés |
| A11 | Carte de la routine (Réglages) et liste des Alertes : une ligne « 💬 nom » quand la routine ne tourne pas dans Principale, avec l'état « créée à la première exécution » / « recréée à la prochaine exécution » | Cohérence de toutes les surfaces ; Principale n'est pas répétée sur chaque carte (carte compacte, arbitrage du 05/08) |
| A12 | Une création par routine compte dans `conversation_created_total`, **pas** dans `user_return_rate_total` ; le journal d'audit l'écrit `created` avec `{"source": "routine", "routine_id"}` | F9 : une routine n'est pas une personne qui revient |
| A13 | Pas d'interrupteur de fonctionnalité nouveau, pas de réglage `.env` | Extension d'un domaine toujours câblé ; la seule capacité optionnelle (créer des annexes) a déjà son interrupteur |

### 1.4 Questions résiduelles bloquantes

Aucune. Quatre arbitrages restent renversables d'un mot : A6 (« Tester » → discussion de la routine), A3
(un nom existant rattache au lieu de dupliquer), A11 (Principale non affichée sur la carte), A8 (pas d'avis
quand la création est coupée).

Une **autorisation** sera demandée au moment de la preuve de bout en bout sur dev : 3 à 4 exécutions réelles
de routine (création, recréation, renommage, proposition), donc une petite dépense de modèle.

---

## 2. Règles fonctionnelles (la spécification)

**Écran** (après le bloc « quand », avant « Exécution ») :

```
[✎  Ce qu'il faut faire        ]   bandeau : fond d'accent 15 %, icône d'accent, titre en gras
[⚡ Quand elle s'exécute        ]
[📅 Quand                       ]   (ou « Ce qu'elle attend », « Adresse et secret »)
[💬 Où elle s'exécute           ]   ← nouvelle section
    Discussion [Principale ▾]   Principale · <annexes, plus récentes d'abord> · Nouvelle discussion…
    Nom [__________]            (si « Nouvelle discussion… »)
    « Elle sera créée à la première exécution. »
    « Lancée à la main depuis le chat, elle répond dans la discussion où tu la lances. »
[▶  Exécution                   ]
```

- R1 — **Défaut** : Principale. Une routine existante ne change pas de comportement.
- R2 — **Discussion existante** : la routine s'y exécute tant qu'elle existe, quel que soit son nom.
- R3 — **Nouvelle discussion** : un nom valide (mêmes règles que la création d'une discussion : visible,
  ≤ 500 caractères). Si une discussion porte déjà exactement ce nom, le formulaire le dit (« la routine s'y
  exécutera ») et la routine s'y rattache à l'enregistrement. Sinon la discussion est créée à la première
  exécution.
- R4 — **Supprimée** : à la prochaine exécution, la discussion est recréée sous son **dernier** nom, une seule
  fois pour toutes les routines qui la visaient. Le formulaire et la carte affichent « Veille (supprimée —
  recréée à la prochaine exécution) ».
- R5 — **Renommée** ou **réinitialisée** : aucun effet ; l'écran affiche le nom courant.
- R6 — **Lancement à la main** : demandé dans le chat → la discussion de la demande ; « Tester » (Réglages, y
  compris dans un panneau du Monde) → la discussion de la routine.
- R7 — **Proposer d'abord** : la proposition est rangée dans la discussion de la routine (créée au besoin), et
  son lien « Lancer maintenant » ouvre cette discussion et y exécute la demande. Lancée à la main depuis le
  chat, la proposition va dans la discussion de la demande (écart F12 corrigé).
- R8 — **Avis** : voir A7. Le coût de l'exécution s'affiche dans le badge de la discussion où elle a eu lieu.
- R9 — **Création coupée par l'instance** : voir A8 ; le formulaire n'offre plus « Nouvelle discussion… » et
  signale qu'une routine en attente s'exécute dans Principale « jusqu'à ce que la création soit rétablie ».
- R10 — **Dupliquer** une routine reprend sa discussion ; un modèle de routine part de Principale.
- R11 — **Assistant** : il nomme la discussion (ou rien pour Principale) ; la carte de confirmation dit
  « Discussion : Veille » et, le cas échéant, « créée à la première exécution » ; plusieurs discussions du
  même nom → l'assistant reçoit un refus typé et demande laquelle.

---

## 3. Conception technique

### 3.1 Données (migration Alembic, une tête)

Table `scheduled_actions`, deux colonnes nullables, commentaires SQL recopiés mot pour mot dans le modèle
(contrôle de rejouabilité) :

- `target_conversation_id UUID NULL REFERENCES conversations(id) ON DELETE SET NULL`, **indexée** (la FK
  `SET NULL` et la recopie du nom à la suppression la lisent).
- `target_conversation_title VARCHAR(500) NULL` (`CONVERSATION_TITLE_MAX_LENGTH`).
- `CHECK (target_conversation_id IS NULL OR target_conversation_title IS NOT NULL)` : une seule colonne est
  touchée par l'action de la FK, qui satisfait le `CHECK` (règle ADR-276 respectée ; preuve par un vrai
  `DELETE` sur PostgreSQL).
- États : `(NULL, NULL)` Principale · `(NULL, nom)` à créer · `(id vivant, nom)` liée · `(id supprimé, nom)` à
  recréer.
- Modèle : `relationship("Conversation", viewonly=True, lazy="selectin")` pour que la réponse lise l'état et
  le nom courant sans requête N+1 (une requête `IN` par liste ; au plus 20 routines par compte).

### 3.2 Contrat d'API

- `ScheduledActionCreate` / `ScheduledActionUpdate` : `target_conversation_id: UUID | None`,
  `target_conversation_title: str | None` (grammaire de titre partagée, voir 3.3). Descriptions en anglais
  technique (lues par le modèle de l'assistant).
- Mise à jour **par paire** : si l'une des deux clés est présente, la paire entière est remplacée (clé absente =
  `null`) ; les deux à `null` = retour à Principale ; aucune clé = inchangé.
- Réponse (`ScheduledActionResponse`) : un objet calculé
  `target_discussion: {state: "main" | "live" | "to_create" | "to_recreate", id: UUID | null, title: str | null}`
  (nom courant si vivante, nom gardé sinon). Il sert l'écran, la liste des Alertes et le lecteur de l'assistant.
- Refus typés (codes stables, messages en 6 langues via `APIMessages`) : `routine_discussion_unavailable`
  (id inconnu, d'un autre compte, supprimé ou Principale), `routine_discussion_ambiguous` (plusieurs
  discussions de ce nom).

### 3.3 La porte d'enregistrement

- Nouveau module `domains/scheduled_actions/discussion_choice.py` : `choose_discussion(db, owner, id, title)`
  → colonnes à écrire ou refus typé. Lit les annexes vivantes du compte (même prédicat que le catalogue), sans
  verrou ni transaction longue.
- Appelée par `ScheduledActionService.create` et `.update` (formulaire **et** assistant : une seule porte).
- Grammaire du titre : la normalisation et la validation de `_TitleGrammar` deviennent une fonction publique
  de `conversations` réutilisée par les deux schémas (une seule règle).

### 3.4 La suppression garde le nom

- `infrastructure/routine_discussion_names.py` (sur le modèle de `discussion_invalidation.py`, métadonnées de
  table, aucun import du domaine routines) : `UPDATE scheduled_actions SET target_conversation_title = :titre
  WHERE user_id = :compte AND target_conversation_id = :annexe`.
- Appelé dans `ConversationLifecycle._apply`, branche suppression, **avant** l'effacement du titre, dans la
  même transaction. Ordre des verrous inchangé : compte → discussion → lignes de routine (le même ordre que
  partout ailleurs, voir R7 du § 5).

### 3.5 La résolution à l'exécution

- Nouveau module `infrastructure/scheduler/routine_discussion.py` :
  - `routine_target(db, action, language) -> ReturnTarget | None`, dans une **transaction courte à elle** :
    verrou du compte (`CONVERSATION_OWNER_LOCK_SCOPE`), relecture fraîche de la paire de la routine, puis :
    liée et vivante → `(id, révision courante)` via `live_annex_revision` ; à créer ou à recréer → création de
    l'annexe par le cœur sans commit du catalogue, puis rattachement conditionnel de toutes les routines du
    compte concernées (A4), commit ; création coupée → `None` (Principale), journalisé.
  - La relance unique après une course (F7) : si le tour échoue à la tentative 0 **et** que la révision vivante
    n'est plus celle transmise (lecture d'état, jamais du texte d'une erreur), nouvelle résolution puis une
    seule relance. Aucun tour n'a démarré : rien n'est rejoué.
- `ConversationCatalogueService` : le corps de `create_secondary` devient un cœur sans commit
  (`_insert_secondary`) partagé par la route HTTP (reçu, interrupteur, métriques inchangés) et la résolution.
  Le cœur assure Principale (comme aujourd'hui) et écrit l'audit `created`.
- Exécuteur (≈ 10 lignes logiques, budget 587 → 597 / 600) : dans `_serve_tick`, après la porte de condition
  et seulement sans origine, `tick.target = await routine_target(...)` ; `_run_pipeline` passe par la relance
  unique ; `tell_tick_end` et la proposition reçoivent la cible. **Si la mesure dépasse 595**, la porte de
  condition (`_ConditionGate`, `_condition_gate`, `_daily_cap_reached`, ≈ 70 lignes) est d'abord extraite dans
  son module : on extrait, on ne relève jamais le plafond.
- Proposition : `send_approval_notification` reçoit l'origine (discussion d'exécution) ; son lien devient
  `…/dashboard/chat?conversation=<id>&intent=<…>` quand la discussion n'est pas Principale.
- Avis sans exécution (plafond) : cible lue sans écriture (`live_annex_revision`), Principale sinon.

### 3.6 Assistant (parité)

- Les deux champs arrivent par héritage dans `RoutineCreateRequest` / `RoutineUpdateChanges` et dans les
  schémas JSON des outils `create_lia_routine_tool` / `update_lia_routine_tool` ; leurs descriptions disent la
  règle (nom ou rien ; plusieurs → refus ; créée à la première exécution).
- `_CONFIGURATION_FIELDS` (empreinte) inclut la paire : un brouillon préparé avant un rattachement par
  l'exécuteur devient périmé et redemandé (sûr par défaut, rare).
- `cards/views_routines.py` : un fait « Discussion » (libellé `card.label.discussion` en 6 langues, mot de
  Principale, note « créée à la première exécution ») sur les cartes de création, de modification et de
  lancement ; la préparation résout le nom en lecture pour que la carte dise « existante » ou « nouvelle ».
- Lecteur `get_lia_routines_tool` : `target_discussion` dans chaque routine.

### 3.7 Écran (web)

- `ui/form-section.tsx` : un contexte d'apparence (`band`) ; le formulaire de routine l'active autour de son
  corps ; l'éditeur de planning et les champs webhook l'héritent sans le savoir.
- `components/settings/RoutineDiscussionField.tsx` : la section, le `Select` (même primitif que
  « Déclenchement »), le champ du nom (validation partagée extraite de `ConversationCreateDialog` vers
  `lib/discussion-title.ts`), les indications (nouvelle, nom existant, recréation, lancement à la main,
  création coupée).
- `hooks/useDiscussionChoices.ts` : le catalogue entier (pages de `page_max_limit` jusqu'au total exact),
  relu à l'ouverture du formulaire, jamais démonté pendant une relecture.
- `ScheduledActionsSettings.tsx` : `FormState` (choix, id, nom), lecture d'une routine (états vivante / à
  créer / à recréer), charges utiles de création et de modification par paire dans un helper (complexité
  < 15), message d'erreur des refus typés, ligne sur la carte.
- `components/notifications/ScheduledActionsList.tsx` : la même ligne.
- Types `hooks/useScheduledActions.ts` ; 6 langues (`scheduled_actions.section_where`,
  `scheduled_actions.discussion.*`) ; mot de Principale : `chat.discussions.main`.

### 3.8 Documentation

ADR-378 (amendement du 18/12 : une routine nomme sa discussion), `docs/technical/SECONDARY_CONVERSATIONS.md`,
`docs/technical/SCHEDULED_ACTIONS.md`, `docs/knowledge/02_chat.md` (« Main receives … scheduled routine
results » devient faux) et `10_scheduled_actions.md`, FAQ en 6 langues (`chat.q1` corrigée, une question
nouvelle dans `scheduled_actions`), une ligne dans `.claude/rules/areas/routines.md` puis `task
docs:sync-agents`, cartes vivantes si l'amendement les touche (`task docs:maps`). Les journaux de version ne
sont jamais réécrits.

---

## 4. Cartographie des impacts

| Couche | Direct | Indirect |
|---|---|---|
| Base | 2 colonnes, FK `SET NULL` indexée, `CHECK` | suppression de compte (FK déclenchée avant l'effacement des routines : sans erreur), export (colonnes exportées, nom compris) |
| Domaine routines | schémas, service (porte d'enregistrement), réponse calculée | lecteur de l'assistant, liste des Alertes |
| Discussions | cœur de création sans commit, recopie du nom à la suppression | route HTTP de création (comportement identique), audit |
| Exécution | résolution, relance unique, proposition, avis | facture de l'exécution dans le badge de l'annexe (`run_bills`), signal de synchronisation du chat |
| Assistant | descriptions d'outils, empreinte, cartes, aperçu | catalogue d'outils (jetons), brouillons périmés plus souvent après rattachement |
| Web | bandeau, section, carte, Alertes | rappels (même éditeur : inchangés grâce au contexte), toast « dans une autre discussion » pour une annexe neuve |
| LLM | aucun appel nouveau | contexte des exécutions : celui de l'annexe (souvent plus court que Principale) |
| Proactivité | aucune | l'ouverture proactive lit les échanges récents de Principale : les résultats d'une routine logée ailleurs n'y figurent plus (isolement voulu par ADR-378) |

---

## 5. Matrice des risques

| R | Risque | Prob. | Impact | Mitigation | Preuve |
|---|---|---|---|---|---|
| R1 | Deux routines créent deux fois la même discussion | moyenne | doublon visible | A4 : verrou du compte + relecture fraîche + rattachement conditionnel dans la même transaction | test PostgreSQL à deux sessions concurrentes |
| R2 | Recréation sous un ancien nom après renommage puis suppression | faible | nom inattendu | A5 : recopie du dernier nom dans la transaction de suppression | test PostgreSQL renommer → supprimer → exécuter |
| R3 | Suppression ou réinitialisation entre résolution et admission → échec compté et avis d'échec | faible | faux échec | relance unique sur constat d'état (révision changée) | test simulant la course |
| R4 | Interblocage verrou du compte / lignes de routine | faible | transaction tuée | un seul ordre partout : compte → discussion → routines ; la proposition prend déjà le verrou du compte avant la ligne de routine ; les règlements ne demandent jamais le verrou du compte | revue des chemins + test concurrent ; `lock_timeout` borne de toute façon |
| R5 | Plafond de 600 lignes logiques de l'exécuteur | élevée | porte rouge | module neuf ; extraction de la porte de condition si > 595 | `test_file_size_ratchet_guard.py` |
| R6 | Métrique de rétention faussée par les créations automatiques | certaine si rien n'est fait | métier | A12 | test unitaire du cœur |
| R7 | Brouillon de l'assistant périmé après un rattachement | faible | redemande | voulu (sûr par défaut) | test d'empreinte |
| R8 | Lien de proposition vers une annexe supprimée entre l'envoi et le clic | faible | demande perdue | vérifier que le chat repli sur Principale garde l'intention ; sinon conserver `?intent=` au repli | test vitest + parcours |
| R9 | Titre de discussion (mots de la personne) dans un journal | moyenne | fuite de vie privée | aucun titre au-dessus de DEBUG ; identifiants et états seulement | `test_log_content_guard.py` |
| R10 | Régression des rappels (éditeur partagé) | faible | visuel | contexte par défaut = apparence actuelle | test du primitif + capture du rappel |
| R11 | Noms très longs (500) dans la liste au téléphone | moyenne | débordement | troncature du déclencheur, retour à la ligne dans la liste, nom complet lisible | captures 320 / 390 |
| R12 | Arbre partagé : modifications non commitées d'une autre session sur `scheduled_actions/repository.py` et les 6 locales | certaine | écrasement | éditions additives, relecture juste avant chaque écriture | revue du diff |
| R13 | Interrupteur de création coupé | rare | routine dans Principale | A8, ligne d'état sur la carte | test unitaire + PostgreSQL |
| R14 | Doublon assumé : une personne crée elle-même « Veille » entre l'enregistrement et la première exécution | rare | deux « Veille » | conséquence de A2, documentée ; le formulaire prévient à l'enregistrement | — |

---

## 6. Piliers transverses

**LLM, coûts, quotas.** Aucun appel de modèle nouveau : créer une discussion n'en coûte aucun (ADR-378, titre
fourni, jamais de titre automatique). Jetons : deux champs décrits dans les schémas des outils de création et
de modification, estimés à 150-200 jetons quand les deux sont liés au tour, **mesurés au lot 6** avant/après
sur le JSON des manifestes ; la mise à jour des descriptions invalide une fois le cache de prompt du
catalogue. Les exécutions gardent les deux plafonds (compte, instance), la même politique de relance et le
même chemin de facturation ; leur coût s'affiche dans la discussion où elles ont eu lieu. Le mode plateforme
sans clé de la personne est inchangé (même chemin LLM). La création côté serveur ne passe pas par le limiteur
HTTP : bornée par les passages des routines (20 au plus par compte), une création par suppression au plus.

**Registres et mémoire.** Registres de décisions, d'actes et de consultations : inchangés (mêmes chemins,
lignes rattachées aux messages de l'annexe). Mémoire, journal et psyché : mêmes consentements et mêmes
portes, quelle que soit la discussion (ADR-378). Historique des échanges (ADR-416) et recherche (ADR-417) :
toutes discussions. État LangGraph : aucune clé nouvelle ; la sélection est passée à l'admission.
Conséquence voulue : ce qu'une routine dit dans son annexe n'entre pas dans le contexte des tours de
Principale (isolement), seulement par la recherche sur demande.

**Front, ergonomie, mobile, accessibilité.** Même dialogue (défilement interne, `dvh`), bandeau en paire
mesurée (clair, sombre, OLED), `fieldset`/`legend` conservés, liste nommée par son libellé, champ du nom
décrit par son indication, erreur annoncée (`role="alert"`), aucun focus déplacé vers un champ de saisie,
champs ≥ 16 px au toucher (règle globale), 6 langues en parité stricte.

---

## 7. Plan de test directeur (TDD)

| Niveau | Fichier (nouveau ou étendu) | Ce qu'il prouve |
|---|---|---|
| TU schémas | `tests/unit/domains/scheduled_actions/test_schemas.py` | paire, grammaire du titre, relecture d'une ligne stockée dans les 4 états |
| TU porte d'enregistrement | `…/test_discussion_choice.py` | id vivant / étranger / supprimé / Principale ; nom unique, absent, en double |
| TU service | `…/test_service.py` | création et modification par paire, inchangé quand absent |
| TU réponse | `…/test_schemas.py` | `target_discussion` pour chaque état |
| TU exécuteur | `tests/unit/infrastructure/scheduler/test_scheduled_action_executor.py` | origine du chat prioritaire ; sans origine → cible ; proposition et avis vers la discussion d'exécution ; avis sans exécution sans création ; relance unique |
| TU avis | `…/test_scheduled_action_notices.py` | lien `?conversation=&intent=` ; origine transmise |
| TU assistant | `tests/unit/domains/agents/application/…` | empreinte (garde-fou), carte « Discussion », aperçu, schéma publié |
| TU métriques | `tests/unit/domains/conversations/…` | création par routine : `conversation_created_total` oui, `user_return_rate_total` non |
| Intégration PostgreSQL | `tests/integration/domains/scheduled_actions/test_routine_discussion_pg.py` | première exécution crée une fois ; deux sessions concurrentes → une création ; supprimer → recréer sous le dernier nom et rattacher toutes les routines ; renommer → aucun effet ; réinitialiser → aucun échec ; interrupteur coupé → Principale, cible gardée ; FK `SET NULL` + `CHECK` sur un vrai `DELETE` ; suppression de compte sans erreur |
| Intégration PostgreSQL | `tests/integration/domains/conversations/…` | la suppression recopie le nom dans sa transaction ; une autre personne n'est pas touchée |
| Migration | `task db:migrate:replay-check` | montée, descente, comparaison structurelle, commentaires |
| Front unitaire | `RoutineDiscussionField.test.tsx`, `ScheduledActionsSettings.test.tsx`, `form-section.test.tsx` | options, états, indications, charges utiles, erreurs typées, clavier, contexte du bandeau (défaut inchangé) |
| Front unitaire | `lib/__tests__/discussion-title.test.ts` | règle partagée identique à l'ancienne (`ConversationCreateDialog` inchangé) |
| Parcours e2e | `e2e/smoke/routine-discussion.spec.ts` | créer avec une nouvelle discussion ; modifier une routine dont la discussion est supprimée ; analyse axe du dialogue ouvert |
| Parcours e2e | lien de proposition | `?conversation=&intent=` envoie dans l'annexe ; annexe supprimée → repli sans perte (R8) |
| Captures | navigateur réel | dialogue et carte en clair, sombre, OLED ; 320, 390, bureau ; nom long |

Simulations et cas limites à éprouver **avant** d'écrire le code concerné : la course de R3 (supprimer entre
résolution et admission, sur PostgreSQL) ; deux passages concurrents (R1) ; renommer puis supprimer (R2) ; le
lien de proposition vers une annexe supprimée (R8) ; la FK et le `CHECK` sur un vrai `DELETE` ; un nom de
500 caractères au téléphone (R11) ; une routine « proposer d'abord » lancée à la main depuis une annexe (F12).

---

## 8. Plan d'actions séquencé

Chaque lot : tests d'abord, puis le code, puis ses portes ciblées. Les portes lourdes une fois à la fin.

1. **Lot 1 — Bandeaux** (indépendant) : contexte de `FormSection`, activation dans le dialogue, tests du
   primitif, captures du dialogue et d'un rappel.
2. **Lot 2 — Données** : migration, modèle, relation, `CHECK`, tests PostgreSQL de la FK et de la rejouabilité.
3. **Lot 3 — Contrat et porte d'enregistrement** : grammaire de titre partagée, schémas, `discussion_choice`,
   service, refus typés (6 langues), réponse calculée, empreinte de l'assistant.
4. **Lot 4 — Suppression** : recopie du nom dans la transaction de suppression, test PostgreSQL.
5. **Lot 5 — Exécution** : cœur de création sans commit, `routine_discussion.py`, branchement de l'exécuteur
   (mesure de taille avant/après), proposition, avis, relance unique ; tests unitaires et PostgreSQL (dont
   concurrence et course).
6. **Lot 6 — Écran** : `useDiscussionChoices`, `RoutineDiscussionField`, formulaire, carte, Alertes, règle de
   titre extraite, 6 langues, tests, parcours e2e, captures.
7. **Lot 7 — Assistant** : descriptions, cartes (6 langues), aperçu, lecteur ; mesure des jetons.
8. **Lot 8 — Documentation** : amendement d'ADR-378 (skill `lia-adr`), docs techniques, corpus d'aide, FAQ
   6 langues, règle de zone, miroirs.
9. **Lot 9 — Portes et preuve** : `task lint`, `task test:backend:unit:fast`, intégration ciblée,
   `task test:frontend`, `task test:frontend:coverage`, cliquets du web, `task db:migrate:replay-check`,
   couverture du diff ; preuve de bout en bout sur dev (avec l'autorisation de dépense) ; revue adversariale à
   froid, fichier par fichier.

Cliquets : aucun relevé. Taille des fichiers Python sous 600 ; aucune fonction web de complexité ≥ 15 ;
`a11y`, `react-hooks`, double assertion et couverture inchangés ou meilleurs.

---

## 9. Auto-évaluation

| Critère | Réponse |
|---|---|
| Analyse complète, robuste, sans zone de flou bloquante ? | Oui pour la conception. Trois points restent à **prouver** (non à décider) et sont placés en tête de leurs lots : F25 (l'intention part dans l'annexe nommée), R8 (repli sans perte), R4 (ordre des verrous, par le test concurrent). |
| Hypothèses confrontées au code réel ? | Oui : 27 faits avec leur emplacement, mesures de dev, 242 tests de base exécutés. |
| Jetons, coûts, registres et mobile cadrés ? | Oui (§ 6) ; le chiffre des jetons est une estimation, mesurée au lot 7. |
| Plans assez précis pour démarrer ? | Oui : fichiers, tests, ordre et portes par lot. |

---

## 10. Journal d'exécution (19/12)

- **Lots 1 à 8 faits**, non commités ; migration `1f6c3e8a9b27` EN DEV (appliquée dans `lia-api-dev`).
- **Défaut trouvé au lot 7 par le test d'intégration** (introduit au lot 3) : l'empreinte d'une routine
  (`routine_operations.routine_snapshot`) passait l'identité de la discussion (un UUID) à un validateur de
  valeurs JSON ; toute commande de l'assistant (pause, modification, suppression, lancement) sur une routine
  tenant une discussion annexe échouait, dite « configuration invalide ». Corrigé (`to_jsonable_python`),
  couvert par deux tests et un mutant tué.
- **Relation morte retirée** : `ScheduledAction.target_conversation` (`lazy="selectin"`) aurait coûté une
  requête de plus à CHAQUE chargement de routines, scrutin du scheduler compris ; `describe` lit en une
  requête par liste.
- **Mesure des jetons** (lot 7, o200k_base) : +175 jetons au schéma de `create_lia_routine_tool`, +169 à
  celui de `update_lia_routine_tool` (+218 et +212 après le classement sémantique du lot 9), environ +50 aux
  descriptions des manifestes ; payés seulement quand ces outils sont proposés au tour.
- **Parcours navigateur** (`e2e/smoke/routine-discussion.spec.ts`) : ordre des sections et bandeaux, refus
  d'un nom ambigu, axe, corps du POST, 320 px sans débordement, carte, lien d'une proposition ouvert dans la
  discussion de la routine ; captures clair, sombre, OLED.
- **Revue à froid du lot 9** : (1) le rappel « liste tronquée » passait `count` à une phrase qui attend
  `{{limit}}` — le nombre disparaissait ; vu par un test au vrai catalogue français, le bouchon global
  renvoyant les clés ; (2) une routine DUPLIQUÉE dont la discussion n'est pas dans la page lue montrait
  une option vide (le nom ne venait que de la routine modifiée) : le choix porte désormais le nom servi ;
  (3) complexité du champ (22) découpée en trois parties sous le cliquet ; (4) champs neufs classés pour
  `semantic:check` (`routine_control` / `routine_description`, aucune dette nouvelle) — +43 jetons par
  schéma, d'où +218 et +212 au total ; (5) le journal de modification d'une routine listait ses champs
  sous une forme que la garde des journaux ne sait pas prouver être des NOMS (`[*edit.values, *target]`) :
  rendue explicite (`.keys()`), la forme d'origine ; (6) le nombre de questions de la FAQ cité par le
  README et GETTING_STARTED réaligné (`task release:sync-counts`).
- **Reste** : preuve de bout en bout sur dev (exécutions réelles, payantes) — soumise à l'accord du
  propriétaire sur la dépense.
