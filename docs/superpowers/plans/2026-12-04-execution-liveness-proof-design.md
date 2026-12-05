# Preuve de mort d'un worker attestée par PostgreSQL — conception (lot 2)

Date : 2026-12-04, Europe/Paris. Statut : **implémentée le 2026-12-04** (les quatre questions de la
section 11 tranchées selon les recommandations) ; décision consignée dans
[l'amendement de l'ADR-378](../../architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md).
Écarts de l'implémentation, tous vérifiés par un test : la connexion de vie passe par un moteur
SQLAlchemy sans pool (`NullPool`, autocommit) plutôt que par asyncpg brut (le dépôt n'importe
jamais asyncpg directement, et MyPy strict l'exige) ; la collision de clé est dite par le journal
(`worker_liveness_key_busy`), sans compteur.

Contexte : l'incident du 2026-12-04 en dev (reset de la Main refusé en 409 `conversation_busy`,
reprise d'un run mort à chaque chargement) et sa correction, le lot 1
([amendement de l'ADR-117 du 2026-12-04](../../architecture/ADR-117-Background-Chat-Runs.md)).
Travail inline, sans sous-agent ; une seule mesure, sur une base PostgreSQL jetable.

## 1. Ce qui reste après le lot 1

Le lot 1 ferme tout ce qu'un worker détient quand il s'arrête **proprement** (rechargement, `docker
stop`, déploiement, recyclage) : son drain arrête et joint chaque exécution avant que ses pools ne
ferment. Reste ce qu'il ne peut pas fermer, parce qu'il ne s'exécute plus :

- un worker **tué net** : SIGKILL de Docker après le délai de grâce, tueur OOM, erreur de
  segmentation (vue en dev le 30/11), coupure de courant du Pi ;
- un propriétaire dont les rédacteurs ne se sont pas joints à temps (`recovering`).

Le compte reste alors occupé : reset refusé (409), l'interface se rebranche sur un run mort puis
affiche `orphaned_run`, et seule la procédure opérateur du
[runbook](../../runbooks/CONVERSATION_EXECUTION_RECOVERY.md) le libère (quarantaine, preuve d'arrêt
du processus, clôture). Sur une instance auto-hébergée, l'opérateur est la personne elle-même, qui
ne connaît pas cette commande ; sur une instance partagée, chaque compte qui avait un tour en vol
au moment du crash attend une intervention.

## 2. Contraintes non négociables

- **ADR-378** : une mort n'est jamais **déduite** — ni d'un battement ancien, ni d'une clé Redis
  absente, ni d'un navigateur fermé. Un worker lent (pause, CPU saturé du Pi, appel fournisseur
  long) déclaré mort à tort continuerait d'écrire : deux rédacteurs sur un même runtime.
- **ADR-304** : aucune transaction ouverte pendant un appel réseau (Redis compris).
- **ADR-283** : le budget de connexions PostgreSQL a un plancher (`ConnectionBudget.persistent_total`,
  `test_postgres_memory_floor_guard.py`) ; toute connexion persistante s'y inscrit.
- **ADR-263** : l'issue d'un appel fournisseur en vol reste « non résolue » ; fermer l'occupation
  ne la déclare ni réussie ni annulée (déjà vrai de la clôture opérateur).

## 3. Mesure préalable

Sonde `liveness_probe.py` (bac à sable de session, non versionnée), dans l'image de dev, contre un
PostgreSQL 16 jetable : un processus fils prend un verrou consultatif **de session** et dort ; un
observateur demande `pg_try_advisory_xact_lock` sur la même clé (lecture exclusive à ce stade ;
la conception retient la lecture partagée, section 6 bis).

| Étape | Réponse de l'observateur |
|---|---|
| fils vivant | verrou pris par un autre : **vivant** |
| fils vivant, seconde lecture | **vivant** (le verrou de transaction de la sonde n'a pas fui) |
| `SIGKILL` du fils | **mort attestée 22 ms** après le signal |

À la mort d'un processus, le noyau ferme ses sockets, le serveur voit la fin de flux, la session se
termine et PostgreSQL libère ses verrous de session. C'est le serveur qui l'atteste, pas une durée.

## 4. Principe

Chaque boot de worker tient, toute sa vie, un **verrou consultatif de session** sur une connexion
PostgreSQL dédiée. Une exécution dont le boot ne tient plus ce verrou a perdu sa session : la
prochaine personne qui a besoin du compte la referme, par les mêmes transitions clôturées que
l'opérateur.

Ce que la preuve établit, et ce qu'elle n'établit pas :

- elle établit que **la session de vie du boot n'existe plus** ;
- elle n'établit pas que le **processus** est mort : il peut vivre avec une connexion perdue
  (coupure réseau, `pg_terminate_backend`, redémarrage de PostgreSQL).

La sûreté ne repose donc pas sur la preuve, mais sur le **cloisonnement déjà en place** : une fois
l'exécution fermée, un ancien propriétaire encore vivant ne peut plus rien écrire de gardé —
jeton propriétaire, `fence` et `require_current` en SQL, autorisation Redis révoquée par jeton —, et
son battement échoue (`supervision_lost`), ce qui annule son propre corps. Un faux positif
interrompt un tour ; il ne corrompt jamais un runtime.

## 5. Conception détaillée

### 5.1 Le détenteur de vie

Module `infrastructure/database/worker_liveness.py`.

- **Au démarrage**, sans jamais bloquer le démarrage : une connexion dédiée, en autocommit, sur
  un moteur SQLAlchemy sans pool (`NullPool`), hors des pools de l'application et de LangGraph —
  jamais rendue à un pool, dont la
  remise à zéro (`pg_advisory_unlock_all()` côté asyncpg) lâcherait le verrou ; les bornes
  serveur de `database/server_bounds.py`, comme toute connexion applicative ;
  `SET idle_session_timeout = 0` (aucune coupure pour inactivité) ; `SET
  tcp_keepalives_idle/interval/count` côté serveur, pour qu'un hôte disparu sans fermer sa
  socket libère le verrou en une à deux minutes au lieu de deux heures ; puis
  `SELECT pg_try_advisory_lock(:espace, hashtext(:boot))`.
- **Jamais `pg_advisory_lock`** (l'attente bloquante) : une requête qui attend un verrou consultatif
  tient un instantané, et `CREATE INDEX CONCURRENTLY` attend tous les instantanés — l'interblocage
  à trois mesuré le 2026-08-16 et documenté dans
  [`setup_lock.py`](../../../apps/api/src/infrastructure/database/setup_lock.py), reproduit le
  2026-12-04 (section 6 bis, mesure B). Toute prise est un `try`, reposé au besoin.
- **Espace de clés à deux entiers** : `(espace, hashtext(boot))`, l'espace étant une constante 32
  bits propre à la vie des workers. PostgreSQL tient cet espace séparé de celui des clés 64 bits
  qu'emploient TOUS les verrous consultatifs actuels de l'application (`owner_lock`, favoris,
  connecteurs, JEV, World, `setup_lock`) : aucune contention possible avec eux (mesure D).
- **Pendant la vie** : un `SELECT 1` périodique sur cette connexion, en autocommit (jamais de
  transaction ouverte, donc jamais d'instantané retenu). S'il échoue, le verrou est perdu : le
  worker se reconnecte et reprend son verrou par `try` répété, sous le **même** boot. Il ne cesse
  **jamais** d'admettre pour une raison de vie (le lot 1 ne ferme les admissions qu'à l'arrêt) :
  ce qu'il admet sans tenir son verrou n'est simplement pas attesté (5.2), donc jamais repris
  automatiquement. Ses exécutions attestées en cours ont pu être reprises entre-temps : le
  cloisonnement les arrête.
- **À l'arrêt** : la connexion se ferme en dernier, après le drain et le rapport du lot 1.
- **Collision de clé** (32 bits, seulement entre boots vivants au même moment : de l'ordre de
  N / 2³² pour N workers) : le boot qui ne peut pas prendre son verrou démarre quand même, le dit
  (journal) et n'atteste rien tant qu'il ne le tient pas ; ses exécutions restent à la
  procédure opérateur. Une clé de boot mort égale à celle d'un boot vivant fait lire « vivant » :
  rien n'est repris, le runbook reste le recours. Jamais un faux « mort », jamais un démarrage
  refusé.

### 5.2 Ce qu'une exécution déclare

Nouvelle colonne `conversation_executions.liveness_attested boolean not null default false`.
**Le serveur la décide**, dans la transaction même de l'admission, par la lecture des reprises
(5.3) appliquée à son propre boot : `NOT pg_try_advisory_xact_lock_shared(:espace,
hashtext(:boot))`, vrai seulement si une session tient la clé du boot à cet instant. Le client ne
s'atteste pas sur la foi de son dernier `SELECT 1`, qui peut dater d'une connexion déjà perdue.
La lecture n'attend jamais ; libre, elle se rend au commit.

**Seules ces lignes** peuvent être reprises automatiquement. Sans cela, pendant un déploiement
progressif, un nouveau worker prendrait pour mortes les exécutions des anciens, qui n'ont jamais
tenu de verrou. Les lignes existantes (`false`) et celles admises pendant une coupure de la
connexion de vie gardent la procédure opérateur.

### 5.3 La lecture « ce boot est-il mort ? »

`pg_try_advisory_xact_lock_shared(:espace, hashtext(:boot))` dans la transaction de l'appelant :
vrai = aucune session ne tient la clé en exclusif. **Partagée**, pas exclusive : deux reprises
simultanées pour deux comptes du même boot mort se verraient sinon l'une l'autre, et la seconde
lirait « vivant » à tort (mesure C : exclusive → mort puis vivant ; partagée → mort, mort). Le
verrou de transaction se libère au commit ou au rollback : rien ne fuit sur une connexion de pool,
comme le veut la doctrine d'`owner_lock`. La lecture n'attend jamais : elle ne peut entrer dans
aucun cycle d'interblocage. Lire `pg_locks` obligerait à décoder `classid`/`objid` et l'OID de la
base.

### 5.4 Qui reprend, quand, comment

- **Qui et quand** : seulement **quand quelqu'un a besoin du compte** — une admission qui trouve le
  compte occupé (`reserve_execution`, `_admit_legacy_turn`), et le reset ou la suppression d'une
  discussion (`ConversationLifecycleService._refuse_busy`, appelé après la reprise). **Jamais de
  balayeur** : un emplacement occupé que personne ne demande ne gêne personne, et l'ADR-378 refuse
  toute reprise sur l'âge.
- **Comment** : les transitions du runbook, dans le même ordre, sans transaction pendant l'appel
  Redis, dans `infrastructure/streaming/run_recovery.py`, à côté du chemin opérateur. Une seule
  porte pour « fermer un graphe arrêté » : l'opérateur atteste l'arrêt par `--confirm-worker-stopped`,
  le chemin automatique par le verrou libre.
  1. **Transaction 1** (verrou propriétaire) : lire la ligne occupante ; si son boot est le nôtre,
     ou `liveness_attested = false`, ou le verrou de son boot est tenu → réellement occupé, fin.
     Sinon `mark_recovering` (conditionnel, clôturé) puis commit.
  2. **Redis**, borné (`STREAM_TEARDOWN_WAIT_SECONDS`) : `close_runtime_writes`, comme
     `run_recovery._revoke_redis`.
  3. **Transaction 2** (verrou propriétaire) : **aucune** nouvelle lecture du verrou. La décision
     est prise et cloisonnée par la transaction 1 (`mark_recovering`, puis l'autorisation Redis
     révoquée) ; le boot peut avoir repris son verrou entre-temps sous le même identifiant (5.1),
     ce qui ne lui rend pas l'exécution, et une relecture laisserait la ligne `recovering` sans
     personne pour la fermer. `close_recovered` (`recovering` → `closed`, fin `interrupted`,
     conditionnel : si l'ancien propriétaire, vivant, l'a fermée lui-même, rien ne change) ;
     `settle_release` (les messages en attente passent en « retenus », ADR-384) ; commit ;
     `announce_release`.
  4. L'admission d'origine est retentée une fois.
- **Concurrence** : deux demandes simultanées pour le même compte trouvent la même ligne ; les
  transitions conditionnelles n'en laissent passer qu'une ; l'autre retrouve un compte libre ou
  occupé par la nouvelle exécution. Cas couvert par un test à deux acteurs.
- Événements : `conversation_execution_orphan_detected`, `conversation_execution_orphan_recovered`
  (`provider_outcome="unresolved"`, comme la clôture opérateur).

### 5.5 Ce que voit l'interface

`GET /agents/runs/active` et le rebranchement restent **en lecture seule** : une exécution dont le
boot est mort est rapportée inactive (même lecture du verrou, en transaction de lecture), si bien
que l'interface ne relance plus un faux traitement. La reprise elle-même se fait au prochain
message ou au prochain reset.

## 6. Pannes et faux positifs

| Situation | Verrou du boot | Effet | Sûreté |
|---|---|---|---|
| worker tué (SIGKILL, OOM, segfault) | libéré à l'instant (22 ms mesurés) | le prochain message ou reset reprend | preuve valide |
| hôte coupé, partition réseau | tenu jusqu'à l'abandon du keepalive serveur | reprise retardée d'une à deux minutes | sûr |
| redémarrage de PostgreSQL | tous libérés ; chaque worker reprend le sien en quelques secondes | une admission dans cette fenêtre peut interrompre un tour vivant | cloisonné ; ce tour était déjà frappé par le redémarrage |
| `pg_terminate_backend` sur la session de vie | libéré | idem, pour ce worker, jusqu'à la reprise de son verrou | cloisonné |
| connexion de vie qui oscille, worker vivant | libéré pendant la coupure | ses exécutions attestées peuvent être interrompues ; il continue d'admettre, sans attester | cloisonné ; aucun refus |
| collision de clé | tenu par l'autre boot | le second démarre et n'atteste rien : procédure opérateur pour ses exécutions | jamais silencieux (journal) |
| worker vivant mais bloqué | tenu | rien n'est repris : il n'est pas mort | inchangé (Stop, puis runbook) |

## 6 bis. Effets sur les verrous de la base (mesurés le 2026-12-04)

Sonde `liveness_lock_side_effects.py` (bac à sable de session), PostgreSQL 16 jetable ; chaque
mesure a son témoin.

| Mesure | Résultat |
|---|---|
| 1. prise du verrou de vie par `pg_try_advisory_lock` | immédiate, sans attente |
| 2. session de vie au repos | `idle`, `backend_xmin` nul, aucune transaction : elle ne retient aucun instantané |
| A. `CREATE INDEX CONCURRENTLY` avec la session de vie présente | aboutit ; **témoin** : avec une transaction ouverte, il attend |
| B. `CREATE INDEX CONCURRENTLY` pendant une attente **bloquante** dans `pg_advisory_lock` | il attend : la raison d'interdire toute prise bloquante (5.1) |
| C. deux lectures simultanées d'un boot mort | exclusives : mort puis **vivant à tort** ; partagées : mort, mort (5.3) |
| D. clé 64 bits aux mêmes bits que la paire tenue | libre : les deux espaces ne se recouvrent pas |
| E. fin de la session de vie | la lecture suivante voit la clé libre |

Ce que cela établit pour le reste de l'application :

- **aucune attente nouvelle** : personne n'attend jamais la clé de vie (lectures et reprises sont
  des `try`) ; aucun cycle d'interblocage n'est donc possible ;
- **aucun instantané retenu** : VACUUM et `CREATE INDEX CONCURRENTLY` (migrations, mise en place
  des schémas LangGraph) ne voient pas les sessions de vie ;
- **aucune contention avec les verrous existants** : espace de clés distinct ;
- **ADR-304** (« rien n'est tenu à travers une attente ») : le verrou est tenu toute la vie, mais
  sur une session sans transaction que personne n'attend ; aucun des dangers que l'ADR vise
  (rédacteurs bloqués, pool épuisé, transaction inactive, horizon de VACUUM) ne s'applique.
  L'amendement le dira ;
- **coût** : une entrée dans la table des verrous et une connexion persistante par worker (+4 sur
  200 en production, visibles par l'alerte « connexions proches de `max_connections` », inscrites
  au budget) ;
- **contrainte de déploiement** : un PgBouncer en mode « transaction » est incompatible avec un
  verrou de session (la session serveur serait partagée). LIA n'en livre aucun ; la connexion de
  vie doit être directe, ce que l'amendement et le guide de déploiement diront.

## 7. Ce qui change dans l'ADR-378 — ce qui est perdu

- **Change** : « un arrêt inconnu va à la reprise » reste vrai ; la reprise devient automatique
  quand PostgreSQL atteste que la session du boot n'existe plus, pour les exécutions qui l'ont
  déclaré (`liveness_attested`). « Une mort n'est jamais déduite d'un délai » reste vrai : ce n'est
  pas un délai, c'est la fin d'une session attestée par le serveur. « Aucun balayage ne reprend sur
  l'âge » reste vrai : il n'y a pas de balayage.
- **Perdu** : la possibilité pour un opérateur d'examiner avant de libérer. Elle ne protégeait pas
  plus qu'aujourd'hui : la clôture opérateur ne réconcilie déjà aucune issue fournisseur, et les
  effets restent revendiqués dans leur registre (ADR-263).
- **Reste manuel** : une exécution sans attestation (lignes anciennes, Live, admises pendant une
  coupure de la connexion de vie ou par un boot en collision), un worker vivant mais bloqué, et
  l'examen des issues fournisseur non résolues.

## 8. Alternatives écartées

- **Âge du battement** : interdit par l'ADR-378, à raison ; un Pi saturé suffit à le tromper.
- **Verrou de fichier (`flock`) sur l'hôte** : aucun faux positif, mais limité à un seul hôte et à
  un seul espace de noms de fichiers ; un conteneur recréé ne voit plus les fichiers de l'ancien.
- **Attestation par le superviseur** (`python -m src.serve` ou le rechargeur d'uvicorn voient leurs
  enfants mourir) : vraie preuve, mais aucune après un SIGKILL du conteneur entier ou une coupure de
  courant, précisément les cas restants ; et le superviseur n'importe rien de `src` (garde AST).
- **Balayage périodique des lignes orphelines** : libère des comptes que personne ne demande, et
  multiplie les fenêtres de faux positif lors d'un redémarrage de PostgreSQL.

## 9. Tests (rouges d'abord)

1. **Deux processus** : un fils tient son verrou et une exécution `running` attestée ; `SIGKILL` ;
   le test admet un nouveau tour sur ce compte → l'ancienne ligne est `closed`/`interrupted`, les
   messages en attente retenus, la nouvelle admission obtenue. Sous Windows : `process.kill()`.
2. **Boot vivant** : même chose sans tuer le fils → `RunBusy`, aucune reprise.
3. **Faux positif** : fils vivant, `pg_terminate_backend` de sa session de vie → reprise ; l'écriture
   gardée suivante du fils lève `ExecutionRevoked`, son battement annule son corps, il reprend son
   verrou ; il n'a jamais cessé d'admettre.
4. **Concurrence** : deux admissions simultanées sur le compte orphelin → une seule reprise, une
   seule nouvelle exécution.
5. **Attestation** : admise par un worker qui tient son verrou, une exécution est attestée ;
   admise pendant une coupure, elle est faite, non attestée — décidé par le serveur dans la
   transaction d'admission, jamais un refus.
5 bis. **Retour entre les deux transactions** : le boot reprend son verrou entre les
   transactions 1 et 2 de la reprise → la reprise se termine, l'ancien propriétaire reste
   cloisonné, la ligne n'est jamais laissée `recovering`.
6. **Ligne non attestée** (`liveness_attested = false`) : jamais reprise automatiquement.
7. **Interface** : `GET /runs/active` rapporte inactive une exécution au boot mort, sans écrire.
8. **Verrous** : sur PostgreSQL réel, une session de vie au repos ne retarde pas `CREATE INDEX
   CONCURRENTLY` (avec son témoin) ; deux lectures simultanées d'un boot mort lisent toutes deux
   « mort » ; une garde AST refuse tout `pg_advisory_lock` bloquant dans le module de vie.
9. **Gardes** : budget de connexions (+1 connexion persistante par worker), ordre de démarrage et
   d'arrêt, couverture des métriques.

## 10. Livraison

- Migration Alembic : colonne `liveness_attested` (défaut `false`, aucune réécriture des lignes).
- `ConnectionBudget` : +1 connexion persistante et +1 en pointe par worker ; le plancher mémoire de
  PostgreSQL est remesuré (environ 7 Mo par backend, mesuré en production le 2026-09-12, soit
  environ 28 Mo pour 4 workers).
- Interrupteur `ORPHAN_WORK_RECOVERY_ENABLED` dans les gabarits et les quatre `.env` vivants.
  Coupé, le verrou est tout de même tenu et les lignes attestées, pour qu'une activation
  ultérieure couvre aussi les exécutions déjà en cours.
- Compteur `conversation_execution_orphans_recovered_total` lu par un panneau, et une alerte sur
  son augmentation : une reprise signifie qu'un worker est mort brutalement en tenant un tour.
- Amendement de l'ADR-378, runbook (le chemin opérateur devient le recours des lignes non
  attestées), une ligne dans `CLAUDE.md`.

## 11. Questions tranchées le 2026-12-04

1. Principe accepté : la fin de session attestée par PostgreSQL, plus le cloisonnement,
   remplacent l'attestation de l'opérateur pour les exécutions de graphe attestées (amendement de
   l'ADR-378).
2. Déclencheurs : admission et reset seulement, sans balayage.
3. Interrupteur `ORPHAN_WORK_RECOVERY_ENABLED` : livré allumé partout.
4. Alerte sur les reprises : oui (`ConversationExecutionOrphanRecovered`, avec son panneau ;
   renommée `OrphanWorkRecovered` par l'extension, section 12).

## 12. Extension du 2026-12-04 au soir — tout travail durable d'un boot mort

Demandée le soir même (« oui pour tout ») : la même preuve libère désormais les quatre autres
réservations qu'un boot tué net laissait à l'opérateur. Ce qui a changé par rapport aux sections
précédentes :

1. **Le détenteur ne touche plus sa connexion après la prise.** Il interroge le SERVEUR à chaque
   période, depuis le pool applicatif, sur sa propre clé ; une clé déclarée libre est reprise
   aussitôt ; une question restée sans réponse ne change rien. Avant, un `SELECT 1` dépassant une
   période invalidait la connexion : un gel de la boucle d'événements de plus de 5 s relâchait le
   verrou d'un worker vivant. Chaque étape (connexion comprise) est bornée par une période.
2. **Une seule porte juge une mort** (`dead_boots`), et seulement si le serveur atteste, dans la
   même transaction, le verrou du boot qui juge, et si son détenteur le tient sans perte depuis
   `WORKER_LIVENESS_SETTLE_PERIODS` périodes. Un redémarrage de PostgreSQL libère tous les verrous
   d'un coup ; sans ces deux conditions, la première demande après le redémarrage aurait libéré le
   travail de workers vivants. L'interrupteur, renommé `ORPHAN_WORK_RECOVERY_ENABLED`, y est lu.
3. **Chaque réservation est attestée à sa création** (migration `2185e268af17`) :
   `conversation_reservation_work`, `focus_executions`, `training_executions`,
   `account_file_writers`, `attachments.io_liveness_attested`, `rag_file_intents`.
4. **Qui en a besoin la libère**, avec la transition de l'opérateur, dans sa propre transaction,
   avant tout verrou de l'appelant, possédée malgré l'annulation et sans jamais lever
   (`recover_or_leave`) : départ, reset ou effacement pour Live (plus la capacité pleine) ; la
   requête suivante pour le coaching et l'entraînement (toute place morte si l'instance est
   pleine) ; l'effacement du compte et le nettoyage RAG pour les fichiers.
5. **Un compteur unique** `lia_orphan_work_recovered_total{work}` (vocabulaire `OrphanWork`,
   chaque membre exporté à zéro et compté quelque part, gardé), l'alerte `OrphanWorkRecovered`,
   le panneau par type.
6. **Résidu assumé** : des octets écrits sur disque hors de la base par un worker coupé de sa
   seule session de vie, au-delà de son temps de stabilisation, ne sont pas clôturés par la base.
   Jamais observé ; écrit dans l'ADR-378.

Preuves : `test_dead_boots_door.py`, `test_live_orphans.py`, `test_focus_orphans.py`,
`test_training_orphans.py`, `test_file_work_orphans.py`. Quatorze conditions de sûreté cassées
volontairement, chacune prise par son test ; le filtre d'attestation de Live, lu deux fois (à la
lecture des boots et à la fermeture), ne l'est qu'une fois les deux lectures retirées.
