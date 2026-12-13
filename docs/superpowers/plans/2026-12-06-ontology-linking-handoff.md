# Reprise Claude — liens pilotés par l'ontologie (analyse du 2026-12-06)

Copier le prompt ci-dessous dans Claude depuis `D:\Developpement\LIA`. Ce document est
l'état de référence de l'analyse : le code au commit `442aeab12` (v6.2.1) prouve les faits,
la mémoire de session oriente.

## État au 2026-12-06 (nuit) — lots 1 à 9 IMPLÉMENTÉS et rejoués, non commités

Le propriétaire a ensuite demandé de dérouler tous les lots d'un trait (TDD, revue à froid
à chaque lot) : les étapes 2 à 4 du prompt ci-dessous (conception séparée, relecture,
approbation) ont été remplacées par cette consigne. La conception est consignée dans
l'**amendement 2026-12-06 de l'ADR-335** (décision, preuves, limites) ; le prompt d'origine
est conservé plus bas pour l'historique.

- **Lot 1** — l'entité de chaque carte dans une seule table (`semantic/card_entities.py`),
  les relations composées à travers les classes imbriquées (`semantic/ontology_links.py`,
  `PostalAddress` pour Contact, Place, CalendarEvent), `REGISTRY_TYPE_TO_KEY` déplacé dans
  `data_registry/card_keys.py`.
- **Lot 2** — rôles producteurs supprimés, rôle du consommateur avec ses types acceptés,
  observation dérivée de l'ontologie et bornée aux types consommables, deux verdicts
  (`unrelated_source` / `unproven_source`), règle unique `source_grounding.chained_output_admitted`.
- **Lot 3** — la même règle filtre les suggestions et les exemples de la section
  « dépendances » ; contrôle avant exécution (`orchestration/plan_link_check.py`) : routage
  `unadmitted_link` vers le validateur, rejet déterministe avec les champs qui passent,
  replanification ; description de `_LOC_PARAM` corrigée ; test d'accord des trois portes
  (`test_link_agreement.py`, 167 couples, sondes de mutation tuées).
- **Lot 4** — `semantic_link_refusals_total{door}` exporté à zéro, alerte
  `SemanticLinkRefusedAtExecution` (gabarit, rendus, cas promtool, runbook, index, recette
  de preuves, requête de diagnostic), panneau du tableau de bord 07, ADR-335 amendé, README
  sémantique, CLAUDE.md (une règle), décomptes réalignés.

- **Lots 5 à 8** (décisions du propriétaire du 06/12 : MCP exclu, toutes les entités, tous les
  chemins, source vide refusée sauf le repli position → domicile) — entités de toutes les cartes
  natives (`card_entity_types.py`), propriétaire de chaque sortie (conteneur typé, `result_class`),
  verdict `empty_source` avec `empty_means=OWN_POSITION`, analyse de chemins complète
  (`reference_sites.py`, `site_meaning.py` : `$context`, clé nue, `items[N]`, sélecteurs, virgules,
  références incrustées, gabarits Jinja composés, `$item` exact ou incrusté), gardes au démarrage
  et recensement à cliquet (`test_output_meaning_ratchet.py`).
- **Lot 9, rejeu réel** (banc hors dépôt : route `/chat/stream` et moteur des routines réels,
  octets fournisseurs factices, compte de preuve, 3 familles de modèles, pipeline et ReAct).
  Défauts trouvés ET corrigés : (1) un lien FOR_EACH légitime refusé à l'exécution (preuves de la
  pré-exécution perdues → `execution_evidence`) ; (2) des adresses nues déclarées en tableau sans
  élément (aperçu de personne, matrice d'itinéraires → élément `path[]` + garde au démarrage) ;
  (3) un planificateur laissant `location` à la position de la personne dans un FOR_EACH (→ contrôle
  avant exécution) ; (4) le schéma ReAct et le manifeste décrivaient différemment `location`
  (→ `LOCATION_DESCRIPTION`) ; (5) formes de références non jugées (→ analyseur complet).
- **Fait** : documentation (ADR-335, décisions 8 à 13, rejeu et limites ; README sémantique ; index des ADR ;
  CLAUDE.md et AGENTS.md), qualification (MyPy strict, complexité, tailles, contrats, audits documentaires).
  Rejeu final : 50 cas, aucun refus de sens à l'exécution, 36 liens justes, 0,96 € au total.
- **Lot 10 (soir du 06/12), le lieu d'un rendez-vous** — directive du propriétaire : « une saisie
  libre avec une ville doit pouvoir être résolue si la ville est correcte ». Chaque carte de
  rendez-vous porte `where` : l'adresse structurée quand l'agenda en déclare une, sinon le
  libellé tel qu'écrit, sauf un lien (`event_location.event_place`, posé avec l'alias `date`
  par `tools/event_card_aliases.py`), typé `physical_address` (« adresse ou description de
  lieu » selon l'ontologie elle-même) : aucun type ni rôle ajouté, tous les consommateurs d'un
  lieu (météo, itinéraire, recherche de lieu, création de rendez-vous) le reçoivent ; le
  libellé reste `Text`. UNE porte : `location_address` n'est plus un champ de la carte (repliée
  dans `where`), car le rejeu ciblé a montré le routage de production la chaîner 3 plans sur 5 et
  perdre le déjeuner sans adresse (ADR-335, décision 14). Au passage :
  5 tests de `tests/agents/` (CI seule) cassés par le lot 3 réparés (le contrôle de liens ajouté
  à la liste des contrôles neutralisés de la classe) ; `core_types.py` 804 → 787, `mixins.py`
  618 → 615, manifeste des rendez-vous 598 → 585 lignes logiques. Rejeu ciblé final : routage de
  production 9/10, deuxième famille 4/4, troisième 2/8 ; chaque échec est un plan qui omet le lieu
  hors FOR_EACH (limite écrite) ; un type distinct essayé en A/B ne fait pas mieux (3/8).
- **Lot 11 (soir du 06/12, feu vert « ok go »), les lieux au complet** — recensement : 268
  paramètres typés, 5 jugés. Une règle de lieu pour toute entité (`core/place_text`, nom puis
  adresse, jamais un lien ; vérifiée sur le vrai géocodeur : 0 m d'écart) ; `where` sur les cartes
  de lieu ; le formateur n'invente plus « Unknown » ; le rôle `location` (adresse ou localité)
  sur l'itinéraire, la matrice (élément par élément, rôle déclaré aussi sur l'outil), la
  recherche de lieu, la création et la modification de rendez-vous, l'adresse d'un contact ;
  une phrase de chaînage commune (`CHAIN_A_PLACE`) ; rôle écrit sous sa forme publiée partout
  (`semantic_role_dict`, la double écriture provoquait un conflit). ADR-335, décisions 15 et 16.
- **Programme décidé (feu vert)** : lot 12 destinataires, lot 13 identifiants, lot 14 instants,
  lot 15 noms/téléphones/libellés, plus un garde « chaque paramètre typé a un rôle ou une
  exemption écrite ». Restent proposés : règle « lieu non lu » hors FOR_EACH ; borne d'outils
  par modèle pour ReAct (une famille répond HTTP 500 au-delà d'environ 300 outils liés).
- **Lot 12 (nuit du 06/12), les destinataires** — rôle `email` sur les 22 paramètres d'adresse
  (envoi, transfert, brouillons, invités, partage de fichier, adresse d'un contact) ; phrase
  `CHAIN_AN_EMAIL` ; producteurs complétés (éléments `emails[]`, `MailboxIdentity`, ligne
  d'analyse typée `EmailMessage`). ADR-335, décision 17. Rejeu 0,09 €.
- **Lot 13 (nuit du 06/12), les identifiants : rôle RETIRÉ après mesure** — posé sur les 102
  identifiants recensés (paramètres et éléments de liste), il refusait ce que l'amendement du 2026-11-30 admet exprès (un
  document choisi sur une carte d'un lecteur non qualifié, un SMS imbriqué), séparait les trois
  portes sur 119 paires de cartes antérieures et doublait les observations d'un tour ReAct.
  Gardé : cinq classes de producteurs (`EmailFilter`, `DevopsSession`, `PlatformIncident`,
  `Routine`, `KnowledgeDocument`), base des sorties sans sens 84 → 76, une dette sémantique
  retirée (`task semantic:ratchet`). Les indices offrent déjà un identifiant par son type exact
  (sondé : id d'événement pour `update_event`, rien depuis une liste de mails).
- **Lots 14 et 15 : pas de rôle, décision 18** — un instant est un scalaire (même contrat), et un
  rôle ne distinguerait pas un début d'une fin ; noms, téléphones et libellés vont à des outils
  qui les résolvent eux-mêmes (SMS et appel : « un nom de contact ou un numéro ») ; un rôle qui
  refuse un nom refuserait la demande. Seules les valeurs qui situent l'acte sont jugées.
- **Garde transverse (décision 19)** — `registry_integrity.role_coverage_errors`, au démarrage :
  dès qu'un rôle accepte un type, tout paramètre natif de ce type porte un rôle qui l'accepte
  (les éléments d'une liste par le rôle de la liste). La liste, ce sont les rôles déclarés.
- **Reste au propriétaire** : indexer les nouveaux fichiers et commiter ; resynchroniser les décomptes publiés
  (`task release:sync-counts`) une fois la métrique et le panneau de la session navigateur intégrés.

---

Tu reprends un chantier d'architecture de LIA : **faire de l'ontologie sémantique le moteur
des liens entre données**, pour tous les outils, en remplacement des rôles recopiés à la
main. L'analyse est TERMINÉE et prouvée ; **rien n'est codé** ; la direction est validée par
le propriétaire ; la conception écrite n'existe pas encore.

Lecture préalable obligatoire, dans cet ordre :

1. `CLAUDE.md` (autorité), puis `MEMORY.md` de la mémoire active du projet, en particulier
   `project_weather_routine_unproven_source_2026_12_06.md` (identifiants privés de l'incident).
2. CE document, en entier.
3. `docs/architecture/ADR-335-Canonical-Semantic-Proofs-And-Constructible-Dependencies.md`
   (décisions 2 et 3, amendements du 2026-11-29 et du 2026-11-30).
4. `apps/api/src/domains/agents/semantic/README.md` (doctrine des types exacts, ADR-233).
5. Le journal du chantier précédent :
   `docs/superpowers/plans/2026-11-29-native-semantic-implementation.md` (lot 5c surtout).

Étapes, sans en sauter :

1. Obtenir la réponse du propriétaire à la question ouverte n° 1 (le corpus de demandes,
   section 9). Elle définit « fini ».
2. Écrire la conception complète, en anglais, dans
   `docs/superpowers/specs/2026-12-06-ontology-driven-linking-design.md`, avec sa partie
   « Approaches » (section 10 ci-dessous : déjà tranchée avec le propriétaire).
3. Faire relire la conception par un sous-agent « constructeur » (procédure
   superpowers:brainstorming), trier ses questions, ne remonter au propriétaire que les
   siennes.
4. Obtenir l'approbation écrite du propriétaire, puis superpowers:writing-plans.
5. Implémenter en TDD, lot par lot, revue adversariale à froid EXHAUSTIVE en fin de lot.

Interdits : aucune action git (le propriétaire s'en charge) ; aucune dépense LLM réelle sans
budget validé ; aucune donnée personnelle dans un document du dépôt (dépôt public) ; ne jamais
afficher une ligne d'un `.env` vivant ; ne jamais raisonner sur un fournisseur ou un modèle
nommé (mécanismes seulement).

---

## 1. L'incident d'origine

Une routine quotidienne du propriétaire (mode pipeline, 06:30 UTC, « la météo du jour à ma
position, sinon au domicile ») répond « météo indisponible » 4 matins sur 5 depuis le 2/12,
alors qu'elle marche quand le propriétaire la relance.

Chaîne prouvée (production, lecture seule) :

1. Le plan fait 2 étapes : `get_current_location_tool` (réussit : position du moment,
   dernière connue ou domicile, puis géocodage inverse), puis `get_current_weather_tool`
   ou `get_weather_forecast_tool` avec
   `location = $steps.step_1.locations[0].formatted_address` (lu dans les checkpoints du
   5/12 et du 6/12).
2. Le paramètre `location` des 5 outils météo / qualité de l'air / pollen
   (`weather/_catalogue_parameters.py::_LOC_PARAM`) déclare un `semantic_role`. Depuis
   l'amendement ADR-335 du 2026-11-30, un champ « sélectionné » pour un tel paramètre doit
   être prouvé par une observation portant un rôle compatible.
3. `locations[].formatted_address` est typé `physical_address` mais SANS
   `semantic_role` (`places/catalogue_manifests.py:553`) ; seul `locations[].locality`
   (ligne 559) en porte un. L'observateur ne produit d'observation que pour un champ à rôle
   (`registry_value_bindings.py::_observe_output`, ligne 116) → aucune liaison →
   `source_freshness.py::selected_source_violation` (ligne 117) → `unproven_source`.
4. L'exécuteur refuse l'étape en 5 ms, avant l'appel (`parallel_executor.py:2441`,
   `INVALID_PARAM_VALUE`). Le nœud de réponse dit que la météo est indisponible. La
   routine est enregistrée `success` (le tour a livré une réponse).

La preuve de lecture de la carte de position était VALIDE (usable, même compte, horodatage
courant) ; le jugement JEV n'intervient pas (une valeur prouvée n'est pas jugée,
`jev_value_kind.py::_values_to_judge`) ; la valeur reprise est exactement la charge utile
de la carte (`step_results.py`, `{**payload, _registry_id}`).

Mesures :

- Loki 7 jours : 5 refus du garde, TOUS `unproven_source` sur un outil météo en pipeline
  (2/12, 3/12, 3/12 soir sur une autre routine, 5/12, 6/12) ; aucun autre refus du garde,
  tous outils confondus.
- `agent_treatments` joint à `scheduled_action_runs.run_id` (rempli depuis le 9/11) : un
  outil météo a tourné CHAQUE matin du 9/11 au 1/12 ; depuis le 2/12, seulement le 4/12.
- Même build le 1/12 (réussi) et le 2/12 (refusé) : aucun déploiement entre le 30/11
  23:59 et le 2/12 20:37 UTC ; mêmes entrées du planificateur (domaines, 8 outils, plan à
  2 étapes). La différence est le champ choisi par le planificateur (tirage du modèle).
- Le refus n'est suivi que par un panneau Grafana (`semantic_param_guard_blocks_total`,
  tableau 07) ; aucune alerte.

## 2. Pourquoi c'est intermittent

- Le planificateur choisit entre `formatted_address` (refusé) et `locality` (admis).
- Sa section « dépendances » (tours multi-domaines) lui donne comme exemple de référence
  pour `physical_address` : `$steps.get_current_location.locations[0].formatted_address`,
  et pour `locality` : `$steps.get_current_weather.weathers[0].location.name` (non
  prouvable non plus). Les suggestions de liaison (`expansion_service.py::_matching_references`,
  ligne 941) se font par TYPE et proposent `formatted_address` en premier.
- La description de `_LOC_PARAM` dit « City name » et « For weather at a CALENDAR EVENT,
  use the event's location field » : deux consignes que le garde refuse.

Ce n'est pas « routine contre lancement manuel » : la routine elle-même a réussi le 4/12.

## 3. Portée réelle (vérifiée avec le vrai code du garde)

### 3.1 Matrice des sources vers le `location` météo (`matrix_weather.py`)

| Source | Champ repris | Verdict |
|---|---|---|
| ma position | adresse complète | refusé |
| ma position | ville | admis |
| contact (« chez mon frère ») | adresse complète | admis |
| contact | ville | refusé |
| rendez-vous Microsoft | adresse structurée `location_address` | admis |
| rendez-vous Google / CalDAV | étiquette libre `location` (seul champ disponible) | refusé |
| lieu (Places) | adresse | admis |
| lieu (Places) | nom | refusé (normal) |
| météo précédente | nom du lieu | refusé |
| itinéraire | `routes[0].destination` | refusé |
| valeur écrite par le planificateur | aucune référence | admis |
| nom du frère mis comme lieu | aucune référence | refusé (règle « nom de personne », correct) |

### 3.2 Le verdict dépend du CHEMIN, pas du sens (`path_dependence.py`)

- `$steps.r.routes[0].destination` (carte du registre) : refusé ;
  `$steps.r.route.destination` (copie `structured_data` sans `_registry_id`) : admis.
- `$steps.c.contacts[0].addresses[0].city` (lu dans le tour) : refusé ;
  `$context.contacts[0].addresses[0].city` (tour précédent) : admis, car le contexte
  stocke la charge utile sans `_registry_id` (`context/decorators.py:200`), donc rien n'est
  « sélectionné » (`reference_bindings.py::_canonical_leaf_reference`, ligne 145).
- Conséquences : refus aléatoires de demandes légitimes ET protection contournable
  (autre chemin, contexte, littéral, mode ReAct).

### 3.3 Frontière

- Seul `_LOC_PARAM` déclare un rôle côté consommateur : seuls les 5 outils météo / air /
  pollen sont soumis (`census_roles.py`).
- Seul le PIPELINE sélectionne : `config_with_resolved_bindings` n'a qu'un appelant,
  l'exécuteur parallèle (`parallel_executor.py:2290`). ReAct recopie les valeurs et n'est
  jamais soumis.
- Une référence vers un champ ABSENT échoue proprement (`condition_evaluator.py`,
  KeyError → étape en échec dit). Une valeur `None` sélectionnée est refusée par le garde :
  pas de météo silencieusement prise à la position de la personne.

### 3.4 Latent ailleurs

- La règle « nom de personne » (`param_guard.py::check_semantic_params`) s'applique à TOUTES
  les adresses / e-mails / villes. Hors météo, aucun rôle consommateur : un homonyme (une
  ville qui porte le prénom d'une personne citée dans la phrase) ne peut jamais être prouvé.
  Non observé en production.
- Tout futur paramètre déclarant un rôle hériterait du défaut de la météo.

## 4. État de l'ontologie (`ontology_inventory.py`, `ontology_census.py`)

### 4.1 Contenu

118 types ; 8 portent des propriétés, toutes À PLAT :

- `Contact` : identifier, name, email, phone, **address → physical_address** (un texte),
  organization, birthday, biography, website.
- `Place` : identifier, **address → physical_address**, **locality → locality**, phone,
  coordinates, website, maps_url, rating, review, business_status, price_level.
- `PostalAddress` (`core_types.py:116`) : streetAddress, **addressLocality → locality**,
  addressCountry, postalCode — mais rien n'y mène : `Contact.address` pointe vers le texte
  `physical_address` (enfant de `PostalAddress`), pas vers une adresse structurée.
- `CalendarEvent` : location → physical_address (« jamais son étiquette libre »),
  attendees → email_address, start_datetime → event_start_datetime, …
- `EmailMessage` : sender et recipients → email_address (même type : AMBIGU sans le chemin).
- `SmsMessage`, `GeoCoordinates`, `coordinate`.

Côté manifestes : 27 objets seulement disent leur classe (`events: CalendarEvent`,
`places: Place`, `emails: EmailMessage`, `sms_messages: SmsMessage`…) ; `contacts[]`,
`contacts[].addresses[]`, `locations[]` ne le disent pas. Impossible aujourd'hui de suivre
« contact → adresse postale → ville », relation que le propriétaire exige.

### 4.2 Les rôles écrits à la main sont des COPIES de l'ontologie

| Champ | Relation donnée par l'ontologie | Rôle écrit à la main |
|---|---|---|
| `contacts[].addresses[].formattedValue` | Contact.address | identique |
| `events[].location_address` | CalendarEvent.location | identique |
| `places[].address` | Place.address | identique |
| `locations[].locality` | Place.locality | identique |
| `locations[].formatted_address` | **Place.address** | **absent → l'incident** |
| `contacts[].addresses[].city` | aucune (relation imbriquée non modélisée) | absent |
| `weathers[].location.name` | carte sans entité | absent |

Le démarrage vérifie seulement que les copies collent à l'ontologie
(`registry_integrity.py::role_relation_errors`, ligne 73). Le garde ne lit que les copies.
Sur les champs typés portés par une carte : 30 relations dérivables sans déclaration, 0 cas
ambigu, 15 « entité sans propriété de ce type », 206 sur des cartes sans entité.

### 4.3 Deux tables « carte → entité »

- `registry_value_bindings.py::_ENTITY_TYPES` (ligne 33) : CONTACT, PLACE, LOCATION, EVENT.
- `expansion_service.py::EVIDENCE_ENTITY_TYPE_BY_DOMAIN` (ligne 460) : contact, event,
  place, email.

Un seul fait, deux portes, deux contenus différents.

## 5. Pourquoi on en est encore là (à ne pas reproduire)

- Le chantier « sémantique native » (fin novembre) a typé environ 9 500 positions, posé des
  cliquets, la preuve de lecture et des recensements, mais n'a jamais fait RAISONNER
  l'exécution avec l'ontologie : le garde compare des rôles recopiés.
- Chaque lot prouvait les relations qu'il nommait (chemin positif, voisin refusé) ; aucun
  test ne tenait « suggéré au planificateur ⇒ accepté avant exécution ⇒ admis par le
  garde » ; le rejeu sur le vrai planificateur, prévu, n'a jamais été fait.
- ADR-233 (août) avait retiré le raisonnement de l'ontologie faute de consommateurs ; il n'a
  pas été rebranché quand le garde en a eu besoin.

## 6. Ce que le propriétaire a dit (citations, 2026-12-06)

- « il faut aussi raisonner générique, je dois aussi bien pouvoir demander : "quelle est la
  météo chez mon frère" par exemple ou encore d'autres demandes »
- « nous avons tout un système de sémantique et d'ontologie qui doit justement servir à
  cela, on utilise une donnée selon son sens »
- « il faut en effet faire comme cela, l'ontologie n'est pas de la décoration c'est une
  relation sémantique qui doit aider à faire des liens intelligents. contact n'a pas de
  propriété ville mais a une adresse postale qui contient une ville !!! et ces remarques
  vont au-delà de la météo et des champs de localisation »
- « on a déjà passé tellement de temps sur ce sujet, je ne comprends pas que nous en
  arrivions encore à ce constat »

## 7. Direction retenue (à transformer en conception écrite, pas encore approuvée)

1. **L'ontologie est le moteur des liens**, y compris imbriqués : une entité a des
   propriétés dont la valeur peut être une autre classe (Contact.address → PostalAddress →
   addressLocality → locality). Le sens d'une valeur = le chemin de relations depuis
   l'entité de la carte jusqu'au champ, dérivé de l'ontologie et des classes déclarées sur
   les objets des manifestes ; une déclaration explicite seulement là où l'ontologie est
   ambiguë (ex. EmailMessage sender / recipients).
2. **Une seule règle de lien**, lue par les quatre portes : suggestions au planificateur
   (section dépendances, indices de liaison, exemples), vérification AVANT exécution (règle
   déterministe du validateur sémantique, `semantic_validator.py`, à côté de la dépendance
   fantôme, ligne 1016, via `_programmatic_rejection` → relance du planificateur avec le
   bon chemin ou l'étape manquante), garde d'exécution, expansion des domaines.
3. **La preuve ne juge plus que la lecture** : fraîcheur, même compte, aucune action
   intercalée (cycle de vie ADR-335 inchangé). Un sens inconnu ne doit plus être rapporté
   comme une lecture périmée (message actuel trompeur).
4. **Une seule table carte → entité**, complète et vérifiée au démarrage (chaque type de carte
   a une entité ou est déclaré sans entité).
5. **Remodeler l'ontologie** : adresse postale structurée pour Contact / Place / événement,
   entités pour les cartes d'itinéraire et de météo si le propriétaire le décide, relations
   e-mail (expéditeur, destinataires, participants), téléphone, dates de rendez-vous.
6. **Annoter la classe des objets** dans les manifestes, avec un cliquet.
7. **Supprimer les rôles recopiés** une fois dérivés (garder une déclaration seulement pour
   lever une ambiguïté) ; amender ADR-335 (le rôle d'un champ est dérivé de l'ontologie) et
   mettre à jour le README sémantique ; respecter ADR-233 (pas de raisonneur général, pas de
   subsomption transitive : composition de relations déclarées seulement).
8. **Ensuite seulement**, appliquer le même jugement de sens aux autres chemins (copies
   `structured_data`, `$context`) pour supprimer la dépendance au chemin : pas avant d'avoir
   comblé les manques de l'ontologie, sinon on ajoute des refus.
9. Corriger la description de `_LOC_PARAM` (ou mieux : la générer depuis la règle).

## 8. Définition de « fini » proposée au propriétaire

1. **Un test d'accord sur tout le catalogue** (rouge aujourd'hui) : chaque lien que
   l'ontologie établit est suggéré, accepté avant exécution et admis par le garde ; chaque
   lien qu'elle n'établit pas est refusé aux trois endroits, avec la même raison.
2. **Un rejeu de vraies demandes sur le planificateur de dev** (budget à valider avant) :
   zéro refus d'un lien légitime, le bon champ choisi. Liste de départ proposée :
   « météo ici » ; « météo chez mon frère » ; « météo de mon rendez-vous de demain » ;
   « itinéraire jusqu'à mon rendez-vous » ; « envoie un mail aux participants de ma
   réunion » ; « réponds à l'expéditeur » ; « appelle mon frère » ; « rappelle-moi la veille
   de mon rendez-vous » ; « quel temps à ma destination ».
3. **Une alerte en production** si un refus de sens survient quand même (série exportée à
   zéro, ADR-119).

## 9. Questions ouvertes au propriétaire

1. **(en attente)** Quelles demandes du quotidien manquent à la liste du rejeu, ou n'y ont
   pas leur place ?
2. Budget du rejeu réel (ordre de grandeur : 0,005 à 0,01 $ par tour pipeline).
3. Liens que l'ontologie n'établit pas : proposition = refus avant exécution avec relance
   du planificateur ; une valeur écrite en dur reste admise (règle « nom de personne » et
   JEV inchangées). À confirmer.
4. Outils MCP (personnels et d'instance) : leurs sorties n'ont ni classe ni entité ; même
   règle, ou exemption comme aujourd'hui (ADR-335 exempte les consommateurs MCP) ?
5. Historique des routines : une exécution dont toutes les étapes de données ont échoué doit-
   elle être enregistrée « échec » au lieu de « succès » (ADR-265 / ADR-303) ?
6. Entités pour les cartes d'itinéraire et de météo (« quel temps à ma destination »).
7. Solution d'attente pour la routine avant le chantier : déclarer le rôle sur
   `locations[].formatted_address` (une ligne, mais c'est une copie de plus que la conception
   supprimera) — à proposer, pas à faire d'office.

## 10. Approches déjà discutées (pour la partie « Approaches » de la conception)

| Approche | Principe | Verdict |
|---|---|---|
| Ponctuelle (« lot 1 ») | déclarer le rôle manquant sur `formatted_address` | juste mais 1 champ sur 10, ne touche ni les suggestions ni la vérification avant exécution |
| A | garder la preuve obligatoire, déclarer des rôles partout, étendre aux autres chemins | recopie l'ontologie à la main, maintenance par champ, plus de refus |
| B (type seul) | juger le sens sur le type déclaré du champ | aligné sur ce qu'on publie, mais ignore la relation (ex. expéditeur ≠ destinataire) |
| **Retenue : ontologie** | dériver la relation (entité, propriétés imbriquées) de l'ontologie, une règle pour les quatre portes, preuve = lecture seulement | choisie par le propriétaire le 2026-12-06 |

Filtrer seulement les suggestions a été écarté : le catalogue du planificateur liste tous
les champs (`smart_catalogue_service.py`, sorties « path:type:semantic_type ») ; seul un
contrôle avant exécution avec relance tient quel que soit le choix du modèle (ADR-346).
Le validateur de plan déterministe (`PlanValidator`) ne convient pas : son verdict n'est pas
lu (`route_from_planner` exécute un plan rejeté tel quel).

Un plan à une seule étape (météo sans `location`, l'outil applique lui-même la cascade de la
personne : `tools/weather_location.py::weather_point`, ligne 31) n'a PAS été proposé : il
perdrait l'âge de la dernière position connue, que l'outil de position énonce.

## 11. Références

- Code (commit `442aeab12`) : `semantic/source_freshness.py` (117 `selected_source_violation`,
  59 `fresh_binding_scope`, 95 `require_current_sources`) ; `semantic/registry_value_bindings.py`
  (33, 116, 152, 196, 239, 254) ; `semantic/value_bindings.py` (99 `binding_matches_role`,
  140 `value_binding_exempts_collision`) ; `semantic/reference_bindings.py` (145, 164) ;
  `semantic/expansion_service.py` (460, 664, 941, 982) ; `semantic/registry_integrity.py`
  (51, 73) ; `semantic/param_guard.py` ; `semantic/jev_value_kind.py` ;
  `semantic/entity_types.py` ; `semantic/core_types.py` (116, 132, 200) ;
  `orchestration/parallel_executor.py` (2290, 2441) ; `orchestration/semantic_validator.py`
  (107, 1016) ; `orchestration/step_results.py` ; `orchestration/condition_evaluator.py` ;
  `context/decorators.py` (200) ; `places/catalogue_manifests.py` (553, 559) ;
  `calendar/catalogue_manifests.py` (`events[].location` Text, `location_address` à rôle) ;
  `weather/_catalogue_parameters.py`.
- Tests existants : `tests/unit/domains/agents/semantic/test_semantic_value_bindings.py`,
  `test_event_location_contract.py` (l'étiquette libre est refusée par conception).
- Documents : ADR-335, ADR-233 (README sémantique), ADR-184 (publié = appliqué),
  ADR-346 (erreurs de plan prises avant exécution), ADR-303, ADR-119.

## 12. Preuves et scripts

Scripts de l'analyse : `.tmp/ontology-linking-20261206/scripts/` (ignoré par git), décrits
dans `.tmp/ontology-linking-20261206/README.md`. Production en lecture seule par
`run_remote.py` ; développement hermétique par `docker exec -i lia-api-dev python -`. Aucune
sortie brute conservée.

## 13. Pièges de méthode rencontrés

- `run_remote.py` : citer les arguments passés à la commande distante (`shlex.quote`), sinon
  un `|` de regex devient un tube du shell distant.
- Les checkpoints d'un fil ne gardent que les ~2 derniers tours ; au-delà, `agent_treatments`
  par `run_id` donne l'historique des outils exécutés.
- Une routine dit `success` même quand sa seule étape de données a échoué : ne jamais conclure
  de l'historique des routines.
- Les manifestes sont des dataclasses (`dataclasses.replace`, pas `model_copy`).
