# ADR-211 : un déploiement ne dérange pas la pile qui sert

**Statut** : ✅ IMPLEMENTED (2026-08-05)
**Contexte** : audit des logs de production API sur 7 jours (2026-07-29 → 2026-08-05)

## Contexte

Le déploiement reconstruisait le répertoire distant **en place** :

```sh
sudo rm -rf ~/lia/* ~/lia/.[!.]*   # puis transfert, build, up --force-recreate
```

Un bind mount est résolu vers un **inode** à la création du conteneur. Supprimer
le contenu du répertoire ne « remplace » donc pas les fichiers vus par les
conteneurs en cours : cela détruit les inodes sous leurs pieds.

**Observé en direct le 2026-08-05**, pendant un déploiement, sur le conteneur qui
servait les utilisateurs :

```
docker exec lia-api-prod ls /app/config           -> vide
docker exec lia-api-prod ls /app/docs/knowledge   -> vide
docker exec lia-api-prod ls /app/data/skills/system -> vide
```

alors que les répertoires hôtes étaient peuplés. Ils ne revenaient qu'au
`--force-recreate`, soit **une dizaine de minutes plus tard** : toute la durée du
build distant. Pendant cette fenêtre, les notifications push échouaient
(`firebase_init_failed`), la FAQ RAG ne répondait plus
(`system_rag_startup_error`) et les skills système disparaissaient — un service
dégradé silencieux à chaque déploiement, que rien ne reliait à la cause.

Le même `rm -rf` emportait aussi les **sauvegardes PostgreSQL** :
`POSTGRES_BACKUP_HOST_DIR` valait `./backups/postgres`, donc *dans* l'arborescence
remplacée. Constat le 2026-08-05 : répertoire vide, horodaté à l'heure exacte du
déploiement. Le sidecar ADR-109 produisait des dumps qu'aucune restauration
n'aurait pu utiliser — rétention réelle nulle, sans que rien ne le signale.

## Décision

**Le déploiement ne touche jamais le répertoire vivant tant que la nouvelle
version n'est pas prête.**

1. Le bundle est déposé dans un répertoire de **staging** (`~/lia.staging`), qui
   n'est monté par aucun conteneur. Le wipe, le transfert et le durcissement des
   permissions y opèrent ; le répertoire vivant est intact pendant tout le build.
2. La bascule finale se fait par **renommage** (`mv`), pas par copie ni
   suppression. Un rename **préserve l'inode** : les conteneurs encore en vie
   gardent des montages valides jusqu'à leur recréation délibérée, juste après.
   Le shell qui exécute `deploy.sh` conserve également son descripteur ouvert,
   pour la même raison.
3. Les deux générations précédentes sont conservées (`~/lia.prev.<horodatage>`)
   pour un retour arrière manuel ; au-delà elles sont purgées, sinon le disque de
   la carte SD se remplit en silence.
4. Une exécution **hors pipeline** (relance manuelle depuis `~/lia`) détecte
   l'absence de staging et enchaîne sans erreur : échouer là priverait
   l'exploitant de la relance la plus simple, au pire moment.
5. **Les sauvegardes vivent hors de l'arborescence déployée**
   (`../lia-data/postgres-backups`). Un dump qu'un déploiement peut atteindre
   n'est pas un dump. Le `.env` de l'exploitant pouvant écraser ce défaut,
   `deploy.sh` avertit explicitement lorsque la valeur configurée est interne.

## Conséquences

- Plus de fenêtre de service dégradé : le conteneur en place conserve ses
  montages pendant les ~10 minutes de build, la bascule dure quelques
  millisecondes.
- La reprise après sinistre redevient réelle : les dumps survivent aux
  déploiements.
- Coût disque : staging + deux générations précédentes coexistent avec le
  répertoire vivant. Borné et purgé, contrairement à l'accumulation silencieuse
  qu'aurait produite une rétention illimitée.

## Preuves

- `apps/api/tests/unit/test_backup_dir_outside_deploy_guard.py` — le défaut de
  `POSTGRES_BACKUP_HOST_DIR` doit s'échapper de l'arborescence déployée, dans le
  compose **et** dans les gabarits que les exploitants recopient.
- `scripts/deploy/deploy-prod.Tests.ps1` (Describe « keeps the live directory
  intact during the build ») — le wipe ne vise jamais le répertoire vivant, la
  bascule utilise `mv` avec des chemins **dérivés** (donc valables pour tout
  `-RemoteDir`), elle se place après le build et avant le `up`, et une exécution
  hors staging reste sans effet.
- 59 tests Pester verts, dont la fixture corrigée pour porter `apps/api/locales`.

## Écartés

- **Conserver le `rm -rf` en accélérant le build** : traite la durée, pas la
  cause — le service resterait dégradé, seulement moins longtemps.
- **Monter les répertoires en lecture seule depuis une image** : supprimerait la
  possibilité de corriger un fichier de connaissance sans reconstruire.
- **Sauvegardes dans un volume nommé** : les rend moins accessibles à la
  synchronisation hors site prévue (ADR-109, phase 2).

## Amendement 2026-11-25 — les collecteurs sont recréés en dernier

**Mesuré.** Entre le 15/11 et le 24/11, les 33 déploiements qui ont atteint l'étape 7 ont tous
tué Alloy (`lia-promtail-prod`) au bout des 10 s par défaut ; Tempo l'a été 16 fois. Le journal
du démon Docker nomme chaque conteneur tué par son identifiant, rattaché à son nom par le fichier
de positions d'Alloy (830 identifiants, aucun conflit). Cause : `up -d --force-recreate --wait`
recrée dans l'ordre des dépendances, donc Loki (arrêté, nouveau conteneur créé mais pas démarré)
AVANT d'arrêter Alloy, qui dépend de lui ; Alloy tente alors d'envoyer son dernier lot à un Loki
absent et dépasse le délai. Le 24/11 : Alloy tué à 02:38:42, nouveau Loki démarré à 02:38:43. Ce
qui se perdait : le lot en attente de tous les conteneurs, et les dernières lignes des anciens
conteneurs (l'API s'arrête juste après), c'est-à-dire la fenêtre d'un incident de déploiement.

**Reproduit** avec les mêmes images et les mêmes réglages client, sur un réseau privé : Loki actif,
arrêt en 0,48 s ; Loki arrêté d'abord, 11,1 s puis code 137 ; Loki arrêté et 30 s de grâce, 15,5 s,
code 0, mais le lot perdu ; Alloy maintenu pendant la recréation de Loki puis arrêté en dernier,
0,41 s, code 0, et 406 lignes sur 406 livrées sans trou. Allonger le délai ne sauve rien tant que
le destinataire est absent : l'ordre est la correction.

**Décision.** L'étape 7 et le retour arrière recréent la pile d'UNE façon,
`recreate_services_collectors_last` (`scripts/deploy/lib/deploy_readiness_gate.sh`) : tous les
services des profils actifs (`docker compose config --services`, mesuré égal aux 19 services en
service) sauf les collecteurs, puis les collecteurs avec `--no-deps`. La liste des collecteurs
(`DEPLOY_COLLECTOR_SERVICES`, `promtail` aujourd'hui) est tenue par
`test_deploy_collectors_last_guard.py` contre le compose de production. La bibliothèque devient
obligatoire (refus avant la construction) et le repli de lecture de `/ready` écrit en dur dans
`deploy.sh`, devenu inatteignable, est retiré. `stop_grace_period: 20s` pour Alloy : sans Loki
(un redémarrage manuel), il renonce proprement à 15,5 s, positions enregistrées.

**Tempo, tué 16 fois sur 33, l'est par le même mécanisme, prouvé de la même façon.** Son
`metrics_generator` envoie à Prometheus (`remote_write`), que compose arrête en même temps que
lui. Reproduit avec les mêmes images et de vraies traces OTLP : Prometheus actif, arrêt en 5,5 s,
code 0 ; Prometheus arrêté d'abord, 10,8 s puis code 137 (dernières lignes : `closing WAL`,
`Stopping remote storage...`) ; Prometheus arrêté et 30 s de grâce, 30,5 s puis code 137 encore.
Tempo rejoint donc les collecteurs (`DEPLOY_COLLECTOR_SERVICES=promtail tempo`) : il reçoit aussi
les dernières traces de l'ancienne API. `stop_grace_period: 30s` : son arrêt normal prend déjà
5,5 s sur un poste de développement, et le Pi est plus lent. Ce qui dépend d'un collecteur passe
en dernier lui aussi (`grafana`, qui dépend de `tempo`) : listé dans la première vague, il y
entraînerait un collecteur dont la configuration a changé, recréé alors comme sa dépendance ; la
garde tient cette fermeture contre le compose de production.
