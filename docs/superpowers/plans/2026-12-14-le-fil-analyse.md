# Le fil — analyse technique et fonctionnelle

**Date :** 14/12/2026. **Statut :** analyse arbitrée par le propriétaire (§3) ; aucun code écrit.
Rédigée inline. Chaque constat porte sa preuve (fichier lu) ; ce qui n'est qu'estimé est marqué « ≈ ».

---

## 1. Synthèse d'alignement

### 1.1 Périmètre cible

Une page « Fil » (`/[lng]/dashboard/feed`), porte d'en-tête entre Accueil et Chat. Une seule liste de
cartes, de la plus récemment AJOUTÉE à la plus ancienne. Chaque carte : icône du type, titre, heure et date
de son ajout au fil, descriptif court mais utile (qui porte l'heure propre de l'élément : « Demain
10:00–11:00 »), illustration (météo, média, news, santé, image partagée).

Contenu : les nouveautés (dans la profondeur choisie : 1 jour, 1 semaine, 2 semaines par défaut, 1 mois)
et l'à-venir proche (+24 h ; cinéma +7 jours ; météo du jour et du lendemain). Mise à jour selon
l'intervalle choisi (15 min, 30 min, 1 h par défaut, 4 h, 12 h, 24 h) et bouton. Filtre par type. Retrait
d'une carte (bouton au bureau, glissement au téléphone), retrouvable ensuite. Un clic ouvre l'élément dans
sa page (sauf les notifications proactives et d'intérêt, non cliquables).

**Valeur :** un coup d'œil agréable sur tout le contexte de la personne et de l'application, sans ouvrir
dix écrans, et sans aucun coût de modèle.

### 1.2 Sources : chaque type a déjà sa porte

| Type | Porte existante (vérifiée) | Illustration | Clic |
|---|---|---|---|
| E-mails urgents / importants | `mail_analysis_items.priority` ∈ {urgent, important}, ligne visible, `left_at IS NULL` ; en-tête et analyse chiffrés, déchiffrés à la lecture (`mail_analysis/models.py`, `vocabulary.py`, ADR-399) | — | `mailHref` (`web/src/lib/briefing-tools.ts`) |
| RDV +24 h | `open_active_calendar` + `read_owned_events` (`briefing/fetchers.py`) | — | `eventHref` |
| Tâches +24 h | `read_every_task_list` + `tasks_card.in_window` | — | `taskHref` |
| SMS reçus | `sms_messages` (entrants), `sms/read_authority.require_read`, identités d'affichage ; codes d'accès jamais stockés (`sms/sensitive_filter.py`) | — | page SMS, message ciblé (paramètre de `SmsFocusedMessage` à confirmer en L7) |
| Rappels +24 h | `ReminderService.list_pending_for_user` | — | `remindersHref` |
| Anniversaires +24 h | `briefing.fetchers.fetch_birthdays` (annuaire du fournisseur de contacts actif, cache jusqu'à minuit local) | — | `birthdayHref` |
| Météo | `read_weather_days` (jour, lendemain ; cache partagé par lieu), `read_weather_page_alerts` (officielles), `weather_alert_firings` (alertes de LIA) ; lieu = `UserLocationService.get_effective_location` (position partagée fraîche et loin du domicile > domicile > aucun) | scène météo (`WeatherIllustration`) | `/dashboard/weather` |
| TV soirée | guide, vue `prime` (`media/views.TvView.PRIME`), filtrée par `favorite_channels` et `favorite_tv_genres` | image de l'émission (proxy Média) | lien d'adresse de Média (`readMediaLink`) |
| Cinéma +7 j | `read_cinema_view` (listes TMDB en cache), `favorite_cinema_genres` | affiche (proxy) | lien Média (film) |
| Stream nouveautés | sélection `recent` de l'instantané en cache, gardée si la sortie TMDB tombe dans la profondeur ; plateformes et genres favoris (`media/stream_tonight.py`, `stream_selection._ranked`) | affiche, logos des plateformes | lien Média (œuvre) |
| News | `read_news_page` avec `my_categories` sous `news_snapshot()` | image (proxy News) | `/dashboard/news/[articleId]` |
| Réunions | `meetings.status = ready` | — | `/dashboard/meetings/[id]` |
| Workboard | `workboard_ticket_events` (actions de LIA ou d'un pair) | — | `/dashboard/workboard/[id]` |
| Santé | `HealthMetricsService.compute_kind_summary` / `compute_kind_daily_breakdown` (pas, fréquence cardiaque) | courbe sur 14 jours | `/dashboard/health` |
| Initiatives | `heartbeat_notifications` (déclencheurs tick, push ET moments anticipés : colonne `trigger`) | — | non cliquable |
| Discussions proactives | `discussion_openings` (sujet, état publié) | — | non cliquable |
| Centre d'intérêt | `interest_notifications` | — | non cliquable |
| Routines exécutées / à venir | `scheduled_action_runs` (un passage, son issue) ; `scheduled_actions.next_trigger_at` (activées, horloge) | — | Réglages › Actions planifiées |
| Messages relayés des pairs | `peer_messages` (reçus, délivrés) | — | Alertes › messages relayés |
| Partages des pairs | `peer_image_shares` (image reçue), `peer_capability_transfers` (compétence reçue), `peer_domain_shares` (agenda ou tâches ouverts par un pair) | l'image partagée | sa page (galerie, compétences, Relations) |

Exclu, et pourquoi : les alertes TV envoyées (aucune trace durable, seulement le message du chat).

Briques transverses réemployées : la doctrine d'Activité (ADR-234 : totaux exacts, coupures dites,
sources en échec nommées) ; les liens vers Outils (`lib/briefing-tools.ts`, `components/dashboard/card-pages.ts`) ; les tons
de domaine des cartes de l'Accueil (`DOMAIN_ICON_TONE`) ; `ui/swipe-row.tsx` ; `ui/list-toolbar.tsx` ;
`UpdatedAtBadge`.

### 1.3 Ce que dit chaque carte (textes utiles, aucun modèle)

| Type | Titre | Descriptif |
|---|---|---|
| E-mail | objet | expéditeur ; résumé, date limite et « réponse attendue » de l'analyse |
| RDV | intitulé | « Demain 10:00–11:00 » ; lieu ; visio |
| Tâche | titre | liste ; « à faire aujourd'hui / demain » |
| SMS | expéditeur (nom du contact) | extrait |
| Rappel / anniversaire | texte du rappel / nom | heure / âge si connu |
| Météo | « Aujourd'hui » / « Demain » ou l'alerte | min/max, ciel, pluie ; niveau et période de l'alerte |
| TV / Cinéma / Stream | titre | chaîne et heure / date de sortie / plateformes ; genres ; début du synopsis |
| News | titre | source ; chapô |
| Réunion | titre | durée ; premier point du compte rendu |
| Workboard | titre du ticket | ce qui a changé (« en cours → terminé », « assigné à… ») et par qui |
| Santé | « Pas » et « Fréquence cardiaque » du jour | valeur et écart à la moyenne sur 14 jours |
| Notifications, discussions | premier fragment du texte / sujet | suite du texte, tronquée |
| Routine | titre | issue et heure du passage / prochaine échéance |
| Pairs | qui | ce qui est relayé ou partagé |

---

## 2. Conception retenue

### 2.1 Serveur

- **Domaine `domains/feed/`** en lecture seule (doctrine ADR-077, ADR-234) : pas de LangGraph, aucun
  modèle. Sources en parallèle, chacune sur sa propre session courte (`get_db_context()`), jamais une
  session autour d'un appel fournisseur (ADR-304). Chaque source relit sa capacité et l'interrupteur de la
  personne AU MOMENT de l'appel : une fonctionnalité non activée ne produit ni carte ni filtre.
- **Registre des sources** (revue du 14/12) : chaque type est UN module qui déclare sa capacité, son
  interrupteur personnel, sa fenêtre, sa lecture, sa clé d'occurrence, sa carte, son lien et son
  illustration (`FeedSource`). Une assertion au démarrage refuse un `FeedKind` sans source (modèle
  ADR-085) ; le miroir web est tenu par la garde des listes fermées. Ajouter un type = un module.
- **Mise à jour et affichage, séparés** (revue du 14/12 : un instantané de contenus dans Redis aurait
  écrit en clair, sur disque — Redis tourne en `--appendonly yes` en dev et en prod — les mots des mails
  analysés et des SMS que leurs domaines chiffrent au repos, et aurait montré un SMS effacé jusqu'à la
  mise à jour suivante).
  - La **mise à jour** (à l'échéance de l'intervalle, ou par le bouton : coalescée entre workers par
    `run_shared_flight`, bornée par un réglage) lit les fournisseurs (agenda, tâches, contacts), garde leur
    réponse dans Redis jusqu'à la mise à jour suivante (famille par compte déclarée dans
    `key_families.py`, comme les caches de l'Accueil), et inscrit les clés nouvelles de TOUTES les sources.
  - L'**affichage** relit les données propres à LIA au moment de la lecture (base locale, l'une après
    l'autre sur une seule connexion : le pool est de 5 + 15 par processus, `DATABASE_POOL_SIZE_DEFAULT`),
    prend les réponses fournisseurs gardées, et ne montre que les éléments dont la clé est inscrite et non
    retirée. Une nouveauté attend donc la mise à jour suivante ; une suppression, un effacement ou une
    fonction coupée valent tout de suite, par construction, sans crochet d'invalidation dans chaque domaine.
  - Le serveur renvoie le fil entier en une réponse (plafond par source, totaux exacts, coupures dites) ;
    l'écran l'affiche par tranches. Aucune page ne se décale pendant un défilement.
  - Aucun fournisseur n'est lu quand le fil n'est pas affiché.
- **Date d'ajout.** Table `feed_entries` (`user_id` FK CASCADE, `kind`, `item_key`, `added_at`,
  `dismissed_at`), unique `(user_id, kind, item_key)`, aucun contenu. Une mise à jour insère les clés
  nouvelles (`ON CONFLICT DO NOTHING`) puis RELIT les dates en base : deux mises à jour concurrentes ne
  datent jamais une même carte différemment. Purge des clés plus vieilles que la profondeur maximale à
  chaque mise à jour : pas de tâche planifiée. Conséquences assumées : à la première ouverture, après une
  profondeur élargie ou une source activée, les cartes concernées portent l'heure de cet ajout.
- **Clés d'occurrence** (revue du 14/12) : une clé nomme une NOUVELLE, pas l'objet, sinon une mise à jour
  ne remonterait jamais : ticket + évènement du journal ; rappel + instant d'échéance (un rappel récurrent
  est réarmé sur la même ligne, `reminders/service.next_arming`) ; routine + instant de la prochaine
  échéance ; santé + jour clos ; météo + jour + rôle (aujourd'hui, demain) ; anniversaire + contact + année ;
  les autres, l'identifiant de leur ligne ou du fournisseur.
- **Retraits** : `dismissed_at` posé (idempotent), effacé pour rétablir, lus à chaque affichage.
  « Afficher les retirés » relit les mêmes lignes.
- **Une lecture = une ligne de registre** : les lectures du fil sont inscrites sous la surface « fil »,
  une ligne par source réellement lue (une réponse gardée n'en écrit pas,
  `shared/consultation_surfaces.record_surface_consultations`) ; une porte qui s'inscrit déjà elle-même
  (les portes météo, `briefing/weather_page_service.py`) n'est pas inscrite une seconde fois.
- **Repère « Nouveau depuis ta dernière visite »** : un instant par compte (dans `feed_preferences`),
  avancé seulement vers l'avant (mise à jour conditionnelle).
- **Mélange.** Ordre : `added_at` décroissant. Les cartes ajoutées au même instant (un même lot) sont
  mêlées par catégorie (algorithme glouton : la catégorie restante la plus nombreuse, différente de la
  précédente ; départage stable par catégorie puis instant propre), et à la frontière de deux lots l'ordre
  du lot le plus récent est choisi pour que ses voisines diffèrent quand c'est possible. La chronologie
  reste exacte puisque les cartes d'un lot ont la même heure. Fonction pure.
- **Préférences** : colonne `users.feed_preferences` (JSONB, modèle `briefing_preferences` : schéma
  strict en écriture, lecteur tolérant) : intervalle, profondeur, types masqués (jamais lus, donc aucun
  appel), repère de dernière visite. Les filtres chaînes, genres, plateformes et catégories restent ceux
  de Média et de News.
- **Capacité d'instance** `PlatformCapability.FEED`, plafond `FEED_ENABLED`, routeur `route_enforced`.
- **Registres** : les lectures sont inscrites au registre des consultations sous une surface « fil »
  (`shared/consultation_surfaces.py`, `effects/direct_client_callers.py`), comme l'Accueil.
- **Charge utile structurée** : `kind`, `item_key`, instants UTC, `label_key`s et données ; aucun texte
  traduit côté serveur (ADR-323). Types fermés : `FeedKind`, miroir web tenu par
  `test_web_closed_lists_guard.py`. Totaux exacts par type, coupures dites (ADR-185).

### 2.2 Web

- Destination `feed` dans `lib/dashboard-nav.ts` (`feed_enabled`) entre Accueil et Chat ; seuil
  `--breakpoint-dock` relevé si la mesure S1 l'exige ; le menu du logo la porte en dessous.
- Page téléphone d'abord (390×844, premier contenu dans le premier écran) : en-tête sur une ligne
  (titre, heure de mise à jour, bouton), filtres repliés (`ListToolbar` / `ListFilters`, `FilterChip`),
  aucune rangée en défilement horizontal ; titres de jour dans le fuseau du compte ; repère de nouveauté.
- Carte en `rounded-surface`, icône du type au ton de son domaine, image en tête sur toute la largeur au
  téléphone (règle Média) ; la carte est un lien nommé, ses actions passent par `RowActions`.
- Retrait : bouton au bureau, `SwipeRow` en variante neutre (le composant est déjà générique sur l'acte ;
  on rend son apparence paramétrable : ton, icône, libellé), notification « Annuler ».
- Section Réglages › Fil (`OptionCard`, un seul écrivain, sans bouton « Enregistrer ») : intervalle,
  profondeur, types masqués, éléments retirés.
- Hooks `useFeed` (lecture décodée, relecture en place, programmation à l'échéance, pause quand la page
  est masquée), `useFeedPreferences`, `useFeedDismissal` (optimiste, retour arrière en cas d'échec).

### 2.3 Avertissements : choix de conception touchés

- **ADR-414, règle 5** : l'instantané est réutilisé selon l'intervalle choisi par la personne. Conciliation :
  heure de mise à jour affichée, bouton, aucune lecture quand le fil est fermé. Écart assumé : une
  modification faite ailleurs n'apparaît qu'à la mise à jour suivante.
- **ADR-399** : l'analyse de la boîte est le seul jugement d'importance des mails.
- **ADR-234 et Alertes** : le fil relit leurs sources par les mêmes portes, il ne les remplace pas.
- **En-tête** : une icône de plus (36 + 4 px) sur une rangée prouvée à 1184 px avec 40 px de marge.

---

## 3. Arbitrages rendus (14/12)

- E-mails : aucune carte sans analyse active ; le filtre le dit et mène au réglage.
- Datation : heure et date d'ajout de la carte au fil ; l'heure propre de l'élément est dans son texte.
- Réunions : fin de l'enregistrement pour l'ordre des sources ; la carte est datée de son ajout.
- Notifications proactives et d'intérêt : non cliquables. Portée : le maximum facile (Initiatives,
  moments compris ; discussions proactives ; alertes météo de LIA dans Météo).
- Stream : (a) — la sortie TMDB dans la profondeur ; non préparé : le fil le dit et mène à Stream.
- Registres : inscrire.
- En-tête : seuil relevé si besoin. Glissement : variante neutre.
- Petites limites acceptées ; règle de localisation existante.
- Mélanger les catégories pour éviter les suites de cartes semblables.
- Suggestions retenues : repère de nouveauté, types masqués jamais lus, textes utiles, retirés
  retrouvables, anniversaires, messages relayés et partages des pairs. Écartées pour l'instant :
  regroupement des rafales, actions rapides, pouce haut ou bas.

---

## 4. Cartographie des impacts

**Base de données** : une migration (tête unique) : `users.feed_preferences`, table `feed_entries`.
Classement dans `users/user_data_map.py` et la carte des colonnes de `users`, purge à la suppression du
compte, politique d'export RGPD.

**Serveur (neuf)** : `domains/feed/` (`constants`, `schemas`, `models`, `repository`, `preferences`,
`sources/*`, `mixing`, `service`, `router`), `core/config/feed.py` dans le MRO de `Settings`, défauts dans
`core/constants.py`.

**Serveur (modifié)** : `api/v1/routes.py` (Activité n'est pas touchée : le fil trie par date d'ajout
puis mélange, sans la fusion par préfixe d'Activité),
`feature_switches/registry.py`, `key_families.py`, `consultation_surfaces.py`, `direct_client_callers.py`,
`users/user_data_map*.py`, suppression de compte ; déclaration de route de dépense Google pour la météo si
la garde l'exige.

**LLM** : aucun appel, aucun créneau, aucun prompt, aucune décision JEV (le fil appelle `read_owned_events`
directement, pas le lecteur de l'Accueil qui qualifie par JEV).

**Coûts et quotas** : par construction ≈ agenda 1 + 1 appel par calendrier, tâches 1 + au moins 1 par
liste, contacts 0 ou 1 (cache jusqu'à minuit), météo 0 ou 1 (cache partagé par lieu, facturée et attribuée
à la personne, seul coût plateforme), TMDB 0 à 2 (listes en cache), le reste en base locale. Négligeable
devant le limiteur de compte (600 appels par 60 s). Types masqués : zéro appel.

**Registres et mémoire** : consultations inscrites (surface « fil »), une ligne par source réellement
lue ; rien dans la mémoire, le journal, les actions ni les décisions. `feed_entries` est un état
d'interface sans contenu : ni une réinitialisation ni « Tout oublier » n'y touchent ; la suppression du
compte le purge. Redis ne garde que des réponses de fournisseurs (comme l'Accueil), jamais les mots que
LIA chiffre au repos.

**Web (neuf)** : route, `components/feed/*`, trois hooks, section Réglages › Fil.
**Web (modifié)** : `lib/dashboard-nav.ts`, `offered-destinations.ts`, table d'icônes de l'en-tête,
`--breakpoint-dock` si besoin, `ui/swipe-row.tsx`, `lib/settings-sections.ts`, six fichiers de traduction,
FAQ. Le chat n'est pas touché.

**Observabilité** : `feed_update_duration_seconds`, `feed_source_status_total{kind,status}`,
`feed_refresh_total{forced}`, `feed_dismissals_total`, chacune lue par un panneau Grafana ; journaux sans
contenu (ADR-317).

**Documentation** : ADR-422, `docs/technical/FEED.md`, `docs/INDEX.md`, `ADR_INDEX.md`, FAQ ×6,
`docs/knowledge`, cartes vivantes ×6 (`task docs:maps`), pointeur `CLAUDE.md` et `task docs:sync-agents`.

**Configuration** : gabarits `.env*.example` et les quatre fichiers vivants, capacité dans CAPABILITIES
OFFERED du démonstrateur (sans clé TMDB, Cinéma et Stream y sont inertes).

---

## 5. Cas limites à éprouver

- Une source échoue ou dépasse son délai : son type est dit « indisponible », les autres s'affichent ;
  « rien trouvé » n'est jamais confondu avec « pas pu regarder » (ADR-292).
- Fonctionnalité coupée (instance ou personne) au moment de la construction : ni carte ni filtre ; ses
  clés restent en base et ressortiront à leur date d'origine si elle revient dans la profondeur.
- Fuseaux : titres de jour dans le fuseau du compte ; fenêtres sur des instants absolus (changement
  d'heure, ADR-318) ; journées entières ; tâches sans heure.
- Occurrences : un RDV récurrent fait une carte par occurrence ; une routine, sa prochaine échéance seule.
- Clés : météo « aujourd'hui » et « demain » sont deux clés par jour ; santé, une clé par jour ; un mail
  Outlook ou IMAP déplacé change de clé et peut revenir.
- Mélange : un lot dominé par une catégorie ne peut pas tout séparer ; l'algorithme étale au mieux.
- Concurrence : deux clics de rafraîchissement (coalescés), deux appareils (unicité des clés), retrait
  pendant une construction.
- Pages stables : instant de construction renvoyé, ordre terminé par la clé.
- Volumes : plafond par source et par instantané, total exact, coupure dite.
- Préférences : profondeur réduite, effet immédiat ; intervalle changé, reprogrammation ; type masqué,
  plus lu dès la construction suivante.
- Réseau coupé : le contenu reste, l'erreur est dite, « Réessayer ». Réponse malformée : refusée à la
  porte (`readAnswer`).
- Page masquée : rien n'est programmé ; au retour, reconstruction si l'intervalle est dépassé.
- Coquilles natives : glissement tactile ; aucune API absente des WebView.
- Images : proxys existants (COEP). Accessibilité : glissement = raccourci, l'acte reste au clavier.

---

## 6. Matrice des risques

| Risque | Prob. | Impact | Mitigation |
|---|---|---|---|
| La rangée d'en-tête déborde à 1184 px | forte | moyen | mesure S1, seuil relevé |
| Appels fournisseur à 15 min | moyenne | moyen | instantané, types masqués, bouton borné, compteurs par route |
| Contenu personnel dans les journaux | moyenne | fort | faits seulement (ADR-317), garde du contenu des journaux |
| Session tenue pendant un appel fournisseur | faible | fort | sessions courtes par source (ADR-304) |
| Glissement compris comme une suppression | moyenne | fort | variante neutre, « Retirer du fil », « Annuler » |
| Registre des consultations bavard (une ligne par source à chaque ouverture) | moyenne | moyen | mesure S2 ; si trop, règle à proposer au propriétaire |
| Pool de connexions saturé par un affichage | faible | fort | sources locales l'une après l'autre, une connexion |
| Réponse du fil trop lourde au téléphone | faible | moyen | plafonds par source, mesure S3, affichage par tranches |
| Cliquets (taille, complexité, métriques, listes fermées, i18n, a11y) | forte | moyen | modules courts, panneaux, miroir web déclaré |
| Coût météo non attribué | faible | moyen | portes déjà comptées ; la garde des routes tranche |
| Dérive documentaire | moyenne | faible | lot dédié, `task lint:docs` |

---

## 7. Plan de test directeur (socle TDD)

**Serveur, unitaires** : correspondances ligne → carte par source (pures) ; requêtes compilées (prédicats
WHERE) ; mélange (même multiensemble, aucune
voisine semblable quand c'est évitable, stabilité, frontières de lots) ; fenêtres en fuseau éloigné d'UTC et
au changement d'heure ; lecteur tolérant des préférences ; type masqué = source jamais appelée ;
capacité coupée = type absent ; statuts ADR-292 ; bornes de la lecture forcée ; gardes transverses.

**Serveur, intégration** (PostgreSQL et Redis jetable sur /15) : chaque source locale sur des lignes
réelles (propriété, fenêtre, ordre terminé par la clé, plafond, totaux exacts) ; `feed_entries` (première
date gardée, deux constructions concurrentes, retrait et rétablissement, purge) ; migration montée et
descente, `task db:migrate:replay-check` ; purge à la suppression du compte ; garde `user_data_map` ;
déchiffrement des lignes d'analyse ; instantané News.

**Web, unitaires (vitest)** : états de la page (premier chargement, relecture en place `aria-busy`, erreur
gardée, page vide avec action, filtre sans résultat, repère de nouveauté) ; carte par type (nom accessible,
lien, date dans la langue de l'application, repli d'illustration) ; hooks (échéance, page masquée,
abandon, retrait optimiste et retour arrière) ; section Réglages ; table de navigation ; décodage.

**Parcours Playwright hermétiques** : téléphone 390 et 320, bureau 1280 ; ouverture depuis l'en-tête et le
menu du logo ; filtres ; rafraîchissement ; retrait par glissement et par bouton, « Annuler », retirés
retrouvés ; clavier ; clic vers la page cible ; une source en échec ; spec d'en-tête à 1184, 1280 et
1536 px avec douze icônes ; axe ; sombre et OLED. Passe à l'image avec du contenu réel et long.

---

## 8. Simulations

S1 se fait avant le code ; S2 à S5 se font sur la vraie mise à jour (L8) et calent les plafonds.

- **S1.** Rangée d'en-tête à douze icônes à 1184 px : décide le seuil.
- **S2.** Une construction en développement : latence par source, appels par route
  (`connector_api_requests_total{operation}`).
- **S3.** Volumes par source à 1, 7, 14 et 30 jours : plafonds et taille de l'instantané.
- **S4.** Analyse de boîte : lignes urgentes et importantes sur 14 jours, temps de déchiffrement.
- **S5.** Vue prime du guide et listes TMDB pour la France ; pays non servi.

---

## 9. Plan d'actions en lots (TDD, chacun vert avant le suivant)

- **L0.** Mesures S1 à S5, brouillon d'ADR-422.
- **L1. Socle serveur** : réglages, constantes, capacité FEED, migration, modèles, classement RGPD et
  purge, famille Redis, schémas, routeur des préférences.
- **L2. Registre des sources, mélange, `feed_entries`** (dates d'ajout, retraits, purge, repère).
- **L3. Sources locales** : initiatives, discussions, intérêts, routines, rappels, workboard, réunions,
  SMS, e-mails (analyse), News, santé, pairs (messages, images, compétences, accès).
- **L4. Sources fournisseur et caches partagés** : agenda, tâches, anniversaires, météo, TV, cinéma,
  Stream ; réponses gardées jusqu'à la mise à jour suivante, lecture forcée coalescée et bornée ;
  registre (une lecture = une ligne) ; déclarations exigées par les gardes.
- **L5. Web, socle** : entrée d'en-tête et seuil, route, hooks, page, carte, chronologie, filtres, états.
- **L6. Web, gestes et réglages** : variante neutre de `SwipeRow`, « Annuler », retirés, Réglages › Fil,
  liens profonds.
- **L7. Observabilité et documentation** : métriques et panneaux, ADR-422, `FEED.md`, index, FAQ ×6,
  `docs/knowledge`, cartes vivantes ×6, `CLAUDE.md` et `AGENTS.md`, gabarits et quatre `.env` vivants.
- **L8. Preuves** : parcours hermétiques, passe à l'image (390, 320, 1280 × clair, sombre, OLED),
  cliquets, `task ci:fast`, revue adversariale à froid de chaque fichier.

≈ 12 à 15 h de mon travail continu, dont 4 à 5 h de portes et de preuves comptées une fois par vague ;
hors validations du propriétaire entre lots. (Un premier chiffrage de 30 à 40 h additionnait chaque lot
comme une journée humaine et comptait les portes à chaque lot : refusé à juste titre.)

---

## 10. Grille d'auto-évaluation

- **Complète, sans flou bloquant ?** Oui sur le fond depuis la revue adversariale du 14/12 (instantané de
  contenus abandonné, clés d'occurrence, dates relues en base, une connexion à l'affichage, une lecture =
  une ligne de registre, registre des sources). Restent des mesures, qui décident des réglages et non la
  conception : S1 (en-tête), S2 (registre, latences), S3 (volumes).
- **Hypothèses confrontées au code ?** Oui pour les portes, les modèles, les préférences, la règle de
  localisation, les liens, les primitives et les ADR cités. Restent estimés (≈) : appels par construction,
  volumes, latences (S2 à S4).
- **Tokens, coûts, registres, mobile ?** Zéro jeton par construction ; un seul coût plateforme, la météo,
  par une porte déjà comptée ; consultations inscrites ; mobile cadré par les règles maison, preuve à
  l'image en L8.
- **Plans prêts ?** Oui ; L0 peut commencer.
