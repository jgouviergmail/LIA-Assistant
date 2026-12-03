# Panneau de diagnostic — simulations et décision de transport

Date : 2026-11-30. Statut : **conception validée pour entrer en TDD, produit non implémenté**.
Travail inline ; aucun sous-agent, aucune opération Git, aucun code métier modifié.

Documents : [analyse](2026-11-30-debug-panel-analysis.md), [plan](2026-11-30-debug-panel-plan.md),
[journal](2026-11-30-debug-panel-evidence.md).

## 1. Réserves examinées et décisions

| Réserve | Expérience / observation | Décision |
|---|---|---|
| Réutilisation du bus de caches supposée gratuite | Le vrai handler attend ses reloaders ; la couture expérimentale conserve leurs appels et logs. Un observateur lent ne doit jamais être attendu par cette branche. | Bus partagé réservé à un réveil typé minimal, avant le filtre PID. Canal diagnostique propre ensuite. |
| Coût d'un index relu à chaque renouvellement | Comparaison équitable : snapshot global en une commande Lua, lecture ciblée en une commande aussi. Coût quadratique en fiches pour le premier. | Snapshot borné au bootstrap/à la fermeture ; renouvellement ciblé. |
| Comment réveiller un nouveau worker sans tâche permanente ? | Trois processus OS distincts ; le troisième démarre pendant une observation puis rejoint sur le renouvellement visible suivant. | Réveil global coalescé par les demandes déjà actives ; aucun coordinateur périodique. |
| Course dernier viewer / nouvelle ouverture | Nouvelle ouverture après la dernière lecture vide, mais avant la fin du cleanup. | État `closing` et réveil mémorisé ; réabonnement après fermeture de l'ancien propriétaire. |
| Réponse Redis tardive | Lecture obtenue avant expiration mais rendue après son TTL ; simulation de sauts de l'heure locale. | Deadline monotone ancrée **avant** l'I/O ; version identique non prolongée. |
| Fermeture et renouvellement concurrents | Six ordres exhaustifs du triplet close/renew2/renew3, 50 courses réelles, 1 440 transitions générées. | Fermeture terminale, mutation atomique sous propriétaire/jeton/portée. Expiration non renouvelable. |
| Reconnexion et ancienne fermeture | Nouvelle identité distincte ; double attachement refusé. | Un viewer correspond à une connexion ; nouvelle identité à la reconnexion, continuité UI par identité des événements. |
| Réservations sans lecteur | Aucun événement autorisé en `pending`, mais capacité déjà consommée. | Compter les réservations ; TTL, plafond et limitation de création. |
| Capture d'une référence mutable | La source change après sa mise en file ; le snapshot doit garder les faits de l'instant. | Copie bornée et immuable avant de rendre la main ; aucune fabrique si masqué ou saturé. |
| Queue logique bornée mais mémoire non mesurée | Mesures `MEMORY USAGE`, renouvellement des TTL, churn de 50 ouvertures/fermetures. | Plafonds en nombre et octets, fermeture supprimant les payloads ; distinguer payload et allocation Redis. |
| Subscriber qui se reconnecte en arrière-plan | Connexion Pub/Sub réellement tuée sur Redis ; aucun redémarrage sans réveil. | Client diagnostique possédé, reprise automatique désactivée, fermeture/jonction complète. |
| Tests verts incapables de déceler une violation | Sept alternatives volontairement fautives déclenchent leur oracle. | Conserver ces contre-épreuves dans les futurs tests, en les portant sur les vraies frontières. |

Le choix ne reste pas à départager au développement. Les primitives nécessaires sont déjà dans
la pile installée. Aucun appel de modèle, embedding, outil ou fournisseur n'est ajouté par le
protocole. La plateforme sans clé personnelle suit exactement la même observation : les quotas
et les registres métier restent leurs autorités, lus sans les recalculer.

## 2. Alternatives et raison du choix

| Alternative | Inactivité masquée | Information disponible | Coût / verdict |
|---|---|---|---|
| Collecter toujours, masquer le rendu | Ne satisfait pas la demande | Détails continus | Rejetée. |
| Un booléen dans la requête chat | Ne suit pas les changements en cours de tour | Seulement les requêtes initiées avec le booléen | Rejetée. |
| Lire uniquement les archives métier | Satisfait la lecture à la demande | Les détails non archivés sont irrécupérables | Conservée comme lecture historique, insuffisante seule. |
| Un subscriber debug permanent | Un abonnement diagnostique subsiste | Réveil simple | Rejetée. |
| Bus cache et snapshot global par heartbeat | Peut s'endormir, mais multiplie les rechargements | Présences à jour | Rejetée pour le coût et le couplage aux reloaders. |
| Réveil borné + canal propre temporaire | Aucun subscriber/polling debug au repos | Observation réelle, trous déclarés | Retenue ; coût de contrôle ciblé et propriétaires explicites. |

On ne crée pas un nouveau bus générique. Le subscriber de caches existant reconnaît une seule
enveloppe supplémentaire et programme le propriétaire diagnostique. Le registre de caches et
sa sémantique restent intacts. Le contrôle ultérieur ne partage pas sa file de rechargement.

Un reloader métier déjà bloqué peut retarder le **premier réveil**. Le diagnostic reste alors
`connecting`, puis annonce une couverture partielle ou indisponible. Il ne suspend pas le chat,
ne prétend pas avoir vu les événements manqués et ne parallélise pas les reloaders pour les voir.
Cette limite est une dégradation spécifiée, pas une décision technique non résolue.

## 3. Environnement et portée des preuves

Expériences temporaires dans `.tmp/debug-panel-analysis-20261130/`, sans import du produit dans
le prototype de protocole. Les trois sondes de couture importent le vrai handler de caches et
compilent **en mémoire** une variante avec la branche de réveil ; aucun fichier applicatif n'est écrit.

- Redis réel : image et digest de la [composition du dépôt](../../../infrastructure/docker/compose.services.yml),
  conteneur dédié `lia-debug-observation-proof-20261130`, écoute locale `127.0.0.1:44657`, base 15.
- Aucun volume ni donnée LIA ; préfixes `lia:debug:probe:<UUID>` ; nettoyage exclusivement par
  préfixe. Persistance désactivée, mémoire du conteneur bornée, Redis en `noeviction`.
- Processus Python séparés créés et joints par le test ; stderr vérifié vide et retour à zéro.
  Ils reproduisent le propriétaire du contrôle, **pas** des workers FastAPI/LangGraph.
- Les erreurs de ressource, coroutine et exception non récupérée font échouer les tests de protocole.
- Aucun PostgreSQL, navigateur, fournisseur payant, déploiement ou changement de configuration permanente.

Le premier lancement des tests dans le sandbox a échoué avant les tests : 24 erreurs de
connexion au serveur local. Le même scénario avec l'accès local nécessaire est passé. Ce n'est
ni un échec du protocole ni un résultat masqué par un mock. Les tests de panne du protocole ont
ensuite réellement coupé une connexion Pub/Sub du Redis jetable.

## 4. Résultats fonctionnels

Dernier passage : **51 tests, exit 0, 6,51 s**. Les identités et jetons sont synthétiques.

| Groupe | Cas réellement exécutés |
|---|---|
| Autorité | Réservation inactive ; mauvais propriétaire, jeton et portée ; capacité compte/instance ; capacité réservée ; second attachement refusé. |
| Cycle de vie | Expiration, renouvellement dupliqué, close puis nouvelle identité, fermeture répétée, annulation pendant bootstrap ; état terminal du propriétaire interdisant le réveil après shutdown. |
| Ordres et concurrence | Six permutations du triplet fermeture/deux renouvellements ; 50 courses close/renew ; 50 courses close/publication ; 120 traces de 12 opérations comparées à un modèle terminal indépendant, graine `20261130`. |
| Transport | Souscription avant snapshot ; événement pendant bootstrap ; réveil pendant le cleanup ; contrôle ancien ou dupliqué ; premier/dernier viewer ; réveils coalescés. |
| Distribution | Deux puis trois processus réellement séparés ; arrivée d'un processus pendant une présence ; extinction complète puis réouverture ; commandes diagnostiques stables après extinction. Connexions nommées des pools diagnostiques absentes dans `CLIENT LIST` au repos, présentes pendant l'observation. |
| Pannes | Révocation perdue, expiration locale, réponse plus lente que son TTL, sauts d'heure locale, JSON de contrôle malformé, exception Redis injectée et connexion Redis réellement tuée. |
| Publication | Absence de lease actif, mauvais scope, identité stable de retry, producteurs distincts, watermark, limites octets/nombre/producteurs. |
| Mémoire | Mutation de la source après capture, file pleine, cycle, objet hostile, entier énorme, nombre non fini, UTF-8 dépassant la borne, maintien du buffer actif et suppression au close, churn. |

Deux derniers oracles ont d'abord échoué sur le prototype : recréation d'une tâche après l'arrêt
définitif du propriétaire et propagation d'une `RuntimeError` du projecteur vers son appelant.
Résultat rouge : **exit 1, deux échecs, 0,42 s**, causes attendues. Corrections uniquement dans
le laboratoire : état terminal `disposed` avant annulation, garde sur réveil/capture, confinement
des exceptions ordinaires à la frontière d'observation. Le repassage complet est le résultat de
51 tests ci-dessus. Il ne s'agit pas de défauts attribués au produit LIA existant.

Le handler de caches a été éprouvé séparément : **3 nouvelles sondes + 8 sondes de
caractérisation rejouées, exit 0, 11 réussites, 0,92 s**. La couture conserve les appels et logs
du handler original sur les messages valides, invalides, inconnus, locaux et les reloaders en
échec. Mille réveils coalescés créent une seule tâche lente ; l'invalidation suivante termine
sans attendre cette tâche. Le cas réciproque confirme qu'un cache lent retarde le réveil initial.

### Contre-épreuves

Sept fautes distinctes sont détectées : appeler la fabrique masquée ; ancrer le TTL à la réception
tardive ; conserver l'alias mutable ; retirer le contrôle de publication après close ; autoriser
la résurrection par renew ; retirer la déduplication ; attendre le diagnostic depuis le bus.
Les assertions attendues échouent sous ces variantes et passent avec les garanties rétablies.
Ces mutations ne sont jamais appliquées au produit. Cela prouve la sensibilité de ces oracles,
pas une couverture de mutation exhaustive de LIA.

## 5. Comparaison des renouvellements

Pour une vague d'un renouvellement par viewer, quatre lecteurs logiques lisent les mêmes
données. **Chaque stratégie fait le même nombre de commandes réseau** : le snapshot global
est lui aussi une seule commande Lua atomique. Trois répétitions ; médiane locale, temps de
lecture et décodage compris. Les trois processus du test précédent constituent une expérience
distincte : ce tableau n'est pas présenté comme un test de charge à quatre processus.

| Viewers | Commandes, chaque stratégie | Fiches global / ciblé | Octets réponse global / ciblé | Médiane globale / ciblée, ms |
|---:|---:|---:|---:|---:|
| 1 | 4 | 4 / 4 | 436 / 384 | 1,784 / 1,629 |
| 8 | 32 | 256 / 32 | 27 680 / 3 072 | 18,520 / 16,456 |
| 32 | 128 | 4 096 / 128 | 445 312 / 12 288 | 111,887 / 91,873 |
| 128 | 512 | 65 536 / 512 | 7 198 208 / 49 504 | 800,462 / 231,249 |

Pour V viewers et W workers, les fiches relues par vague sont `W × V²` contre `W × V`.
Les octets dépendent aussi de la forme de la réponse ; ne pas appeler le ratio temporel un gain
garanti de l'application. La reconstitution locale de l'index de portées reste bornée par le
nombre de présences ; le point d'observation métier effectue un lookup, jamais un scan de viewers.
L'expérience à 128 viewers est un stress du contrôle, pas le plafond proposé à livrer.
Le tableau mesure les lectures et leur décodage, pas tous les coûts du récepteur : il n'autorise
pas à qualifier le protocole entier de linéaire. L'index local est petit et borné ; sa maintenance
et l'équité du drain seront également mesurées avec les producteurs réels au lot de qualification.

## 6. Capture et mémoire

Cinq séries de 20 000 appels par état ; projection synthétique de quelques champs et 20 valeurs,
copie bornée, sérialisation JSON, aucun réseau. Temps par appel médian des séries :

| État | Appels de fabrique / 100 000 essais | Commandes Redis | Temps local indicatif |
|---|---:|---:|---:|
| Masqué | 0 | 0 | 0,170 µs |
| Visible | 100 000 | 0 | 13,803 µs |
| File pleine | 0 | 0 | 0,295 µs |
| Autre portée | 0 | 0 | 0,173 µs |

La garantie est l'absence de fabrique/I/O masqué ; ce tableau ne prétend pas qu'une branche
machine coûte zéro, ni que la future projection complète aura ces temps. Les limites de
parcours ont aussi été testées sur un million de caractères, une liste de cent mille éléments,
un cycle et un objet dont `repr` échoue. La copie visite au plus le budget de nœuds, puis refuse
une sortie trop grosse. Cette fonction de laboratoire n'est pas un nettoyeur de secrets :
l'allowlist de champs et les permissions doivent agir **avant** la projection.

Un buffer plafonné à 64 Kio conserve exactement 64 événements de 1 Kio après 100, 1 000 puis
3 000 publications. Allocation Redis du stream et des deux compteurs : 91 384 octets aux trois
points de la dernière mesure. La mémoire n'augmente pas avec tout l'historique dans ce corpus.

Stress simultané : **32 buffers de 1 Mio**, 33 publications de 32 Kio chacun pour éprouver
l'éviction. Streams alloués : **42 482 348 octets**, environ 40,5 Mio. Mémoire Redis totale :
1 883 120 octets avant, 43 992 152 au pic, 1 934 040 après close. Les buffers sont supprimés ;
les petits tombstones ont encore leur TTL à cette dernière mesure, puis sont nettoyés.

Décision : remplacer la proposition initiale de 128 viewers par 32 ; limiter séparément le
nombre d'événements et les octets, la file locale **par worker**, les producteurs, les réservations
et le rythme de création. Un plafond de payload n'est jamais présenté comme un plafond de RAM.
Le dimensionnement réel d'une instance devra inclure ses services métier et son nombre de workers.

## 7. Contrat opérationnel à implémenter

Les valeurs ci-dessous sont des **paramètres proposés**, pas une description des réglages actuels.
Elles seront centralisées, publiées et vérifiées, sans modifier les plafonds métier existants.

| Paramètre | Choix initial / raison |
|---|---|
| Présence / renouvellement | 15 s / 5 s ; fermeture locale immédiate, borne distante par expiration. Retard réseau refusé, pas de prolongation par réception tardive. |
| Réveil | Chaque passage 0→1 ; hors de ces ouvertures, au plus un par fenêtre globale de 5 s, déclenché par un renouvellement visible. |
| Admission | 4 viewers par compte, 32 par instance, réservations incluses ; créations proposées à 2/s par compte et 8/s globalement, bursts de même taille. Refuser avant toute capture ; fermeture jamais différée par ce quota d'ouverture. |
| Événement / buffer Redis | 32 Kio ; 1 000 événements et 1 Mio par observation ; plus petite limite gagnante, coupure exacte. |
| File worker | 256 événements / 1 Mio au total ; files de portées équitablement drainées, jamais attente dans le producteur. |
| Projection | 256 nœuds, profondeur 8, au plus 4 096 caractères par chaîne, sortie finale 32 Kio ; limites de sécurité, pas promesse d'afficher tout contenu. |
| Déduplication | 64 producteurs au plus par observation ; UUID de processus/producteur et séquence monotone bornée, un drain FIFO par producteur. Une lacune est annoncée. |
| Réseau diagnostique | Pool propre : quatre commandes courtes simultanées et un Pub/Sub par worker ; pool séparé de lecteurs SSE borné au plafond d'observations. Connexion/commandes courtes : 500 ms ; lecture bloquante proposée de 1 s, socket 1,5 s ; aucun retry automatique. Pas de connexion diagnostique gardée au repos. |
| Conservation | Buffer supprimé au close, TTL à l'expiration ; renouvellement prolongeant les clés actives. Historique local 20 runs / 1 Mio, accessible uniquement visible. |

Ces valeurs constituent une configuration de départ exécutable, ajustable uniquement par des
mesures et publiée avec les limites. Le pool court à cinq connexions et les délais de 500 ms ont
servi aux essais de propriété du pool ; les lecteurs HTTP/SSE et les rate limits sont à qualifier
dans leur lot, avec les primitives existantes. Au plafond proposé, le diagnostic ouvre au plus
32 lecteurs SSE au total plus cinq connexions par worker actif ; le pool métier n'est pas consommé.
Aucune valeur n'est déduite d'un quota LLM. Ce n'est pas une configuration universelle optimale
pour chaque installation auto-hébergée : réduire les maxima reste possible et doit rester annoncé.

Le compte, la discussion/révision et le droit de voir un script proviennent des portes canoniques.
Une révocation invalide la publication ; sans notification, la lease expire. L'identité de viewer
est émise par le serveur ; un POST rejoué ne recrée pas une ancienne identité active. Au retour
d'une réponse devenue obsolète, le front ferme la réservation reçue et n'attache aucun flux.

La publication vérifie atomiquement la présence. La capture locale qui avait déjà commencé
pendant la propagation d'un close ne publie pas après sa révocation. Sous partition réseau,
l'arrêt distant n'est pas physiquement simultané à la fermeture locale ; le dossier publie
cette borne plutôt que de promettre une impossibilité.

## 8. Reproduction locale et limites

Les scripts temporaires existent sur ce workspace ; ils ne sont pas un nouveau module de
production ni un gate CI distribué. Un clone devra reprendre les oracles dans les suites du plan.
Le Redis jetable doit être lancé avec la même image épinglée, un port local connu, sans volume,
et sa configuration de persistance vérifiée avant les essais. Le port est volontairement refusé
par les fixtures s'il ne correspond pas à la cible de laboratoire.

Depuis la racine, sur ce Redis dédié :

```powershell
$env:DEBUG_PROBE_REDIS_URL = 'redis://127.0.0.1:44657/15'
.\apps\api\.venv\Scripts\python.exe -m pytest -c .tmp/debug-panel-analysis-20261130/transport/pytest.ini .tmp/debug-panel-analysis-20261130/transport/test_protocol.py .tmp/debug-panel-analysis-20261130/transport/test_adversarial.py .tmp/debug-panel-analysis-20261130/transport/test_bounds_mutations.py -q --tb=short
.\apps\api\.venv\Scripts\python.exe .tmp/debug-panel-analysis-20261130/transport/measure.py
.\apps\api\.venv\Scripts\python.exe .tmp/debug-panel-analysis-20261130/transport/measure_capacity.py
```

Depuis `apps/api`, pour la couture et la contre-caractérisation :

```powershell
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml -p tests.conftest ../../.tmp/debug-panel-analysis-20261130/test_bus_seam.py ../../.tmp/debug-panel-analysis-20261130/test_backend_probes.py --no-cov -o addopts= -o log_cli=false -q --tb=short
```

Sorties locales : `transport/final-protocol-tests.log`, `transport/measurements.json`,
`transport/capacity.json` et `bus-seam-tests.log`. Le journal atteste le nettoyage du conteneur.

Restent des **critères de qualification de l'implémentation**, pas des choix de conception laissés
ouverts : authentification réelle HTTP, révocation de droits, reset concurrent et nouvelles routes ;
parité prompts/outils/extractions/coûts sur les deux moteurs et MCP ; vrais commits PostgreSQL ;
cycle React/StrictMode, storage, SSE et callbacks tardifs ; quotas des pools, équité et saturation
avec tout le runtime ; clavier, mobile, six langues, trois navigateurs et appareils physiques.
Les lots du plan placent ces oracles avant les modifications qu'ils protègent.

La solution retenue est générique et son coût structurel est mieux établi que celui des alternatives
évaluées. Une certification de fiabilité du produit ou une optimalité absolue avant son implémentation
serait infondée. Aucune réserve architecturale identifiée ne bloque désormais le démarrage du TDD.
