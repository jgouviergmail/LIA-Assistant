# Refonte du panneau de diagnostic — analyse préalable

Date : 2026-11-30. Statut : **proposition de conception, aucun code métier modifié**.
Travail réalisé inline, sans sous-agent, opération Git ni appel de fournisseur. Un Redis jetable
isolé a servi aux simulations ; aucun service applicatif LIA n'a été démarré.

**Conclusion après simulations du 2026-11-30 :** le choix du transport est arrêté : réveil borné
sur le canal existant, puis contrôle ciblé sur un canal diagnostique temporaire. Le rechargement
global à chaque renouvellement est écarté. Les courses, les bornes et l'arrêt ont été éprouvés
sur Redis réel, avec trois processus distincts. La conception est prête pour une implémentation
TDD ; ces preuves ne constituent pas une qualification du produit refondu, qui n'existe pas encore.

Documents associés : [plan d'exécution TDD](2026-11-30-debug-panel-plan.md),
[preuves et limites de l'analyse](2026-11-30-debug-panel-evidence.md),
[simulations et décision de transport](2026-11-30-debug-panel-simulations.md).

## 1. Alignement et résultat attendu

Le panneau doit expliquer une exécution réelle : ce qui a été demandé, ce que le système a décidé,
ce qu'il a effectivement tenté, les résultats obtenus, les attentes, les refus et les dépenses.
La lecture principale suit les événements dans le temps. Les détails de routage, contexte, outils,
modèles et registres expliquent les événements sélectionnés, au lieu de demander de parcourir
toutes les rubriques pour reconstruire soi-même l'histoire.

La contrainte première est l'**observation facultative**. L'autorisation d'utiliser le panneau
n'autorise pas une collecte permanente. Masquer le panneau arrête son observation ; cela ne
suspend jamais le tour, la facturation, les registres, les extractions autorisées ou la trace
normale conservée avec les messages.

« Aucun impact sur le code existant » est traduit en garanties vérifiables : mêmes entrées métier,
prompts, appels nécessaires, décisions, résultats, écritures et règles de reprise, que le panneau
soit observé ou non ; aucune nouvelle dépendance du succès du tour envers le diagnostic.
Il faut modifier les points de branchement du diagnostic existant pour obtenir cette garantie :
une refonte purement visuelle ne peut pas supprimer ses traitements actuels côté serveur.
L'élimination d'un appel exclusivement déclenché par le diagnostic est un effet attendu de cette
séparation, pas un changement de la fonction d'extraction métier.

### Périmètre

- Chat classique et chat intégré au World, Principale et annexes ; Pipeline, ReAct et choix Auto.
- Tour actif, segments de reprise HITL, travaux différés rattachés au tour et lecture de faits
  durables existants. Un historique non observé n'est jamais présenté comme une trace complète.
- Tous les outils effectivement offerts/exécutés, natifs et MCP, par les contrats et registres
  existants. Pas de nouvelle liste de domaines entretenue par le panneau.
- Appels LLM, embeddings, décisions JEV et autres dépenses lorsqu'elles sont attribuées au tour.
  Une activité JEV du compte sans lien avec ce tour reste dans une vue distincte et explicitement nommée.
- Desktop redimensionnable et mobile accessible ; ouverture et fermeture explicites.
- Aucun lancement d'analyse, nouvelle tentative d'outil, modification de seuil, édition de prompt,
  écriture dans les registres ou action fournisseur depuis ce panneau.

### Arbitrages retenus

1. Séparer **autorisation**, **ouverture locale** et **visibilité effective**.
2. Isoler le transport d'observation du flux conversationnel et de son replay.
3. Lire les résultats réellement produits ; supprimer toute réexécution destinée à remplir le panneau.
4. Réutiliser les identités serveur, les collecteurs et les prédicats métier existants.
5. Afficher la provenance, la portée et l'état de complétude de chaque information.
6. Préserver les données de fonctionnement même lorsqu'elles sont aujourd'hui rangées dans une structure nommée `debug`.
7. Localiser les commandes et explications dans les six langues ; conserver les identifiants techniques verbatim.
8. Ne pas ajouter de table métier, de migration, de fournisseur, de prompt ou de bibliothèque pour cette refonte.
9. Ne transporter sur le bus partagé qu'un réveil sans contenu ; posséder et arrêter séparément
   les connexions, tâches, files et renouvellements diagnostiques.

L'[ADR-209](../../architecture/ADR-209-Debug-Panel-Ordre-D-Execution-Et-Chronologie-Ancree.md)
fixe actuellement sept phases et un panneau en anglais. La chronologie observée, la visibilité
comme condition de collecte et la localisation des commandes constituent une évolution explicite
de cette décision, à documenter lors de l'implémentation. L'instruction actuelle d'i18n à six
langues s'applique ; les noms d'outils, paramètres et codes ne sont pas traduits.

Le réveil typé étend aussi explicitement le rôle du canal de l'[ADR-063](../../architecture/ADR-063-Cross-Worker-Cache-Invalidation.md).
Il ne devient ni une entrée du registre de caches ni un reloader. Les règles existantes de cache,
dont leur traitement séquentiel et leur filtrage de PID, restent inchangées. Cette évolution doit
être documentée avec son branchement ; elle n'est pas assimilée à une simple réutilisation gratuite.

## 2. État réel, vérifications et contre-vérifications

Les numéros ci-dessous sont les références du dossier, pas de nouveaux constats du registre d'audit.
Les chemins renvoient au code lu le jour de l'analyse. Le journal de preuve distingue inspection,
simulation et qualification restant à réaliser.

| Réf. | Constat vérifié | Contre-vérification / implication |
|---|---|---|
| F01 | `ChatWorkspace.tsx` affiche le panneau avec autorisation et largeur desktop ; importe statiquement le panneau et appelle `useDebugMetrics` même masqué. | Conditionner le JSX ne suffit pas à supprimer validation, chargement de code et traitements associés. |
| F02 | `ChatDiscussionHost.tsx` conserve des slots non affichés ; `useChat` reçoit `debugPanelVisible` indépendamment de `displayed`. | La discussion sélectionnée doit faire partie de la condition d'observation. Une discussion conservée pour son exécution n'est pas visible. |
| F03 | `useChat.ts` hydrate le reducer avec le stockage puis persiste l'historique dans un effet sans condition de visibilité. | Les sondes confirment lecture et écriture, y compris pour un historique vide. Les clés ont déjà une portée compte/discussion/révision : la réutiliser. |
| F04 | `api/service.py` appelle `can_read_debug` et fige le booléen dans `StreamingService` pour l'invocation. Aucun état de visibilité n'est transmis. | Le contrôle d'accès existe et doit rester ; il ne constitue pas un abonnement. Mobile, onglet masqué et fermeture en cours de tour ne le retirent pas. |
| F05 | `_emit_debug_metrics` attend les tâches du run, avec un timeout de 15 secondes propre à ce chemin, puis assemble et enrichit le diagnostic avant la fin du streaming. | Ce n'est pas une latence de 15 secondes mesurée : c'est une attente possible constatée dans le code. Les attentes normales de comptabilité en fin de tour ont un autre propriétaire et restent nécessaires. |
| F06 | `add_interest_detection` appelle `analyze_interests_for_debug`, qui peut exécuter `_analyze_interests_core`, appeler un modèle sur défaut de cache et rechercher des similarités. | La sonde prouve l'appel au cœur d'analyse, sans fournisseur. Un cache partagé réduit parfois le travail ; il ne prouve pas l'absence de travail supplémentaire. Le décorateur JEV peut aussi observer l'extraction quand elle lance réellement son prompt. |
| F07 | Les caches mémoire, journaux et boucles ouvertes sont alimentés par leurs producteurs, indépendamment de l'affichage. Plusieurs contextes sont construits avec `include_debug=True`. | Il faut fermer la production de copies diagnostiques, pas uniquement leur émission SSE. Les extractions métier restent actives selon leurs règles normales. |
| F08 | Le contexte des journaux transporte `injected_revisions`, consommé ensuite par le fonctionnement des extractions. | Son option native `include_debug=False` conserve déjà texte, identifiants et révisions. Une sonde le prouve ; aucun second constructeur de contexte n'est nécessaire. |
| F09 | Chaque chunk est déjà enrichi par `with_invocation_identity` avec discussion, révision, run et stream. Les handlers debug créent pourtant un UUID local ; le reducer met à jour l'entrée la plus récente. | Pas besoin d'inventer une identité serveur. Une mise à jour d'un ancien run atteint la nouvelle entrée dans la sonde ; un replay du même snapshot crée deux entrées. |
| F10 | `execution_timeline` parcourt le plan ; une étape présente dans `completed_steps` reçoit `completed`, y compris avec `success=False`. Le lifecycle groupe les noms de nœuds et additionne les durées des appels. | `success=False` reste disponible et certaines vues le signalent : ne pas prétendre que tout échec est caché. Deux appels simultanés de 100 ms produisent toutefois 200 ms et un nœud d'erreur reçoit `completed` dans les données lifecycle. |
| F11 | `TokenUsageRecord` conserve les écritures de cache normales et prolongées ; `breakdown_entry` ne les publie pas. Certaines fenêtres/budgets sont recalculés lors de l'assemblage. | Les informations existent en amont : enrichir la projection, sans changer l'inférence ni réimplémenter le tarif. Un calcul tardif n'est pas nécessairement la configuration effectivement utilisée. |
| F12 | Les images ont leur propre récapitulatif et sont aussi projetées en pseudo-appels dans `llm_calls`. | Le résumé LLM est construit avant cet ajout : aucun double comptage actuel du total d'en-tête n'a été démontré. La nouvelle somme doit néanmoins s'appuyer sur des identités et familles disjointes. |
| F13 | `collectAnomalies` applique des règles métier avant le détecteur Zod ; les données originales restent utilisées. | La sonde fait arriver `steps` malformé via le handler réel et obtient une `TypeError`. Une frontière d'erreur globale protège le chat, mais ne rend pas les autres sections exploitables. |
| F14 | JEV a déjà une route autorisée, des traces chiffrées et bornées. Sa capture dépend des droits, pas d'un observateur visible. `useJevDebug` conserve son intervalle tant qu'il est monté. | Le callback évite certains rafraîchissements lorsque le document est caché ; cela ne couvre ni le premier fetch, ni l'existence du timer, ni la production serveur. Les décisions JEV et leurs statistiques métier ne doivent pas dépendre de l'écran. |
| F15 | Le panneau a déjà de nombreuses sections : ReAct, HITL, contexte, coût, extractions et registres. | La refonte doit restructurer et corriger ces projections, pas les annoncer comme absentes. Le snapshot des registres indique déjà une décision non réglée ; il ne prouve pas un commit. |
| F16 | Le panneau réduit déjà `BrowserContext.viewport_width` côté desktop ; `response_node` utilise cette largeur pour le rendu. | Séparer visibilité d'observation et géométrie du chat. Préserver cette sémantique existante, tester la parité à largeur de chat identique ; un panneau mobile superposé ne doit pas soustraire la largeur desktop. |
| F17 | Le stockage coupe les 50 dernières entrées d'un tableau ordonné de la plus récente à la plus ancienne ; l'ajout normal est limité à 20. | Le sens de coupe est erroné au-delà de 50, mais cette condition est généralement masquée par la limite d'ajout. La sonde caractérise une limite latente, pas une perte reproduite dans tous les parcours. |
| F18 | Le subscriber du bus de caches attend chaque handler ; la détection d'un message émis localement compare uniquement `publisher_pid`. | Propriétés confirmées. La simulation retient une branche de réveil avant le filtre PID, indépendante des reloaders, et un canal temporaire pour les renouvellements. Un reloader lent peut retarder le premier réveil : couverture partielle annoncée, jamais collecte permanente pour compenser. |
| F19 | `JourneyTiming.measurements()` publie les temps des premiers contenus, pas une durée finale ou un état de run. Après un premier token, `close('cancelled')` ne compte pas un parcours sans réponse. | Comportement SLI légitime, confirmé par sonde. Il ne faut pas s'en servir comme verdict de réussite du tour. Les événements de fin du producteur et les registres restent leurs propres autorités. |
| F20 | `get_redis_cache` expose un pool partagé, limité, dont les options sont dans `core/config/database.py`. | Les connexions bloquantes du nouveau flux ne doivent pas consommer ce pool. Le diagnostic aura un client/pool borné, créé à la demande et fermé au repos ; aucune modification des options ou de la reprise du client métier. |

### Sources principales inspectées

| Zone | Sources |
|---|---|
| Montage / discussion / stockage | [ChatWorkspace](../../../apps/web/src/components/chat/ChatWorkspace.tsx), [ChatDiscussionHost](../../../apps/web/src/components/chat/ChatDiscussionHost.tsx), [useChat](../../../apps/web/src/hooks/useChat.ts), [reducer](../../../apps/web/src/reducers/chat-reducer.ts), [portée](../../../apps/web/src/lib/conversation-selection.ts) |
| Réception et présentation | [handlers](../../../apps/web/src/lib/sse-handlers/handlers.ts), [DebugPanel](../../../apps/web/src/components/debug/DebugPanel.tsx), [anomalies](../../../apps/web/src/components/debug/utils/anomalies.ts), [schémas](../../../apps/web/src/components/debug/validation/schemas.ts) |
| Autorisation / assemblage | [debug_access](../../../apps/api/src/domains/system_settings/debug_access.py), [service API](../../../apps/api/src/domains/agents/api/service.py), [streaming](../../../apps/api/src/domains/agents/services/streaming/service.py), [builder](../../../apps/api/src/domains/agents/services/streaming/debug_metrics_builder.py), [stages](../../../apps/api/src/domains/agents/services/streaming/debug_metrics_stages.py) |
| Identité / transport | [stream_identity](../../../apps/api/src/domains/agents/api/stream_identity.py), [background_runner](../../../apps/api/src/domains/agents/api/background_runner.py), [run_output](../../../apps/api/src/domains/agents/api/run_output.py), [stream_relay](../../../apps/api/src/domains/agents/api/stream_relay.py), [broker](../../../apps/api/src/infrastructure/streaming/run_stream_broker.py) |
| Contexte / extractions | [response_context](../../../apps/api/src/domains/agents/services/response_context.py), [journaux](../../../apps/api/src/domains/journals/context_builder.py), [intérêts](../../../apps/api/src/domains/interests/services/extraction_service.py), [memory_extraction_debug](../../../apps/api/src/domains/agents/services/memory_extraction_debug.py), [journaux différés](../../../apps/api/src/domains/journals/extraction_debug_store.py), [boucles ouvertes](../../../apps/api/src/domains/agents/services/open_loop_extractor.py) |
| Temps / comptabilité / registres | [journey_timing](../../../apps/api/src/domains/agents/services/streaming/journey_timing.py), [tracking_records](../../../apps/api/src/domains/chat/tracking_records.py), [run_records](../../../apps/api/src/domains/chat/run_records.py), [register_debug](../../../apps/api/src/domains/agents/services/streaming/register_debug.py), [turn_verdicts](../../../apps/api/src/core/turn_verdicts.py) |
| JEV / contrôle distribué | [jev_debug_store](../../../apps/api/src/infrastructure/llm/jev_debug_store.py), [route JEV](../../../apps/api/src/domains/llm_config/jev_debug_router.py), [useJevDebug](../../../apps/web/src/hooks/useJevDebug.ts), [invalidation](../../../apps/api/src/infrastructure/cache/invalidation.py), [startup caches](../../../apps/api/src/infrastructure/startup/caches.py) |

## 3. Contrat de visibilité et limites physiques

### 3.1 Une seule définition

`visible = ouverture demandée ∧ surface montée ∧ discussion affichée ∧ document visible ∧ accès accordé`.

Un panneau ouvert dont une autre vue recouvre entièrement la surface cesse d'observer ; les
dialogues de détail appartenant au panneau conservent sa visibilité. Le propriétaire du workspace
fournit cette information : un `display:none` ou un simple breakpoint n'est pas un abonnement.
Le système d'exploitation ne permet pas de prouver que les yeux regardent la fenêtre ; la promesse
porte sur la visibilité que l'application et le navigateur peuvent effectivement connaître.

À l'ouverture, une coquille visible vérifie l'accès puis charge le contenu autorisé. Aucun appel
spécifique à `/debug-panel-status` ne part au seul montage d'un chat fermé. Les droits utilisateur
déjà présents peuvent guider l'affordance ; le serveur reste l'autorité. Un refus est expliqué dans
la coquille, puis l'observation reste arrêtée. Un réglage d'accès ne devient jamais un état « ouvert ».

### 3.2 Ce qui doit être nul quand le panneau est inactif

- Aucun fetch, rafraîchissement, retry, timer périodique ou abonnement propre au panneau.
- Aucun parsing de payload debug, dispatch de diagnostic, validation, tri, agrégation, rendu de
  détail, comptage de tokens, lecture/écriture d'historique par ses hooks.
- Aucun appel LLM/embedding, lecture métier supplémentaire, projection de contenu, remplissage
  de cache ou émission d'événement motivé par le panneau côté serveur.
- Aucun abonnement JEV détaillé si le panneau entier n'est pas visible. Selon la précision du
  propriétaire pendant l'implémentation, le panneau visible active ensemble la capture discussion
  et JEV, indépendamment de l'onglet sélectionné ; le périmètre compte de JEV reste annoncé.
- Aucun travail de rattrapage pour inventer les détails non observés.

Restent le fonctionnement normal du produit et le minimum de contrôle : une branche inactive,
l'enregistrement dormant d'un point d'observation, l'invalidation du droit, l'annulation, la
libération et l'expiration d'une observation précédemment active. Ce ne sont pas des analyses.
La sérialisation des données n'a lieu qu'après la décision d'observer, via une fabrique paresseuse.

Un contexte transmis à une tâche contient l'identité de son observation, jamais un booléen
`visible=True` valable pour toute sa vie. Après un `await`, le producteur relit la présence
courante avant de construire des détails, puis le sink contrôle encore la génération avant de
publier. Le `ContextVar` peut transporter les coordonnées immuables de l'invocation ; il ne rend
pas une autorisation ou une visibilité immuable. Les coordonnées des travaux différés viennent
de leur propriétaire au lancement, sans recherche SQL ajoutée pour deviner leur discussion.

### 3.3 Fermeture pendant une opération

Le navigateur coupe immédiatement ses abonnements, invalide sa génération locale et ignore toute
réponse tardive. Il annule ses lectures et demande la révocation de sa présence serveur, sans
attendre pour masquer la surface. Les travaux exclusivement diagnostiques sont annulés et joints
par leur propriétaire. Rien ne transmet cette annulation au producteur du chat.

Une révocation distante n'est pas instantanée sur un réseau. La garantie serveur est : **aucun
nouveau travail de diagnostic après révocation appliquée ; en cas de perte du signal, arrêt au
plus tard à l'expiration de la présence**. Une opération déjà terminée ne peut pas être défaite.
Une file encore en attente est jetée. Le contrôle final avant publication empêche une écriture
tardive de rouvrir l'observation. La suppression des états transitoires fait partie de la fermeture.

La Page Visibility API est nécessaire ; le ralentissement des timers par le navigateur ne les
arrête pas. `AbortController` annule la lecture côté client, sans constituer un accusé de révocation
serveur. Sources : [Page Visibility](https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API),
[AbortController.abort](https://developer.mozilla.org/en-US/docs/Web/API/AbortController/abort).

Ce bornage est une limite technique déclarée, pas une hypothèse de synchronisme. Si « aucune
action » devait aussi interdire l'instruction de fermeture ou exiger un arrêt serveur simultané
malgré une partition réseau, la demande serait irréalisable telle quelle. Aucune preuve à 100 %
ne peut honnêtement être promise sur cette interprétation littérale.

## 4. Architecture cible

```mermaid
flowchart LR
  UI[Surface visible et autorisée] --> O[Abonnement de diagnostic borné]
  O --> G[Présences actives par compte et discussion]
  G --> S[Point d'observation dormant si absent]
  B[Exécution métier inchangée] --> C[Résultats et collecteurs existants]
  C --> S
  S --> Q[File diagnostique bornée et facultative]
  Q --> F[Flux de diagnostic distinct]
  F --> V[Validation puis chronologie]
  UI --> R[Lecture explicite de faits durables]
  R --> V
  B --> M[Messages, comptabilité et registres normaux]
```

### 4.1 Choix du transport

| Option | Verdict |
|---|---|
| Masquer le JSX et garder les snapshots actuels | Refusée : F03 à F08 restent actifs. |
| Ajouter un booléen à chaque requête chat | Insuffisant : fermeture, ouverture en cours de tour, reprises, plusieurs onglets et exécution sur un autre worker ne sont pas couverts. |
| Lire uniquement les registres persistés | Utile pour l'historique, insuffisant pour les choix intermédiaires, le détail du contexte et les intervalles non conservés. |
| Observation facultative séparée + lecture des faits déjà persistés | Retenue : l'affichage peut disparaître sans toucher au flux du chat ; la couverture partielle reste explicite. |

Le flux principal garde ses événements fonctionnels, ses mécanismes de replay et sa trace de
message. Il ne transporte plus de nouveaux payloads debug détaillés. Cela évite de les enregistrer
dans le broker du chat puis de les rejouer sur une interface masquée ou dont les droits ont changé.
Une ancienne forme de diagnostic reçue d'un serveur précédent est ignorée avant projection si
le panneau est inactif ; active, elle peut être présentée comme archive legacy incomplète.

La garantie complète exige le couple serveur/client refondu : un ancien serveur continue ses
traitements même si un nouveau client ignore ses événements. Aucune compatibilité ne doit
réactiver ce chemin. Nouveau serveur/ancien client : le chat reste utilisable, le diagnostic
ancien n'est plus alimenté. Nouveau client/ancien serveur : pas de repli activant l'ancien collecteur ;
le diagnostic indique une version incompatible. Le lot final teste ces combinaisons et documente
la mise à jour coordonnée, sans lancer de déploiement dans cette étude.

### 4.2 Présence distribuée, sans polling sur le chemin métier

L'abonnement est un observateur, jamais un détenteur d'autorité d'exécution. Il porte un identifiant
opaque de viewer, un jeton propriétaire, une génération et une échéance. Sa portée est celle du
compte authentifié et de la discussion/révision ; elle couvre les tours qui s'y exécutent tant que
la surface reste visible. Une sélection d'un run historique est une lecture séparée, sans capture.

Les créations, renouvellements et clôtures sont des opérations idempotentes, conditionnées au
jeton/génération ; une vieille fermeture ne peut pas fermer la nouvelle ouverture. Deux onglets
sont deux viewers : fermer l'un ne retire pas l'autre. Le navigateur n'envoie ni compte arbitraire
à lire, ni jeton d'autorité du run.

Le worker conserve un miroir local à échéance. Le point d'observation ne consulte ni Redis ni
PostgreSQL en l'absence de présence locale. Pas de nouveau balayage périodique au repos.
L'échéance locale ne s'étend pas sans renouvellement confirmé ; elle est dérivée du TTL restant
de la présence serveur et d'une horloge monotone locale, jamais de l'horloge fournie par le client.
Une lecture ou notification arrivée en retard ne redonne pas une durée complète à un ancien bail.

**Décision validée au niveau du protocole : réveil minimal + contrôle temporaire ciblé.**

1. Réserver un viewer ne produit aucune capture. Les réservations comme les viewers attachés
   occupent les capacités compte/instance. Seul l'attachement du flux active la présence.
2. Le passage de zéro à un viewer publie toujours un réveil. Les renouvellements visibles peuvent
   republier un réveil, coalescé globalement ; cela permet à un worker nouvellement lancé de rejoindre
   une observation existante. Aucun coordinateur périodique n'est ajouté au serveur.
3. Le réveil est une enveloppe typée minimale, distincte d'une invalidation, sans compte ni contenu.
   Sa branche se place avant le filtrage PID ; elle ne lit pas Redis et n'attend pas l'observateur.
   Elle programme au plus une tâche possédée. Aucun reloader diagnostique dans le registre des caches.
4. Cette tâche s'abonne au canal de contrôle propre **avant** de lire l'index actif borné. Chaque
   notification suivante nomme une présence ; le worker relit uniquement celle-ci. Une notification
   ancienne relit donc l'autorité actuelle, sans remettre en vigueur un ancien état.
5. Le miroir indexe les portées `(compte, discussion, révision, type de capture)`. Le point métier
   ne parcourt pas les autres viewers : lookup local et échéance, puis retour si inactif. Les détails
   JEV et les détails de tour sont des capacités d'observation distinctes.
6. La dernière disparition déclenche une réconciliation finale bornée. L'état `closing` est posé
   avant cette lecture ; un réveil concurrent mémorise une reprise après nettoyage. Abonnement,
   attente de timeout, file et connexions diagnostiques sont alors fermés et joints.

L'arrêt définitif du propriétaire est un état distinct de ce sommeil : `disposed` est terminal,
posé avant l'annulation, et refuse tout réveil ultérieur, y compris pendant le cleanup. Une
exception ordinaire de projection est confinée à la frontière d'observation et comptée comme
perte ; elle ne remonte jamais vers son appelant métier. Les signaux d'arrêt du runtime ne sont
pas avalés. Ces deux garanties ont fait échouer le prototype avant correction et repassage vert.

Le canal permanent existant reste celui du fonctionnement normal de LIA. Au repos, le diagnostic
n'a ni son propre subscriber, ni scanner, ni retry. Un réveil déjà en vol peut provoquer une ultime
vérification vide : c'est une opération de contrôle/fermeture, pas une autorisation de collecte.
Le verrou de coalescence du réveil n'est **pas** un lease d'autorité : marqueur `SET NX` expirant,
sans renouvellement ni suppression par un propriétaire ; il ne conditionne jamais la capture.

Les mesures comparent aussi le meilleur cas d'un snapshot global en **une** commande Redis :
pour 128 viewers et quatre lecteurs, 65 536 fiches décodées contre 512 en ciblé, environ 7,20 Mo
contre 49,5 ko de réponses. La décision repose sur ce coût structurel et les oracles de cycle de
vie ; les temps locaux ne sont pas des SLI de production. Voir le [rapport de simulation](2026-11-30-debug-panel-simulations.md).

Un cache métier lent peut retarder le réveil initial ; le panneau annonce `connecting` puis
`partial/unavailable` si nécessaire. Une fois l'observateur démarré, ses renouvellements passent
sur son canal propre. Ne pas paralléliser les reloaders de caches pour accélérer le diagnostic.
L'oracle d'isolation est l'absence d'attente et de changement des résultats métier ; l'ajout d'une
branche et de messages bornés ne justifie pas une promesse de coût CPU strictement nul.

Les délais sont calculés par `monotonic_avant_lecture + min(PTTL_reçu, TTL_max_local)` ; une
réponse reçue après cette échéance est refusée. Une version identique ou antérieure ne prolonge
pas le miroir. Redis reste l'autorité du lease : sa disponibilité et son horloge d'expiration
constituent des hypothèses d'infrastructure explicites, pas une garantie contre un serveur fautif.
Une déconnexion connue ferme immédiatement le miroir ; un silence expire au plus tard au lease.
La reprise automatique du client diagnostique est désactivée : seule une nouvelle demande visible
ou un réveil valide peut le relancer. Le client de caches existant conserve sa propre politique.

Une connexion par viewer : attacher deux fois est refusé. Reconnexion ou réouverture crée une
nouvelle identité serveur, avec nouvelle génération locale ; l'ancienne fermeture reste sans
effet dessus. Un UUID fourni par le navigateur ne devient jamais une identité serveur réutilisable
après expiration. Une réponse de réservation perdue se résout par idempotence tant qu'elle est
valide ; devenue caduque, elle ne peut qu'aboutir à une nouvelle réservation inactive.

Le client Redis diagnostique utilise les mêmes paramètres de connexion autorisés mais son propre
pool, créé à la demande, borné et fermé au dernier utilisateur local. Les lectures SSE bloquantes
ont une capacité distincte des commandes courtes. L'admission refuse un surplus au lieu d'attendre
le pool métier. Aucun `XREAD`, ping ou reconnexion de ce client ne persiste au repos. Sources :
[client Redis actuel](../../../apps/api/src/infrastructure/cache/redis.py),
[configuration actuelle](../../../apps/api/src/core/config/database.py).

Les erreurs Redis désactivent la capture ; elles ne bloquent pas le chat. Les contrôles existants
de session, de propriété et de droit debug sont appliqués à l'ouverture, aux lectures et aux
renouvellements. Une révocation publiée ferme les présences ; leur expiration borne aussi une
notification perdue. Pas d'`AsyncSession`, transaction ou verrou tenu pendant le flux ou un wait.

Les limites proposées seront des paramètres dédiés, annoncés par l'API : durée de présence,
intervalle de renouvellement strictement inférieur, viewers par compte/instance, octets par
événement et par observation, événements en file, durée de lecture, rétention et limites d'export.
La proposition initiale passe de 128 à **32 viewers par instance**, réservations comprises, avec
au plus quatre par compte. À 1 Mio de payload par viewer, le stress de 32 buffers a alloué environ
40,5 Mio aux streams seuls. Cela ne mesure pas la mémoire disponible d'une instance LIA : la
configuration doit pouvoir réduire le plafond. La file locale reste bornée globalement par worker,
pas multipliée sans limite par source ; un ordonnanceur équitable dessert les portées actives.
Un dépassement produit une coupure comptée, jamais une attente du producteur métier.

Fermer supprime immédiatement le buffer serveur correspondant ; expirer entraîne sa disparition
par TTL. Renouveler prolonge aussi les clés d'un buffer encore actif. Seuls des tombstones de contrôle
sans contenu peuvent survivre, sous TTL et rate limit de création ; pas d'archive debug serveur
permanente. La lecture ultérieure utilise les faits durables normaux, ou le snapshot local déjà chargé.

La copie est **immuable au moment de l'événement**, jamais une référence vivante sérialisée plus tard.
Elle n'est construite qu'après vérification de la présence et d'une place en file. La projection
déclarée a des limites de profondeur, nœuds, texte et octets ; elle n'appelle ni `repr` d'objets
arbitraires ni parcours illimité. Les sept contre-épreuves du rapport détectent notamment la copie
masquée, l'alias mutable, l'extension tardive, la résurrection, le replay et l'attente sur le bus.

### 4.3 Contrat de données

Créer une enveloppe versionnée et des variantes typées par famille, avec validation serveur et
frontière front sur `unknown`. Ne pas recopier le dictionnaire libre actuel dans une nouvelle API.

| Groupe | Informations requises |
|---|---|
| Identité | Version, discussion/révision, `run_id`, `stream_id`, identifiant d'événement stable, identité du producteur et sa séquence locale ; curseur de transport distinct. Compte établi par l'authentification. |
| Causalité | Identifiant du parent, étape/appel/tentative, groupe parallèle, reprise ou récupération ; absence déclarée si la source n'en possède pas. |
| Temps | Instant UTC observé, offset monotone dans son invocation si disponible, début/fin/durée réellement mesurés ; horodatage de réception distinct. |
| État | État natif et projection explicite : en cours, réussi, échoué, partiel, annulé, interrompu/HITL, non tenté, inconnu ; aucune valeur déduite d'un silence. |
| Preuve | Source, moment de lecture, portée (appel/invocation/run/compte), observé vs relu durablement, provisoire vs réglé. |
| Disponibilité | Disponible, vide, non demandé, désactivé, non observé, indisponible, tronqué ; causes bornées et compteur de coupure. |
| Données | Variante typée et bornée, sans secret, traceback brut ou HTML exécuté ; détails de contenu chargés seulement sur demande visible. |

Les états d'affichage ne deviennent pas un nouvel enum de statut métier. Les prédicats d'échec,
de quota, de blocage et d'action accomplie restent leurs portes canoniques. Un rejet du validateur
ne prouve pas que le plan n'a pas été exécuté. Une tentative échouée suivie d'un succès conserve
les deux événements sans déclarer à tort l'échec final du tour.

Une enveloppe d'identité invalide est refusée ; une section invalide est isolée et signalée, les
autres restent lisibles. Un champ inconnu d'une version compatible ne fait pas planter la vue.
Les erreurs de parsing sont des faits bornés, pas des logs du contenu reçu.

### 4.4 Chronologie et vérité des mesures

- L'unité principale est le run ; chaque `stream_id` est un segment d'invocation. Une reprise HITL
  conserve son lien au tour, mais ne partage pas artificiellement l'origine monotone du processus précédent.
- Les événements sont dédupliqués par identité stable. La séquence locale ordonne les événements
  d'un même producteur ; le curseur du feed indique l'ordre de réception, pas l'ordre causal réel.
  Plusieurs producteurs d'un segment ne partagent pas un compteur par convention. Les timestamps
  et liens explicites situent les événements ; un ordre indécidable reste présenté comme tel.
- Le plan et ses vagues sont une **intention** ; les tentatives et leurs résultats sont l'exécution.
  Les items FOR_EACH sont des enfants identifiés, pas un nombre comparé au seul nombre d'étapes du plan.
- Afficher durée murale, temps jusqu'au premier contenu utile, premier token de réponse, attente HITL,
  durée d'appel et somme des temps de travail comme des mesures distinctes. Réutiliser `journey_timing`.
  La somme des appels parallèles ne constitue jamais une durée de requête.
- Réutiliser les mesures réellement exposées par `JourneyTiming`, sans lui attribuer un état
  terminal qu'il ne conserve pas. La borne finale est capturée à la fermeture réelle par son
  propriétaire, dans le même domaine d'horloge que son début ; elle n'est pas recalculée lors
  d'une ouverture ultérieure. Le statut de fin vient du producteur/registres, pas du SLI du premier token.
- Fin du transport, fin de l'invocation et résultat métier sont trois faits : un flux terminé sur
  une question HITL conserve son état d'attente. La fin propre du transport ne transforme pas
  cette question en opération accomplie.
- Les appels répétés d'un nœud restent distincts. Les regroupements sont une vue secondaire.
  Une date manquante est « non mesurée », pas un offset zéro.
- Un `done` du chat ne signifie pas que tous les traitements différés et coûts tardifs sont réglés.
  Les ajouts enrichissent leur run, sans modifier la chronologie d'un autre tour.
- Une ouverture tardive montre « observation démarrée à… » ; les étapes précédentes relues depuis
  les traces de message ou les registres conservent leur granularité réelle et leurs limites.

## 5. Informations à couvrir et sources de vérité

| Question du lecteur | Source à réutiliser / règle de projection |
|---|---|
| Quelle exécution et quelle entrée ? | Identité admise, source du tour, sélection de discussion, pièces jointes par métadonnées ; texte déjà détenu seulement avec accès à son détail. Ne pas réinterpréter la demande. |
| Pourquoi Pipeline ou ReAct ? | `executed_mode_of`, mode demandé, mode résolu et raison déjà capturée ; Auto n'est jamais affiché comme moteur exécuté. |
| Pourquoi ces domaines et ces outils ? | `query_intelligence`, sélection réelle, snapshot de `build_turn_catalogue`, manifeste offert et autorisations effectives. Si le motif détaillé d'une exclusion n'est pas produit, le dire ; ne pas relancer le catalogue. |
| Qu'a prévu puis fait le Pipeline ? | Plan validé/corrigé, dépendances, FOR_EACH, événements réels de `tool_step_outcomes`, résultat explicite. Montrer les bornes/clamps observés et la différence plan/tentatives. |
| Comment ReAct a-t-il progressé ? | Itérations, outils réellement liés, budget initial/effectif/plafond, extensions, récupérations, coupures de résultats, sortie et raison d'arrêt natives. Le contenu des scripts sandbox reste réservé aux administrateurs ; les autres comptes autorisés voient les métadonnées et le résultat permis. |
| Qu'attendait la confirmation ? | Types HITL, séquence de brouillons, confirmation/refus/annulation, dépendances en attente et invocation de reprise. Aucun clic debug ne confirme un outil. |
| Qu'a reçu chaque modèle ? | Slot et modèle effectivement servis, profil de raisonnement résolu, paramètres autorisés de l'invocation, fenêtre et plafond à cet instant, contexte sélectionné et coupes. Ni nouveau rendu du prompt, ni re-tokenisation pour reconstruire une vérité passée. |
| Que disent les sources ? | Mémoire, espaces/RAG, journaux, connaissances et skills : identifiants autorisés, volumes, état, sélection et coupe observés. Distinguer « pas lu », « vide », « erreur » et « ignoré par configuration ». |
| Quels résultats d'outils ? | Métadonnées natives et MCP, identité de serveur/outils issue des registres, résultat explicite et compte exact/coupé. Les nouveaux domaines passent par le schéma commun, pas par des noms en dur. |
| Que s'est-il passé après la réponse ? | Résultats réels des extractions mémoire/journaux/boucles ouvertes/intérêts, révisions et décisions de publication. Capture conditionnelle dans le producteur, aucune deuxième analyse. |
| Qu'est-ce qui est durablement enregistré ? | Lectures des effets, consultations, décisions et dépenses. Séparer snapshot vivant et lignes réglées ; la présence d'un événement SSE n'atteste pas une livraison durable. |
| Quelle activité JEV ? | Traces natives, tentative, verdict, action/fallback et coût connu. Vue du run lorsqu'il est lié ; vue du compte explicitement choisie pour le reste. Le diagnostic n'active aucune décision JEV. |

Les traces de messages de l'[ADR-133](../../architecture/ADR-133-Execution-Trace-Per-Message.md)
ne sont pas une capture complète : elles sont bornées et agrégées. Elles constituent une source
de faits partiels, jamais un journal exhaustif des appels.
Les contrats des [discussions](../../technical/SECONDARY_CONVERSATIONS.md) et des
[registres](../../technical/AI_ACT_TRACEABILITY.md) restent les autorités de cycle de vie.

## 6. Tokens, dépenses, quotas et ressources

La refonte n'ajoute aucun prompt et ne consomme aucun token pour produire son diagnostic. Elle
n'appelle ni tokenizer, ni recherche vectorielle, ni fournisseur pour compléter une case vide.
Les appels métier et la gestion normale des quotas continuent quand le panneau est masqué.

- Lire les compteurs normalisés et les enregistrements facturés existants. Montrer entrée/sortie,
  lecture de cache, écriture de cache et part à durée prolongée, raisonnement quand fourni.
  Une part de cache ou de raisonnement ne s'additionne pas deux fois à son total parent.
- Le coût global facturé du run vient de l'autorité de facturation, dont
  `MessageTokenSummary.billed_cost_eur`, avec son instant de règlement. Les lignes détaillées
  restent réconciliables ; les appels échoués facturés et les fallbacks payants demeurent comptés.
- Identifier modalité, payeur et portée. Google/Maps, images, TTS, STT et JEV ne deviennent pas
  implicitement des tokens de chat. Une estimation de coût sur clé personnelle Live est signalée
  comme telle ; elle n'est pas ajoutée au registre plateforme.
- L'état « inconnu/non tarifé/pas encore remonté » n'est jamais un zéro. Un coût tardif est une
  mise à jour du même run, pas une nouvelle facture du panneau.
- Afficher les verdicts de quota et les limites effectivement consultés, datés, en utilisant
  les règles compte/instance/payeur existantes. Ne pas faire une requête supplémentaire à chaque
  événement pour simuler un solde « temps réel » ni créer un nouveau quota métier.
- Le panneau a ses propres bornes de débit, mémoire et taille de lecture pour protéger le service.
  Un consommateur lent perd des détails avec une coupure déclarée ; le modèle n'attend pas sa file.
- Toute mesure de non-régression compare les mêmes entrées, y compris la géométrie du chat.
  Le surcoût visible doit être mesuré et borné ; « aucun coût CPU » serait une promesse fausse.

## 7. Mémoire, persistance, permissions et registres

Les collecteurs de tokens, l'autorité d'exécution, les effets, les consultations, les décisions,
les statistiques JEV, les observations JEV configurées pour le produit et les apprentissages
autorisés sont **métier**, même si le panneau les lit. Leur collecte ne doit jamais dépendre de lui.
Les copies de détails, l'assemblage de diagnostics, leur sérialisation et leurs caches lui appartiennent.

La projection peut observer les collecteurs pendant qu'ils vivent ; elle ne les consomme pas par
`pop`, ne les remet pas à zéro et n'y écrit aucune décision. En particulier, plusieurs viewers
ne doivent pas se voler les extractions différées. Les compléments sont attachés par identité,
pas par « dernière entrée ». Le snapshot `settled=False` des décisions est conservé comme tel.

Pas de nouveau champ de checkpoint pour une donnée uniquement diagnostique. Les références
fonctionnelles des journaux restent dans leur contrat existant. Les anciennes données debug
présentes dans un checkpoint ne sont ni nécessaires au nouveau panneau ni supprimées par une
migration hasardeuse. La production de nouvelles copies devient conditionnelle et éphémère.

Les nouvelles familles Redis déclarent leurs portées : présence/cache par compte et index de
contrôle global distinct. Les buffers sont bornés en octets, en nombre et en durée ; les données
de contenu autorisées sont chiffrées avec le mécanisme existant. Aucun secret fournisseur, cookie,
entête d'autorisation, jeton de run ou corps d'erreur brut n'est transmis.

L'historique local reste borné et versionné dans la portée existante. Il ne conserve que des
résumés autorisés ; les détails bruts restent éphémères. Lecture/validation/écriture seulement
pendant l'affichage. La purge de confidentialité existante à la déconnexion/changement de compte
reste obligatoire : c'est une fermeture, pas une collecte en arrière-plan. Au reset ou changement
de révision, les réponses tardives de l'ancien scope sont refusées. Aucune lecture d'une annexe
supprimée ne doit être réattribuée à Principale.

L'export est une action explicite sur les observations déjà chargées, avec version, portée,
troncatures et données retirées annoncées. Il ne relance aucun fetch après fermeture et ne prétend
pas être une extraction exhaustive du registre ni une preuve cryptographique.

## 8. Parcours et conception UI

### Lecture en trois niveaux

1. **Résumé du tour** : demande courte, discussion, moteur exécuté, état réel, durée murale et
   coût connu/provisoire. Signal des erreurs, attentes et informations manquantes.
2. **Chronologie** : liste verticale chronologique, appels parallèles regroupés visuellement,
   segments HITL identifiés, transitions et étapes différées ; filtre local « Tout / Anomalies /
   Modèles / Outils / Contexte ». Les filtres n'altèrent ni collecte ni totaux.
3. **Détail d'un événement** : pourquoi, entrée autorisée, résultat, source et limites ; lien vers
   les détails de registre existants lorsque disponibles. Les détails lourds restent repliés.

Le bandeau distingue « connecté », « reconnexion », « observation interrompue », « accès retiré »
et « couverture partielle ». Une réponse sans outil possède une chronologie courte, pas sept
accordéons vides. Une section inapplicable ne suggère pas une panne.

### Interactions

- Ouvrir depuis une commande nommée du chat ; état fermé par défaut de la session d'interface.
  La préférence d'autorisation existante n'ouvre plus automatiquement une capture.
- Réutiliser le panneau desktop et sa mécanique de redimensionnement clavier, avec fermeture visible.
  Sur mobile, employer le `Dialog` existant en plein espace utile, avec safe areas et défilement interne.
- Distinguer l'espace réellement réservé au chat de l'ouverture du diagnostic. Ne pas appliquer
  le retrait de largeur desktop à une superposition mobile.
- À l'ouverture : focus sur le titre/commande principale ; Escape ferme ; à la fermeture le focus
  revient au déclencheur s'il existe, sinon au point de retour déclaré du workspace.
- Les mises à jour ne volent ni focus ni position de lecture. Le sélecteur conserve une exécution
  explicitement choisie ; choisir la plus récente permet de revenir à l'exécution courante.
- Un statut possède un texte et une icône, pas seulement une couleur. Les unités, dates et sommes
  utilisent les formateurs localisés existants ; les heures suivent la zone d'affichage du compte.
- Le lecteur d'écran reçoit les transitions importantes, pas tous les tokens ni chaque appel.
  Liste sémantique, boutons natifs, noms accessibles traduits, états disabled/loading/error.
- Utiliser les primitives, rayons, couleurs et contrastes du design LIA. Pas de texte microscopique
  ni d'opacité décorative pour des informations essentielles. Reflow à 320 px et zoom élevé.
- Une sélection ou un filtre peut être conservé localement sans exécuter de calcul pendant la
  fermeture. Les détails de registre se lisent sur demande ; les flux discussion et JEV suivent
  le panneau entier, même lorsque leur onglet n'est pas sélectionné. Pas de HTML externe exécutable.

L'inspection visuelle de l'interface actuelle n'a pas été réalisée : aucun conteneur de dev n'était
en cours. Ces choix sont une conception fondée sur les composants, pas une validation esthétique.

## 9. Cartographie des impacts et risques

| Surface | Impact prévu | Risque | Mesure et oracle |
|---|---|---|---|
| Chat / World / slots conservés | Montage paresseux, observateur séparé | Activité d'une discussion invisible ; arrêt accidentel du chat | Compteurs nuls hors scope ; tour normal mené à terme après fermeture. |
| SSE et replay | Flux diagnostic séparé ; identité native | Doublons, compléments attribués au mauvais run, fuite via replay | Mélange de deux runs/révisions/streams et replay déterministe ; aucune donnée debug sur transport normal. |
| API d'observation | Routes propres, droits et leases | Accès indu, révocation perdue, ancien onglet fermant le nouveau | Deux comptes, deux onglets, deux workers ; jeton/génération et expiration, panne Redis. |
| Exécution / callbacks | Points d'observation inactifs par défaut | Latence ajoutée, exception diagnostique propagée | Fabrique non appelée masqué ; file saturée, sérialisation fautive, worker diagnostic arrêté ; sorties métier égales. |
| Contexte et mémoire | Suppression des copies inutiles | Perte de révisions ou variation de prompt | Parité texte/ids/révisions et prompts exacts ; test différentiel avec collecte désactivée. |
| Extractions et JEV | Publier le résultat existant | Analyse doublée, coût supplémentaire, suppression de l'observation métier | Espions sur appels et écritures ; mêmes extractions/quota/statistiques quelle que soit la visibilité. |
| PostgreSQL / registres | Lectures courtes uniquement | Transaction pendant un flux, lecture prématurée prise pour commit | PostgreSQL jetable, états pending/settled, transactions observées ; aucune ligne créée par le panneau. |
| Coûts / temps | Projections corrigées | Addition des parallèles ou des sous-compteurs ; faux zéro | Oracles chiffrés déterministes, rapprochement avec facturation, dates manquantes explicites. |
| Typage / payloads | Validation avant utilisation | Une section cassée abat tout le panneau ; contenu non borné | Fuzz de formes/tailles, section isolée, frontière d'erreur indépendante du chat. |
| Stockage navigateur | Accès uniquement visible et borné | Données d'un ancien compte/révision, quota de stockage atteint | Corruption, indisponibilité, purge existante, limite octets/nombre, fermeture avant résolution. |
| UI / responsive | Surface mobile, focus, commandes traduites | Soustraction de largeur incorrecte, focus perdu, scroll instable | Scénarios clavier, 6 langues, zoom, moteurs ; géométrie chat contrôlée. |
| Documentation / ratchets | ADR et docs synchronisées | Conception présentée comme livrée ; dette augmentée | Statut par lot, preuves fraîches, aucune baseline relevée ; audit documentaire en preview. |

Les risques de première priorité sont F06 (observation qui agit), F09 (identité), F07/F08
(séparation diagnostique/métier) et l'arrêt distribué. La cosmétique vient après leurs oracles.

## 10. Stratégie de preuve et auto-évaluation

Les [tests directeurs et lots](2026-11-30-debug-panel-plan.md) imposent une preuve de l'invariant
avant de déplacer le premier point d'observation. Les suites ciblées actuelles sont vertes, mais
elles ne testaient pas cette garantie de visibilité. Les sondes de caractérisation ont confirmé
des comportements à corriger ; leur succès ne signifie pas que la refonte est déjà réalisée.

| Question finale | Verdict honnête |
|---|---|
| L'intention, les frontières et les choix structurants sont-ils définis ? | Oui, avec une définition explicite de visibilité et de fermeture distribuée. |
| Les hypothèses déterminantes ont-elles été confrontées au code ? | Oui : autorisation/visibilité, identité, activité des extractions, contexte mixte, chronologie, comptabilité et transport ont été vérifiés et contre-vérifiés. Les nouveautés proposées ne sont pas prétendues existantes. |
| Tokens, coûts, registres, mémoire et mobile sont-ils cadrés ? | Oui dans le contrat et les oracles ; leur qualification d'implémentation reste à réaliser. |
| Peut-on commencer le développement sans décision métier manquante ? | Oui. Le transport, son propriétaire, ses courses, ses bornes et le traitement des pannes sont arrêtés. Aucun arbitrage métier bloquant identifié. Les tests permanents et les branchements restent à réaliser dans l'ordre du plan. |
| Le caractère générique est-il établi ? | Le contrôle dépend de portées et d'identités, pas de noms d'outils, de fournisseurs ou de domaines. Les projections lisent les contrats existants. La parité concrète de chaque branche native/MCP sera prouvée lors de son déplacement. |
| La solution est-elle optimale ? | Le choix le plus sobre parmi les alternatives évaluées satisfait les contraintes : aucun scanner permanent, renouvellement ciblé, copie bornée, zéro nouveau modèle. Sa meilleure complexité est mesurée. Aucun optimum universel ni latence de production n'est prétendu. |
| Est-elle fiable et robuste ? | Le protocole expérimental passe 51 tests, dont 1 440 transitions, des processus séparés, la disparition des connexions diagnostiques vérifiée côté Redis et deux corrections issues d'oracles rouges ; la couture au bus passe trois sondes sur le handler réel transformé en mémoire. Les garanties d'intégration HTTP/React, PostgreSQL, UX et de charge réelle restent des critères de livraison. |
| L'analyse garantit-elle à 100 % la réussite et l'absence de régression ? | Non : une analyse ne certifie pas du code inexistant. Les réserves de choix architectural ont été levées ; les obligations de qualification sont localisées et ne sont pas des décisions laissées en suspens. |

La qualification actuelle couvre Redis réel et le protocole dans plusieurs processus de test,
pas les workers applicatifs LIA. Elle ne couvre pas PostgreSQL, le nouveau parcours navigateur,
un fournisseur réel ou un déploiement. La conception peut entrer en TDD sans nouvelle étude de
transport ; la livraison reste conditionnée aux oracles de non-régression et aux gates du plan.
