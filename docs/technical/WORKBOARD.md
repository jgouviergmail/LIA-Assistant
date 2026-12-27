# Workboard — le tableau de tickets

> Une unité de travail avec un cycle de vie, un porteur et un résultat.

**ADR** : [ADR-276](../architecture/ADR-276-Workboard.md)
**Drapeau** : `WORKBOARD_ENABLED` (défaut `true`)
**Domaine** : `apps/api/src/domains/workboard/`

---

## Vue d'ensemble

Le workboard tient ce qu'aucune surface existante ne tenait. Les tâches d'un
fournisseur sont une liste sans cycle de vie ni porteur ; un rappel est une
poussée à un instant, dont rien ne subsiste après la sonnerie ; une routine est
une instruction répétée, qui ne se termine jamais.

Un ticket porte un titre, une description, une priorité, une date de début et
une échéance, un porteur, des sous-tickets, des commentaires et une histoire. Il
traverse sept états, dont six sont toujours à l'écran :

| Colonne | Ce qu'elle veut dire |
|---|---|
| `idea` | noté, pas encore engagé — jamais exécuté par LIA |
| `todo` | prêt à être pris |
| `in_progress` | en cours, humain ou LIA |
| `waiting` | arrêté, en attente d'une décision de la personne |
| `confirming` | LIA a construit une action qu'elle ne peut pas mener seule — **dessinée seulement quand elle tient un ticket** |
| `validating` | LIA a rendu son résultat, il reste à le valider |
| `done` | terminé, refus compris |

« Annulé » n'existe plus (lot 8) : un ticket refusé est un ticket qu'on ne fera
pas, ce que « Terminé » dit déjà, et la colonne gagnée vaut plus que la
distinction perdue — l'ÉVÉNEMENT garde la raison (`refused`), qui est l'endroit
où elle sert.

L'ordre d'affichage est DÉRIVÉ de l'énumération (`STATUS_ORDER` dans
`constants.py`) : une seconde liste serait une seconde autorité.

## Qui détient un ticket

Un ticket est détenu par un couple `(assignee_kind, assignee_user_id)` :

| Couple | Signification |
|---|---|
| `('human', NULL)` | le propriétaire, de ses propres mains |
| `('lia', NULL)` | la LIA du propriétaire — c'est elle qui l'exécutera |
| `('human', <pair>)` | un pair connecté |
| `('admin', NULL)` | l'administration de l'instance — un ticket rangé dans un couloir intégré |

**`NULL` signifie « le propriétaire le détient ».** Cette convention n'est pas un
raccourci d'écriture : elle est ce qui permet à la clé étrangère `SET NULL` de
rendre automatiquement le ticket à son propriétaire quand le compte du pair
disparaît, sur les quatre chemins de suppression dure, présents et futurs.
`effective_assignee_id` la résout en un seul endroit.

Deux genres ne nomment aucun compte, LIA et l'administration : qui lit la
convention lit donc le GENRE d'abord (`waits_on` côté serveur, `heldBy` et
`assigneeParty` à l'écran), sans quoi un ticket que l'administration porte se
lirait comme détenu par son auteur.

La quatrième combinaison que la forme autorise — un pair déléguant à SA propre
LIA — est refusée par le service (`workboard_cross_account_delegation`), dans
les deux sens : l'instruction appartient au propriétaire, et l'exécuter sans
surveillance avec les outils de l'autre compte mettrait les données de ce
compte dans un commentaire que le propriétaire lit.

## Le tableau de qui

Un ticket est sur le tableau de U si **U le possède, OU U le détient, OU
l'administration le porte et U est un administrateur actif**. Ce prédicat est
écrit une seule fois (`board_queries.visible_predicate`) et toutes les lectures
du TABLEAU le réutilisent. Ce qui décrit la personne ou lui parle sans qu'elle
demande lit un second prédicat, `personal_predicate` — sans le bras des
administrateurs — : voir « Les deux couloirs intégrés ».

Un ticket que l'appelant ne voit pas répond 404, exactement comme un ticket qui
n'existe pas : personne ne peut sonder l'existence d'un identifiant.

Le filtre « détenu par » a trois valeurs et elles sont **disjointes du point de
vue du lecteur** : `me` accepte les deux écritures de « je le tiens » (mon
identifiant, et le NULL qui veut dire que le propriétaire le tient), `lia` lit
le genre, et `peer` veut dire **quelqu'un d'autre** — donc jamais le lecteur
lui-même. Un pair lit aussi son propre tableau, et chaque ticket qu'il détient
porte SON identifiant : sans cette exclusion, « Une connexion » lui rendait son
propre travail sous un libellé qui dit le contraire, et « Moi » rendait les
mêmes lignes.

L'historique d'un ticket distingue trois faits que le journal range sous un
seul genre `assigned` : **confié** à quelqu'un, **rendu** par son détenteur, et
**rendu parce que la connexion a pris fin** — le panneau lit la charge utile de
l'événement, jamais le seul genre, sinon un ticket revenu au départ d'un pair se
lirait « Confié ».

Chaque passage de main porte ses DEUX bouts depuis le 2026-10-22 —
`from_kind`/`from_user` puis `to_kind`/`to_user`, écrits par une seule fonction
(`workboard/history.holder_fields`) —, le retour d'une exécution (`handed_back`,
de LIA au propriétaire) et la libération d'une connexion (`connection_removed`,
du pair au propriétaire) compris : ils n'écrivaient que la destination. Le
panneau affiche « Détenu par : Moi → LIA » ; une entrée plus ancienne sans
origine nomme le seul nouveau détenteur plutôt que d'inventer d'où venait le
ticket. L'entrée `created` porte aussi le premier détenteur, affiché seulement
quand ce n'est pas le propriétaire lui-même. Un `NULL` d'un côté désigne le
PROPRIÉTAIRE du ticket, jamais le lecteur — sur un ticket qu'un pair possède,
c'est ce pair (`holderParty`).

## Quand la relation se termine

Un pair qui s'en va ne doit pas emporter le travail. Trois sorties, trois
comportements, et aucun n'est celui d'un autre :

| Sortie | Ce que le tableau fait | Ce que les gens lisent |
|---|---|---|
| retrait d'une connexion acceptée | libère les tickets des DEUX sens | les deux côtés, chacun avec SON compte |
| blocage | libère de la même façon | **rien** — un blocage n'observe rien |
| refus d'une demande | rien du tout | rien |

Un refus met fin à une paire qui n'a jamais été acceptée : aucun ticket n'a pu
y être assigné, donc interroger le tableau serait une requête pour rien.

**La paire EST la connexion.** `peer_connections` porte une ligne par paire à
vie, donc aucun ticket ne stocke d'identifiant de connexion qui pourrait
périmer : la libération se retrouve par ses deux participants
(`list_held_between`, appelé dans les deux sens).

**Le tableau est atteint par une couture, jamais par un import.**
`workboard` importe `peers`, donc `peers` important le tableau fermerait un
cycle — et le ratchet de couplage compte aussi les imports locaux.
`domains/shared/peer_release_sink` porte la couture, `release_adapter`
l'installe à l'import, et le démarrage refuse une couture muette.

**La libération est tout ou rien.** Elle s'exécute dans un SAVEPOINT : la
couture répond « rien n'a bougé » quand le tableau échoue, et c'est cette
réponse que les deux côtés reçoivent — une libération à moitié écrite ferait
d'un compte affiché un mensonge (ADR-185). La séparation elle-même est en
dehors : `transition_status` est un UPDATE serveur déjà parti sur le fil.

**Le compte est celui du destinataire.** Une paire tient presque toujours du
travail dans les deux sens, donc le tableau compte par PROPRIÉTAIRE et chacun
lit sa propre clé. La phrase rejoint le corps du retrait au lieu d'être une
seconde notification, et n'apparaît pas quand rien n'a bougé.

Un quatrième chemin existe et ne passe pas par là : la **suppression de
compte** NETTOIE la ligne `users` au lieu de la supprimer, donc aucune action
de clé étrangère ne se déclenche — `build_workboard_release` est la libération
de ce chemin-là, écrite en ligne dans `users` qui n'importe aucun domaine.

## Droits

| Action | Propriétaire | Pair détenteur |
|---|---|---|
| Changer le statut, la priorité, les dates | oui | oui |
| Commenter | oui | oui |
| Régler SON suivi | oui | oui |
| Rendre le ticket | — | oui |
| Modifier le titre ou la description | oui | non |
| Réaffecter à un tiers | oui | non |
| Confier à LIA | oui, si personne d'autre ne le détient | non |
| Supprimer | oui | non |
| Ajouter un sous-ticket | oui | non |

Le drapeau de suivi de l'assigné est réécrit à chaque changement de porteur
(`feedback_lanes.new_holder_follows`) : à faux pour une personne ou pour LIA,
le porteur suivant n'héritant jamais de l'abonnement de quelqu'un d'autre ; à
vrai pour l'administration, qui suit ce qu'on lui confie.

Un **administrateur**, sur un ticket que l'administration porte, a la colonne
« Pair détenteur » — moins « Rendre le ticket » : le ticket quitte
l'administration quand son propriétaire le sort du couloir. Aucune règle neuve,
ce sont les branches du service pour un détenteur qui n'est pas le
propriétaire. Tant qu'un ticket est dans un couloir intégré, personne ne le
réaffecte, son propriétaire compris (`workboard_lane_holder_fixed`).

## Ce que la base garantit, et ce qu'elle ne peut pas

Quatre tables : `workboard_tickets`, `workboard_comments`,
`workboard_ticket_events` (celle-ci en ajout seul, sans `updated_at`) et
`workboard_categories` (les couloirs d'un tableau, voir plus bas).

**La base ne peut PAS porter l'invariant « une affectation à un pair est
autorisée par une connexion acceptée ».** Une contrainte `CHECK` croisant deux
colonnes qu'une action de clé étrangère peut modifier est violable quel que soit
son sens, l'ordre des cascades n'étant pas fixé, et PostgreSQL refuse un `CHECK`
`DEFERRABLE`. L'invariant vit donc dans le service, qui revérifie la connexion à
chaque écriture — ce qui est aussi la bonne règle : un partage se revérifie à
l'exécution et ne se lit jamais depuis une ligne stockée.

Ce que la base garantit :

| Situation | Effet |
|---|---|
| Le pair détenteur supprime son compte | le ticket survit, rendu au propriétaire ; son commentaire reste, sans auteur |
| Le propriétaire supprime son compte | le ticket, ses enfants, ses commentaires et son histoire partent |
| Suppression d'un ticket parent | ses enfants partent avec lui |
| Suppression d'une catégorie | ses tickets retournent dans « À catégoriser » (`SET NULL`) ; aucun n'est supprimé |
| Suppression de compte (scrub) | la purge libère explicitement ce que le compte détenait sans le posséder |

## Les catégories et les couloirs

Une **catégorie** est un nom que le propriétaire d'un tableau donne à un
couloir ; un ticket en porte une ou aucune (`category_id`, nullable). Le
tableau dessine un rang de ses colonnes par catégorie, et un rang
« À catégoriser » pour le reste (amendement d'ADR-276 du 2026-11-11).

**La catégorie est celle du PROPRIÉTAIRE du ticket.** Le classer, c'est écrire
son `category_id` — par un déplacement, une mise à jour ou la création — et
seul le propriétaire le peut, sous l'une de ses propres catégories
(`WorkboardCategoryService.file`, `creation_category`). Un pair détenteur lit
le couloir et ne le change pas ; une étape naît dans le couloir de son ticket.

**Qui voit quelle catégorie a une seule écriture** :
`WorkboardCategoryRepository.on_board_of` — les siennes, plus la catégorie de
chaque ticket qu'on détient pour quelqu'un d'autre, et rien d'autre du
vocabulaire de cette personne. La liste, les couloirs et les noms passent tous
par ce prédicat.

**Les couloirs voyagent avec la page** : `BoardPage.lanes` porte, pour chaque
catégorie en vue, son nom, son propriétaire et un compte EXACT par colonne,
calculé sur le filtre même de la page (`lane_counts_stmt` dérive de
`filtered_stmt`, il ne le réécrit pas). La liste n'est jamais vide : ce qui
n'est rangé nulle part, les catégories du lecteur, celles des autres, puis les
deux couloirs intégrés. Le filtre de couloir (`category`, répétable,
`uncategorized` et `feedback_lane`, répétable) élargit : « Maison, ce qui
n'est pas classé, et Bugs ». « Non rangé » a une seule écriture
(`board_queries.unfiled` : ni catégorie ni couloir intégré).

**Hors du tableau, le nom voyage avec la page qui porte le ticket**, lu par
`WorkboardCategoryService.names_for(lecteur, tickets)` : une question pour
toute la page, aucune quand rien n'y est classé. L'énoncé qu'elle pose
(`names_stmt`) porte lui-même le prédicat du lecteur, donc aucun appelant —
les deux cartes de confirmation de l'assistant le posent pour un seul
identifiant — ne peut nommer une catégorie hors du tableau de celui qui lit.
Le hub (`NeedsMePage.categories`), la carte de l'accueil
(`WorkboardTicketItem.category`) et les outils de l'assistant s'en servent ;
le bloc des chiffres du tableau lit `BoardSummary.lanes`.

**Toute écriture de catégorie prend la barrière du compte**
(`lock_peer_pair(compte, compte)`) avant de lire : le plafond, l'unicité du nom
plié et l'ordre dense tiennent sous deux requêtes simultanées
(`tests/integration/domains/workboard/test_categories_db.py`, trois courses à
deux sessions). Le nom est plié par `fold_name`, la seule autorité du pliage :
« Maison » et « maison » sont une catégorie.

## Les deux couloirs intégrés : « Idées » et « Bugs »

Chaque tableau porte, après les couloirs de la personne, deux couloirs que
personne ne crée, ne renomme ni ne supprime : ce qu'on y range est **confié à
l'administration de l'instance** et lu par chacun de ses administrateurs
(amendement d'ADR-276 du 2026-12-24). C'est par là qu'une personne signale un
problème ou propose une idée.

**Un couloir intégré est une marque du ticket** : `feedback_lane` (`ideas` ou
`bugs`, `FeedbackLane`), qui exclut `category_id`. Leur nom est une traduction,
jamais un texte stocké. Les règles sont pures et vivent dans
`workboard/feedback_lanes.py` :

| Geste | Effet |
|---|---|
| ranger dans un couloir intégré (création, mise à jour, déplacement) | le porteur devient l'administration (`('admin', NULL)`), qui suit le ticket dès cet instant ; le suivi de l'auteur s'allume, et l'historique le dit ; la part de LIA s'arrête — sa réclamation est révoquée, un brouillon en attente de confirmation est abandonné |
| sortir du couloir (`clear_category`, ou une catégorie) | le ticket revient dans les mains de son propriétaire, et personne n'hérite du suivi de l'administration |
| passer d'un couloir intégré à l'autre | le porteur ne change pas, ni son suivi |
| réaffecter un ticket qui y est | refusé (`workboard_lane_holder_fixed`), pour son propriétaire comme pour un administrateur |

Une requête porte UNE instruction de rangement parmi `category_id`,
`clear_category` et `feedback_lane` : le schéma refuse deux d'entre elles
ensemble. Une étape hérite de la catégorie de son ticket, jamais d'un couloir
intégré : un porteur ne change pas par héritage. LIA n'exécute jamais un ticket
que l'administration porte (`claimable_stmt` exige le genre `lia`).

**Deux regards sur la table.** `board_queries.py` écrit les deux prédicats, et
chaque module qui lit la table des tickets déclare le sien dans
`workboard/ticket_sights.py` (`Sight.BOARD` ou `Sight.PERSONAL`, avec sa
raison) ; `test_ticket_sights_guard.py` refuse un lecteur non déclaré, une
entrée périmée et un regard autre que celui déclaré.

| Regard | Prédicat | Qui le lit |
|---|---|---|
| le tableau | `visible_predicate` : on possède le ticket, on le détient, ou l'administration le porte et on est administrateur actif | la page et ses comptes, les couloirs, les chiffres du tableau (`GET /summary`), le détail, l'ordre autour d'un ticket, la barrière de mutation, l'export de Focus et de Training, les outils du chat qui lisent le tableau |
| ce qui est personnel | `personal_predicate` : on le possède, ou on le détient en son nom | le portrait, les discussions proactives, les relances du heartbeat, « m'attend » (badge et liste du hub, briefing, radio, condition de routine), la carte de l'accueil, les tickets clos de la radio, le fil, la carte des capacités, ce qu'un run hérite des tickets d'avant |

Le second regard tient la décision du propriétaire : ce que les autres comptes
déposent est sur le TABLEAU d'un administrateur, jamais dans ce que son
assistant dit de lui ou lui dit sans qu'il demande. « Administrateur actif » a
une seule écriture, `users/administrators.py` (`is_active_administrator`), lue
par le prédicat à chaque requête et par la liste des destinataires : un rôle
retiré change le tableau à la lecture suivante, sans tâche de maintenance.

**Qui est prévenu** (`notifications.recipients_for`, `assignment_notifications.py`) :

| Événement | Destinataires |
|---|---|
| un ticket entre dans un couloir intégré (`assigned`, avec une phrase à elle) | chaque administrateur actif, l'auteur de l'acte excepté, quels que soient les drapeaux de suivi |
| sa colonne change (`status_changed`), un commentaire arrive (`commented`) | l'autre côté s'il suit le ticket : l'auteur par `follow_owner`, les administrateurs par `follow_assignee`, un seul drapeau pour toute l'administration. Les deux sont allumés quand le ticket entre dans le couloir, et chaque côté coupe le sien ; l'acte d'un administrateur atteint aussi les autres tant que l'administration suit |

L'administration suit ce qu'on lui confie parce que seul l'auteur peut ajouter
à son retour, et que rien d'autre ne le dit à un administrateur : ni « m'attend »,
ni le briefing ne parlent du ticket d'un autre compte. Éteint à l'arrivée, ce
suivi laissait sans destinataire la réponse de l'auteur à une question posée en
commentaire (décision du propriétaire, 2026-12-24).

Ces deux événements ne se disent que d'un ticket que l'administration porte. Le
service COLLECTE, une seule porte envoie après le commit
(`dispatch_ticket_notices`, `dispatch_committed_ticket_notices`), et elle
redemande `recipients_for` sur la ligne telle qu'elle est au moment d'envoyer :
un rôle retiré, un suivi coupé ou un ticket sorti du couloir entre-temps annule
la notification. Les mots d'un autre compte — un commentaire toujours, un titre
pour qui ne l'a pas écrit — y sont cités littéralement (`markdown_literal`,
ADR-316).

**Montrés à l'administrateur, jamais donnés à son assistant.** Un avis est
archivé dans la discussion de son destinataire, et tout ce qui lit une
discussion y lirait ces mots. Dit à un administrateur d'un ticket qu'il n'a pas
écrit (`told_as_an_administrator`), il porte deux marques dans ses métadonnées :

| Marque | Qui la lit |
|---|---|
| `FIELD_ADMINISTRATION_NOTICE` | l'archive, qui n'en garde rien dans l'historique des échanges (ADR-416), donc rien pour le journal ni le portrait ; et, par `message_reads.without_administration_notices`, la fenêtre anti-redondance du heartbeat, la radio et l'ouverture d'un message ou d'un appel, qui l'écartent dans la requête, avant toute limite |
| la vue modèle (`message_view.MODEL_VIEW_KEY`) | le tour suivant et une réponse à ce message : le fait, l'identifiant du ticket et son couloir (`workboard_notice_lines.txt`), sans un mot de l'autre compte |

La discussion de l'auteur ne porte aucune des deux : c'est son ticket, et la
réponse qu'on lui a faite. Un ticket confié à une connexion non plus.

**Les noms voyagent avec la lecture.** Un administrateur lit des tickets de
comptes avec lesquels il n'a aucune connexion : `BoardPage.authors` et
`TicketDetail.authors` (identifiant de compte → nom) sont construits par
`workboard/lane_authors.py`, qui ne nomme quelqu'un que pour un ticket que
l'administration porte et vérifie lui-même le rôle du lecteur. Pour tout autre
lecteur les deux champs sont vides.

**La référence du tour.** `created_run_id` est le run du tour de chat qui a
PROPOSÉ le ticket (`core/run_config.run_id_of`) : la proposition le porte hors
de sa partie publique, l'exécuteur confirmé l'écrit et le vérifie sur la ligne.
Sa longueur est bornée par `RUN_ID_MAX_CHARS`, la largeur de la clé des
registres. Un ticket créé sur le tableau n'en porte pas.

**Tirer les retours.** `task workboard:feedback:pull -- --out <fichier>`
(`apps/api/scripts/workboard/pull_feedback.py`) écrit les tickets OUVERTS des
deux couloirs, de tous les comptes : identifiant, couloir, colonne, priorité,
date, titre, description, fil, identifiant du compte auteur et `created_run_id`.
La commande a deux faces, parce que la base ne répond que dans le réseau de
l'application : `--emit` lit dans le conteneur de l'API, dans UNE transaction
`READ ONLY`, et imprime une ligne marquée ; `--out` tourne sur la machine de
l'opérateur, demande cette ligne à un conteneur (`--container`) ou la prend sur
l'entrée standard (`--stdin`, pour une lecture faite sur un autre hôte), puis
écrit le fichier. La cible est refusée partout dans le dépôt, avant toute
lecture : le fichier porte ce que des personnes ont écrit. Il nomme les comptes
par leur identifiant, jamais par un nom ni une adresse, et une lecture qui a
échoué n'est jamais écrite comme « aucun retour ».

## API

Toutes les routes sont sous `/api/v1/workboard`, protégées par la session, et
montées seulement si `WORKBOARD_ENABLED`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /tickets` | une page du tableau, le total EXACT, un compte exact par colonne, ses couloirs (`lanes`), le nombre de tickets ouverts que chaque ticket attend (`waiting_on`) et les bornes du contrat et de l'ordre |
| `GET /needs-me` | ce qui attend l'appelant, et ce qui est en retard, avec le nom des catégories de la page |
| `GET /summary` | le tableau d'un coup d'œil : agrégats sur tout le tableau, plafonds, couloirs |
| `GET /tickets/{id}` | un ticket, ses enfants, son fil, son histoire et l'ordre autour de lui (`links`) |
| `POST /tickets` | créer, avec son contrat (`done_when`, `close_when_met`) et son ordre (`after`) |
| `PATCH /tickets/{id}` | modifier sous les droits de l'appelant ; `after` remplace tout l'ordre |
| `POST /tickets/{id}/move` | déplacer vers une colonne et une place, et ranger dans un couloir dans la même écriture (`category_id`, `clear_category` ou `feedback_lane`) |
| `POST /tickets/{id}/run-now` | armer un ticket LIA pour le prochain balayage |
| `POST /tickets/{id}/comments` | commenter |
| `DELETE /tickets/{id}` | supprimer (propriétaire seul) |
| `GET /categories` | les catégories du tableau du lecteur, le compte exact de chacune, les plafonds publiés |
| `POST /categories` | créer une catégorie (la sienne) |
| `PATCH /categories/{id}` | renommer et/ou déplacer dans l'ordre |
| `DELETE /categories/{id}` | supprimer ; répond le nombre de tickets rendus à « À catégoriser » |

La page et ses compteurs sortent du même énoncé filtré : un en-tête de colonne
annonçant 7 au-dessus d'une colonne en montrant 3 serait pire que pas
d'en-tête. Toute colonne déclarée est présente, à zéro si vide.

Les refus sont des **codes stables** (`workboard_*`), jamais des phrases : ce
sont des clés de traduction que le frontend résout dans les six langues.

Il y a **deux familles de codes, et deux tables** : un REFUS répond à une
demande que la personne vient de faire (`WorkboardError`, montré en toast),
tandis qu'un ÉCHEC D'EXÉCUTION est ce qu'un balayage a écrit sur le ticket des
heures plus tôt (`RunError`, stocké dans `last_run_error` et lu sur la carte et
dans le panneau). Les deux se résolvent dans les locales — `WORKBOARD_ERROR_KEYS`
et `WORKBOARD_RUN_ERROR_KEYS` — et `test_frontend_error_keys.py` tient chaque
famille à sa table, dans les deux sens. `last_run_error` porte le code puis,
parfois, un message technique borné après `: ` ; la phrase traduite est ce que
la personne lit, le message technique reste comme preuve (l'infobulle sur la
carte, une ligne atténuée dans le panneau) — jamais comme titre.

## Réglages

Chaque borne est un réglage, dont le défaut vit dans `core/constants.py`, et la
même valeur est publiée à qui produit la donnée (règle ADR-184).

| Variable | Défaut | Ce qu'elle borne |
|---|---|---|
| `WORKBOARD_ENABLED` | `true` | la fonctionnalité entière |
| `WORKBOARD_RUN_SWEEP_SECONDS` | 60 | l'intervalle du balayage d'exécution |
| `WORKBOARD_RUN_TIMEOUT_SECONDS` | 600 | la durée d'une tentative, jamais sous les appels modèle d'un tour (ADR-221) ; une réclamation n'est périmée qu'après toutes les tentatives |
| `WORKBOARD_RUN_MAX_ATTEMPTS` | 3 | les tentatives d'UN run |
| `WORKBOARD_QUOTA_RETRY_MINUTES` | 30 | le report après un refus de quota |
| `WORKBOARD_MAX_TICKETS_PER_USER` | 2000 | les tickets qu'un compte possède |
| `WORKBOARD_MAX_CHILDREN_PER_TICKET` | 50 | les sous-tickets d'un ticket |
| `WORKBOARD_MAX_PREDECESSORS_PER_TICKET` | 10 | les tickets après lesquels un ticket peut venir |
| `WORKBOARD_DONE_WHEN_MAX_CHARS` | 1500 | le contrat « Terminé quand… » |
| `WORKBOARD_CONTRACT_MAX_CRITERIA` | 10 | les points d'un contrat, un par ligne |
| `WORKBOARD_CONTRACT_MAX_PASSES` | 2 | les passes automatiques vers un contrat non tenu, en plus du plafond de runs ; `0` garde la vérification sans passe |
| `WORKBOARD_MAX_CATEGORIES_PER_USER` | 20 | les catégories qu'un compte définit |
| `WORKBOARD_CATEGORY_NAME_MAX_CHARS` | 40 | le nom d'une catégorie |
| `WORKBOARD_MAX_RUNS_PER_TICKET` | 10 | les runs d'un ticket dans sa vie |
| `WORKBOARD_HIDDEN_ROWS_RETENTION_DAYS` | 90 | la conservation des transcriptions cachées après clôture |
| `WORKBOARD_TITLE_MAX_CHARS` | 200 | le titre |
| `WORKBOARD_DESCRIPTION_MAX_CHARS` | 8000 | la description |
| `WORKBOARD_COMMENT_MAX_CHARS` | 4000 | un commentaire |
| `WORKBOARD_CLOSED_HIDE_DAYS_DEFAULT` | 30 | le filtre « masquer les tickets clos » |
| `WORKBOARD_NUDGE_DUE_HOURS` | 24 | la fenêtre d'échéance du heartbeat |
| `WORKBOARD_NUDGE_WAITING_HOURS` | 48 | l'attente jugée trop longue |
| `WORKBOARD_NUDGE_COOLDOWN_DAYS` | 2 | l'intervalle entre deux relances |

Le réglage refuse au démarrage un délai d'expiration inférieur à l'intervalle du
balayage : le moissonneur libérerait des runs encore en vol.

## Quand LIA exécute un ticket toute seule

Un balayage toutes les minutes (`SCHEDULER_JOB_WORKBOARD_RUN_SWEEP`, avec
gigue — un job périodique sans gigue s'aligne pour toujours sur ses diviseurs)
fait trois choses, dans cet ordre :

1. **du ménage** : il libère les revendications qu'un worker mort tient encore,
   et supprime les transcriptions cachées des tickets clos au-delà de la
   rétention. Les deux d'abord, pour qu'un ticket échoué soit reproposé dans le
   même tour.
2. **il revendique UN ticket** — `FOR UPDATE SKIP LOCKED` et un `UPDATE`
   conditionnel dans la même transaction, validée avant que le moindre travail
   commence. Un seul à la fois : un worker qui en aurait pris cinq avant d'être
   tué en abandonnerait cinq.
3. **il l'exécute, puis solde depuis un résultat EXPLICITE** — jamais depuis
   l'absence d'exception.

Trois refus peuvent arrêter un ticket revendiqué, et **aucun n'est un échec** :
un compte inactif (permanent : le ticket garde sa colonne et dit pourquoi), un
plafond de quota et une conversation occupée (les deux RENDENT la
revendication, restituent le run au budget du ticket et se journalisent
« sauté »). Le solde cite son run (`last_run_id`) : une personne qui a déplacé
le ticket pendant l'exécution GAGNE, et le solde tardif n'écrit rien.

**Le mode d'exécution est une colonne de la LIGNE** (lot 10) : chaque ticket
et chaque action planifiée porte le sien (`execution_mode`, NOT NULL, `react`
par défaut ; `pipeline`, `react` ou `auto`, où le routeur choisit le moteur du
run comme pour un tour du chat — ADR-390), modifiable tout au long de la vie du ticket et lu à la PROCHAINE
exécution — jamais au milieu d'un run. Le réglage d'instance qui décidait pour
tout le monde a été supprimé, sa constante et ses lignes `.env` avec : deux
autorités sur la même question, c'est une de trop, et celle qui reste est celle
que la personne voit. Le menu de l'en-tête du chat ne parle que du chat,
et ne lit rien de tout cela.

### Ce que le ticket dit à LIA

L'instruction est composée à partir des **mots du propriétaire uniquement** :
titre, description, et — pour un ticket décomposé — le titre du parent et ceux
des frères. **Les commentaires d'un pair n'y entrent jamais** : un pair qui
détient un ticket peut en écrire un, et un commentaire porté dans un tour sans
surveillance serait un inconnu dictant ce que LIA fait avec le compte, les
outils et le quota d'un autre. **Ceux du propriétaire y entrent** depuis le
lot 7, les plus récents écrits depuis le dernier run (bornés par
`workboard_brief_max_notes`) : sa réponse à une confirmation passe par là. La
règle tient par la FORME : la seule requête de commentaires que pose le module
(`owner_notes_since`) prend le propriétaire pour auteur et fixe le type `user`,
si bien que les mots d'un pair ne peuvent pas en revenir, quel que soit l'appel.

**Un run dit qu'il commence APRÈS le bail, jamais à la revendication** : une
revendication rendue ensuite (quota, conversation occupée) serait un « LIA a
commencé » pour rien. `run_started` et `run_finished` sont des événements de
PROGRÈS, donc filtrés par le suivi ; « en attente de vous » ne l'est jamais. Le
moissonneur NOMME ce qu'il a fait (`workboard_run_reaped`) plutôt que de
répéter le message du run précédent sous un « échoué » neuf ; `run_now` remet
les tentatives à zéro (un ticket relancé à la main après trois échecs était
abandonné aussitôt) ; et la rétention purge aussi les lignes cachées ORPHELINES
d'un ticket supprimé, qu'aucun `ticket_id` vivant ne nommait plus.

**Chaque chose qu'un run dit est revendiquée à part** dans le registre des
effets (ADR-263). La revendication d'une notification proactive était UNE par
run, écrite pour des balayages qui ne parlent qu'une fois ; un run de ticket
parle jusqu'à trois fois (commencé, terminé, en attente) et, mesuré en
conteneur, le registre ne tenait que la première — la seconde perdue comme un
rejeu. La couture `send_proactive_notification` porte un champ nommé
`occurrence`, la clé d'idempotence le compose. Une notification qu'aucun run
n'a causée nomme l'acte qui l'a causée : le run d'un transfert est
l'événement `ASSIGNED` lui-même (`ticket-event:<id>`, `event_run_id`), et la
couture EXIGE un `run_id` — l'adaptateur substituait l'identifiant du ticket
en silence. Elle exige aussi l'autorité (`source`, amendement ADR-263 du
2026-12-03) : ce qu'un run dit à qui SUIT le ticket (désactivé par défaut) est
sa propre instruction (`scheduled`), comme la décision et les lectures du run ;
un transfert, qu'aucun drapeau ne filtre, est dit sans avoir été demandé et
reste à l'initiative de LIA (`proactive`).

### Ce que la personne lit

| Issue | Colonne | Commentaire |
|---|---|---|
| une réponse | en validation | la réponse, telle quelle |
| un brouillon à confirmer (lot 7) | à confirmer | la question, l'aperçu détaillé du brouillon, comment répondre |
| une clarification, ou une capacité refusée faute d'accord | en attente | ce qui a été fait, ce qui est en attente, la question de LIA |
| aucune réponse, ou un échec | en cours (inchangée) | aucun ; un code typé sur le ticket |

Une réponse vide n'est pas une réponse : elle se solde en échec plutôt que de
déposer un commentaire vide et d'annoncer que quelque chose a été fait.

Les notifications suivent le drapeau par ticket, **à une exception près** :
« ce ticket t'a été confié » part toujours, parce que personne ne s'abonne à un
ticket qu'il ne sait pas encore détenir. Une question — « ça t'attend », « ça
attend ton accord » — suit le drapeau comme le reste depuis le 2026-09-09 (D59),
mais n'est offerte qu'au DÉTENTEUR : le côté qui ne peut pas y répondre ne la
reçoit pas, fût-il abonné.

« Ce ticket t'a été confié » ne part qu'**après le commit** de l'attribution, sur
une session courte à elle (`dispatch_committed_ticket_notices`), depuis l'écran
comme depuis le chat : le service ne fait que la COLLECTER. Envoyée sous la
clôture de mutation (ADR-335), qui tient en `FOR UPDATE` les lignes `users` des
comptes concernés, la notification réclamait son acte dans `agent_effects` sur une
connexion à elle, dont la clé étrangère attend un verrou partagé sur la ligne du
destinataire : la requête attendait une réclamation qui l'attendait, cycle que
PostgreSQL ne voit pas, et toute écriture suivante du compte s'empilait derrière
(production, 2026-10-21, jusqu'au redémarrage).

### Quand LIA a besoin d'un accord (lot 7)

Un run rencontre un outil qui demande une confirmation (`confirm`) ou qui
construit un brouillon (`draft`). Hors tour, la porte des effets refusait les
deux ; un run de TICKET, lui, peut porter la question à la personne, donc la
porte le laisse demander (`RunOrigin.can_carry_draft`) et le moteur lit
l'interruption dans les chunks que le flux émet vraiment
(`hitl_interrupt_metadata` → jetons de la question → `hitl_interrupt_complete`).

Le solde écrit alors :

- le ticket en **« À confirmer »**, rendu à la personne — la colonne n'est
  dessinée que si elle tient au moins un ticket ;
- `pending_action` sur la ligne (`draft_id`, `draft_type`, `draft_content`,
  `tool_name`, `question`, `approved`) ;
- UN commentaire de LIA : exactement ce que le chat a montré — la carte
  écrite par le renderer et la question écrite par le modèle, un seul flux
  depuis le lot 14 — puis la consigne « réponds par un commentaire — oui, non,
  ou ce qu'il faut changer ». Rien n'y est rendu deux fois : jusqu'au lot 14
  la question portait déjà la carte du modèle et le solde y ajoutait l'aperçu
  du renderer, donc l'e-mail se lisait deux fois sur le ticket ;
- une notification `confirming` au détenteur **s'il suit le ticket** (D59) —
  le drapeau régit aussi les questions depuis le 2026-09-09 : désactivé, LIA
  reste silencieuse même bloquée, et la confirmation attend sur le tableau, que
  le badge du hub compte et que le heartbeat relance après
  `WORKBOARD_NUDGE_WAITING_HOURS`.

La clé HITL du fil de conversation est effacée : rien n'attend dans le chat.

**Ce que le run écrit dans la conversation, et ce que la personne y lit.** Un run
qui s'arrête sur une confirmation écrit TROIS lignes, de deux natures :

| Ligne | Dans le chat | Tampon du run | Purgée avec le ticket |
|---|---|---|---|
| le brief | non | oui | oui |
| la question de LIA (avec l'aperçu du brouillon) | non | oui | oui |
| la notification « attend ton accord » | **oui** | non | non (message ordinaire) |

Les deux premières sont des lignes DU RUN : le registre de décisions pointe
dessus, la lecture les tient hors du chat, la rétention les enlève quatre-vingt-
dix jours après la clôture du ticket. La troisième est ce que la personne doit
lire. Toute métadonnée archivée d'un tour est construite par un
`build_*_metadata` (`agents/api/archive_metadata.py`) — une garde refuse un
dictionnaire écrit sur place, parce que c'est exactement ainsi que l'aperçu d'une
suppression s'est retrouvé dans le chat.

**La réponse est un commentaire, lue quand le propriétaire confie le ticket à
LIA.** Sa dernière note depuis le dernier run est classée sans appel modèle,
par un lexique en six langues replié comme elle (accents, casse, ponctuation) :

| Réponse | Colonne | Détenteur | `pending_action` |
|---|---|---|---|
| approbation nue (« oui », « ok vas-y », « yes please », « ja », « sí », « 好的 ») | à faire | LIA | conservé, `approved: true` |
| refus nu (« non merci », « annule », « nein », « 取消 ») | terminé | la personne | effacé |
| tout le reste (« oui mais… », une précision, une question) | à faire | LIA | effacé ; la note entre dans le brief |
| aucune note | refus `workboard_answer_required` | inchangé | inchangé |

Seules les notes du PROPRIÉTAIRE comptent, par la forme de la requête
(`owner_notes_since` prend l'auteur en paramètre et épingle le genre `user`) ;
celles d'un pair, signées `peer`, n'atteignent ni le brief ni la décision. Le
balayage suivant revendique le ticket comme n'importe quel ticket « à faire »
tenu par LIA — « En cours » suit donc dans la minute.

**Envoyer le commentaire suffit** (lot 9) : sur un ticket « À confirmer » dont
on est le propriétaire, l'envoi classe la réponse, repasse le ticket à LIA en
« À faire » et remet ses compteurs de tentative à zéro — sans qu'il faille en
plus changer la colonne et le détenteur à la main. Le plafond de runs est
vérifié AVANT la relance : une approbation ne contourne pas
`WORKBOARD_MAX_RUNS_PER_TICKET`.

**La carte de confirmation a UN auteur, et c'est le renderer** (lot 14).
Dans le chat, la carte était écrite par le modèle sous un prompt qui la
décrivait : sa forme variait avec lui (des champs devenus paragraphes, un
`---` affiché tel quel). `render_confirmation_card` la rend désormais —
l'emoji et le titre du registre d'affichage, puis l'aperçu détaillé — et
l'interaction la streame avant le premier jeton du modèle, `---` entre deux
lignes vides, puis la question seule que le prompt lui demande. Même carte
dans le chat et sur le ticket, moins de jetons, et le repli sans modèle la
montre aussi.

**L'aperçu du brouillon a UNE forme, et c'est du Markdown** (lot 13). Le rendu
émettait `<br/>` en tête de chaque ligne *et* comme séparateur : tout aperçu
s'ouvrait sur une ligne vide et chaque champ était séparé par deux. Une liste
Markdown tient un champ par ligne sans balise dans le chat, et s'aplatit
proprement là où rien n'est rendu — c'est la même chaîne qui sert les deux
surfaces. Neuf des vingt-six types de brouillon n'avaient par ailleurs aucun
résumé et s'annonçaient « Draft (ticket_delete) » ; ils ont désormais le leur,
dans les six langues, sous une garde de complétude au démarrage.

**Le rejeu tourne dans le graphe, sous verrou d'empreinte.** Le brief cite
l'action approuvée à la lettre, le run publie l'identité de ce qui a été montré
(type de brouillon + `draft_digest` du contenu), et quand l'outil reconstruit
son brouillon, `decide_draft` (`nodes/draft_preapproval.py`) le laisse passer
sur cette identité exacte et sur rien de plus large : identique → confirmé,
exécuté par l'exécuteur du chat sous portée approuvée ; différent → nouvelle
question sur le ticket, avec le nouvel aperçu. L'approbation est dépensée au
premier match, et un lot de brouillons est une seule identité : chaque aperçu
est montré, et le lot entier — pas son premier élément — est ce qui est approuvé. `workboard_replays_total{result="matched"|"mismatched"}`
compte les deux issues (tableau 29).

**Indépendance avec le chat, dans les deux sens.** Un ou plusieurs tickets « À
confirmer » ne bloquent rien : le brouillon vit sur le ticket, la clé HITL
Redis est effacée, et la sonde du balayage (`conversation_has_pending_hitl`)
lit cet enregistrement — le même que le chat consulte pour router une réponse
— et non le point de reprise LangGraph, qui dit « interrompu » jusqu'à la
prochaine entrée. Dans l'autre sens, une question pendante DANS LE CHAT écarte
toujours les runs (`skipped_busy`) : un run ne doit pas marcher sur une
question que la personne est en train de répondre.

### Qui lit la table des messages, et avec quelle portée

Le repository applique le prédicat `hidden` à chaque lecture qu'il possède ;
cela ne dit rien des modules qui construisent leur propre `select` sur la même
table. Mesuré le 2026-09-09 : dix-neuf modules référencent le modèle, et le
« dernier message de la personne » du heartbeat prenait la question synthétique
d'un run pour ses derniers mots. `conversations/message_readers.py` fait de la
réponse une DÉCLARATION sur une liste COMPLÈTE (la doctrine de
`direct_client_callers`) : onze lecteurs, deux portées — `VISIBLE_ONLY` pour
ceux qui interprètent les lignes comme celles de la PERSONNE (la sonde
d'activité, l'agrégateur du heartbeat) et `WHOLE_RECORD`, avec sa raison écrite,
pour ceux qui mesurent, exportent, purgent, joignent ou se restreignent à des
lignes qu'un run n'écrit jamais. La consolidation des journaux est
`VISIBLE_ONLY` : ses deux lectures d'enrichissement filtraient des rôles que
le repository n'écrit jamais (`human`/`ai`) — mortes depuis la v1.7.0 — et
prenaient l'heure UTC pour celle de la personne ; réparées, prouvées sur
PostgreSQL (fuseau `Pacific/Kiritimati`). La garde AST refuse un lecteur non déclaré,
une déclaration périmée, et un `VISIBLE_ONLY` dont la source ne porte ni
`hidden.is_(False)` ni `visible_only(`.

### Ce que les lignes cachées coûtent

Un run archive sa question et sa réponse, cachées du chat mais gardées dans le
dossier. Deux bornes tiennent le volume — dix runs par ticket, et la fenêtre de
rétention — et il est **mesuré** plutôt que supposé : `lia_hidden_run_rows` et
`lia_hidden_run_bytes`, sur le tableau de bord 29 avec les issues des runs et
les notifications.

**Le tampon n'est pas la colonne.** L'origine écrit `hidden` dans les
métadonnées ; la colonne, elle, est DÉRIVÉE au seul endroit qui construit la
ligne (`create_message`). Mesuré le 2026-09-09 : sans cette dérivation, les deux
lignes d'un vrai run s'affichaient dans le chat alors que toute la suite était
verte — les tests d'intégration inséraient eux-mêmes `hidden=True` et ne
prouvaient donc que le filtre.

## Enchaîner des tickets, et dire quand c'est terminé

Deux choses qu'un ticket peut porter à côté de son brief : **l'ordre** — les
tickets après lesquels il vient — et **le contrat** « Terminé quand… ». Aucune
des deux n'est un découpage : un sous-ticket dit « ceci est une étape de cela »,
un lien dit « ceci attend cela », et le contrat dit à quoi l'on reconnaît que
c'est fait.

### L'ordre : « vient après »

Un lien (`workboard_ticket_links`) ordonne deux tickets d'UN même tableau.

- **Le balayage attend, et la réclamation aussi.** Un ticket qui vient après un
  ticket ouvert n'est jamais proposé, et l'énoncé qui le réclame revérifie la
  même règle SQL (`link_queries.no_open_predecessor`) : rouvert entre le scan et
  l'écriture, le précédent retient encore le suivant. « Terminé » veut dire
  **clos** (`CLOSED_STATUSES`) : un résultat qui attend la validation n'a pas
  été accepté, et le suivant construirait dessus.
- **L'ordre est celui du PROPRIÉTAIRE, sur son tableau.** Un pair qui détient
  un ticket lit l'ordre et ne le change pas ; un ticket d'un autre tableau,
  supprimé ou inventé reçoit la même réponse (`workboard_link_unknown`), pour
  qu'un identifiant ne puisse pas être sondé. La liste est bornée
  (`WORKBOARD_MAX_PREDECESSORS_PER_TICKET`).
- **Jamais de boucle, et deux écrivains ne se croisent pas.** Le contrôle
  parcourt ce qui vient déjà après le ticket (requête récursive), sous la
  barrière de mutation du tableau : elle verrouille d'abord la ligne du COMPTE
  propriétaire, donc deux écritures d'un même tableau sont sérialisées quels
  que soient leurs tickets, et la seconde lit le lien de la première.
- **L'ordre s'écrit AVEC le ticket**, à la création et à la mise à jour
  (`after`), jamais par une porte à part : un ticket confié à LIA dès sa
  naissance ne doit pas être réclamable avant de savoir ce qu'il attend, et une
  seconde requête laisserait cette fenêtre au balayage. La liste envoyée
  REMPLACE l'ordre ; une liste vide l'efface, l'absence du champ n'y touche pas.
- **Ce que les précédents ont livré arrive au run comme une donnée.** Le brief
  reçoit, pour chaque ticket précédent clos, son titre et le dernier résultat
  que LIA y a déposé (`read_handoff`, borné par `WORKBOARD_COMMENT_MAX_CHARS`),
  dans un bloc marqué comme contenu à lire, jamais comme consigne. Le run
  s'exécute sur le compte de son DÉTENTEUR : un ticket hors de sa vue ne lui
  transmet rien, sinon le run d'un pair lirait le travail d'un autre compte.
- **Un ticket supprimé emporte ses liens, et le dit.** Les deux clés
  étrangères suppriment en cascade, et le ticket qui attendait écrit dans son
  histoire pourquoi il n'attend plus (`link_removed`, motif `deleted`).
- **Le lecteur voit ce qu'il a le droit de voir.** Le détail d'un ticket porte
  `links` : les tickets avant et après qu'il voit, et le nombre EXACT de ceux
  qu'il ne voit pas, jamais leur titre. Rien ne borne le nombre de tickets qui
  viennent APRÈS un ticket : ce côté est une liste bornée, les plus anciens
  d'abord (`WORKBOARD_SUCCESSORS_SHOWN_MAX`), et le reste est compté exactement
  (`then_more`), à part de ce que le lecteur ne voit pas. La page du tableau
  porte `waiting_on` : pour chaque ticket, le nombre exact de tickets OUVERTS
  qu'il attend.

### Le contrat : « Terminé quand… »

Le propriétaire écrit les points à tenir, **un par ligne** (`done_when`,
bornes `WORKBOARD_DONE_WHEN_MAX_CHARS` et `WORKBOARD_CONTRACT_MAX_CRITERIA`). Un
contrat qui ne nomme aucun point est stocké `NULL` : « ce ticket a un contrat »
n'a qu'une orthographe.

Après un run **allé au bout** — une réponse, ni question ni brouillon — une
vérification lit ce que le ticket détient et rapporte, point par point, ce
qu'elle a trouvé. **Ce que ce rapport DÉCIDE est une règle pure** (`decide`,
dans `apps/api/src/domains/workboard/contract.py`), jamais le modèle :

| Rapport | Décision | Colonne |
|---|---|---|
| tous les points tenus | `met` | « à valider », ou « terminé » si le propriétaire a choisi `close_when_met` pour CE ticket |
| un point manque, et il reste une passe | `retry` | « à faire » : LIA reprend d'elle-même |
| un point manque, plus de passe | `unmet` | « à valider », avec ce qui manque |
| un point que seule la personne peut débloquer | `blocked` | « en attente », avec la question |
| aucun jugement possible | `unverified` | « à valider », avec le motif |

- **Les pièces sont celles du TICKET, pas du run.** Les actes de tous les runs
  qui l'ont porté (le registre des effets) et les réponses que LIA y a
  déposées : un ticket est porté par plusieurs runs — ses passes, un run arrêté
  sur une question et celui qui a repris — et un point qu'un run antérieur a
  tenu se lirait « manquant », ce qui renverrait LIA refaire un acte.
- **Un point n'est jamais déclaré tenu sur parole.** Le juge lit des faits ;
  un rapport qui ne couvre pas chaque point exactement une fois est lu comme
  aucun rapport (`unverified`, motif `malformed`), jamais comme un demi-verdict.
  Le verdict porte le texte du PROPRIÉTAIRE, pas la reformulation du juge.
- **Les passes automatiques sont bornées deux fois** :
  `WORKBOARD_CONTRACT_MAX_PASSES` par cycle, en plus du plafond de runs du
  ticket (`WORKBOARD_MAX_RUNS_PER_TICKET`). `0` garde la vérification et coupe
  les passes. Une passe ne ré-annonce pas « LIA commence » : la personne a déjà
  été prévenue une fois.
- **Un contrat réécrit ouvre un nouveau cycle.** Le verdict qui jugeait les
  anciens mots est effacé à l'écriture, et un verdict rendu pendant qu'on
  réécrivait est rangé `unverified` (motif `changed`).
- **Une vérification qui ne peut pas juger le dit** : dossier illisible,
  plafond atteint, modèle en échec ou délai dépassé donnent « non vérifié »,
  jamais une supposition — et jamais un renvoi de LIA refaire ce qu'on n'a pas
  su lire.
- **Elle facture le run du ticket.** Créneau `workboard_contract_judge`, un
  appel, compté sous l'identifiant du run et le compte du détenteur : ce que le
  ticket dit avoir coûté inclut ce que sa vérification a coûté. Rien n'est tenu
  pendant l'appel (ADR-304) : le dossier et le registre sont lus sur des
  sessions courtes, fermées avant de solliciter le modèle.
- **Une annulation en plein contrôle ne perd pas le run.** Un worker qui
  s'arrête peut couper la vérification, jamais le fait que le tour est fini : le
  run est réglé tel qu'il s'est déroulé, son contrat « non vérifié », au lieu
  d'être rangé « en échec ».

L'histoire du ticket dit l'issue (`run_finished` porte `contract`, et `closed`
quand un contrat tenu a clos le ticket), dans les six langues.

Le banc `apps/api/scripts/workboard/measure_contract_judge.py` rejoue un corpus
de tickets fictifs contre le créneau ; il est PAYANT et ne se lance qu'avec un
budget validé. Les défauts des réglages du contrat restent provisoires tant
qu'il n'a pas tourné.

## Quand LIA relance d'elle-même

Le heartbeat porte une source `WORKBOARD` : les tickets du tableau de la
personne qui méritent un mot, avec **le motif qui les a fait remonter**.

| Motif | Ce qui le déclenche |
|---|---|
| `overdue` | l'échéance est passée, et la personne tient le ticket |
| `due_soon` | l'échéance tombe dans `workboard_nudge_due_hours`, et la personne tient le ticket |
| `waiting` | LIA a posé une question depuis plus de `workboard_nudge_waiting_hours` |
| `validating` | LIA a livré un résultat qui attend validation depuis plus de `workboard_nudge_waiting_hours` |

Quand deux motifs sont vrais du même ticket, `overdue` gagne : la personne a
besoin du plus tranchant des deux, pas des deux. **Un ticket que LIA tient n'est
jamais « en retard » pour la personne** : c'est le retard de LIA, le balayage
l'exécute et sa notification d'échec parle s'il n'y arrive pas. Les colonnes
closes ne remontent jamais, et `idea` non plus — une note que personne n'a
engagée ne peut pas être en retard.

**Un ticket arrêté est cité, jamais paraphrasé.** L'entrée d'un ticket
`waiting` ou `validating` porte l'extrait du dernier commentaire de LIA — sa
question, ou ce qu'elle a livré — borné comme la notification push. Sans ce
texte, la consigne « dis ce qu'il attend » fabriquait la question.

**Le rétrécissement vit en SQL** (`list_nudge_worthy`), jamais dans le
récupérateur : un tableau peut porter des milliers de tickets et la décision en
veut huit. Le plafond est un réglage (`workboard_nudge_max_items`) appliqué sous
un tri explicite — priorité, puis échéance la plus proche, puis clé primaire —
parce qu'un plafond sans tri rend les lignes les plus anciennes.

**Le refroidissement démarre à la délivrance**, pas à la lecture : estampiller
au moment du `fetch` ferait taire un ticket que la décision a vu et choisi de ne
pas mentionner. Il dure `workboard_nudge_cooldown_days` et il est compté côté
serveur.

**Deux portes commandent la source**, et elles ne disent pas la même chose : le
refus de la personne (l'interrupteur des réglages) et le drapeau du déploiement
(`WORKBOARD_ENABLED`). La seconde compte pour le registre autant que pour la
notification — une source coupée n'ouvre rien, donc elle n'est pas enregistrée
comme lue. Quand la source a servi, la lecture laisse une ligne de consultation
du domaine `ticket`.

## Ce que l'écran montre, et comment il se manipule

La carte ne porte **aucun contrôle de colonne** : elle est dans la colonne qui
la nomme. On la déplace en la saisissant — **toute la carte**, pas une poignée
— ou on ouvre son panneau d'un tap. Sous `lg`, le glisser réordonne la colonne
affichée et le panneau est l'endroit où l'on change de colonne.

Le tableau se lit avant d'être lu :

| Signe | Ce qu'il dit |
|---|---|
| l'arête colorée de la carte, et le fond d'un ticket urgent | la priorité, sur quatre niveaux — jamais en badge : son nom reste, masqué, pour un lecteur d'écran |
| le porteur, en tête de carte | qui le tient — avant même le titre |
| la cloche, sous le titre, devant l'échéance | si le chat en parlera, et pour quand — une seule ligne |
| « En retard », sur sa propre ligne sous la date | que l'échéance est passée ; la date reste (lot 17) |
| l'anneau + le triangle + la phrase | le ticket est en retard, dit trois fois |
| le glyphe du badge de détenteur | moi, LIA, ou un pair |
| l'icône de l'en-tête de colonne | de quelle colonne il s'agit |

Aucun de ces signes n'est seul : le mot est toujours à côté.

**Une échéance est un JOUR, et c'est le jour du lecteur.** Le champ parle en
jours (`YYYY-MM-DD`), l'API stocke un instant, et la conversion est faite une
seule fois (`lib/workboard/dates.ts`) : l'instant stocké est la **fin** du jour
choisi, dans le fuseau du lecteur, et le champ est dérivé de l'instant en heure
locale — jamais tranché dans la chaîne ISO. Minuit UTC rendait un ticket « en
retard » à midi le jour même de son échéance, et un lecteur à l'ouest de
Greenwich relisait le jour PRÉCÉDENT celui qu'il avait choisi.

**Une colonne ne dit « rien ici » que si son compteur le dit aussi.** La page
est plafonnée à 200 lignes là où un compte peut en posséder 2 000, donc une
colonne peut légitimement tenir des tickets que cette page ne porte pas : elle
dit alors qu'ils ne sont pas sur cette page, ce qui envoie vers les filtres,
plutôt que de contredire son propre en-tête (ADR-185).

**Le tableau se relit tout seul, et ne dérange jamais** (lot 12). Une
relecture toutes les 30 secondes, qui ne lève pas l'indicateur d'occupation (le
bouton « rafraîchir » ne doit pas tourner tout seul), garde le dernier tableau
que le serveur a confirmé si elle échoue — un tableau d'une minute vaut mieux
qu'une page d'erreur pour ce que personne n'a demandé — et s'abstient dans
trois cas : onglet caché, carte en cours de déplacement, écriture en vol (un
COMPTEUR, pas un booléen : deux écritures qui se chevauchent ne rouvrent pas la
porte à la première qui finit).

Une colonne qui tient des tickets **respire**, et une colonne vide est immobile
— le mouvement est le signal ; « En cours » tourne, parce que son glyphe EST un
compteur. Les deux animations sont `motion-safe` : qui a demandé l'immobilité
la garde. Et « Urgent » prend un fond rose pâle, mesuré nécessaire : un badge
rouge et un badge « élevé » se lisent comme un même niveau quand on parcourt le
tableau.

**Le panneau est l'endroit où l'on modifie, en sept panneaux d'un seul
cadre** (lot 15) : données (titre et description pour le propriétaire),
réglages — colonne, priorité, **qui détient le ticket** (la liste complète
pour le propriétaire, un simple « le rendre » pour un pair qui le détient,
parce que c'est la seule chose que le service lui permet), l'échéance, le
**mode d'exécution** du prochain run (« Mode Pipeline » / « Mode ReAct » /
« Mode automatique », les mots et les marques du menu de l'en-tête du chat) et « Notifier l'avancement dans le chat », tous
modifiables à tout moment du cycle de vie (lot 12) —, puis dernière exécution
(le VERDICT du run — répondu, en attente, à confirmer, en échec, reportée
pour quota ou pour conversation en cours — jamais la colonne), coût, étapes,
commentaires, historique, chacun sur sa ligne à pleine largeur. Chaque panneau
porte son titre avec l'icône du thème et nomme sa région pour un lecteur
d'écran.

**Sur un téléphone** (lot 17) : une colonne à la fois, que l'on change d'un
balayage horizontal, des deux flèches ou de la liste ; rien ne se glisse, un
doigt posé n'importe où sur une carte ouvre son détail, et la carte porte
deux listes entre son titre et son échéance, l'une sous l'autre — la colonne
puis le porteur (lots 19-20), chaque item son glyphe devant son nom dans la
liste de l'application (D79 : `GlyphSelect`, dont `StatusSelect` et
`HolderSelect` sont les deux vocabulaires ; le sélecteur de colonne du
téléphone est la même liste avec ses compteurs), les mêmes écritures que le
panneau, où elles sont aussi en tête des réglages. Un ticket en retard garde
sa date, dit « En retard » sous elle, aligné sur la cloche, et son contour
rouge respire lentement, un cadre INTÉRIEUR qui part de la couleur d'un bord
normal et laisse le liseré de priorité dehors — immobile, à pleine force,
sous `prefers-reduced-motion` (D80). Toutes les listes du tableau — colonne,
porteur, priorité, mode d'exécution, les trois filtres de la barre, et le
formulaire de création — sont la même liste à glyphes (D81), et les glyphes
de personnes portent la couleur du thème (D82). Le
tableau n'a pas de bouton « Rafraîchir » : il se relit seul. Ses filtres
partent de l'URL (`?overdue=1&assignee=lia`) et l'URL les suit ensuite.

**Sous `lg`, le bloc de filtres se replie** (2026-09-10). Cinq contrôles
au-dessus d'UNE colonne de cartes prennent tout le premier écran, et le
lecteur vient voir ses tickets. Replié, il reste un index : il dit le nombre
EXACT de rétrécissements actifs et les nomme avec les mots de leurs propres
contrôles — un résumé qui ne dit rien fait ouvrir le bloc pour savoir, ce que
le repli existe précisément pour éviter. Fermé signifie **démonté** (le
`<details>` natif de `components/ui/disclosure.tsx` ne rend ses enfants
qu'ouvert) et l'état des filtres vit dans la PAGE, donc replier ne coûte ni ne
perd rien. Au-dessus de `lg`, le bloc est inchangé. Le compte, la phrase et le
prédicat « le tableau est-il rétréci ? » viennent du même module
(`lib/workboard/active-filters.ts`) : l'état vide ne peut donc pas annoncer
« aucune correspondance » pendant que le résumé annonce « aucun filtre ». Le
**tri n'est pas un rétrécissement** — il change l'ORDRE, jamais l'ensemble.

**Le tableau en un coup d'œil est au-dessus des filtres** (`BoardGlance`,
`GET /workboard/summary`) : total, en retard, chez LIA, mes tickets (ce que le
compte détient — jamais un ticket de LIA ou d'un pair), un compte exact par
colonne et par catégorie ; la capacité du compte contre le plafond de
l'instance ; le coût des exécutions dans le vocabulaire du compteur du chat.
Les comptes portent sur ce que le compte voit, les sommes sur ce qu'il possède,
et tous portent sur le tableau ENTIER, quels que soient les filtres dessous —
le bloc le dit même replié. C'était une section des réglages (lot 18), chaque
chiffre un lien vers le tableau réduit ; le propriétaire l'a déplacée sur le
tableau le 2026-11-11, et la section des réglages n'existe plus. Trois choses
en découlent :

- **un chiffre est un BOUTON qui rétrécit le tableau sur place**, un seul à la
  fois (« Sur ton tableau » efface tout filtre). Un lien vers la page où l'on
  est déjà serait défait par elle : ses filtres partent de l'URL puis la
  mènent ;
- **le bloc se replie, et arrive replié là où l'écran est petit** (sous `lg`,
  et toujours quand le tableau est hébergé dans une autre interface). Replié,
  il ne lit rien : les chiffres sont des enfants du repli, et un repli fermé
  n'en a pas. Le choix de la personne est celui de l'appareil
  (`workboardLanesStore.summaryOpen`, `null` tant qu'elle n'a pas choisi) ;
- **les chiffres sont relus chaque fois que le tableau l'est** (`useBoardReads`),
  et après chaque écriture réussie de la page. Aucun compte de la page ne dit
  quand ils ont bougé : une échéance qui passe, une catégorie renommée, un
  ticket confié à LIA depuis un autre appareil ne déplacent aucune colonne. Le
  réducteur du tableau ne modifie jamais ses lignes en place : chaque réponse
  du serveur (la relecture périodique, le retour sur l'onglet, un filtre, la
  relecture qu'un dialogue demande) et chaque écriture qu'il applique rendent
  un NOUVEAU tableau de lignes, et c'est ce témoin que le bloc suit. Le compteur
  d'écritures de la page est le second témoin : un ticket que la page ne porte
  pas — ouvert par son lien sous un filtre qui le cache — change un chiffre et
  aucune ligne. Ouvert, le bloc coûte donc une lecture d'agrégats par lecture
  du tableau ; replié, rien. Les chiffres attendent la première lecture du
  tableau, ce qui est à l'écran y reste jusqu'à la réponse, et une relecture
  qui échoue garde les derniers chiffres connus.

**The dashboard has a workboard card**: the `workboard` card of the
« Mon dashboard » grid (configurable like the others: hidden and reordered
from the grid settings). `briefing.fetch_workboard` reads
`summary_queries.read_attention` — your tickets (what you hold), held by LIA,
held by peers, overdue, open, all EXACT aggregates over the OPEN tickets, each a
link to the board narrowed to the same set — then the first two tickets of each
set, each a link to `/dashboard/workboard/<id>`. Always read live (like the reminders card), and
hidden when the instance has switched the workboard off (the switch is read at
call time). Details: [BRIEFING_DOMAIN.md](BRIEFING_DOMAIN.md#the-workboard-card).

**Ce que le ticket a coûté** y figure aussi (lot 11), quand « jetons et coûts
visibles » est actif dans l'en-tête de l'application : sur UNE ligne, 🟠 IN ·
🟢 OUT · 🔵 CACHE · 🟣 GOOGLE · euros, CUMULÉS sur tous les traitements, dans le
vocabulaire du compteur du chat, le nombre de runs à côté du titre « Coût ». Rien n'est compté deux fois : les colonnes `total_*` sont
l'addition des `last_run_*`, écrites par arithmétique de colonnes dans la
transaction du solde, et la source est la ligne que le tracker du compte écrit
déjà. Le ticket ne crée aucune comptabilité, il LIT la sienne — la dépense d'un
run est celle du compte, sous les mêmes plafonds.

Le fil de commentaires est daté, chaque tour séparé du suivant, et **les mots de
LIA y sont du texte brut** : un commentaire est un paragraphe de texte échappé,
donc les DEUX vocabulaires y étaient lus tels quels — le HTML d'un modèle et le
Markdown de sa propre prose. Ils sont aplatis par une porte unique
(`markdown_to_plain_text`) là où le run les écrit, donc le panneau, l'extrait de
notification, la citation du heartbeat et l'export du registre en profitent
ensemble.

L'historique porte les **deux valeurs** de chaque changement — « Priorité :
moyenne → urgente », « Échéance : aucune → 01/09/2026 » — et non le seul fait
que quelque chose a bougé.

**Quand LIA passe la main, elle rend le ticket.** Une question posée ou un
résultat à valider retournent au propriétaire dans l'écriture qui solde le run.
Un échec, non : rien ne le rejoue, mais rien n'est demandé non plus, et la carte
continue de dire que c'est LIA qui a trébuché — ce que seule la REVENDICATION
en cours permet de savoir, un run échoué laissant le ticket en « en cours ».

## Depuis le chat

Sept capacités, agent `ticket_agent`, domaine `ticket` (drapeau
`workboard_enabled`) : créer un ticket, le modifier, le commenter, lister le
tableau, lire un ticket en entier, en supprimer un, et lister les catégories
du tableau.

**Aucune règle métier n'est dans les outils.** `WorkboardService` possède les
droits, les bornes, les transitions et la résolution des pairs ; un outil qui
en redéciderait une serait une seconde autorité, et les deux finiraient par
diverger. Trois conséquences visibles :

- **un refus voyage sous son CODE** (`workboard_*`), jamais sous une phrase :
  le frontend le traduit, le modèle le reformule ;
- **les dates passent une seule fois** par `normalize_user_datetime` — le
  modèle écrit l'intention LOCALE de la personne, parfois avec le mauvais
  décalage ;
- **un ticket se nomme par id OU par titre exact**, et un titre ambigu est
  REFUSÉ plutôt que deviné : agir sur le mauvais ticket est pire que demander
  lequel.

Chaque borne que le service applique est **publiée** dans le manifeste, lue
depuis les réglages (ADR-184) : un `.env` modifié déplace la borne appliquée et
la borne publiée ensemble.

**L'assistant cherche par mots et lit l'ensemble « ouvert » du tableau**
(qualification du mode automatique, ADR-390). Un plan s'écrit en un seul
coup et ne peut pas réessayer sur une page vide : `list_tickets` lit donc
`query` comme des MOTS, tous exigés, chacun dans le titre ou la description,
dans n'importe quel ordre (`board_queries.search_words`, `mentions_word`) — un
plan qui demandait « t-shirt voile » ne trouvait rien sous « Commander les
t-shirts de l'équipe de voile », et la chaîne s'arrêtait là. `open_only` garde
toutes les colonnes sauf les fermées (`CLOSED_STATUSES`) : « mes tickets
ouverts » n'est plus lu comme la seule colonne `todo`. La recherche de l'écran
(`q`) reste un fragment du titre, comme son contrat le dit.

**L'assistant dit le contrat et l'ordre comme l'écran.** `create_ticket` et
`update_ticket` prennent `done_when`, `close_when_met` et `after` — une liste de
tickets nommés par id ou par titre exact, résolus dans la vue de l'ACTEUR pour
qu'un détenteur n'apprenne rien des autres tickets du propriétaire. Une liste
vide efface l'ordre et un texte vide retire le contrat : `None` veut dire « non
mentionné », jamais « effacer ». La carte de confirmation nomme les tickets par
leur TITRE (`comes_after`), relu à l'exécution : un ticket renommé, supprimé ou
réordonné depuis rend la proposition périmée, et l'ordre réellement écrit est
prouvé sur les liens, pas sur l'absence d'erreur. `get_ticket` rend le contrat,
ce que la dernière vérification a trouvé pour chaque point (`contract`) et les
tickets autour (`order`, avec le nombre exact de ceux que le lecteur ne voit
pas) ; `list_tickets` rend pour chaque ticket le nombre exact de tickets
ouverts qu'il attend (`waits_on`). La carte du ticket dans le chat montre les
mêmes faits, dans le vocabulaire du tableau et les six langues.

**L'assistant lit, filtre et classe par catégorie ; il n'en administre
aucune.** Un ticket rendu par un outil porte le NOM de sa catégorie, jamais son
id — `null` quand il n'est sous aucune catégorie du tableau du lecteur, ce qui
couvre l'étape qu'un propriétaire a rangée dans un couloir que le détenteur du
ticket ne voit pas ; `list_tickets` restreint à une catégorie par son nom
(`category`) ou à ce qui n'est pas classé (`uncategorized`) ; `create_ticket`
et `update_ticket`
classent sous une catégorie EXISTANTE du compte (`category`), et
`clear_category` — un interrupteur, pas un mot-clé qu'une catégorie pourrait
porter — sort un ticket de la sienne ; `list_ticket_categories` liste les
catégories avec leurs comptes exacts, et c'est là qu'arrive une demande de
créer, renommer, réordonner ou supprimer une catégorie : son résultat dit où
cela se fait (`managed_from`), parce que le modèle qui rédige la réponse du
mode Pipeline lit les données d'un outil, jamais sa description. La phrase est
de l'anglais technique, lue par un modèle seul ; les deux NOMS qu'elle cite —
la page du menu et le bouton — sont ceux de la langue du tour, tels que
l'écran de la personne les montre (`core/i18n_workboard_categories.py`). Un
outil ne lit pas un fichier du frontend : la table les redit sous les codes du
backend (`zh-CN`), et `tests/unit/core/test_i18n_workboard_categories.py` la
tient égale aux six fichiers de langue du web (`navigation.workboard`,
`workboard.categories.manage`) et vérifie que l'écran dessine toujours ces
deux clés. La langue est celle du tour, c'est-à-dire celle du compte, que
l'interface suit ; une adresse forcée dans une autre langue montrerait
d'autres mots que ceux que la réponse cite. Un nom inconnu
est REFUSÉ
(`workboard_category_unknown`) : il ne crée pas de catégorie, et une liste
filtrée sur un nom absent ne répond pas une page vide, qui dirait autre chose.
Pour classer, le nom est lu parmi les catégories de l'ACTEUR
(`normalize_workboard_legacy`), donc un détenteur n'apprend rien du vocabulaire
du propriétaire. Un détenteur qui nomme l'une de SES catégories passe les mots
et c'est la source qui refuse (`workboard_peer_cannot_edit_field`) : deux
refus que le modèle doit pouvoir distinguer. Le code l'atteint donc depuis
TOUS les outils du tableau. La modification, le commentaire et la suppression
passent par la préparation commune des outils natifs (`prepare_native_tool`),
qui répond à tout refus de validation une phrase sans cause — mesuré en
conteneur le 2026-11-11, la modification refusait sans dire pourquoi ; un refus
dont le détail est l'un des codes de `WorkboardError` voyage désormais par la
porte que cette préparation garde aux refus finis
(`agents/tools/workboard_refusal.py`, une seule écriture :
`workboard_refusals()` autour de la préparation de chacun des trois), et tout
autre détail reste la phrase commune : une validation qui cite les mots de
quelqu'un n'entre pas dans un prompt. Le cas qui comptait le plus pour le
commentaire et la suppression est le titre porté par deux tickets
(`workboard_ambiguous_reference`) : sans le code, le modèle ne pouvait pas
demander LEQUEL. Un ticket introuvable garde sa propre réponse, qui ne dit pas
si le ticket existe.
Créer, renommer, réordonner et supprimer une catégorie se font sur le
tableau : aucun outil ne le fait, et les manifestes le disent
(`agents/workboard/category_manifest.py`).

**Les deux couloirs intégrés suivent la même règle : ce que le tableau gagne,
les outils le gagnent** (amendement du 2026-12-24). `create_ticket` et
`update_ticket` prennent `lane` (`ideas` ou `bugs`, la liste fermée de
`FeedbackLane`) ; `list_tickets` restreint à un couloir par `lane`, et un mot
hors de la liste est refusé (`INVALID_INPUT`, la liste nommée) avant toute
lecture, jamais rendu comme une page vide ; chaque ticket rendu dit son couloir ;
`list_ticket_categories` dit les deux couloirs avec leurs comptes exacts
(`built_in_lanes`), vides compris. La carte de confirmation dit le couloir, que
le ticket sera détenu par l'administration et que ses administrateurs le
liront. Un administrateur lit aussi de qui est chaque ticket que
l'administration porte (`filed_by`, par la porte `lane_authors`), dit au
modèle et montré sur la carte, jamais stocké avec le ticket. Ce que les
manifestes disent des deux couloirs tient en une phrase commune
(`agents/workboard/lane_manifest.py`) : ils servent à ce que la personne veut
faire lire à ceux qui tiennent l'instance, et le couloir « ideas » n'est pas la
colonne « idea ».

**La suppression demande d'abord.** Elle déclare `draft` — la forme native de
tout outil destructeur ici ; `confirm` est réservé aux outils MCP tiers, où la
politique est DÉDUITE des annotations du serveur. Le premier appel rend une
carte de confirmation, la suppression a lieu sur la relecture approuvée. Un run
sans surveillance ne supprime donc rien : la porte refuse une politique `draft`
quand personne ne peut répondre, et le ticket se solde « en attente retour ».

**Un ticket est connu du système de contexte.** `context_domain` sur un
outil de lecture n'est une promesse tenue qu'avec un `RegistryItemType`, un
`ContextTypeDefinition` enregistré et des `registry_updates` émis — mesuré le
2026-09-09, la déclaration seule était inerte. Le domaine a donc
(`agents/workboard/context.py`) : `RegistryItemType.TICKET`, classé EXTERNAL
dans `TRUST_BY_REGISTRY_TYPE` parce qu'un pair écrit dedans (titre,
description, commentaires d'un ticket qu'il a confié) ; le type de contexte
`tickets`, qui est le `result_key` du domaine — une seule orthographe pour le
magasin, la référence `$steps.<étape>.tickets` et la `context_key` des deux
manifestes de lecture, que le chargeur vérifie au démarrage ; une LISTE
alimentée par `list_tickets` ; un ticket LU par `get_ticket` qui devient le
COURANT sans toucher la liste (« celui-là » est le ticket lu, « le deuxième »
reste le tableau montré, mode `CURRENT`) ; et une suppression confirmée qui
retire la ligne du contexte (`_DRAFT_TYPE_TO_TCM_DOMAIN`) et nomme le ticket
comme référence de la ligne du registre (`ticket_id` dans `PROVIDER_REF_ORDER`).
La charge utile offerte au registre est la vue BORNÉE (`_ticket_summary`),
jamais la description : le modèle la paierait à chaque référence. En chinois
un ticket est « 工单 » dans chaque table qui le nomme, jamais « 任务 » — le
nom du domaine des tâches (`test_wording.py`).

**La suppression confirmée a SON exécuteur** (`execute_ticket_delete_draft`),
comme `event_delete` et `task_delete` : la relecture générique d'un brouillon
`TOOL_CALL` appelle la coroutine avec ses seuls arguments, sans `runtime`, et un
outil natif qui lit son identité dans le runtime ne peut pas être rejoué par
elle. L'exécuteur revérifie les droits (un délai arbitraire sépare la question
de la réponse, et le ticket peut avoir changé de mains), et rend le TITRE parce
que la phrase de succès est rendue depuis le RÉSULTAT, pas depuis le brouillon.
Une seconde confirmation du même brouillon est REFUSÉE par le registre (une
ligne, jamais deux) — mesuré en conteneur le 2026-09-09 par le moteur même que
la reprise HITL appelle.

**Le routage est mesuré, pas supposé** : 18 familles × 6 langues
(`tests/unit/domains/agents/workboard/routing_corpus.json`), dont **trois
familles NÉGATIVES** — une tâche du fournisseur, un rappel et une routine — qui
doivent partir ailleurs. Six familles portent sur les catégories (lister les
catégories, une catégorie, ce qui n'est pas classé, classer un ticket, créer
dans une catégorie, et « crée une catégorie », qui doit atteindre le lecteur et
non un outil d'écriture).
La moitié déterministe est un test unitaire (le vocabulaire atteint-il le
domaine ?), la moitié fournisseur un script
(`task workboard:corpus:measure`) : un test qui se saute sur une clé absente est
vert et pourrit. La mesure est hors registre (une mesure d'ingénierie n'est pas
une action de LIA — même choix que le script de récurrence). Le script réchauffe
lui-même le cache des clés fournisseur depuis la base, comme le démarrage : sans
cela un script autonome tourne sur les valeurs par défaut et chaque appel
répond 401.

Mesuré le 2026-09-09 sur les douze premières familles : **72/72 sur
`deepseek-v4-flash`, 72/72 sur `gpt-5.6-luna`**, environ 0,02 $ par passage.
Mesuré le 2026-11-11 sur les dix-huit, 108 phrases par modèle, en deux passages
(0,115 $ pour les six) :

| Modèle | Premier passage | Après correction |
| --- | --- | --- |
| `claude-haiku-5-5` (créneau `planner` de l'instance de dev, sans raisonnement) | 102/108 | 107/108 |
| `deepseek-v4-flash` (raisonnement `low`) | 102/108 | 108/108 |
| `gpt-5.6-luna` (raisonnement `low`) | 97/108 | 107/108 |

Aux deux passages, aucune phrase destinée à un voisin n'atteint le tableau
(54/54). Le premier a montré deux défauts dans la description du lecteur des
catégories, corrigés avant le second :

- **« Crée une catégorie » n'atteignait le lecteur qu'une fois sur 18.** La
  description demandait de DIRE où cela se fait : dix-sept fois le modèle
  répondait sans appeler d'outil — jamais par un outil d'écriture. En mode
  Pipeline, le modèle qui rédige la réponse ne lit aucune description : il
  n'en aurait rien su. La description demande maintenant l'appel, et le
  RÉSULTAT du lecteur dit où les catégories se gèrent (`managed_from`), sur le
  téléphone aussi : 18/18.
- **Créer ou classer dans une catégorie partait cinq fois sur 36 vers le
  lecteur**, toutes sur le même modèle : sa description demandait d'y passer
  « avant de classer un ticket quand la personne nomme une catégorie que tu
  n'as pas vue ». Un nom inconnu est déjà refusé par un code stable, et le
  paramètre qui refuse nomme le lecteur : la consigne est retirée, 35/36.

Restent deux écarts sur 324 : une phrase espagnole de classement prise pour une
création (le même modèle aux deux passages), et un commentaire en chinois pris
pour une lecture, une fois.

Vérifié ensuite sur deux VRAIS tours de chat (2026-11-11, comptes jetables,
0,047 $) : « Crée une catégorie Jardin sur mon tableau de tickets », en Pipeline
puis en ReAct. Dans les deux, le lecteur est appelé, rien n'est créé, et la
réponse dit que cela se fait par le bouton des catégories en citant les
catégories existantes et leurs comptes. Le tour Pipeline a montré un défaut de
la formulation : « the workboard page » était rendu « la page du tableau de
bord », c'est-à-dire l'accueil. Le résultat NOMME maintenant la page comme le
menu la nomme (« the page named 'Workboard' ») ; le tour ReAct, joué après,
répond « va sur la page Workboard ».

Le tour Pipeline a été rejoué une fois la formulation corrigée et le bouton
nommé dans la langue de la personne (2026-11-11, compte jetable en français,
0,012 $) : le lecteur est appelé une fois, rien n'est créé, et la réponse dit
« depuis la page « Workboard » du menu de l'application, via le bouton
« Catégories » », avant de citer les deux catégories existantes et leurs
comptes. Sur un compte allemand le résultat cite « Kategorien », sur un compte
chinois « 分类 » et « 工作看板 » (preuve Docker, sans appel de modèle).

## L'écran

**Deux routes, un composant.** `/{lng}/dashboard/workboard` lit `?ticket=` ;
`/{lng}/dashboard/workboard/<id>` est la forme que `ticket_url` met dans CHAQUE
notification de ticket — et qui répondait 404 avant le lot 4 (mesuré le
2026-09-09). Les deux montent `WorkboardPage`, et le ticket ouvert est DÉRIVÉ de
l'URL : un panneau est un lien qu'on envoie, et le bouton retour le ferme.
Le tableau est une **destination de l'en-tête**, juste après les réunions
(`lib/dashboard-nav.ts`, propriétaire, 2026-11-11), offerte là où l'instance
offre le tableau MAINTENANT (`workboardAvailable`, l'interrupteur de l'opérateur
compris) — dans l'en-tête, le menu du logo et la liste « Application » du monde
3D, qui lisent une seule liste (`components/dashboard/offered-destinations.ts`,
ADR-280) ; la section « Tickets » du hub des alertes lit la même porte
(`lib/alert-categories.ts`). D16 la lui avait refusée — sept libellés étaient le maximum mesuré de
la rangée — et le tableau s'atteignait par une section de réglages ; la rangée
ne dessine plus que des icônes depuis le 2026-10-31, et cette section a disparu.
On y arrive aussi par « Mes raccourcis » de l'accueil, par la section
« Tickets » du hub des notifications, par chaque notification dans le chat, et
par l'étoile du tableau dans la constellation des capacités
(`CAPABILITY_PAGE`). Le tableau porte UN glyphe partout où il est désigné
(`SquareKanban`). Un test tient la place de la destination et l'absence de la
section, pour que ce soit une décision et non un oubli. Le serveur tient la
même liste (`core/settings_surface.py`, les sections qu'un compte peut
épingler) : le jeton `workboard` en est sorti avec la section. Un épinglage
ancien est toléré à la lecture et laissé de côté, et rien ne peut plus
épingler une section que l'écran n'a pas.

**Le contrat et l'ordre se disent sur le ticket, là où l'on écrit le reste.**
Le formulaire de création et le panneau portent « Terminé quand… » (un point
par ligne, enregistré à la sortie du champ) et, une fois qu'il y a des points,
l'interrupteur « clore quand le contrat est tenu ». Sous le contrat, la
dernière vérification : chaque point avec ce qui a été trouvé, et une phrase
pour l'issue — un contrôle qui n'a pas pu juger le dit en trois voix (plafond
atteint, points réécrits, vérification non aboutie), jamais en code technique.
« Vient après » se choisit par une RECHERCHE par titre, jamais dans la page
affichée : le tableau à l'écran est une page filtrée, et un sélecteur nourri
par elle manquerait des tickets en silence. La recherche ne propose que ce que
le service accepterait — un ticket du tableau du lecteur, autre que lui-même et
que ceux qu'il suit déjà — et, à la borne publiée, elle cède la place à la
phrase qui dit pourquoi. La liste part avec la création ; dans le panneau elle
est réécrite d'un geste, et seulement quand le lecteur la voit en entier : avec
un ticket hors de sa vue, il lit l'ordre et ne change rien. La carte dit
« Après N tickets » tant qu'il reste des tickets ouverts devant. Les bornes
viennent de la page du tableau (`BoardPage`), jamais d'une constante du
frontend (ADR-184), et deux gardes tiennent le contrat entre les deux côtés :
`apps/api/tests/unit/domains/workboard/test_frontend_row_contract.py` (les
champs) et `apps/api/tests/unit/domains/workboard/test_frontend_vocabulary_sync.py`
(les vocabulaires).

**Le tableau est en couloirs, et c'est le serveur qui les envoie.** Un rang des
mêmes colonnes par couloir (`LaneBoard`) : ce qui n'est pas rangé en tête, les
catégories, puis « Idées » et « Bugs », les colonnes nommées UNE fois
au-dessus. Le tableau n'a qu'UNE forme : une page qui ne porte aucun couloir
(`lanes` vide : une API antérieure aux couloirs intégrés, le temps d'un
déploiement) est dessinée comme UN couloir, ce qui n'est pas rangé, compté comme
le tableau l'est (`lanes.boardLanes`), et un filtre qui ne garde que des tickets
d'un couloir que la page ne sait pas nommer l'est de même. Le tableau plat, qui
dessinait ces pages, a été supprimé le 2026-12-24. Les couloirs
alternent les deux fonds du thème et une carte prend le fond opposé à celui de
son couloir — aucune couleur par catégorie. De `lg` vers le haut ce tableau est
sa propre zone de défilement, dans les deux sens et bornée à l'écran : c'est ce
qui permet aux noms de colonnes de rester collés en haut (un en-tête collant ne
colle pas à la page depuis un conteneur qui défile de côté, mesuré dans un
navigateur). Un couloir se replie, et l'appareil s'en souvient ; un couloir
vide est son seul en-tête, qui reçoit aussi un dépôt. Pendant un glisser, les
couloirs où la carte ne peut pas entrer sont estompés et leurs cibles
désactivées. Un trait fin marque chaque colonne de la précédente, au même
endroit sous les noms de colonnes et dans chaque couloir (`ColumnRule`, la
couleur neutre des bordures, un pixel au milieu de la gouttière) : avec six
colonnes de front et un fond par couloir, rien ne disait où une colonne
finissait. Sous `lg` : une colonne à la fois, groupée par couloir, le nom de
chaque couloir épinglé sous l'en-tête de l'application ; rien ne se glisse, le
couloir est une liste sur la carte de son propriétaire, à côté de la colonne
et du porteur, dès qu'il a une catégorie à lui — sans catégorie, une troisième
liste sur chaque carte coûtait une ligne pour deux couloirs où l'on déplace
rarement un ticket, et le panneau porte le couloir pour tout le monde. Les
catégories se gèrent depuis le bouton « Catégories » du tableau
(`CategoryManager`) : un nom s'écrit à la sortie du champ, l'ordre se change
d'un cran à la fois, la suppression annonce le nombre EXACT de tickets qui
restent sur le tableau sans catégorie, et le plafond est affiché ; les deux
couloirs intégrés y sont listés, sans champ ni action.

**Un couloir a UNE clé partout où il voyage** (`lib/workboard/lanes.ts`) :
`unfiled`, l'identifiant d'une catégorie, `ideas` ou `bugs` — le DOM, un dépôt,
la mémoire d'un repli, chaque liste. Trois couloirs d'un tableau n'ont aucune
catégorie : un identifiant de catégorie ne pouvait plus en nommer un. Le
couloir de ce qui n'est pas rangé se lit « Tickets » pour qui n'a aucune
catégorie à lui et « À catégoriser » dès qu'il en a une (`unfiledLabel`, une
seule formulation pour l'en-tête, le filtre, son résumé replié, les chiffres et
chaque liste). L'en-tête d'un couloir intégré dit « Lu par les
administrateurs », sur sa propre ligne sur un téléphone.

**Le porteur qu'un couloir décide est un fait, jamais une liste grisée**
(`HeldByAdministration`, dans le formulaire et dans le panneau) : une liste
que personne ne peut ouvrir est sautée par le clavier. Dans un couloir intégré
le formulaire ne demande ni le mode — LIA n'exécute jamais ce ticket — ni le
suivi, allumé par règle ; une ligne sous le couloir dit que les
administrateurs liront le ticket et que son auteur saura ce qu'il devient. Ce
qui avait été choisi avant est gardé pour un ticket qui en sort. Un
administrateur lit les mots de l'auteur comme des mots, jamais comme des
champs, et la carte nomme l'auteur sous l'étiquette du porteur — entier,
passant à la ligne plutôt que coupé. Sous son interrupteur de suivi, une phrase
lui dit que ce réglage est commun à tous les administrateurs : le couper le
coupe pour tous (`FollowField`) ; l'auteur, dont l'interrupteur est le sien, ne
la lit pas. Dans le fil, « Toi » est celui qui LIT,
jamais le propriétaire du ticket (`commentAuthor`).

**Un geste qui confie le ticket à l'administration demande d'abord.** Une
dépose sur un couloir intégré, la liste d'une carte et celle du panneau passent
par une seule porte (`WorkboardPage.fileIn`) : quand le ticket ENTRE dans un tel
couloir (`lanes.handsToAdministration`), une question nomme le ticket et le
couloir, et dit que les administrateurs seront prévenus et pourront tout lire.
Refusée, rien n'est écrit, la carte et le clavier restent en place, et le glisser
n'annonce aucune dépose. Entre les deux couloirs intégrés, ou pour en sortir,
rien n'est demandé.

**De `lg` vers le haut**, une carte se glisse au pointeur ET au clavier
(dnd-kit), chaque étape ANNONCÉE en nommant le couloir et la colonne — « déplacé
en position 3 » ne dit rien à qui écoute ; le corps de page ne défile jamais
latéralement, c'est le tableau qui défile. Limite du clavier : il vise les coins
des cartes et des cellules, et n'atteint donc pas l'en-tête d'un couloir VIDE ;
la liste du panneau y range le ticket. **Sous `lg`** : une colonne à la
fois, choisie par la liste des colonnes portant son compteur, deux flèches ou un
balayage horizontal, et aucun glisser — le capteur tactile prend une contrainte
d'activation pour qu'un doigt qui fait défiler ne saisisse jamais une carte. Le
déplacement passe alors par les listes de la carte, qui appellent LA MÊME
mutation que le glisser (`board-gestures.tsx`, `lib/workboard/dnd.ts`).

**La poignée de glisser n'est pas le titre** : le capteur clavier s'active sur
Espace/Entrée et annule le défaut, donc posé sur le titre il ferait démarrer un
glisser là où le pointeur ouvre le ticket. Deux contrôles, deux noms. La carte
qu'on saisit est un GROUPE nommé (`role="group"`), jamais un bouton : un bouton
cache aux lecteurs d'écran les contrôles qu'il contient — le titre qui ouvre le
ticket, son menu (axe `nested-interactive`, mesuré le 2026-11-11).

**La carte ne porte pas de badge de statut** — elle est dans sa colonne — et son
badge de priorité ne marque que `high` et `urgent` : `medium` est le défaut et
`low` tomberait sur le gris réservé aux éléments inactifs. Le compteur d'étapes
n'apparaît que si la page tient TOUT le tableau, et quand la page est partielle
une ligne l'énonce : un plafond est dit, jamais appliqué en silence (ADR-185).

**Ce que le tableau écrit** : un déplacement est optimiste et son retour arrière
restaure l'ordre EXACT (l'instantané d'avant, pas un déplacement inverse
reconstruit) ; création et suppression relisent le tableau, parce qu'elles
touchent des lignes que la page ne voit pas ; un refus voyage sous son CODE, que
le front traduit. Rien ne pousse le changement d'un pair vers un onglet ouvert
(hors périmètre) : la page relit au retour du focus.

## Ce que les lots 1 à 3 livrent, et ce qui suit

Livré : le vocabulaire, les trois tables et leurs migrations, la purge,
l'export, le repository, le service, les routes, le badge du hub, le moteur
d'exécution hors tour partagé avec les routines, le balayage, le brief versionné,
les notifications filtrées par le suivi, les métriques et leur tableau de bord,
les six premiers outils d'agent, leur corpus de routage, le ticket dans le système de
contexte, l'exécuteur de la suppression confirmée, la déclaration des lecteurs
de la table des messages, et la notification « ce ticket t'a été confié » — qui part du SERVICE et traverse donc une couture
(`domains/shared/proactive_sink`), parce que `agents` importe désormais
`workboard` et que le distributeur importe `agents` : l'importer depuis le
domaine fermerait un cycle. Le démarrage DÉCLARE ce câblage et refuse une
couture muette, comme pour le registre de consultations (ADR-270).

Le lot 4 a livré l'écran : les deux routes, le tableau et ses sept colonnes,
la carte, le panneau, les filtres, la section de réglages (la porte du
tableau jusqu'au 2026-11-11), la section « Tickets » du hub, la rangée d'actions sous une
notification de ticket dans le chat, l'i18n des six langues et le parcours e2e.

Le lot 5 a livré la fin d'une relation : la couture inversée et son refus d'un
câblage muet, la libération dans les deux sens sur le retrait comme sur le
blocage, le SAVEPOINT qui la rend tout ou rien, et la phrase par destinataire
dans les six langues.

Le lot 6 clôt le programme : la source heartbeat et ses trois motifs, la requête
plafonnée sous un tri explicite, le refroidissement à la délivrance, la table de
placement qui a libéré la place dans un fichier gelé, et la seconde porte que le
registre ignorait.

Le programme des catégories (2026-11-11) ajoute les couloirs : la table des
catégories et sa migration, les quatre routes, les couloirs et leurs comptes
dans la page du tableau, l'écran en couloirs sur ordinateur et sur téléphone,
le gestionnaire de catégories, le badge de catégorie partout où un ticket se
montre hors du tableau, et les outils de l'assistant qui lisent, filtrent et
classent — sans administrer. Il donne aussi au tableau sa destination dans
l'en-tête, déplace ses chiffres au-dessus de ses filtres en supprimant la
section des réglages qui les portait, et marque les colonnes d'un trait fin sur
ordinateur.

Le lot 7 ajoute la confirmation sur le ticket : la colonne « À confirmer » qui
n'existe que lorsqu'une confirmation attend, le brouillon porté par la ligne,
la réponse par commentaire classée sans modèle dans les six langues, le rejeu
dans le graphe sous verrou d'empreinte, et la sonde de question pendante
réalignée sur l'autorité du chat.

Le lot 29 ajoute l'ordre et le contrat : la table des liens et sa migration,
la règle d'attente lue par le scan et par la réclamation, ce que les tickets
précédents ont livré dans le brief, le contrat « Terminé quand… », sa règle
pure, sa vérification sur les pièces du ticket et ses passes bornées, les deux
champs et la liste sur l'écran, les mêmes mots dans les outils de l'assistant
et sur la carte du chat, et l'histoire du ticket qui dit chaque issue.
