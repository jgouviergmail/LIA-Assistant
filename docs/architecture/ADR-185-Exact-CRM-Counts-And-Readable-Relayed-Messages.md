# ADR-185 : un compteur est une affirmation, et la source lisible est la seule source

**Statut**: ✅ IMPLEMENTED (2026-07-31)
**Date**: 2026-07-31
**Décideurs**: Équipe LIA
**Complète**: [ADR-176](ADR-176-Personal-CRM-Relations.md) (CRM personnel),
[ADR-180](ADR-180-Peer-Connections.md) (connexions entre utilisateurs, §11 D2)

## Contexte

Deux chantiers distincts ont convergé sur la même exigence d'honnêteté.

**1. Les messages relayés n'apparaissaient nulle part.** Le pont CRM prévu par
la spec peers §11 (décision D2) n'avait livré qu'un booléen `is_peer`. Deux
conséquences mesurées :

- un peer connecté **sans** open loop ni appel n'avait **aucune carte** — le
  badge « LIA » n'avait littéralement personne à décorer ;
- les messages échangés par assistants interposés, pourtant le cœur de la
  fonctionnalité, restaient invisibles hors du fil de conversation.

**2. Les compteurs du CRM étaient faux, et se taisaient.** `build_overview`
chargeait une fenêtre de lignes (`relations_max_items × 4`) puis comptait la
longueur du résultat ; `build_detail` chargeait 200 open loops, 200 appels et
**500 mémoires** avant de filtrer en Python. Trois défauts en découlaient :

- **incomplétude silencieuse** : `list_open_for_user` trie par échéance
  (`due_hint asc nulls_last`), donc au-delà de 200 engagements ceux **sans
  échéance** d'une personne donnée tombaient hors fenêtre — la fiche « 360° »
  pouvait être partielle sans le dire ;
- **coût invisible** : une normalisation NFKD du contenu **entier** de 500
  mémoires à chaque ouverture de fiche, pour n'en retenir que quelques-unes ;
- **troncature muette** : `[:per_section]` coupait à 10 sans jamais indiquer
  combien restaient.

## Décision

### 1. La source lisible est la seule source

Le registre `peer_messages` **efface le contenu à la livraison** (spec peers
§8.4) : cette décision de confidentialité n'est pas revenue en arrière. Le
texte livré ne survit que dans l'archive de conversation du **destinataire**.

Le CRM lit donc **deux magasins, chacun pour ce que lui seul peut donner** :

- le **registre** est l'épine dorsale — identité par **clé étrangère**, donc un
  renommage ne scinde jamais une chronologie, un homonyme n'en fusionne jamais
  deux, et un compte supprimé disparaît de lui-même ;
- l'**archive** fournit le texte, et **uniquement pour les messages reçus** :
  un message envoyé n'a laissé aucune copie chez son auteur.

**Un message dont le texte n'existe plus garde sa date et le dit.** Une
conversation réinitialisée dégrade l'entrée exactement comme un message
envoyé — jamais en entrée manquante. Aucun compteur ne promet donc un texte
qui ne peut pas être affiché.

**Bornage prouvable** : la lecture d'archive est plafonnée par l'instant
d'**enfilement** du plus ancien message hydraté, qui précède nécessairement
son archivage. La requête épouse ainsi l'index `(conversation_id, created_at)`
au lieu de balayer un historique entier. Une marge de 5 minutes absorbe un
éventuel décalage d'horloge : les deux `created_at` viennent de l'horloge
**applicative** (`TimestampMixin`), écrits par deux processus différents.

### 2. Un compteur est une affirmation : il est exact ou il n'existe pas

- **L'aperçu ne compte plus des lignes, il interroge des agrégats.** Chaque
  source expose un `GROUP BY` sur son orthographe brute (`NameActivity` :
  `raw_name`, `count`, `last_at`). La fenêtre `relations_max_items × 4`
  disparaît, et une personne dont la seule activité était hors fenêtre obtient
  enfin sa carte.
- **La fiche interroge chaque source POUR CETTE PERSONNE.** Les orthographes
  exactes viennent des mêmes agrégats, pliées en Python : le SQL matche des
  chaînes brutes (`IN (...)`) et n'a **jamais** d'avis sur qui est la même
  personne. `fold_name` reste l'unique implémentation de l'identité.
- **Chaque section porte son total exact à côté de sa page.** L'UI affiche les
  10 premiers, révèle le reste à la demande, et énonce ce que la page n'a pas
  pu porter. Un plafond est dit, jamais appliqué en silence.

Seules les **mémoires** gardent un prédicat SQL (`unaccent` + `ILIKE` des deux
côtés, l'exact pattern de la recherche de messages) : elles matchent par
sous-chaîne, il n'existe pas d'orthographe à énumérer. Deux divergences avec
le pliage Python qu'il remplace sont assumées et documentées — `unaccent`
n'étend pas les ligatures comme NFKD, et `lower()` n'étend pas `ß` comme
`casefold()`. En échange, le plafond de 500 lignes disparaît : le rappel
augmente. Le caractère best-effort de ce rattachement était déjà énoncé à
l'écran (ADR-176) ; il le reste.

### 3. La connexion elle-même devient lisible, dans les deux sens

Le bloc `lia_peer` que la spec §11 réservait est livré : **connectés depuis**,
**ce que je partage**, **ce qu'ils partagent**. Les deux directions sont
énoncées — décrire seulement ce que l'utilisateur a réglé donnerait une vue
unilatérale d'un arrangement bilatéral. Le bloc reste en **lecture seule** :
le partage s'accorde et se révoque dans les réglages Connexions, jamais ici.

Une **seule** lecture du domaine peers sert le badge ET le bloc
(`list_accepted_peer_profiles`) : interroger deux fois le même domaine pour la
même page, c'est inviter les deux réponses à diverger.

### 4. Une relation en sommeil, et une liste qu'on peut interroger

Un silence de plus d'un trimestre porte une pastille « en sommeil » — une
invitation à agir, jamais un verdict sur la personne. Elle sert aussi de
filtre, aux côtés d'un filtre « sur LIA » et d'un tri (récence / nom /
volume). **Tout est client**, sur des lignes déjà chargées : une préférence
d'affichage ne vaut pas un aller-retour serveur, et le classement du serveur
reste le défaut, pour que la page s'ouvre sur ce qui compte le plus.

### 5. Répondre préremplit, et ne part jamais

Les actions rapides de la fiche — **écrire**, **appeler**, **suivre un
engagement** — utilisent toutes `?draft=`, **jamais** `?intent=`. Les deux
liens profonds coexistent dans le même composant et leur différence est
structurante : `?intent=` est **auto-envoyé** (QW-24, ADR-173), ce qui est
légitime pour « préparer un point 360° » — le clic sur un bouton nommé EST
l'acte délibéré — mais pas pour ce qui atteint un autre humain ou déclenche
un appel (contrat A4 des peers pour le relais). L'action « écrire »
n'apparaît d'ailleurs que sur une connexion encore active : la proposer après
une suppression promettrait un relais impossible.

Une action, **un seul endroit** : le bouton de relais a quitté l'en-tête de la
section messages pour rejoindre cette barre, où il existe même quand aucun
message n'a encore été échangé.

## Conséquences

**Positives**

- Le pont D2 de la spec peers est enfin livré, et au-delà de la lettre
  (contenu, pas seulement la date du dernier relais).
- Les compteurs deviennent exacts. Les chiffres qui changent sont ceux qui
  étaient faux.
- L'ouverture d'une fiche cesse de charger 500 mémoires et de les normaliser
  en Python ; l'aperçu ne lit **aucune** archive JSONB — cette lecture est
  confinée à la seule fiche que l'utilisateur a ouverte.
- Deux défauts de contraste **réels** (AA) ont été corrigés au passage,
  révélés par un scan axe ajouté sur une page qui n'en avait aucun.

**Négatives / assumées**

- Un utilisateur verra certains compteurs augmenter : ils étaient plafonnés.
- Les agrégats couvrent tout l'historique, donc une personne appelée une fois
  il y a trois ans peut réapparaître dans la liste — le tri par récence et le
  plafond `relations_max_items` la placent en fin de liste.
- `relations_max_items_per_section` passe de 10 à 25 (plafond 50 → 200) :
  c'est désormais la taille de page renvoyée, pas ce qui est affiché.
- Les divergences `unaccent`/NFKD sur les mémoires sont documentées et
  couvertes par un test, pas silencieuses.

**Ce qui N'A PAS été fait, et pourquoi**

- **Conserver le contenu dans `peer_messages`** aurait rendu l'hydratation
  triviale — et serait une régression de confidentialité. Le relais ne garde
  pas copie.
- **Un index partiel sur `message_metadata`** a été envisagé pour l'aperçu ; il
  est devenu inutile dès lors que l'aperçu ne lit plus l'archive du tout.
- **Fusion/séparation manuelle d'identités** corrigerait les faux positifs à
  la racine, mais créerait une table et un second verbe d'écriture : Relations
  cesserait d'être une lentille. À décider sur un dossier propre.

## Alternatives écartées

| Alternative | Pourquoi non |
|---|---|
| Compter depuis le registre et lire le texte depuis l'archive, sans dégradation | Divergence garantie après une réinitialisation : « 3 messages » avec une section vide |
| Prédicat SQL d'identité (`unaccent(lower(...)) =`) pour loops et appels | Deuxième autorité sur « même personne », divergente de `fold_name` sur `ß` et les ligatures |
| Préfiltre SQL large + autorité Python, sans agrégats | Ne donne pas de total exact sans charger tout le jeu |
| Statut de présence « en ligne / absent » | Aucune utilité (les messages sont asynchrones), divulgation forte des rythmes de vie, infrastructure entière à créer. La disponibilité issue du partage calendrier **déjà consenti** sert le même besoin |

## Amendement 2026-10-24 — les outils résolvent une personne comme la liste la connaît

Les trois outils de lecture du CRM (appels, engagements ouverts, messages
relayés) résolvent le nom dit contre la liste des relations
(`RelationsService.directory`, construite par la même lecture que la liste,
`_identities`, fusions comprises) avec la règle commune
`shared/name_resolution` : un prénom qui désigne une seule personne lit sa
fiche, plusieurs personnes sont demandées, et un nom qu'aucune relation ne
porte est DIT (`NOT_FOUND`) au lieu d'une fiche vide qui affirmerait que la
personne n'a rien — la liste est bâtie à partir des enregistrements mêmes que
ces outils lisent. La fiche ouverte depuis la page, qui passe un nom exact,
ne change pas. Cette liste est celle de l'ASSISTANT : un expéditeur de SMS n'y
figure que si la personne a permis à l'assistant de lire ses SMS, puisque les
candidats d'une ambiguïté atteignent le modèle (ADR-182, même amendement).

## Amendement 2026-10-24 (b) — la chronologie d'une fiche

Une section **Chronologie** réunit les enregistrements datés de la fiche —
engagements ouverts, appels, souvenirs, messages relayés, SMS — sur un seul fil,
du plus récent au plus ancien (`GET /relations/{name}/timeline`, et son alias
`/lookup/person/timeline` pour les noms que le chemin ne peut pas porter).

- **Un ordre, un curseur, jamais un décalage.** Tout élément est rangé par
  `(instant, type, id)` décroissant ; le curseur est opaque et désigne le
  dernier élément servi. Chaque source n'est interrogée que pour une page
  strictement APRÈS lui (`infrastructure/database/keyset.py` : à l'instant du
  curseur, un type antérieur reste à servir, un type postérieur a déjà été
  servi, le même type reprend par son id), les pages sont fusionnées et le
  curseur avance au dernier élément gardé. Un enregistrement arrivé entre deux
  pages n'en répète ni n'en perd aucun — prouvé sur PostgreSQL avec des égalités
  d'instant entre sources ET dans une même source —, et une page coûte cinq
  lectures quelle que soit la profondeur. La taille de page est
  `relations_max_items_per_section`, publiée dans la réponse.
- **La personne est celle de la fiche.** La résolution d'identité de
  `build_detail` est extraite (`RelationsService.scope`,
  `relations/identity_scope.py`) et lue par les deux ; chaque élément est
  formulé comme sa section le formule (`relations/mappers.py`).
- **Aucun compteur propre (§ 2).** Le chiffre du titre est la somme des totaux
  exacts de la fiche, plus les e-mails et rendez-vous que la chronologie place.
  Un total renvoyé par la chronologie elle-même a été écrit puis retiré avant
  livraison : personne ne le lisait, et c'était un second compte des mêmes
  enregistrements, qui ne pouvait que contredire la fiche.
- **Les e-mails et l'agenda restent sur les fenêtres de la fiche.** Ils sont
  placés côté client, seulement dans ce que les pages déjà lues couvrent : un
  e-mail plus ancien que le plus ancien enregistrement chargé passerait devant
  des enregistrements pas encore servis. Une fois la base épuisée, tous sont
  placés ; les rendez-vous à venir ouvrent la section, à part. Les fenêtres
  sont rappelées sous la liste.
- **Repliée, elle ne lit rien** : la première page est demandée à la première
  ouverture, et ce qui a été lu survit au repli.
- **Hors périmètre (décidé)** : les engagements clos, les réunions enregistrées
  avec la personne et les e-mails hors fenêtre — comme les sections de la fiche.
  Les index existants servent les cinq lectures (EXPLAIN sur la base de dev) :
  aucune migration.

## Amendement 2026-11-15 — une lecture d'une seule requête dit sa coupure, une fenêtre se lit en entier

**Le constat.** La section « Rendez-vous » de la fiche d'une relation est restée
vide alors que la personne était invitée à une réunion du jour. La lecture
demandait 250 événements à `list_events`, la porte d'UNE requête que chaque
client plafonne au plafond des agents (`api_max_items_per_request`), sans page
suivante et du plus ancien au plus récent depuis 90 jours : mesuré en
production, 25 événements lus (du 18 août au 4 octobre) sur 88, la réunion en
56ᵉ position ; les 12 lectures faites depuis une fiche en 30 heures avaient
toutes rendu exactement 25. Le débrief et le point 360° lisent la même section.

**La même classe ailleurs** (inventaire du 15/11, 84 appels de portes plafonnées) :
créneaux libres hors Google (250 et 100 demandés), recherche d'agenda de
l'assistant (les 25 premiers événements de la fenêtre), recherche d'événements
des Outils (50 demandés, 25 rendus par agenda, coupure tue), radio (30), noms
de listes de tâches (100), menu de la liste par défaut (20), historique Gmail du
heartbeat et du réveil par push (une page de 25 enregistrements, puis l'ancre
avancée à l'identifiant COURANT de la boîte : les pages suivantes perdues pour
toujours), compteur de non-lus de l'accueil (la longueur d'une page), style
d'écriture (50 mails configurés, 25 lus). Déjà sains et laissés tels quels :
lecture des tâches, synchro mail des espaces, parcours Drive, export de
contacts, conversations Outlook.

**Décision.**

- **Le plafond borne ce qu'UNE requête rend à un agent, jamais ce dont un
  lecteur interne a besoin.** `list_events` dit sa coupure (`truncated`) chez
  les trois fournisseurs ; chez Graph, dont `calendarView` ne promet aucun
  ordre, la fenêtre est lue en entier puis triée avant d'être coupée
  (`connectors/clients/event_order.py`, une seule clé d'ordre pour Apple et
  Microsoft).
- **Un lecteur d'une fenêtre ou d'un ensemble draine les pages, borné, et dit
  sa coupure** : `list_events_window` (fiche, débrief, 360°, créneaux libres,
  recherche de l'assistant, radio — `CALENDAR_WINDOW_READ_MAX`),
  `connectors/clients/gmail_history.read_history` (une seule lecture de
  l'historique ; une lecture complète reprend à l'identifiant de la boîte, une
  lecture coupée après son dernier enregistrement, jamais au-delà),
  `list_every_task_list`, une boucle `page_token` (style d'écriture). Une liste
  de tâches introuvable dans une lecture coupée est dite non lue (`LISTS_CUT`),
  jamais « aucune liste ne répond ». Un plafond d'éléments retenus garde les
  plus récents (réveil, delta du heartbeat), jamais les plus anciens.
- **Un compte affiché est celui du fournisseur** (`unread_counts(0)` : la boîte
  de réception et les indésirables seuls, sans lister libellés ni dossiers),
  ou rien ; il est dit « non lus » de la boîte de réception partout où il
  apparaît (carte, synthèse `unread_in_inbox`, radio), jamais « d'aujourd'hui ».
- **Une recherche par mots reste filtrée par le fournisseur** : chez Graph, le
  `$filter` du sujet accompagne la lecture page par page de `calendarView`
  plutôt que de relire toute la fenêtre pour filtrer localement.
- **Une lecture déclenchée par une notification est enregistrée** : la synchro
  mail d'un espace par push dépose sa consultation (`space_read`), comme celle
  de Drive.
- **Garde** `tests/unit/test_connector_ceiling_guard.py` : un appel à une porte
  d'une requête ne demande jamais, par un littéral ou une constante, plus que
  le plafond, sauf s'il draine ses pages ; passée sur les versions commitées,
  elle refuse les dix appels d'origine.
- **Les rendez-vous avec une personne se lisent dans TOUS les agendas que le
  compte possède** (décision du propriétaire, même jour, comme les listes de
  tâches le 10/11) : l'agenda par défaut dit où un événement se CRÉE, jamais où
  une réunion se trouve. Mesuré en production : la fiche lisait un agenda nommé,
  l'agenda principal, qui reçoit les invitations, n'était jamais lu.
  `connectors/clients/calendar_lists.py` est la seule porte : l'agenda par
  défaut d'abord, quel que soit son rôle, puis chaque agenda que le fournisseur
  dit possédé (Google `accessRole: owner`, Graph `canShare`, normalisé en
  `owner`) ; un agenda qu'un autre partage n'est jamais lu. La liste entière est
  demandée (`CALENDAR_LIST_PAGE_MAX`) avant le tri, car son ordre est celui du
  fournisseur ; les trois clients disent si leur liste est coupée
  (`list_calendars` → `truncated`), et une liste coupée ou plus de
  `CALENDARS_READ_MAX` agendas possédés est une coupure dite. Les fenêtres se
  lisent `CALENDAR_READ_CONCURRENCY` à la fois sur le même client
  (`read_calendar_windows`) ; un échec annule les autres et remonte tel quel,
  jamais comme un groupe. Lecteurs : la fiche (débrief et 360° compris) et
  l'historique d'un contact des Outils. La qualification reste UNE requête par
  section, chaque événement portant l'agenda où il a été lu. Prouvé en
  production le même soir (nouveau code chargé en mémoire, lecture seule) :
  trois agendas listés, les deux possédés lus (le défaut d'abord), celui en
  lecture seule écarté, 121 événements sur la fenêtre, aucune coupure.
- **La même règle pour chaque lecteur de l'agenda de la personne** (décision du
  propriétaire, même soir) : créneaux libres du chat et du téléphone, synthèse
  du jour (et les routines qui la lisent), heartbeat, garde « en réunion » et
  suivi d'une réunion terminée, radio, contexte d'un appel, rattachement d'un
  enregistrement à son événement. Une seule porte de haut niveau,
  `read_owned_events` (agendas possédés, fenêtres lues, chaque événement une
  fois, l'agenda de chacun, la coupure). freeBusy de Google reçoit tous les
  agendas en UNE requête, et un agenda qu'il rend avec `errors` (sans plage
  occupée) n'est jamais lu comme libre (`unread_in_freebusy`) : la réponse est
  dite incomplète (prouvé en production, lecture seule : les deux agendas
  possédés demandés en une requête, chacun répondu sous son identifiant, aucune
  erreur). Un moment de suivi garde une EMPREINTE de l'agenda où il a
  été lu (`calendar_ref`), jamais son identifiant, que Google écrit comme une
  adresse ; la relecture le retrouve parmi les agendas possédés. Restent sur
  l'agenda par défaut, par décision : les outils d'agenda de l'assistant (leur
  contrat est à part) et la lecture par un pair (son consentement nomme
  l'agenda par défaut).

**Limites dites.** La garde ne résout ni les tailles calculées ni les réglages :
`BRIEFING_MAX_AGENDA_ITEMS`, `BRIEFING_MAX_MAILS_ITEMS` et
`RELATIONS_PROVIDER_MAX_ITEMS` acceptent jusqu'à 50 mais valent 10 partout ; le
seul réglage au-delà du plafond, `WRITING_STYLE_SENT_MAILS`, est désormais lu
par pages. Les deux aides de pagination inutilisées des clients de base, dont
le total était lui-même plafonné, restent à retirer. CalDAV ne publie aucun
rôle dans sa liste : chez Apple, chaque agenda du compte est lu comme le sien,
un agenda qu'un autre compte iCloud partage compris (aucune preuve réelle sur
une boîte grand public). Une routine qui guette un événement à venir voit,
au premier passage, ceux de l'agenda principal qu'elle n'avait jamais vus :
un premier signalement unique, et juste, puisqu'ils n'avaient jamais été dits.

## Amendement 2026-12-25 — ce qu'une boucle traite est ce qui a été approuvé, et ce qu'elle laisse est dit

**Le constat.** Une étape « pour chaque » annonçait les 25 éléments trouvés, la personne approuvait,
la boucle s'arrêtait à son plafond par défaut et la réponse parlait de « tes mails » sans dire qu'il
en restait. L'agrégat gardait en outre le mot de son DERNIER élément : une lecture de plusieurs
documents dont le premier n'avait été lu qu'en partie passait pour complète.

**Décision.**

- **Un plafond que personne n'a demandé est un filet posé avant que la liste soit comptée.** Une
  fois le compte mesuré, il lui cède (`nodes/for_each_hitl_prep.with_measured_caps`), dans la limite
  du schéma ; un nombre donné par la personne reste. La question, l'aperçu et l'exécution portent
  le même nombre, lu par la même fonction (`for_each_utils.items_walked`).
- **Ce qu'une boucle laisse de sa liste est porté par son agrégat** (`FIELD_FOR_EACH_LEFT_OUT` :
  trouvés, laissés, raison) **et dit** par le bloc d'honnêteté du tour
  (`runtime_failure_directive.held_not_run_block`). Il est tu quand la boucle a traité exactement le
  nombre demandé, jamais « au moins » ce nombre, qui peut compter une autre liste.
- **La complétude d'un agrégat est celle de TOUS ses éléments** : une lecture unique de ce qu'un
  résultat dit de lui-même (`core/tool_outcome.declared_completeness`).
- **La marque est lue strictement.** Les données d'un outil tiers peuvent porter la même clé, et ce
  qui est lu ici entre dans une consigne : deux nombres et une raison de notre vocabulaire, ou rien.
