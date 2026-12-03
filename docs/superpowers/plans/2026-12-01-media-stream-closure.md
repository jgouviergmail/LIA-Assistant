# Stream — clôture des contrats de fraîcheur, charge et rejeu IA

**Date :** 2026-12-01. **Périmètre :** conception et preuves isolées exclusivement.
Stream reste le troisième onglet de Media, après TV et Cinema.
Aucun module produit, migration, configuration ou donnée LIA n'est modifié par cette revue.
Aucun sous-agent, aucune commande Git, aucun appel TMDB ou LLM supplémentaire.

Documents : [analyse](2026-11-30-media-stream-analysis.md),
[plan TDD révisé](2026-11-30-media-stream-plan.md),
[journal initial](2026-11-30-media-stream-evidence.md),
[résultats reproductibles](2026-12-01-media-stream-proof/results.json).

## 1. Décisions fermées

| Réserve | Décision | Contre-épreuve |
|---|---|---|
| Une copie d'offre peut gagner trois heures | Échéance immuable de l'observation ; fraîcheur de la génération = minimum de ses dépendances, publication séparée | Le mutant « expiration = publication + trois heures » ajoute 10 799 s à une offre vieille de 2 h 59 min 59 s ; il est refusé |
| Chaque catalogue possède sa propre limite de charge | Admission globale de fond, indépendante du shaper permissif ; file et places communes aux workers, reprises fermées | La limite isolée de quatre appels peut autoriser 144 appels pour 36 catalogues ; le protocole commun plafonne les permis à quatre |
| Une perte Redis efface l'interdiction de rejouer un appel payé | Reçu PostgreSQL commis avant l'opération, conservé pour la vie du compte ; résultat Redis facultatif | L'autorité Redis seule produit deux générations simulées après effacement ; les reçus SQL n'en réautorisent aucune, même après redémarrage |

Ces décisions sont valables pour les types/pays/langues admis par le registre ; elles ne
contiennent aucun traitement spécifique à un titre ou à une plateforme. Aucun système
générique d'orchestration supplémentaire n'est nécessaire : les règles restent dans Media,
le client TMDB reçoit un protocole, et la comptabilité conserve sa porte existante.

## 2. Fraîcheur : une observation ne rajeunit pas

`observed_at` est le début de la tentative HTTP réussie ; `expires_at` est son échéance.
Cette convention est conservatrice : le temps passé à recevoir la réponse consomme déjà
de la fraîcheur. Une absence d'offre vérifiée possède exactement la même enveloppe.
Un échec ne produit aucune nouvelle observation et une forme malformée n'est pas un vide.

La lecture ne peut dire « frais » que si toutes les dépendances nécessaires sont valides
et `server_now < fresh_until`, avec `fresh_until = min(expires_at)`. Une génération partielle
continue à déclarer ses sources aveugles, même si les observations obtenues sont fraîches.
Le stockage physique plus long, les métadonnées de fiche et le texte IA conservé ne modifient
aucune de ces dates. Une observation dont l'instant est dans le futur est refusée.

Un rafraîchissement réutilise les dépendances encore fraîches, relit les expirées et ne
réexécute pas Discover pour une simple expiration d'offres. Le résultat peut n'avoir que
quelques secondes de fraîcheur restante ; il le dit. S'il est déjà périmé à la publication,
il ne devient pas la tête fraîche. Ni une marge préventive arbitraire, ni une boucle de
relectures sans fin ne sont introduites. La limite active de construction reste applicable.

Les écritures comparent atomiquement l'instant d'observation : une réponse ancienne arrivant
après une récente ne l'écrase pas. Le client lit les échéances serveur, compte la durée
restante sur une horloge monotone et revalide après suspension/focus/reconnexion. Une carte
archivée ne devient pas une preuve de disponibilité actuelle au moment où on la relit.

**Preuve acquise :** 120 combinaisons d'instants, âges, délais et résultats vides/non vides ;
égalité à l'expiration ; enveloppes futures/incohérentes ; copie et sérialisation ; minimum
des dépendances ; réponse retardée ; échec et revalidation de la seule dépendance expirée.
Le CAS réel et le parcours navigateur seront éprouvés avec le produit en L2/L3/L6.

## 3. Admission de charge : limites d'instance

Le code inspecté impose une distinction :
[wait_for_slot](../../../apps/api/src/infrastructure/rate_limiting/slot_waiter.py)
permet au demandeur de continuer après son délai ou une erreur Redis. Le
[client TMDB](../../../apps/api/src/domains/connectors/clients/tmdb_client.py) le compose
pour chaque tentative. Ce mécanisme reste inchangé pour les utilisateurs existants.
Le précédent de [capacité vocale](../../../apps/api/src/domains/voice/provider_capacity.py)
montre l'intérêt d'une admission fermée ; sa table réservée aux fournisseurs vocaux ne
doit pas accueillir artificiellement TMDB.

La configuration proposée pour Stream est centralisée, publiée et validée ensemble :

| Réglage proposé | Valeur initiale | Rôle |
|---|---:|---|
| `MEDIA_STREAM_BUILDERS_MAX` | 2 | Travaux actifs pour toute l'instance |
| `MEDIA_STREAM_HTTP_INFLIGHT_MAX` | 4 | Places HTTP de fond globales |
| `MEDIA_STREAM_HTTP_ADMISSIONS_PER_SECOND` | 8 | Espacement des admissions, aucun crédit accumulé |
| `MEDIA_STREAM_QUEUE_MAX` | 64 | Clés en attente, dédupliquées |
| `MEDIA_STREAM_QUEUE_TTL_SECONDS` | 1 800 | Âge maximal de la demande en file, inchangé au join |
| `MEDIA_STREAM_BUILD_MAX_SECONDS` | 180 | Durée active, file exclue |
| `MEDIA_STREAM_OWNER_LEASE_SECONDS` | 15 | Lease renouvelée, sans dépasser la durée active |
| `MEDIA_STREAM_CLOSE_GRACE_SECONDS` | 1 | Grâce après la borne d'une tentative |
| `MEDIA_STREAM_POLL_MAX_SECONDS` | 60 | Budget de polling visible par geste, publié au navigateur |

La borne murale d'une tentative est dérivée du timeout du client TMDB, **pas** du timeout
du slot IA. La preuve utilise 10 s ; la lease d'appel et la quarantaine utilisent alors
11 s. Ne pas recopier une valeur indépendante : ces deux bornes sont dérivées et vérifiées.
Le nombre de constructeurs ne dépasse pas celui des places. La part par travail est
`max(1, floor(places / travaux_actifs))` ; un seul travail retrouve toutes les places.
Une variation du nombre de travaux ne révoque pas un transport déjà en cours.

Le permis est pris après le shaper, juste avant le transport. Le demandeur vérifie son
échéance monotone avant de démarrer ; une réponse d'acquisition perdue n'autorise aucun
envoi. La borne englobe envoi et lecture du corps. Le client garde ses propres retries
classifiés : chacun prend une nouvelle admission. La fermeture est attendue avant libération.
Catalogue, origines et vérification de lots de recherche suivent cette porte ; les fiches
unitaires ne deviennent pas des travaux de fond.

L'état de coordination tient dans un enregistrement Redis borné : file, owners, appels,
époque et prochaine admission. Toutes ses mutations sont atomiques. Une absence, une
corruption ou un changement du processus Redis crée une **nouvelle** époque, même si le
premier demandeur est un ancien propriétaire. La quarantaine laisse passer au moins la
borne des appels antérieurs avant toute nouvelle autorisation. En panne d'autorité, le
fond ne s'exécute pas. Aucun repli par worker ne contourne ces limites.

L'état de chaque construction, déjà prévu à côté des instantanés, conserve son issue et
son identifiant de tentative sous TTL. Expiration/échec de travail ne se confondent pas avec
absence de catalogue : les GET suivants ne le réarment pas. Une nouvelle demande explicite
peut le faire. Un drain enregistré reprend la file sur une prochaine lecture après crash,
sans tâche permanente de scheduler et sans attente attachée à chaque lecteur. Une file
pleine/expirée produit `deferred`, sans effacer l'ancien catalogue daté.

### Dimensionnement et compromis mesurés

Le simulateur utilise 236 appels par catalogue froid, d'après le relevé précédent. Son
scénario mixte synthétique donne une durée de 0,1 s à la plupart des appels, 0,4 s à certains
et 2 s à un appel sur cinquante. Ces durées sont des hypothèses de stress reproductibles,
**pas** un ajustement sur une distribution de latence TMDB réellement observée.

| Scénario | Résultat simulé avec deux travaux, quatre places et huit admissions/s |
|---|---|
| 36 catalogues, aucun partage d'offres | 1 061,975 s au total ; tous terminent ; durée active maximale 62,150 s |
| 36 catalogues, mêmes ensembles d'offres pour les six langues de chaque pays | 304,475 s ; hypothèse de partage explicite, non garantie par l'échantillon |
| Six catalogues, chaque appel dure 1 s | 354,750 s ; tous terminent |
| Six catalogues, chaque appel atteint 10 s | Six expirations actives à 180 s ; aucun faux succès |
| Six catalogues, 260 tentatives chacun pour inclure des retries | 195,625 s ; mêmes limites globales |
| Premier catalogue lent, suivants normaux | Premier autre résultat à 31,575 s ; le lent expire ; avec un seul constructeur le premier succès attend 210,375 s |

La matrice compare aussi un/quatre constructeurs et quatre/douze admissions par seconde.
Douze améliore le débit au prix de davantage de charge ajoutée. Quatre constructeurs
n'accélèrent pratiquement pas la vidange à débit fixé, retardent les premiers résultats et
peuvent atteindre la borne active. Deux et huit constituent donc un compromis explicite
entre disponibilité et charge, pas un « optimum universel » supposé.

**Preuve Redis acquise :** 48 tentatives, quatre clients indépendants, pic de quatre places,
espacement minimal de 125 ms, FIFO, déduplication, plafond de file, expiration d'une entrée,
part protégée du deuxième travail, rejet d'un owner étranger, perte totale du cache et
ancienne époque. Après redémarrage réel, un ancien état restauré passe en quarantaine.

**Frontière de garantie :** l'autorité borne les admissions et les permis valides. Une
exécution saine ferme ses transports dans leurs bornes ; le fournisseur distant peut
continuer un traitement après une cancellation. Ce laboratoire ne démontre ni l'absence
de sockets résiduelles lors d'un gel de l'OS, ni la latence des fiches sous trafic Cinema.
Les lectures unitaires et le shaper permissif empêchent de promettre une limite TMDB totale.
Une restauration opérateur dans le même processus doit invalider l'état de coordination
avant reprise ; un ancien état ne doit jamais être restauré silencieusement en service.

## 4. IA : autorité durable et résultat facultatif

Le [Workbench](../../../apps/api/src/domains/workbench/idempotency.py) garde son contrat
Redis avec exécution dégradée sans protection ; il ne satisfait pas ce besoin. Les effets
du chat et les seams best-effort ne sont pas non plus une autorité de dépense adaptée à un
clic Media sans thread. Le reçu dédié possède une responsabilité étroite ; il ne remplace
ni les registres d'actes ni la [comptabilité existante](../../../apps/api/src/infrastructure/proactive/tracking.py).

Le repository retourne un owner seulement après commit d'une insertion unique par
compte/geste. Le même ID avec un autre payload est refusé. L'empreinte porte les paramètres
normalisés et est protégée lorsqu'elle dérive de texte privé ; les faits et la configuration
effectifs sont ceux figés par l'exécuteur, pas recalculés pour comparer un replay.
Les refus préalables, les réponses conservées sans modèle et les résultats produits ferment
chacun le reçu. Les contrôles de capacité, quotas et fenêtre ne sont jamais dispensés.

| Moment de panne | Comportement autorisé |
|---|---|
| Avant un commit confirmé | Aucun appel de modèle ; un commit ambigu n'est pas deviné |
| Après commit, avant envoi possible | Le reçu peut rester sans résultat ; aucun autre owner ne prend sa place |
| Après envoi, avant réponse/clôture | État `unknown` ou encore `admitted` jusqu'au constat ; aucun rejeu ; résultat tardif sous l'owner original seulement |
| Après clôture, avant cache de réponse | Issue durable, `result_available=false` ; aucune régénération implicite |
| Redis absent, expiré ou effacé | Même autorité PostgreSQL, indépendamment de la présence du résultat |
| Erreur de facturation/stockage après effet | Garder les faits connus, signaler l'inconnu ; ne pas relancer le modèle pour réparer la comptabilité |
| Nouveau geste explicite avec un nouvel ID | Nouvelle opération possible sous les contrôles habituels ; deux gestes distincts peuvent coûter deux fois |

Le `request_id` obligatoire est une évolution assumée des quatre POST IA Media : les anciens
clients sans ID reçoivent un refus traduit, sans génération, et doivent recharger. Les formes
historiques film/émission restent supportées. Une désactivation retire la production, pas
la lecture authentifiée du reçu. Le cache personnel de réponse dure au plus 24 h ; le reçu
SQL n'a pas d'expiration par âge. Il disparaît avec le compte, jamais avec un reset de chat.
Son volume est observé et ses créations limitées ; aucune purge ne réautorise un vieil ID.

Le futur déploiement ne laisse pas coexister une ancienne porte payante et la porte à reçus :
nouvelles productions temporairement suspendues avec MEDIA_AI, anciens appels drainés,
migration et remplacement de tous les workers, contrôle du protocole puis réactivation.
Un ancien worker ignorant l'identifiant contournerait autrement toute la garantie. Ce
passage est inscrit en L9 ; aucune action de déploiement n'a été effectuée pendant l'analyse.

On coalesce les livraisons du même geste, **pas** toutes les demandes dont le texte semble
identique. Le contrôleur frontend conserve l'UUID du geste en cours, y compris au double-clic
et à la réouverture ; les lectures d'issue sont des GET sans modèle. Deux comptes ne partagent
pas une autorité comptable. Le cache de réponse publique validée peut toujours éviter un
appel ultérieur, sous les règles de confidentialité existantes.

Un seul owner alimente la comptabilité native avec le `run_id` persistant du reçu. Une
relecture affiche le coût connu de l'opération initiale sans l'ajouter au total ; une dépense
inconnue ne devient pas zéro. La règle porte sur une seule **exécution logique** de l'opération,
pas sur un nombre supposé d'envois HTTP : le SDK garde sa politique de retries sûrs.

**Preuve PostgreSQL acquise :** 64 livraisons concurrentes ; isolation par compte ; mismatch ;
rollback ; simulations d'arrêt aux trois frontières ; Redis effacé en vol et après succès ;
cancellation attendue ; refus d'un faux owner ; résultat tardif ; base fermée ; nouveau geste ;
suppression du compte ; lecture de `pg_stat_activity` sans transaction laissée ouverte pendant
l'attente simulée. Après redémarrage réel des deux bases, huit reçus sont relus avec un
fournisseur de remplacement qui lèverait une erreur s'il était appelé : zéro appel.

**Frontière de garantie :** PostgreSQL doit conserver ses commits acquittés. La preuve vérifie
`fsync=on` et `synchronous_commit=on` sur sa base jetable ; elle n'audite pas la configuration
de production. Une restauration PostgreSQL antérieure aux reçus impose de garder la production
IA fermée jusqu'à réconciliation. Perdre le relevé d'usage d'un fournisseur après crash peut
laisser une dépense inconnue : ce protocole n'invente pas une facturation exactement une fois.

## 5. Reproduction et résultat

Le laboratoire est autonome, sans import de `apps/api/src` ni de module produit :

- [modèles de fraîcheur et de charge](2026-12-01-media-stream-proof/freshness_load.py) ;
- [admission atomique de laboratoire](2026-12-01-media-stream-proof/admission.lua) ;
- [épreuves Redis/PostgreSQL](2026-12-01-media-stream-proof/run_protocols.py) ;
- [vérification après redémarrage](2026-12-01-media-stream-proof/verify_restart.py) ;
- [sortie JSON et empreintes des scripts](2026-12-01-media-stream-proof/results.json).

Les scripts sont des expériences destinées à rendre les décisions réfutables. Ils ne sont
ni installés, ni importés, ni proposés comme une implémentation à copier telle quelle.
Ils effacent exclusivement les données de leur laboratoire : les exécuter uniquement sur
deux conteneurs vides identifiés comme tels. Aucun service LIA existant n'a été arrêté.

Images déjà présentes, sélectionnées par identité immuable locale : PostgreSQL `b0f9560a2de0`
et Redis `858f009f9709`, mesurés comme PostgreSQL 17.11 et Redis 7.4.11. Aucun pull/install.
Les conteneurs portent l'étiquette `lia.proof=stream-closure-20261201`, leurs ports sont liés
à `127.0.0.1`. Les droits locaux du bac à sable ne permettaient pas la connexion initiale ;
les exécutions réussies ont utilisé l'accès local autorisé aux seuls conteneurs de preuve.

Création du laboratoire utilisé (mot de passe factice réservé à ces données synthétiques) :

```powershell
docker run --detach --name lia-stream-closure-pg-20261201 --label lia.proof=stream-closure-20261201 --publish 127.0.0.1::5432 --env POSTGRES_USER=stream_proof --env POSTGRES_PASSWORD=disposable_stream_proof --env POSTGRES_DB=stream_proof b0f9560a2de0
docker run --detach --name lia-stream-closure-redis-20261201 --label lia.proof=stream-closure-20261201 --publish 127.0.0.1::6379 858f009f9709 redis-server --save '' --appendonly no
docker port lia-stream-closure-pg-20261201 5432
docker port lia-stream-closure-redis-20261201 6379
docker exec lia-stream-closure-pg-20261201 pg_isready -U stream_proof -d stream_proof
```

Relever les ports à chaque création/redémarrage et remplacer ceux des commandes enregistrées
ci-dessous. Une reproduction nécessite les mêmes images localement ou une image PostgreSQL/
Redis explicitement identifiée et qualifiée ; aucun tag flottant n'est résolu par les scripts.

Commande finale du protocole, depuis la racine, **exit 0**, 18,864 s :

```powershell
.\apps\api\.venv\Scripts\python.exe -W error::ResourceWarning docs/superpowers/plans/2026-12-01-media-stream-proof/run_protocols.py --postgres-port 44837 --redis-port 46349 --output docs/superpowers/plans/2026-12-01-media-stream-proof/results.json
```

Les deux conteneurs ont ensuite été redémarrés après vérification de leur étiquette. Docker
a changé leurs ports éphémères : une tentative sur les anciens ports a échoué avant toute
épreuve. `docker port` et `pg_isready` ont identifié la cause ; relecture sur les ports réels,
**exit 0** :

```powershell
.\apps\api\.venv\Scripts\python.exe -W error::ResourceWarning docs/superpowers/plans/2026-12-01-media-stream-proof/verify_restart.py --postgres-port 45625 --redis-port 44687 --output docs/superpowers/plans/2026-12-01-media-stream-proof/results.json
```

Les résultats contiennent 50 contrôles nommés, répartis en sept contrôles temporels, neuf
de simulation de charge, treize Redis, dix-huit PostgreSQL et trois de redémarrage. Ce sont
les contrôles d'un banc de protocoles, pas cinquante tests du produit Stream. Aucune alerte
de ressource ni erreur après le résumé des exécutions réussies ; zéro appel réel de modèle.

Contrôle documentaire final sans Git :
[résultat structuré](2026-12-01-media-stream-proof/document-checks.json), cinq documents/entrée
d'index contrôlés, quatre empreintes de scripts exactes, douze fichiers du socle inspecté
inchangés depuis le début de cette révision. Ce dernier contrôle ne fige pas le checkout entier.
Ruff avec la configuration du backend et Black ont terminé chacun avec **exit 0** sur les
trois scripts. L'audit natif `lint:docs:preview`, qui lit l'index Git, n'a pas été relancé.
Les deux conteneurs de preuve et leurs volumes anonymes ont été supprimés après contrôle
des étiquettes et des identifiants complets ; l'inventaire filtré ne contient plus de conteneur
de cette preuve. Aucun conteneur préexistant n'a été modifié.

```powershell
.\apps\api\.venv\Scripts\python.exe .tmp/stream-closure-20261201/check_documents.py
.\apps\api\.venv\Scripts\python.exe -m ruff check --config apps/api/pyproject.toml --output-format concise docs/superpowers/plans/2026-12-01-media-stream-proof
.\apps\api\.venv\Scripts\python.exe -m black --check --line-length 100 docs/superpowers/plans/2026-12-01-media-stream-proof/*.py
```

## 6. Verdict et passage à l'implémentation

Les trois réserves sont fermées au niveau de la conception. Les choix sont explicites,
leurs anciens contre-exemples reproduits et leurs frontières annoncées. Le plan place les
preuves produit dans L2/L3/L6/L9 et la qualification intégrée dans L11. Il n'y a pas de
raison restante, identifiée dans ces trois points, de reporter un arbitrage essentiel.

La conviction porte sur ces contrats et leur adéquation au besoin. Elle ne transforme pas
le laboratoire en qualification du futur Stream : migrations réelles, intégration de toutes
les routes, fermeture des transports TMDB, coût natif, navigation, langues et appareils
restent les gates de l'implémentation. Aucune case d'implémentation n'a été cochée par cette revue.
