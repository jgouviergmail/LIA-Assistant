# Refonte du panneau de diagnostic — plan TDD

> **Exécution future :** inline uniquement, aucun sous-agent ni opération Git.
> Ce document prépare le développement ; aucune case cochée ne signifie une livraison.

**Objectif :** une chronologie fidèle des exécutions, riche en explications et strictement facultative,
dont les traitements s'arrêtent avec la visibilité du panneau, sans modifier l'assistant.

**Architecture :** observateur dormant par défaut, présence distribuée bornée, flux distinct du chat,
projection des résultats existants et lectures explicites de faits durables. Identité de run/invocation
réutilisée ; aucune table métier, aucun appel de modèle, aucun changement de prompt.

**Socle :** bibliothèques et primitives déjà installées dans LIA ; FastAPI/Pydantic, Redis, instrumentation
existante, React, Zod, composants UI LIA, pytest, Vitest et Playwright. Aucune dépendance nouvelle prévue.

**Spécification de référence :** [analyse fonctionnelle et technique](2026-11-30-debug-panel-analysis.md).
**État initial et preuves :** [journal d'analyse](2026-11-30-debug-panel-evidence.md).
**Décision mesurée :** [simulations du protocole et du bus](2026-11-30-debug-panel-simulations.md).

**Après simulations :** le transport est choisi : un réveil typé et coalescé sur le bus existant,
puis un canal de contrôle propre présent uniquement pendant l'observation. Aucun rechargement
global par renouvellement, aucun subscriber diagnostique permanent. L'expérience d'architecture
du lot 0 est terminée ; les cases d'implémentation restent ouvertes. Aucun arbitrage métier bloquant.

## Contraintes communes et critères de sortie

- Travailler sur les fichiers réellement présents, préserver les modifications concurrentes. Pas de
  restauration globale, de staging, de commit, de branche ou de déploiement dans ce plan.
- Pour chaque lot : écrire un oracle comportemental qui échoue, vérifier la cause de l'échec, faire
  le changement minimal cohérent, revoir la frontière métier/diagnostic, puis lancer les contrôles.
- Les défauts actuels caractérisés par les sondes ne doivent pas devenir des attentes de régression
  permanentes. Les nouveaux tests décrivent les garanties cibles.
- Aucun seuil abaissé, baseline augmentée, erreur ignorée, `Any` ajouté ou double assertion introduite
  pour absorber le changement. Les fichiers touchés respectent les contraintes de taille et de complexité.
- Un lot peut être intégré localement par étapes, mais aucun chemin de diagnostic concurrent ancien/nouveau
  ne doit être publié. Pas de compatibilité qui réactive la collecte masquée.
- Une panne du diagnostic ferme le diagnostic et ne bloque pas le tour. Une donnée inaccessible reste
  inaccessible ; « fail-open pour l'assistant » n'est jamais « fail-open pour la permission ».
- L'annulation du panneau n'appelle jamais `cancel` sur le run métier. Les tâches diagnostiques ont
  leur propriétaire et sont annulées puis attendues avant sa destruction.
- Aucun test fournisseur payant n'est nécessaire : fixtures aux frontières SDK, HTTP/SSE contrôlés,
  PostgreSQL/Redis jetables pour les propriétés qui les exigent. Runtime UI dans Docker.
- La sortie de chaque lot indique commandes exactes, exit codes, nombres de tests, avertissements,
  limites, chemins touchés et résultats des contre-épreuves. Une suite ciblée ne remplace pas un gate global requis.

## 1. Contrats à figer avant les composants

### API proposée, exclusivement diagnostique

Les chemins suivants sont une proposition à créer, pas des routes déjà disponibles.

| Route | Contrat |
|---|---|
| `POST /api/v1/debug/observations` | Réserve une observation pour une discussion/révision autorisée, avec UUID d'opération idempotent et identité de viewer créée par le serveur. Retourne génération, échéance et limites. Pas de capture avant attachement ; la réservation consomme déjà une capacité. |
| `GET /api/v1/debug/observations/{id}/events` | Authentifie via la dépendance de streaming, contrôle la propriété en session courte, attache une seule fois le viewer et sert le flux borné. Un second attachement est refusé. Aucun secret dans l'URL. |
| `PATCH /api/v1/debug/observations/{id}` | Renouvelle le viewer visible, conditionné à son jeton/génération et à l'accès courant ; ne prolonge pas une présence expirée en silence. |
| `DELETE /api/v1/debug/observations/{id}` | Ferme de façon idempotente le viewer nommé ; aucun effet sur les autres viewers ni sur le chat. La réponse distingue révocation acceptée et borne d'arrêt distribuée. |
| `GET /api/v1/debug/observations/{id}/runs/{run_id}` | Lit les faits durables autorisés de ce run, dans la discussion/révision annoncée ; limites, provenance et absence de données dites explicitement. |

Le jeton de viewer est opaque, transmis par le client HTTP authentifié, jamais journalisé. Il ne
remplace pas l'authentification ni la vérification d'appartenance. Une réponse de création perdue
ne doit pas laisser une capture active sans flux. Les opérations répétées ne créent pas un deuxième
viewer. Une génération locale changée rejette les réponses et callbacks de la précédente.
Une reconnexion utilise une nouvelle identité serveur : aucun `EventSource` ne réattache en boucle
l'ancien viewer. Les faits déjà chargés restent dédupliqués par leur identité d'événement ; la
lacune est publiée. L'idempotence d'une réservation caduque ne permet pas de réactiver son identité.

La lecture détaillée JEV réutilise sa route existante et son modèle ; sa capture est ouverte par
une présence de type JEV seulement pendant sa vue visible. Son périmètre compte est annoncé.
Les lectures de registres réutilisent leurs repositories et schémas, sans dupliquer leur métier.

### Modules proposés et responsabilité

Les noms nouveaux sont regroupés par responsabilité, sans créer un nouveau domaine métier.
L'implémentation peut ajuster un nom au voisinage réel, pas fusionner les responsabilités pour
contourner un ratchet.

| Fichier proposé | Responsabilité |
|---|---|
| `apps/api/src/core/debug_observation.py` | Proposé : contrats typés communs et port d'observation ; aucun import d'un domaine. Fabrique paresseuse, contexte/identité et événement normalisé. |
| `apps/api/src/infrastructure/debug_observation/presence.py` | Proposé : leases avec jetons, générations et échéances ; miroir local borné, sans lecture distante dans le chemin inactif. |
| `apps/api/src/infrastructure/debug_observation/control.py` | Proposé : réveil coalescé, abonnement temporaire au canal propre, transitions ciblées, tâches et pool diagnostique possédés ; arrêt propre. |
| `apps/api/src/infrastructure/debug_observation/feed.py` | Proposé : file/flux séparés, bornes en nombre et octets, publication conditionnelle, replay limité aux observations réellement capturées. |
| `apps/api/src/domains/agents/api/debug_schemas.py` | Proposé : requêtes/réponses HTTP validées et schéma de lecture historique ; `Field` documentés. |
| `apps/api/src/domains/agents/api/debug_router.py` | Proposé : authentification, propriété, rate limits, durée de vie HTTP ; aucune orchestration métier. |
| `apps/api/src/domains/agents/services/streaming/debug_projection.py` | Proposé : adaptation des résultats existants aux variantes typées, sans appel externe ni mutation des sources. |
| `apps/web/src/components/debug/DebugObservationBoundary.tsx` | Proposé : montage et arrêt selon la visibilité effective ; l'état d'ouverture est distinct des droits. |
| `apps/web/src/components/debug/hooks/useDebugObservation.ts` | Proposé : transport, renouvellement actif seulement, génération locale et nettoyage. |
| `apps/web/src/components/debug/state.ts` | Proposé : reducer normalisé identité/segments/événements ; mises à jour idempotentes, historique borné. |
| `apps/web/src/components/debug/contract.ts` | Proposé : validation des enveloppes `unknown`, types dérivés des schémas, isolation des sections. |
| `apps/web/src/components/debug/ExecutionTimeline.tsx` | Proposé : chronologie sémantique et détail de sélection ; aucune source de données indépendante. |

Les déclarations de clés/configuration restent dans les propriétaires existants : `core/constants.py`,
`core/config`, `infrastructure/cache/key_families.py`, composition des settings et templates env.
Les nouvelles briques d'infrastructure sont déclarées dans les cartes vivantes, conformément à leur procédure.

## 2. Lots ordonnés

### Lot 0 — Oracles, corpus et état de référence

**Dépendance :** aucune. **Sortie :** on sait faire échouer chaque invariant avant de coder sa solution.

Fichiers existants à utiliser : tests du panneau, des handlers SSE et du reducer ; tests backend
`tests/unit/services/test_debug_*.py`, `test_streaming_debug_metrics_characterization.py`, tests de
`domains/agents/services/streaming`, `test_register_debug_delivery.py`, `test_debug_access.py`,
`test_jev_debug*.py`. Les sondes locales du journal servent de point de départ, pas de tests à copier aveuglément.

- [ ] Construire un corpus synthétique typé : conversation simple, Pipeline avec parallélisme/FOR_EACH,
  ReAct avec récupération, reprise HITL, erreur/annulation, extraction tardive, MCP avec alias,
  modèle avec cache écrit/prolongé, image/voix/Maps et décision JEV.
- [ ] Poser des compteurs indépendants : appels fournisseur, appels d'extraction, recherches de
  similarité, lectures SQL/Redis diagnostiques, sérialisations, émission de chunks, timers, storage,
  validations, dispatchs, requêtes réseau et rendus du sous-arbre masqué.
- [ ] Enregistrer les sorties normales : prompts exacts, outils/arguments, transitions, messages,
  révisions de contexte, dépenses et registres. Fixer la largeur du chat pour comparer des entrées égales.
- [ ] Définir les bornes initiales comme **valeurs proposées à éprouver**, non comme mesures acquises :
  lease de 15 s, renouvellement visible de 5 s, au plus 4 viewers par compte, **32 par instance**,
  32 KiB par événement, 1 MiB et 1 000 événements par observation, 20 runs/1 MiB d'historique local.
  Réservations incluses ; le plafond initial de 128 a été réduit après mesure mémoire. File locale
  globale par worker : 256 événements/1 MiB, desserte équitable des portées. Limiter aussi producteurs
  par observation, nœuds/profondeur/texte projetés et création de tombstones. Une limite plus petite
  gagne ; publier la coupure. Les valeurs sont des propositions de conception, pas des defaults déjà codés.
  Les paramètres de projection, création, I/O et pools sont précisés dans le rapport de simulation ;
  utiliser ce jeu initial, puis conserver les preuves de tout ajustement de dimensionnement.
- [ ] Pour la latence : comparer hors capture, capture active et capture saturée sur corpus identique,
  avec suffisamment de répétitions pour distinguer dispersion et régression ; fixer avant modification
  le budget admissible à partir de la baseline. L'oracle prioritaire masqué reste zéro travail diagnostique,
  pas une seule moyenne de temps. Aucune attente diagnostique sur le chemin critique n'est admissible.
- [ ] Faire échouer volontairement les tests en appelant une fabrique masquée, en changeant le run
  destinataire et en bloquant la file ; consigner que ces mutations sont détectées puis les retirer.
- [x] **Expérience de conception, hors code métier :** comparer snapshot global et contrôle ciblé,
  avec un réveil minimal commun. Récepteur dormant, premier/dernier viewer et nouveau processus
  démontrés sur Redis réel ; aucune lecture distante sur l'événement métier inactif.
- [x] Mesurer 1/8/32/128 viewers, quatre lecteurs pour la comparaison, puis trois processus réels
  pour le protocole. Éprouver reloader métier lent, diagnostic lent, notifications perdues/anciennes,
  délais dépassant le TTL, fermeture/réouverture et suppression des buffers. Voir les limites exactes
  du rapport : les temps ne sont pas un benchmark des caches ou de l'assistant en production.
- [x] Figer le transport : réveil typé avant le filtre PID, canal propre temporaire, lecture ciblée,
  TTL monotone conservateur, tâches jointes, pas de nouveau bus générique. Les expériences lèvent
  le choix architectural préalable ; elles ne cochent pas les tests permanents des lots suivants.

### Lot 1 — Identité et contrat d'observation

**Dépendance :** lot 0. **Sortie :** contrat validé des deux côtés, sans producteur actif.

Créer le contrat commun backend, les modèles HTTP et `contract.ts`/`state.ts`. Réutiliser
`stream_identity`, `ConversationRef`, `conversation-selection.ts` et les constantes de champs.

- [ ] RED : deux runs, deux streams du même run, deux révisions, replay et événement inconnu/malformé.
- [ ] GREEN : enveloppe versionnée, variantes, availability/provenance, refus d'identité invalide,
  validation par section avant toute règle ; identifiant d'événement stable à travers les retries.
  Séquence locale associée à un producteur identifié ; curseur du feed distinct de l'ordre causal.
- [ ] Réconciliation des événements : mise à jour par identité, aucun overwrite de `history[0]`,
  état courant distinct de l'historique ; les segments et tentatives ne fusionnent pas par nom de nœud.
- [ ] Figer des fixtures JSON consommées par Pydantic et Zod. Tester round-trip de tous les champs,
  montants décimaux sérialisés sans perte et absence distincte de zéro.
- [ ] Adapter une lecture legacy active sans inventer d'identité manquante : entrée isolée, incomplète,
  non fusionnable ; inactive, abandon avant analyse de son contenu.

### Lot 2 — Présence et transport serveur facultatifs

**Dépendance :** lot 1 et oracles permanents du lot 0 ; décision de transport déjà prise.
**Sortie :** observation contrôlable sans couplage au producteur du chat.

Créer les modules d'infrastructure et `debug_router.py`. Brancher le routeur dans la composition
existante et le contrôle dormant dans le startup/shutdown existant. Réutiliser les mécanismes de
session/ownership, exceptions centralisées, rate limiting et Redis. Le canal partagé ne reçoit
qu'un réveil minimal ; les caches gardent leur registre, leurs reloaders et leur politique.

- [ ] RED : pas de viewer, réservation sans flux, fermeture tardive, perte du réseau, Redis indisponible,
  deux viewers, reprise avec nouvelle génération, deux workers et redémarrage d'un worker.
- [ ] GREEN : réserve → attache → renouvelle → ferme/expire ; mutations atomiques conditionnées au
  propriétaire. Aucun Redis/SQL par événement métier lorsque le miroir local est vide.
- [ ] Borner les réservations avant attachement ; refuser deuxième attachement, renouvellement expiré
  et réutilisation d'une identité ancienne. Reconnexion = nouvelle réservation, jamais résurrection.
  Limiter la création par compte et globalement ; un refus de capacité ne touche pas le chat.
- [ ] Les notifications du bus contiennent des coordonnées de contrôle, pas le contenu des traces.
  Les renouvellements sont ciblés et bornés ; un bootstrap d'index n'est pas un scan par heartbeat.
  Pas de scanner permanent. Ne jamais prolonger une échéance locale sur la seule foi d'un message
  ancien ou d'un rechargement échoué. Utiliser le TTL serveur restant et une borne monotone locale,
  sans dépendre de l'heure du navigateur ; tester un message livré après son expiration.
- [ ] Implémenter la couture éprouvée : branche de réveil sans `await` diagnostique avant le filtre
  PID, une tâche coalescée par worker ; conserver à l'identique les résultats/logs des messages cache.
  Passage global 0→1 toujours annoncé ; réveils de renouvellement coalescés pour les nouveaux workers.
  Le throttling des réveils n'est ni un verrou métier ni une autorité de capture.
- [ ] Abonner avant snapshot ; lire une présence par notification ; utiliser la version courante,
  sans prolonger sur une version égale. Deadline = instant monotone **avant** lecture + PTTL borné.
  Poser `closing` avant réconciliation finale, mémoriser le réveil concurrent et joindre la tâche.
- [ ] Distinguer sommeil réversible et arrêt définitif du propriétaire. `disposed`, posé avant
  annulation, refuse toute recréation de tâche ou copie par réveil/callback tardif. Tester le
  shutdown pendant bootstrap, lecture, drain et fermeture du pool.
- [ ] Client/pool Redis diagnostique propre, créé à la demande ; quota distinct des lectures SSE
  bloquantes, limites d'I/O, aucun retry automatique. Une panne ferme le miroir ; un réveil ultérieur
  peut relancer. Fermer connexions et tâches quand plus aucune opération locale ne les possède.
  Tester Redis réellement déconnecté, pas seulement une exception fabriquée.
- [ ] Traiter la course enregistrement/notification/attachement : handshake et ack de génération,
  démarrage de capture annoncé, trous explicitement signalés. Un worker nouveau n'invente pas les événements manqués.
- [ ] Borner en nombre et octets la file et le stockage ; à saturation, comptabiliser les pertes,
  préserver la réponse métier, et livrer un événement de coupure dès que possible.
- [ ] Une file FIFO et un drain possédés par producteur ; identité UUID de producteur, séquence locale
  monotone et watermark de déduplication borné en producteurs. Le curseur SSE n'est pas l'ordre causal.
  Une lacune/reconnexion ne transforme jamais le buffer en historique exhaustif.
- [ ] Étendre le TTL des buffers sur renouvellement, supprimer leurs contenus à la fermeture, TTL
  à l'expiration ; aucun payload retenu dans un tombstone. Tester un churn d'ouvertures/fermetures,
  les petites entrées nombreuses, les gros événements et la mémoire réellement allouée par Redis.
- [ ] Révocation : supprimer l'autorité de publication, invalider les miroirs, annuler les tâches
  propres à l'observation ; distinguer accusé de réception et expiration maximale. La capture déjà
  engagée pendant la propagation ne doit ni republier après clôture, ni rouvrir le viewer.
- [ ] Vérifier renouvellement contre les droits courants et la révision ; expiration ferme même si
  la notification manque. Plusieurs viewers d'une même portée partagent une projection, pas leurs jetons.
- [ ] Déclarer familles Redis, limites et settings ; boot completeness, purge compte/reset et arrêt propre.
  Si un module settings nouveau est nécessaire, l'ajouter au MRO et aux templates dans le même lot.
- [ ] Tester sur Redis jetable, avec deux acteurs réels ; vérifier l'absence de session SQL tenue
  pendant les attentes réseau. Aucun besoin d'Alembic dans ce lot.

### Lot 3 — Frontière frontend et fermeture effective

**Dépendance :** lots 1–2. **Sortie :** le sous-système ne travaille plus masqué.

Modifier `ChatWorkspace.tsx`, `ChatDiscussionHost.tsx`, `useChat.ts`, `useDebugPanelEnabled.ts`,
les handlers/types SSE et `chat-reducer.ts` ; déplacer uniquement leurs responsabilités debug
dans la boundary et les hooks proposés. Préserver leurs autres branches.

- [ ] RED : accès autorisé mais fermé, onglet masqué, slot conservé non affiché, World recouvert,
  mobile, changement de discussion pendant une requête, ouverture/fermeture rapide, React StrictMode.
- [ ] GREEN : subtree chargé paresseusement à l'ouverture, coquille visible de vérification d'accès,
  abonnement seulement quand toutes les conditions sont vraies. L'accès n'est plus une ouverture automatique.
- [ ] Retirer `useDebugMetrics` et les imports lourds de la branche fermée ; aucun parsing, effet de
  persistence, timer ou projection debug dans `useChat` ou son reducer lorsqu'inactif.
- [ ] Couper le flux, timers, fetchs et handlers à la fermeture ; incrémenter la génération avant
  l'abort. Une réponse déjà résolue ne doit plus dispatcher ni écrire dans le stockage.
- [ ] Conserver le flux chat, l'exécution en arrière-plan, les messages d'attente et les traces
  utilisateur ; ne pas fermer leur connexion en fermant le diagnostic.
- [ ] Réutiliser la clé de portée de l'historique ; lecture/écriture seulement visible, version et
  bornes octets/nombre, gestion du JSON corrompu et du quota stockage. Tester le sens de coupe.
- [ ] Séparer état d'observation et géométrie desktop ; conserver le contrat `viewport_width` du chat.
  L'affichage mobile superposé ne doit pas lui soustraire la largeur réservée au panneau desktop.

### Lot 4 — Producteurs passifs et retrait des effets diagnostiques

**Dépendance :** lots 2–3. **Sortie :** mêmes travaux métier, que le panneau soit visible ou masqué.

Points existants : `api/service.py`, `streaming/service.py`, `debug_metrics_builder.py`,
`debug_metrics_stages.py`, `deferred_debug.py`, `extraction_debug.py`, `register_debug.py`,
`core/turn_verdicts.py`, `response_context.py`, `planner_node_v3.py`, `response_node.py`,
`memory_extraction_debug.py`, `memory_extractor.py`, `journals/context_builder.py`,
`journals/extraction_debug_store.py`, `journals/extraction_service.py`, `open_loop_extractor.py`,
`interests/services/extraction_service.py`, `infrastructure/llm/jev_debug_store.py`.

Ce lot comporte trois sous-lots atomiques, testés séparément : contexte et verdicts ; extractions ;
assemblage/émission. Ils ne modifient pas les décisions des producteurs.

- [ ] RED : fabrique qui échoue si appelée masqué ; nombre identique d'appels et d'écritures visibles/
  masqués ; erreur/saturation du sink ; deux observateurs ; extractions finissant après fermeture.
- [ ] Utiliser les options natives `include_debug` en préservant les révisions des journaux.
  Éprouver les versions planner, réponse et consommateurs hors tour ; ne pas remplacer tous les
  paramètres par `False` sans identifier les données nécessaires aux consommateurs.
- [ ] Les producteurs publient une copie bornée de ce qu'ils viennent réellement de faire si la
  présence est active. La fabrique de copie n'est pas évaluée sinon ; pas de conversion JSON anticipée.
- [ ] Figer la copie avant toute mutation ultérieure de la source ; ne jamais mettre un objet
  métier vivant en file. Contrôler place et budget avant copie, puis profondeur/nœuds/texte/octets
  pendant la projection. Tester cycles, chaînes géantes, objets non supportés et Unicode.
- [ ] Confiner toute exception ordinaire de projection au port diagnostique, avec compteur de
  perte/fait borné sans contenu ; ne jamais la propager à l'appelant métier. Ne pas avaler les
  signaux d'annulation/arrêt du runtime. Rejouer l'oracle `RuntimeError` du laboratoire.
- [ ] Recontrôler la présence après chaque attente précédant la construction des détails : aucun
  booléen capturé au début du tour ne survit comme autorisation de collecte. Les travaux différés
  portent leur identité immuable depuis leur propriétaire, sans lookup SQL diagnostique pour la deviner.
  Tester une fermeture entre le fetch métier et `_pack_entries`, et entre la copie et sa publication.
- [ ] Remplacer l'analyse d'intérêts du panneau par l'observation de l'extraction normale et de ses
  décisions effectivement appliquées. Supprimer l'entrée exclusivement diagnostique et ses exports
  devenus morts après vérification de tous ses lecteurs. Conserver le cache utile au métier.
- [ ] Les extractions configurées avec observation JEV conservent leurs appels, comptabilité et
  statistiques ; seule leur copie détaillée pour le panneau dépend de l'observateur.
- [ ] Supprimer les attentes, recherches et lectures exclusivement diagnostiques du streaming métier.
  Ne pas supprimer l'attente de règlement normal des tokens ni les collecteurs des registres.
- [ ] Remplacer les consommations destructives de caches de diagnostic par la publication à un feed
  commun ; détacher l'assemblage du chat. Éliminer les nouvelles copies diagnostiques dans le checkpoint.
- [ ] Vérifier les portes canoniques de réussite, registre, catalogue et moteur exécuté. Couvrir
  outils natifs, MCP tiers et alias, sans heuristique sur leur nom ni suppression des marqueurs d'échec.
- [ ] Gate final du lot : la projection et ses dépendances n'ont aucun chemin vers un SDK modèle,
  une extraction, une écriture métier ou une confirmation. Un test mutant doit détecter chaque violation.

### Lot 5 — Chronologie, coûts et explications complètes

**Dépendance :** lots 1 et 4. **Sortie :** données fidèles, pas encore besoin d'un design définitif.

Réutiliser `journey_timing.py`, `tool_step_outcomes.py`, `tracking_records.py`, `run_records.py`,
les collecteurs et repositories existants. La projection de diagnostic reste séparée des producteurs
de facturation ; si `breakdown_entry` change, vérifier tous ses lecteurs avant de l'étendre.

- [ ] RED : parallélisme, nœud appelé plusieurs fois, FOR_EACH, échec récupéré, interruption, annulation,
  plusieurs streams, temps manquant, événement reçu hors ordre, double réception et fin différée.
- [ ] GREEN : séquence par producteur, liens parent/tentative/groupe, dates UTC et durées monotones
  disponibles ; plan prévisionnel séparé, véritables résultats indépendants du nombre d'étapes prévues.
- [ ] Plusieurs producteurs d'une invocation : séquences locales distinctes et curseur de transport,
  jamais ordre global inventé. La fermeture fournit sa borne temporelle réellement capturée.
  Un tour annulé après son premier token reste annulé dans la vue, même si le SLI « sans réponse »
  ne le compte pas ; ne modifier ni le SLI ni son propriétaire pour adapter ce libellé.
- [ ] Distinguer fin du transport, fin de l'invocation et résultat métier : un flux proprement clos
  sur une question HITL reste une attente de la personne, pas une action réussie. Tester les trois
  faits séparément, puis leur projection commune.
- [ ] Couvrir toute la matrice d'information de l'analyse : moteur demandé/résolu, catalogue effectif,
  bornes et corrections, budgets ReAct, récupérations, HITL, sources et coupes, skills, extractions.
- [ ] Photographier les paramètres au moment où leur propriétaire les emploie, sans recomposer un
  prompt. Si la donnée n'a pas été capturée, afficher son absence plutôt qu'une valeur actuelle.
- [ ] Tokens/coûts : normalisation existante, cache écrit/prolongé, raisonnement, multimodalités,
  tentative facturée en erreur, fallback, facture tardive ; somme sans doublon et rapprochement durable.
- [ ] Lire les registres en sessions propres et courtes à la demande ; afficher pending/settled,
  consultations et effets distincts. Aucune nouvelle décision ou consultation produite par cette lecture UI.
- [ ] Test chiffré : deux appels en parallèle de 100 ms représentent 100 ms de mur et 200 ms de
  travail, lorsqu'ils partagent réellement leurs bornes ; une fenêtre d'observation incomplète ne
  permet pas de publier la durée murale totale comme mesurée.
- [ ] Tester budget/limite imposés par la configuration runtime, pas des valeurs codées en dur.
  Une capacité inconnue et un fournisseur sans tarif ne produisent pas un zéro fabriqué.

### Lot 6 — Présentation, accessibilité et détails à la demande

**Dépendance :** lots 3 et 5. **Sortie :** parcours lisible desktop/mobile, toujours facultatif.

Refondre `DebugPanel.tsx`, `RequestEntryHeader` et les sections en réutilisant ce qui reste juste ;
conserver `ResizableDebugPanel` et ses utilitaires. Employer le `Dialog` et les mécanismes de retour
de focus existants. Adapter `useJevDebug` à une durée de vie réellement visible.

- [ ] RED : parcours clavier ouverture → sélection d'un run → événement → détail → fermeture ;
  mise à jour en lisant le passé ; erreur d'une section ; permission retirée ; écran étroit.
- [ ] GREEN : résumé, chronologie et détail ; états de connexion/couverture, filtres purement locaux,
  tentative et résultat explicites. Le plan ne remplace pas la chronologie.
- [ ] Pas de panneau vide pour les tours conversationnels ; pas de scroll ou focus forcé à chaque
  mise à jour. Détails et JSON lourds paresseux, contenu externe rendu comme texte.
- [ ] Noms traduits, texte de statut, formateurs existants, commandes natives, focus visible, contrastes
  et géométrie LIA. Mise à jour des six `locales/*/translation.json` dans le même lot.
- [ ] Vue JEV distincte pour l'activité du compte ; aucune capture ou polling de cette vue quand elle
  n'est pas affichée. Les traces anciennes relues sont identifiées comme telles.
- [ ] Export explicite du snapshot déjà chargé, borné et expurgé ; zéro fetch supplémentaire à la
  fermeture. Copie d'identifiants autorisés seulement, aucune commande exécutable de replay métier.
- [ ] Réaliser puis regarder les captures navigateur : desktop aux largeurs réelles, mobile portrait/
  paysage, thème clair/sombre, zoom/reflow et langues longues. Ne pas conclure de seuls tests DOM.

### Lot 7 — Qualification transverse, documentation et retrait du legacy

**Dépendance :** tous les lots précédents. **Sortie :** preuve actuelle de la promesse, limites dites.

- [ ] Parcours à créer : `apps/web/e2e/smoke/debug-observation.spec.ts` et
  `debug-observation-mobile.spec.ts` ; étendre les parcours existants `debug-jev`, discussions,
  étape-outil, messages d'attente, reprise et World concernés.
- [ ] Sur environnement jetable : deux comptes/onglets/workers ; révocation, expiration, panne Redis,
  kill du worker diagnostic, réseau lent, consommateurs saturés, extraction tardive et reset concurrent.
- [ ] Mesurer requêtes/timers/storage/CPU du panneau fermé, ouvert, masqué puis rouvert, et tracer
  les sessions SQL pendant le streaming. Distinguer travaux métier normaux et travaux debug par oracle.
- [ ] Prouver la réconciliation des factures et registres sans effets de bord, en vrais commits/rollback
  pour le socle métier. Ne pas remplacer ces frontières par un mock pour annoncer la parité.
- [ ] Chromium pour tous les parcours ; Firefox/WebKit pour visibilité, annulation, focus, reflow et
  persistance. Contrôle lecteur d'écran et qualification mobile physique explicitement séparés de l'émulation.
- [ ] Supprimer les branches debug devenues inutiles après vérification des lecteurs, sans retirer
  les traces de message ni les données nécessaires à la reprise.
- [ ] Tester ancien client/nouveau serveur et nouveau client/ancien serveur : chat préservé,
  diagnostic incompatible explicitement indisponible, aucun repli sur la capture permanente.
  La garantie d'inactivité complète n'est publiée que pour le couple serveur/client refondu.
- [ ] Mettre à jour `DEBUG_PANEL.md`, remplacer les explications obsolètes de
  `DEBUG_PANEL_ARCHITECTURE.md`, amender ADR-209 et ADR-063, maintenir `docs/INDEX.md`, le guide de debug,
  les cartes et leurs traductions si les nouvelles briques l'exigent. Documenter les droits,
  rétentions et la limite d'arrêt sous partition réseau.
- [ ] Répercuter dans les documents d'architecture réellement impactés la séparation du transport ;
  ne pas recopier des versions, seuils et comptes appartenant au code. Aucune mention « livré » avant preuve.
- [ ] Publier le journal final des lots, défauts résiduels et bornes mesurées. Aucun déploiement ni Git implicite.

## 3. Matrice de tests directrice

| ID | Niveau | Scénario / oracle impératif |
|---|---|---|
| V01 | TU front + e2e | Fermé dès le chargement : zéro requête debug, zéro timer, zéro validation, zéro storage, sous-arbre lourd non monté. |
| V02 | TU front + e2e | Fermeture, tab hidden, route/World recouverts, discussion non affichée : arrêt de l'observation, chat poursuit ses événements. |
| V03 | TU front | Fetch résolu juste après close/abort, StrictMode, callback d'ancien scope : aucun dispatch ou stockage tardif. |
| V04 | Intégration Redis | Réservation sans flux, renouvellement perdu, lease expirée, ancienne fermeture, plusieurs viewers, plafond atteint : aucune présence fantôme. |
| V05 | Intégration multiworker | Message de contrôle perdu, worker nouveau, révocation, panne Redis : arrêt borné, capture manquée annoncée, pas de blocage métier. |
| I01 | TU front/back | Run A tardif pendant B, reprise HITL, deux révisions, même nom de nœud répété : attribution exacte. |
| I02 | TU + flux | Replay, duplicate, hors ordre, lacune de séquence, enveloppe future ou identité invalide : idempotence et signalement, pas d'invention. |
| M01 | TU + intégration | Contexte mémoire/journaux/RAG inchangé texte/ids/révisions, prompts inchangés à entrées égales. |
| M02 | TU + intégration | Nombre et paramètres des modèles, embeddings, outils, extractions, écritures et décisions identiques avec/sans observateur. |
| M03 | TU | Projection qui lève, sérialisation refusée, file pleine, deux lecteurs : résultat métier inchangé, perte diagnostique déclarée. |
| M04 | Intégration PostgreSQL | Ledger pending/settled, rollback, facture tardive, annulation : aucune écriture du panneau, aucune transaction pendant son wait. |
| T01 | TU | Deux appels parallèles, attente HITL, reprise sur autre worker, timestamp absent, décalage d'horloge : mur et travail distincts. |
| T02 | TU | FOR_EACH, étape échouée, outil déclaré en échec sans exception, validation rejetée mais exécutée, fallback réussi : vocabulaire fidèle. |
| C01 | TU + intégration | Cache lu/écrit/prolongé, reasoning, appels échoués facturés, images/Maps/TTS/STT/JEV, clé personnelle : aucune somme double. |
| C02 | TU | Quotas compte/instance, payeur personnel, modèle absent/non tarifé, limite de sortie inconnue : provenance et inconnu, jamais zéro inventé. |
| S01 | TU + HTTP | Autre compte, run d'une autre discussion, ancienne révision, droits retirés, session expirée, identifiant forgé : refus serveur. |
| S02 | TU front/back | Payload surdimensionné, champs malformés/null, cycles côté producteur, texte HTML hostile, secrets dans les sources : bornage et présentation sûre. |
| S03 | TU front | Session storage absent/corrompu/plein, nouvel utilisateur, purge/reset : aucune fuite de scope, panneau isolé du chat. |
| S04 | TU + HTTP | Administrateur et utilisateur autorisé : scripts sandbox détaillés réservés à l'administrateur, même règle sur le flux, les détails et l'export. |
| J01 | TU + e2e | JEV fermé/masqué : aucune collecte détaillée/poll ; JEV métier poursuit ses décisions, statistiques et dépenses normales. |
| U01 | e2e + axe | Clavier, Escape/retour de focus, lecture pendant les updates, disabled/error, ordre accessible, status non colorimétrique. |
| U02 | Navigateurs | Mobile, paysage, 320 px, zoom, langues longues/zh, thèmes, trois moteurs ; captures inspectées. |
| P01 | Mesure | Compteurs strictement nuls pour le debug inactif ; budgets visibles, saturation, mémoire bornée, aucune régression TTFT/fin imputable à une attente debug. |
| P02 | Expérience puis intégration | Renouvellement ciblé, premier/dernier viewer, contrôle lent ou perdu, mêmes PID sur instances distinctes : aucune régression des invalidations métier, pas de polling debug permanent. |
| P03 | Redis + mesures | Réservations sans flux, churn, 32 buffers pleins, limites d'événements et de producteurs : allocation mesurée, contenu libéré à la fermeture, TTL au silence. |
| P04 | Intégration + flux | Pools diagnostiques nommés absents au repos dans `CLIENT LIST`, fermeture puis réouverture, aucune connexion empruntée au pool métier ; quotas de lecteurs et saturation isolés. |

### Contrôles de mutation obligatoires

Rendre successivement le sink toujours actif, oublier une révision, fusionner dans la dernière
entrée, supprimer un cleanup, remplacer `include_debug=False` par `True`, doubler une extraction,
attendre le drain de la file depuis le producteur, et convertir un inconnu en zéro : chacun doit
être détecté par son oracle. Le périmètre inclut des outils natifs et MCP externes avec alias.
Les mutations sont temporaires et retirées avant la suite verte ; elles ne sont pas un nouveau mécanisme de production.
Porter également les sept contre-épreuves de conception : TTL prolongé à tort, alias mutable,
renouvellement d'une fermeture, publication après close, watermark retiré, fabrique masquée et
diagnostic attendu par le bus. Le succès du prototype ne dispense pas de les faire échouer sur
les véritables points d'intégration.

## 4. Commandes et gates pendant le développement

Adapter la suite ciblée aux fichiers du lot, puis exécuter les gates requis par son impact :

```powershell
task lint
task test:backend:unit:fast
task test:frontend
task test:frontend:coverage
```

Les modifications de tâches de fond passent aussi la couverture backend séquentielle
(`task test:backend:unit:coverage`) : pas de coroutine abandonnée, de transport non fermé ni de
stderr tardif. Les intégrations s'exécutent avec PostgreSQL et Redis explicitement jetables, selon
la procédure du dépôt. Les parcours navigateur passent par `task test:e2e` sur le runtime Docker.
Avant toute éventuelle publication ultérieure, `task ci:fast` et les suites avec services pertinentes
complètent cette preuve. Pas de suite backend exhaustive par défaut.

Pour les documents non indexés, `task lint:docs:preview` vérifie le contenu qui serait pris en compte
sans effectuer de staging. Les erreurs d'index qui disparaissent en preview ne justifient pas de
modifier des liens valides. Une modification de migration ou de déploiement n'est pas prévue ; si le
périmètre change, les gates correspondants deviennent obligatoires avant qualification.

## 5. Revue finale avant déclaration de fin

- [ ] Le panneau fermé n'a aucune activité utile de diagnostic ; les seules opérations de fin sont
  identifiées et leur borne distribuée mesurée.
- [ ] Aucun modèle, outil, quota, contexte, registre ou signal d'arrêt métier ne dépend de la surface.
- [ ] Les identités et toutes les reprises sont éprouvées, et la chronologie dit ce qui lui manque.
- [ ] Les dépenses sont réconciliées, les inconnus restent inconnus, les temps parallèles ne sont pas additionnés en durée murale.
- [ ] Le parcours desktop/mobile a été vu et testé, pas seulement déduit du JSX.
- [ ] Les nouveaux contrats ont producteurs, lecteurs, branchement runtime, documentation et tests.
- [ ] Les ratchets n'ont pas été affaiblis ; le journal distingue résultats locaux, navigateur,
  services réels, appareils physiques et ce qui n'a pas été qualifié.
