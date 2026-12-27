# ADR-133 : Coulisses par message — la trace d'exécution survit à la réponse (Lot 2 P2-V1)

**Statut** : Accepté — implémenté. V1 frontend session-only (preuve runtime dev) ;
V2 persistance `message_metadata` livrée 2026-07-22 (backend + hydratation, preuve
runtime dev + navigateur — voir Périmètre).
**Date** : 2026-07-18
**Contexte produit** : P2 du chantier « UX cœur conversationnel » (specs 2026-07-18), suit [ADR-132](ADR-132-HITL-Approval-Cards.md).

## Contexte

Pendant l'exécution, le chat affiche les étapes agentiques (`execution_step` :
router → planner → validator → outils…) et le raisonnement en direct (💭)
dans une bulle de progression. **Ces éléments sont effacés en bloc au premier
token de réponse** (`handleToken` vide `executionStepsRef`/`reasoningBufRef`) —
comportement documenté comme volontaire (« the whole block is ephemeral »,
`ReasoningScroll.tsx`). Après coup, il ne reste que tokens/coût.

Conséquence : l'utilisateur non-admin n'a **aucun moyen** de savoir ce que LIA
a réellement fait — quels outils, combien d'étapes, quelle durée — alors que
l'éthique produit affiche déjà le coût au centime et que la landing vend la
visibilité des coulisses. Le seul substitut (panneau debug) est admin-only et
desktop-only.

## Décision

Renverser l'éphémère : **capturer la trace et l'attacher au message** au lieu
de la détruire.

- **Accumulateurs parallèles flip-survivants** : deux refs de handler
  (`traceStepsRef`, `traceReasoningRef`) accumulent en parallèle des refs
  éphémères existantes mais **ne sont PAS vidés au flip progress→answer**. Ils
  vivent du début du tour (`router_decision` / nouvel envoi les ré-initialisent)
  jusqu'au `done`. C'est le mécanisme précis qui fait survivre le record.
- **Steps structurés, pas des strings** : `{ emoji, label, category }` où le
  label réutilise les mêmes traductions `execution.steps.<i18n_key>` que la
  bulle live (déjà i18n ×6), donc la trace conservée correspond à ce que
  l'utilisateur a vu. `category` (system/agent/tool/context) vient du metadata.
- **Attache au `done`** : `TRACE_ATTACH` attache `{ steps, reasoning,
  durationMs }` au message (durée depuis le `done` metadata). No-op quand aucun
  step n'a été capturé (une réponse pure-conversation n'affiche pas de
  disclosure vide). Fonctionne dans les deux modes : `content_replacement`
  (ReAct/HTML) crée le message sous le même id sans toucher aux refs de trace.
- **Cap** : `MAX_TRACE_STEPS = 100` (la queue est conservée) — un FOR_EACH sur
  des centaines d'items ne fait pas gonfler l'état/DOM.
- **Rendu** : `ExecutionTraceDisclosure` — ligne repliée « ⚙ N étapes · X s »
  sous la bulle, dépliable vers les steps groupés par catégorie + le bloc
  raisonnement. Sans dépendance, monté paresseusement (le contenu déplié n'est
  dans le DOM que quand ouvert). i18n `chat.trace.*` ×6.

## Périmètre

- **V1 (livré)** : session-only. La trace vit dans l'état React du tour ; un
  rechargement d'historique ne la reconstruit pas.
- **V2 (livré 2026-07-22, chantier Quick Wins UX Lot 1)** : persistance dans
  `message_metadata` à l'archivage. Capture serveur miroir de l'accumulateur
  frontend — module `services/streaming/trace_capture.py` : reset + seed
  routeur sur `router_decision`, dédup par `i18n_key` par tour (une occurrence
  par clé, comme l'early-return `emittedStepKeysRef` du live), exclusion
  `reasoning`/`tool_error`, cap queue-conservée settings-driven
  (`EXECUTION_TRACE_PERSIST_MAX_STEPS`). Garde PII **structurelle** : la forme
  persistée est `{emoji, i18n_key, category}` — ni `detail` ni raisonnement
  n'ont de slot (la trace rechargée n'a pas de bloc 💭, assumé). Attache
  branch-free à l'archive (`with_persisted_trace`, à côté de
  `with_persisted_widgets`, clé `FIELD_EXECUTION_TRACE` + `duration_ms`).
  Hydratation : `lib/execution-trace-hydration.ts` re-résout les libellés
  depuis les clés (`toUiMessage`) — même type `ExecutionTrace`, même
  `ExecutionTraceDisclosure`, zéro changement de rendu. Tests : 16 unitaires
  capture/attache (reset, dédup, cap, PII), 10 hydratation (malformés,
  catégories, cap), round-trip des champs sérialisés couvert par les deux.
- **Différé** : éventuel step-par-outil en ReAct si la granularité par nœud
  s'avère trop grossière à l'usage.
- **Hors périmètre** : la trace sur une carte HITL (la carte est le focus
  visuel là ; le prochain `router_decision` de reprise ré-initialise les refs).

## Conséquences

- La confiance par la preuve, dans le produit et plus seulement le marketing ;
  et un outil de diagnostic quotidien (« pourquoi cette réponse a pris 40 s »)
  lisible dans la bulle au lieu de Grafana.
- **Renversement assumé** d'un choix explicite : l'éphémère devient
  persistant-au-message, globalement, sans réglage supplémentaire. Les tests
  qui vérifiaient l'effacement au flip restent valides (les refs *live* sont
  toujours vidées — seuls les refs *trace* survivent).
- Changement purement frontend : aucun contrat SSE modifié (les steps portaient
  déjà emoji/i18n_key/category), aucun backend touché.

## Preuves

- Reducer `TRACE_ATTACH` : 5 tests (attache par id, no-op id inconnu, remplace
  une trace antérieure, cap+queue, isolation des autres slices).
- Handlers : 2 tests prouvant le cœur — les steps survivent au flip (les refs
  live sont vidées, les refs trace non) et s'attachent au `done` ; skip quand
  aucun step (pure conversation).
- Composant : 6 tests (rien sans trace/steps, résumé replié, dépli, bloc
  raisonnement, durée optionnelle) — oracles rôle/nom.
- Suite frontend complète 1 357 verts ; tsc clean ; eslint clean ; ratchets
  a11y/react-hooks/CC tenus. Parité i18n ×6 vérifiée.
- Runtime dev : trace visible et dépliable après une requête météo réelle.

## Amendement 2026-10-24 — ce que chaque étape a fait

Demande du propriétaire : montrer sur les étapes intermédiaires des quantités, des réussites
et des échecs — jamais les noms des éléments consultés.

**Constat.** Un outil n'était émis qu'à l'état `started` : en ReAct, un outil appelé trois
fois n'apparaissait qu'une fois (déduplication par `i18n_key`) et un appel échoué se lisait
comme un appel en cours ; en pipeline, les outils n'apparaissaient qu'après l'orchestrateur,
toujours `started`.

**Décision.** Chaque étape d'outil porte un statut fermé (`started`, `completed`, `failed`) et
des ENTIERS sous `outcome` (`calls`, `found`, `shown`, `failed`), jamais de mots — la trace est
persistée avec le message.

- **ReAct** : `started` quand le modèle demande l'appel (`react_call_model`), `completed` ou
  `failed` à son retour (`react_execute_tools`), les deux sous `step_key` (l'id de l'appel). Le
  `ToolMessage` porte `items_found` / `items_shown` — le total et la part montrée au modèle par le
  bloc de données d'ADR-286, que `react_call_execution` écrit à côté du code d'échec.
- **Pipeline** : à la fin de l'orchestrateur, UNE étape par outil du plan qui a tourné, ses appels
  additionnés à partir des `completed_steps` que l'orchestrateur écrit déjà (vérification
  d'entrée : aucun coût supplémentaire). Un FOR_EACH se compte par ses ITEMS (`step_2_item_0`…) :
  le plan de l'état garde l'étape non dépliée et l'exécuteur réécrit la fusion des items sous son
  id — lue comme un appel, une boucle de dix items affichait ×1 et perdait tout échec partiel. Le
  format de cet id est désormais déclaré une seule fois (`ExecutionStep.item_step_id`,
  `FOR_EACH_ITEM_INFIX` dans `plan_schemas`), lu par l'expansion, `plan_blockers` et la préparation
  HITL du FOR_EACH ; `diagnostics/failure_context` le réécrit encore (autre domaine, laissé tel
  quel). Une branche non prise, une boucle vide, n'apparaissent pas ; sans résultats, l'affichage
  d'avant.
- **Une ligne par libellé**, additionnée par la même règle côté client (ligne en direct,
  `lib/execution-outcome.ts`) et côté serveur (trace persistée, `trace_capture._Tally`) : un appel
  compté une fois par sa clé, son dernier résultat gardé ; un total de pipeline pris tel quel.
  S'affichent : ×N au-delà d'un appel, les résultats, les « lus » quand ils sont moins nombreux
  que les trouvés, les échecs. Le libellé perd alors son ellipse finale (« Récupération des
  e-mails… — 12 résultats » se lisait comme encore en cours) : `settledLabel`, une seule règle
  pour la ligne en direct et le panneau.
- **Garde PII** : seuls des entiers non négatifs aux noms connus atteignent le stockage, et seuls
  ceux-là sont relus à l'hydratation.
- **Ligne en direct** : le premier jeton de la réponse et une question HITL REMPLACENT les lignes
  mais gardent les comptes (la trace continue d'apprendre) ; une ligne n'est donc réécrite que
  dans le tableau où elle a été écrite, jamais à son ancien index dans le nouveau.

`streaming/tool_step_outcomes.py` porte l'émission (sortie de `streaming/service.py`, gelé, qui
passe de 1 293 à 1 220 SLOC logiques). Limite assumée : pas d'affichage en temps réel pendant un
plan pipeline — ses étapes arrivent à la fin de l'orchestrateur, comme avant.

## Amendement 2026-12-23 — la trace ne porte plus de raisonnement

Le raisonnement en direct est retiré ([ADR-087](ADR-087-Native-ChatOpenAI-And-Per-Provider-Reasoning.md),
amendement du même jour) : depuis juin 2026 il ne s'affichait plus, sauf sur un modèle servi
par Ollama, et le propriétaire a choisi de retirer le chemin plutôt que de le rétablir.

Ce qui change ici :

- `ExecutionTrace` n'a plus de champ `reasoning` : une trace est ses étapes et sa durée, en
  direct comme rechargée. Le tampon `traceReasoningRef`, son jumeau éphémère `reasoningBufRef`
  et le bloc « Raisonnement » du panneau dépliable partent, avec le composant `ReasoningScroll`
  et les deux clés de traduction du bloc ;
- côté serveur, `trace_capture` n'exclut plus le sous-type `reasoning`, que plus rien n'émet ;
  une étape sans `i18n_key` reste écartée par construction.

Ce que le contexte de cet ADR disait du premier jeton (« efface les étapes et le raisonnement »)
ne vaut plus que pour les étapes.
