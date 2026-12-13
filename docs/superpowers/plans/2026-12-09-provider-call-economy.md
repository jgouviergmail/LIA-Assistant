# Économie des appels aux fournisseurs — audit et plan (2026-12-09)

> Plan daté (document de travail, français admis). Origine : incident de production du
> 2026-12-09 dans Outils › E-mails, puis demande du propriétaire : « une gestion optimisée des
> appels aux API, tant pour les quotas que pour le traitement par l'application, et par principe
> — à condition de ne dégrader ni le fonctionnement technique, ni le fonctionnel, ni l'expérience
> utilisateur ». Audit complet demandé pour tous les outils et tous les fournisseurs, puis une
> règle inscrite dans les bonnes pratiques générales.

## 1. L'incident, mesuré (lecture seule, production)

- 10 h 29-10 h 34 UTC : 11 déplacements (dont 8 mises à la corbeille) et 6 changements « lu »
  d'un même compte → environ 960 appels Gmail. Les actes eux-mêmes : 17 appels.
- 55 appels mis en attente par NOTRE limiteur (`BaseOAuthClient._rate_limit` : 600 appels par
  60 s glissantes, par compte et par type de connecteur), jusqu'à 10 s chacun, la suppression
  suivante comprise. Google n'a rien refusé (aucun `api_rate_limited_retrying`).
- Cause : chaque acte relisait TOUS les compteurs (Gmail : un appel par libellé, 43 pour ce
  compte, 2,6 s) et le panneau d'analyse (une lecture de fil par ligne non répondue), sans rien
  réutiliser, car toute écriture vieillit la génération du cache de la boîte.

## 2. La semaine, mesurée (Prometheus, Loki ; tous comptes ; prod = Google seulement)

| Connecteur | Appels / 7 j | Routes dominantes |
|---|---|---|
| Gmail | 28 287 | `messages.get` 8 374 · `labels.get` ≈ 10 600 (= 249 relectures des compteurs × 43) · `threads.get` 4 795 · `history` 2 457 · `messages.list` 1 155 · `profile` 239 |
| Agenda | 14 785 | `events.list` 6 111 · `calendarList` 5 893 (dont 29 par l'écran Outils) · `events.get` 2 777 |
| Tâches | 6 086 | listes 2 483 (130 par l'écran Outils) · tâches 1 887 · `tasks.get` 1 716 |
| Contacts | 559 | `connections` 389 · `people/{id}` 79 · `searchContacts` 75 |
| Drive | 538 | `/changes` 248 · `files/{id}` 167 · `files` 68 |

Limiteur sur la semaine : 190 attentes et 12 refus (notre propre 429) pour `GoogleGmailClient`.
**Plus de 90 % des appels Agenda et Tâches viennent HORS de l'écran Outils** (détecteur de
moments, battement de cœur, briefing, assistant, routines, analyse des mails).

## 3. Méthode

Quatre audits du code en lecture seule (agenda ; tâches et contacts ; e-mail hors correctif ;
fichiers, lampes et mécanismes transverses), chacun attribuant les mesures aux chemins d'appel
et argumentant la non-dégradation de chaque correctif. Les constats marqués **vérifié** ont été
relus dans le code ; les autres sont des déductions des auditeurs, à vérifier avant leur lot.
Un registre condensé des quatre rapports est conservé hors dépôt.

## 4. Lot 1 — FAIT (2026-12-09, non commité)

- Après un acte, seuls les compteurs que l'acte a pu changer sont relus (`figuresMoved`,
  `UnreadScope`, trois fournisseurs, borne publiée `counts_folders_max`, fusion par
  `acceptUpdate`, une seule lecture en vol) — amendement ADR-369 du 2026-12-09. Coût d'une
  suppression ESTIMÉ ~70 → ~20 appels, à MESURER en production une fois déployé.
- Le libellé `operation` des métriques ne laisse plus passer d'identifiant de ressource
  (`Label_102`, ids Drive courts, `:updateContact`, `search(q=…)`, `:/chemin:`) — amendement
  ADR-317. C'est l'instrument de mesure de tout le reste.
- **M2 FAIT, Gmail ET Outlook** (même jour, non commité) : les trois lecteurs d'un message ouvert
  (message, HTML, désabonnement) partagent une lecture entre workers (`message_flight.read_once`,
  une porte pour les deux) ; Outlook gagne une génération de cache que toute écriture déplace
  (`mail_cache_generation`, mécanisme commun) ; la conversation part du fil que la ligne connaît
  (`thread_id`). Ouverture : 5 appels au plus → 2, sur les deux fournisseurs. Les voies de
  désabonnement gardent leur route, qui ne coûte plus d'appel propre. Le partage est un CHOIX
  explicite des lecteurs de l'écran (`shared=True`) : tout autre lecteur (résultats d'une
  recherche, assistant) lit comme avant, et une lecture fraîche hors partage contourne toujours
  le cache entier (contrat du 30/09, qu'une première version avait rompu : vu par la suite
  complète, corrigé, deux mutations à l'appui).
- **Seconde cause, côté page, trouvée par le parcours navigateur** : les notifications « Undo »
  restaient dépliées en haut de l'écran ; trois recouvraient la commande de la quatrième
  suppression (390, 1024, 1280 px mesurés ; libre à 1440 et 1920) pendant 5 s. Elles se rangent
  désormais en pile (`components/ui/toaster.tsx`, tous les écrans) ; chaque « Undo » reste.
- Preuves navigateur (`e2e/smoke/workbench-mail.spec.ts`, paquet de production) : quatre
  suppressions d'affilée faites pendant que la première lecture des compteurs est retenue, puis
  une seule lecture pour les trois suivantes, jamais deux à la fois, rien que la boîte de
  réception et le libellé touchés ; commande suivante à portée à 390, 1024 et 1280 px. 239
  parcours voisins verts.

## 5. Constats, par ordre d'impact

Notation : gain estimé par les auditeurs, au volume mesuré ; S/M/L = effort.

### E-mail (Gmail d'abord ; parité Outlook/iCloud notée)

| Id | Constat | Correctif proposé (sans dégradation) | Gain | Effort |
|---|---|---|---|---|
| M1 | Le **sondage** des compteurs (toutes les 2 min, page visible) relit tous les libellés (~44 appels) | Sondage validé par l'historique Gmail : 1 `history.list` ; relire seulement les libellés touchés ; ancre périmée → lecture complète | 3 500-7 000 appels/sem. | M |
| M2 | **FAIT (section 4)** — **Ouvrir un message** le lit 3-4 fois (`read_message` sans cache — **vérifié** ; HTML, désabonnement, images lus en même temps → tous ratent le cache) + l'ancre de conversation relit le message pour son `threadId` | Lecture fraîche qui écrit le cache + `single_flight` ; passer `thread_id` ; voies de désabonnement tirées des en-têtes déjà lus | ~500-650 `messages.get`/sem. ; 5-6 → 2 appels par ouverture | S-M |
| M3 | « Répondu ? » (`threads.get`, 10 unités) relu à chaque liste, panneau, battement, briefing, outil | État par fil validé par l'historique (jamais par l'âge) | 2 000-3 000/sem. | L |
| M4 | Une page de liste = `messages.list` + 25 `messages.get` sans cache | Métadonnées par message validées par l'historique ; ids toujours listés en direct | 1 800-2 700/sem. | L |
| M5 | (socle) Pas de **fil des changements** de la boîte | Un lecteur d'historique par compte (ancre Redis, `shared_flight`) servant M1, M3, M4, M6, M7 | — | L |
| M6 | L'analyse relit l'index de la boîte toutes les 30 min même sans changement | Sans changement dans l'historique → rien | 400-1 000/sem. | M |
| M7 | Un réveil push lit l'historique une fois PAR consommateur | Une lecture depuis l'ancre la plus ancienne, filtrée par consommateur | 600-1 200/sem. (estimé) | M |
| M8 | Adresse propre (`profile`) relue à chaque usage ; synchro push relit `profile` toutes les 6 h même avec un canal valide | Adresse en cache par autorisation (change avec la reconnexion) ; synchro : `profile` seulement si renouvellement | 150-200/sem. | S |
| M9 | `batchModify` (50 unités) pour un seul message | `messages.modify` (5 unités) quand un seul id | unités | S |
| M10 | Le briefing lit le compteur SPAM qu'il n'affiche pas | Ne lire que la boîte de réception | faible | S |
| M11 | Toute écriture invalide TOUT le cache de la boîte (génération) | Invalidation par message/fil (corps et en-têtes immuables) — avec M5 | — | M |

Outlook : ouverture d'un message = 4-5 GET identiques (même correctif que M2 — FAIT, section 4). iCloud : déjà en
cache. Le fil des changements a un équivalent Graph (delta) ; IMAP n'en a pas de bon marché.

### Agenda (les trois fournisseurs partagent les chemins)

| Id | Constat | Correctif proposé | Gain | Effort |
|---|---|---|---|---|
| C1 | **Détecteur de moments** : lit l'agenda toutes les 5 min (**vérifié**) pour ~156 passages/jour/compte, alors que le résultat ne change qu'aux fins d'événements | Lire à chaque fin d'événement connue + plafond 15 min (le délai de suivi), le push forçant une lecture ; variante sûre : cadence 10 min | ~55-65 % des appels agenda (estimé) | M |
| C2 | Une lecture liste les calendriers **deux fois** quand le calendrier par défaut est un nom (**vérifié** : `resolver.py` puis `calendars_to_read`) | Mémoriser `list_calendars` par instance de client (un déclencheur) : exact | ~400/jour (estimé) | S |
| C3 | La liste des calendriers (quasi statique) n'est jamais en cache | Cache par compte ~10 min, invalidé par les écritures de LIA et les changements de connecteur ; jamais pour une cible d'écriture | 150-250/jour | M |
| C4 | Plusieurs lecteurs de fenêtres recouvrantes à chaque battement (garde « occupé », contexte, départ) | Un instantané par battement (union des fenêtres), `shared_flight` | 100-200/jour | M-L |
| C5 | L'analyse des mails relit les calendriers et rouvre le client PAR JOUR | Une liste par passe, une fenêtre par calendrier | selon volume | S-M |
| C6 | Outils : relecture de toute la fenêtre après chaque acte ; `update_event`/`respond` Google relisent l'événement déjà lu | Relire le(s) seul(s) calendrier(s) touché(s) ; passer l'événement déjà lu | faible volume | S-M |
| C7 | iCloud : `get_calendars()` à chaque appel, `get_event` = REPORT sur ±365 j | Mémoriser par instance ; fenêtre étroite quand la date est connue | (pas de compte en prod) | S |

### Tâches et contacts

| Id | Constat | Correctif proposé | Gain | Effort |
|---|---|---|---|---|
| T1 | Résolution des listes par nom : `find_task_lists` lit les listes puis `default_task_list_id` les relit (**vérifié**) ; ~75 % des lectures de listes ne sont suivies d'aucune lecture de tâche (déduit) | Une lecture des listes par déclencheur, transmise ; cache court nom → id, revérifié en direct avant toute réponse négative | ~200-250/jour | S-M |
| T2 | `find_task_lists` sonde chaque liste par tâche inconnue puis jette ce qu'il a lu ; l'aperçu et la mise à jour relisent la tâche | Réutiliser l'enregistrement sondé ; indice tâche → liste vérifié par la lecture que l'acte fait déjà | ~150-230/jour | M |
| T3 | `update_task` Google = GET + PUT (Microsoft : PATCH) | PATCH partiel (une preuve réelle d'abord) | 1 appel par écriture | S-M |
| T4 | Aucun lecteur de tâches ne partage sa lecture ; une routine `task_overdue` lit tout toutes les 10 min en contournant le cache du briefing | Instantané par déclencheur (`shared_flight`) ; la routine lit la section du briefing | jusqu'à 576/jour par routine | M |
| T5 | Écran Tâches : relecture complète après chaque case cochée ; listes lues en double à l'ouverture | La ligne vient de la réponse ; relecture regroupée seulement si l'ordre change | modéré | M |
| T7 | Préchauffage des contacts à chaque tour de chat, probablement sur une clé que personne ne lit | Mesurer, puis aligner ou supprimer (code mort) | ≤ 389/sem. | S |
| T8 | Écran Contacts : page relue après un acte local ; groupes lus deux fois | Retrait/remplacement local exact ; une lecture des groupes | faible | S |

### Fichiers, lampes

| Id | Constat | Correctif proposé | Gain | Effort |
|---|---|---|---|---|
| F1 | **Lampes** : tout le pont (5 GET successifs) relu après chaque acte (**vérifié**) | Ne relire que les lampes (et les scènes après une scène) | ~4 appels par acte | S-M |
| F2 | Drive `/changes` : le fil est lu AVANT de prendre le verrou de synchro ; refusé → relu au balayage suivant | Vérifier le verrou avant de lire ; intervalle propre au fil Drive (décision) | relectures jetées | S |
| F3 | Détail d'un fichier : chemin parent relu (2k+3 appels) ; id racine (immuable) relu à chaque fois | Id racine en cache ; chemin du dossier réutilisé ; pas de chemin sur une relecture non demandée | ~k par lecture | S-M |
| F4 | Déplacement vers la racine : id racine lu par fichier ; parcours d'arbre listant chaque dossier deux fois | Résoudre une fois ; une seule liste par dossier (preuve d'équivalence) | faible | S-M |
| F5 | Hue `/clip/v2/resource` en un seul appel | À mesurer sur un vrai pont avant tout | 5 → 1 | M |

### Mécanismes transverses

| Id | Constat | Correctif proposé | Effort |
|---|---|---|---|
| X1 | Le limiteur dort à l'aveugle (1, 2, 3, 4, 5 s puis 429) et ne distingue pas l'acte de la personne d'une lecture de fond | Attendre exactement la libération d'une place ; voie « interactive » prioritaire (le fond admis sous ~80 % de la fenêtre, avec un plancher) | M |
| X2 | Une lecture abandonnée par la page continue jusqu'au bout côté serveur | Lectures GET seulement : s'arrêter quand le client est parti | M |
| X3 | Libellé de métrique fuyant des ids — **corrigé au lot 1** | — | — |
| X4 | Disjoncteur OAuth jamais consulté (`_make_authenticated_request` sans appelant — **vérifié**) ; il compterait un 429 comme une panne (contraire à ADR-108) | Supprimer, ou câbler sur 5xx/réseau seulement | S-M |
| X5 | `Retry-After` Microsoft non borné ; iCloud relance aussi les écritures (pas de `may_resend`) | Borner ; ne jamais renvoyer un acte | S |
| X6 | Un client HTTP (et une poignée de main TLS) par requête | Client partagé par processus — après mesure | M-L |
| X7 | La relecture « retour sur la page » ignore les lectures faites par les actes | Remettre le minuteur à chaque lecture | S |

## 6. Variantes écartées (elles dégraderaient)

- Mettre en cache « répondu ? », une page de liste ou les compteurs **par l'âge** : une réponse
  envoyée depuis un autre appareil resterait invisible le temps du cache. Seule la validation par
  le fil des changements est acceptable.
- Ralentir le sondage des compteurs, le battement de cœur ou une routine : retarderait ce que la
  personne voit ou reçoit.
- Le lot HTTP (« batch ») Google ou Graph pour « économiser » : chaque sous-requête est décomptée
  du quota ; il contournerait notre limiteur sans rien économiser.
- Mettre en cache la liste des listes de tâches pour les vues de l'écran : une liste créée ailleurs
  apparaîtrait en retard.

## 7. Lots proposés

1. **Lot 1 — FAIT** (section 4).
2. **Lot 2 — corrections exactes et petites** : M8, M9, M10, C2, C6b, T1a, T2a, F1, F2a,
   F3 (id racine), F4a, X4, X5, X7, T7 (après mesure).
3. **Lot 3 — le fil des changements de la boîte** (M5, puis M1, M3, M4, M6, M7, M11 ; Graph delta
   ensuite).
4. **Lot 4 — lecteurs de fond** : C1, C3, C4, C5, T4, T3 (après preuve).
5. **Lot 5 — limiteur et serveur** : X1, X2, X6 (après mesure).
6. **Lot 6 — instrument** : un libellé `caller` (route, tâche planifiée, outil) sur les métriques
   des connecteurs ; un budget d'appels par parcours tenu par un test.

Décisions du propriétaire avant le lot concerné :
- C1 : fins d'événements + plafond 15 min (heure de service inchangée ; un événement saisi dans le
  passé détecté jusqu'à 15 min plus tard) — ou cadence 10 min — ou rien.
- C3 : jusqu'à ~10 min de retard pour un calendrier ajouté hors de LIA, pour les lecteurs de fond
  seulement (l'écran Outils reste en direct).
- F2b : intervalle minimal du fil Drive (fraîcheur des espaces de N minutes).
- T3 et F5 : une preuve réelle (une tâche jetable sur Google Tasks ; le pont Hue du propriétaire).

## 8. La règle générale (proposée)

Nouvel ADR « Un appel au fournisseur se dépense sur ce qui a changé », et dans `CLAUDE.md` :
une règle systémique (2-4 lignes) et un point de la liste de revue. Esprit : une relecture après
un acte ne demande que ce que l'acte a pu changer ; ce qui est quasi statique se lit une fois par
déclencheur et se met en cache là où une écriture de LIA l'invalide ; un changement s'apprend du
fil du fournisseur avant toute relecture ; rien n'est mis en cache par l'âge là où la personne
verrait la différence ; chaque appel est compté par appelant et un parcours a un budget tenu par
un test.
