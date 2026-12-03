# News — fermeture des trois arbitrages

Date : 1er décembre 2026. **Décisions de conception arrêtées avant implémentation.** L'exécution ultérieure et ses preuves sont suivies dans le [journal d'implémentation](2026-12-01-news-implementation-evidence.md).

Ce complément ferme les réserves exprimées sur le financement, la disponibilité sous quota et la simplicité. L'[analyse](2026-11-30-news-analysis.md), le [plan TDD](2026-11-30-news-implementation-plan.md) et la [validation](2026-11-30-news-validation.md) sont réalignés sur ces décisions. Les expériences SQL/Python archivées ici sont des modèles de validation isolés ; elles ne sont importées par aucune application.

## D1 — Une dépense IA a un compte bénéficiaire déterminé

**Décision : aucune traduction ni sortie IA News partagée entre comptes dans ce périmètre.** Les lectures et représentations publiques admissibles du catalogue restent mutualisables sans modèle. Une traduction est réutilisée par le même compte, pour la même révision/langue/politique, sur tous ses appareils et toutes les surfaces News. Son auteur comptable est immuable dès l'admission. Une lecture du résultat n'engendre aucune nouvelle facture.

Cette décision remplace le financement par « le premier demandeur admis ». Elle vaut aussi pour les métadonnées et pour les copies conservées. Elle ne modifie pas les règles existantes du cache fournisseur : une réduction effectivement déclarée par le fournisseur est comptée, jamais présumée.

| Option confrontée | Avantage | Coût / limite | Verdict |
|---|---|---|---|
| Premier compte paie, résultat partagé | Minimum de générations pour des demandes identiques | Le montant personnel dépend de l'ordre d'arrivée ; un lecteur bénéficie du quota d'un autre | Abandonnée |
| Financement collectif par l'instance | Économise les traductions communes et ne choisit pas un payeur arbitraire | Exige un service éditorial réellement commun, une politique d'admission distincte des demandes personnelles et une nouvelle dérogation motivée à l'attribution par bénéficiaire | Non retenue pour le flux personnel demandé |
| Répartition du prix entre lecteurs | Recherche d'équité financière | Les lecteurs futurs sont inconnus ; répartition rétroactive et comptabilité multi-comptes absentes des portes actuelles | Écartée |
| Résultat et dépense par compte | Identité, quota, suppression, reçus et contexte concordants ; aucune facture arbitraire | Deux comptes peuvent financer deux traductions identiques | **Retenue**, compromis explicite de simplicité et de traçabilité |

### Preuves de compatibilité et de limite

- [cost_bearers.py](../../../apps/api/src/domains/usage_limits/cost_bearers.py) attribue au compte bénéficiaire les appels sur clé d'instance ; [usage_guard.py](../../../apps/api/src/infrastructure/llm/usage_guard.py) résout un seul propriétaire, puis vérifie compte et instance.
- [instance_spend.py](../../../apps/api/src/domains/usage_limits/instance_spend.py) existe réellement. Il sert aux actes sans compte bénéficiaire, notamment contenus de catalogue et broadcasts ; il ne constitue pas un compteur collectif à substituer implicitement au quota d'une demande personnelle. L'option collective est donc possible comme autre produit, pas nécessaire à News.
- La simulation permute l'arrivée de trois comptes : **six ordres donnent trois répartitions différentes** avec « premier payeur », **une seule** avec attribution personnelle. Une requête identique répétée par le même compte demeure idempotente ; la même clé textuelle chez un autre compte est distincte, prouvé sur PostgreSQL.
- Le surcoût maximal sur un texte identique demandé par `k` comptes est `k` traductions au lieu d'une ; il n'est pas caché. Exemple synthétique : 100 notices à 0,106 € par compte donnent 2,12 € pour 20 comptes, contre 0,106 € avec financement commun. Ce n'est pas le coût minimal absolu. Les avantages retenus sont les quotas personnels cohérents, l'absence de subvention aléatoire et un seul chemin comptable.

La clé de résultat comprend donc **compte + référence immuable + langue + politique de publication** ; la clé logique de travail ajoute fonction, options et identité d'une éventuelle régénération explicite. Le modèle est capturé par l'admission gagnante, pas dans la clé de dédoublonnage d'un travail en cours : changer l'override ne doit pas faire payer deux fois deux onglets. Le modèle utilisé est conservé comme provenance, sans invalider à lui seul un résultat déjà valide. Ni un hash public ni un cache Redis global ne doit franchir cette portée.

La pause d'un abonnement du catalogue ne met pas en pause la source pour ses autres abonnés. Le retrait d'une source technique globale est une opération distincte, réservée à sa politique de catalogue. Ces deux niveaux de génération sont séparés.

## D2 — Le fond ne peut pas prendre tout le budget de lecture

**Décision : trois classes de travail, sous les mêmes plafonds News par compte et par instance.**

| Classe | Contenu | Admission maximale |
|---|---|---|
| Interactive | Ouverture/traduction demandée, préparation d'une page demandée, aides manuelles | Tout solde restant de l'enveloppe News et des plafonds globaux |
| Automatique nécessaire | Préparation des titres/extraits, sans demande d'ouverture | Au plus 50 % de l'enveloppe News |
| Automatique facultative | Digest, regroupement et classement IA activés | Au plus 10 % de l'enveloppe News, **inclus dans les 50 % précédents**, pas ajoutés |

Les mêmes deux fractions sont appliquées au compte et à l'instance. Elles bornent **consommé + réservé**, pas seulement les factures terminées. Le disponible interactif peut emprunter tout le disponible automatique ; le fond ne peut pas emprunter la part protégée. Il s'agit d'un plafond d'engagement automatique, pas d'argent débité ou immobilisé pour un utilisateur absent.

Le choix de moitié donne une règle compréhensible et, dans les trois profils éprouvés ci-dessous, garde une première page tout en augmentant les corps lisibles aux tarifs contraints. Le dixième évite qu'un digest/classement facultatif absorbe la préparation nécessaire. Ces proportions sont des valeurs initiales explicites, pas un optimum universel déduit de trois tarifs ; L0/L11 les calibrent sur le corpus réel sans changer la règle d'attribution ou de priorité.

Cette protection n'empêche pas la personne d'épuiser volontairement son budget par des lectures/aides manuelles. Elle ne prétend pas réserver des euros dans les autres fonctionnalités de LIA. Le guard global est lu avant chaque appel, y compris si News avait réservé ses propres fonds : un autre domaine peut rendre un travail News différé. La réservation universelle de tous les domaines n'est pas ajoutée dans ce projet.

### Disponibilité concrète

1. Aucun GET du flux ou du dashboard n'envoie de modèle. Il sert les traductions prêtes et dit combien de textes attendent.
2. Une activation prépare d'abord une première page, puis la collecte récente. Un passage prend **au plus un lot par compte avant de revenir à ce compte**, avec ordre `last_served_at`, puis identifiant. Les rejets sont temporisés ; ils ne brûlent pas toute la boucle. Un lot ne contient jamais plusieurs comptes.
3. La queue persistée n'est pas une copie de tous les articles en attente : au plus un travail automatique en attente/exécution par compte et fonction. Les articles non préparés sont un état dérivé du corpus ; leurs corrections et les versions de réglages remplacent la sélection future. Le corpus a sa rétention, les jobs terminés leur politique de conservation. Une saturation ne crée pas une file croissant chaque tick.
4. Les demandes interactives passent avant le fond, avec tour de rôle entre comptes prêts. Un compte ne dispose que d'un appel modèle actif ; la limite d'instance s'applique entre workers. La priorité s'exerce entre appels, sans interrompre une génération déjà envoyée.
5. Pour lire un corps long, le texte est d'abord extrait sans LLM, le plan couvre tous ses blocs, puis **l'ensemble des appels nécessaires est admis avant le premier envoi**. Si l'enveloppe ne le permet pas, le refus est immédiat et chiffrable ; aucune demi-traduction payée n'est présentée comme une lecture complète.
6. La recherche et les sujets annoncent leur couverture traduite. Un résultat vide ne signifie pas que les textes encore en attente ont été recherchés. Une action explicite peut préparer la page récente sous la classe interactive ; le dashboard reste passif.

Les limites initiales 0,25 €/compte/jour et 5 €/instance News/jour restent des **valeurs de départ**, non une promesse de volume. Le coût affiché et l'admission utilisent le modèle, le plafond de sortie, les tarifs et le taux effectifs de l'instance. Un plafond inférieur au coût d'une seule lecture est signalé comme configuration insuffisante, pas comme une attente sans fin. Aucun fournisseur moins cher n'est choisi en secret.

### Simulation comparée, avec des plafonds de sortie distincts des factures

Hypothèses **synthétiques** : 200 notices nouvelles, lot de 20 ; entrée d'un lot 3 200 tokens, sortie plafonnée à 4 096 et usage simulé 3 600 ; corps 2 500 tokens d'entrée, sortie plafonnée à 4 096 et usage simulé 2 000. Réservation avec marge de 25 %, cache sans majoration dans cette simulation. Budget personnel 0,25 €. Dix ouvertures de corps demandées après la préparation automatique.

| Tarifs d'entrée/sortie, €/million (paramètres de sensibilité) | Politique | Notices prêtes | Corps prêts | Dépense simulée |
|---|---|---:|---:|---:|
| 0,1 / 0,4 | Sans protection | 200 | 10 | 0,02810 € |
| 0,1 / 0,4 | Protection retenue | 200 | 10 | 0,02810 € |
| 1 / 5 | Sans protection | 200 | 1 | 0,22450 € |
| 1 / 5 | Protection retenue | 100 | 10 | 0,23100 € |
| 3 / 15 | Sans protection | 60 | 0 | 0,19080 € |
| 3 / 15 | Protection retenue | 20 | 3 | 0,17610 € |

Ces nombres ne sont ni des prix actuels de fournisseur ni une garantie de qualité. Ils établissent l'effet de la politique à charge contrôlée : la réservation conservatrice peut refuser un appel même si sa facture moyenne aurait tenu ; c'est voulu. Les notices non préparées restent visibles par leur état/compteur et accessibles à une demande explicite ; leur texte original n'est pas affiché en remplacement.

**Équité entre comptes :** cent comptes attendent chacun dix lots de notices, même tarif intermédiaire, budget automatique d'instance de 2,50 €. La même dépense de **2,4804 €**, pour 117 lots, donne une première page à **12 comptes en FIFO par compte**, contre **100 comptes avec le tour de rôle**. Dans ce scénario précis, le solde de l'enveloppe d'instance de 5 € permet ensuite un corps par compte. À mille comptes, avec ce plafond inchangé, on ne promet pas ce niveau de service : la couverture et l'insuffisance doivent être dites.

**Vérification abstraite :** 1 296 séquences de quatre demandes combinant classes et tailles respectent les plafonds total/automatique/facultatif. Ce contrôle est indépendant des transactions SQL et complété par la concurrence réelle ci-dessous.

## D3 — Un exécuteur News, deux tables de travaux, aucun second livre de comptes

**Décision : `news_jobs` + `news_job_calls`.** Les tables `news_budget_buckets` et `news_spend_reservations` du premier cadrage sont supprimées du plan. Pas de Celery, nouveau broker, moteur de workflow générique ni migration des jobs Writing/Discussions.

| Élément | Responsabilité unique |
|---|---|
| `news_jobs` | Commande, compte, classe, fonction, entrées/plan, résultat, état, propriétaire de claim et génération ; une identité d'opération |
| `news_job_calls` | Identité d'appel/unité/tentative, compte et classe financiers immuables, prix/bornes, instant d'envoi, référence de reçu natif et rapprochement ; aucune URL, question, réponse, source ou texte d'article |
| Ledger existant | Tokens, euros facturés, attribution et affichage ; seule autorité sur la facture |
| Scheduler et locks existants | Cadence, leadership, transactions courtes et concurrence ; pas de nouvelle autorité parallèle |

Une ligne d'appel planifiée est la réservation. Après reçu natif appliqué, son montant engagé devient le coût réel ; après annulation avant envoi, zéro ; après envoi inconnu, la borne reste engagée. La valeur de contrôle est dérivée des lignes, sans compteur de bucket à maintenir en plus. Les montants de contrôle utilisent un `Decimal` en euros avec précision au moins égale au ledger et arrondi supérieur pour les bornes ; le coût natif n'est pas réarrondi comme nouvelle facture. Les entiers de la simulation sont des unités synthétiques exactes, pas une preuve de conversion monétaire du produit.

L'admission prend le verrou PostgreSQL transactionnel d'instance News, puis les verrous de compte nécessaires dans un ordre constant, et insère commande + appels dans la même transaction. Elle somme **les coûts reçus ce jour et toutes les réservations encore ouvertes, même antérieures**. Aucun réseau n'est attendu sous ces verrous. Le chemin de clôture financière prend le même verrou ; une publication tardive refusée par le fence n'interdit pas de comptabiliser l'appel réellement envoyé.

Le lien d'un reçu financier vers `news_jobs` est nullable avec `SET NULL`, sans CASCADE de compte. Le compte et la classe de financement du reçu restent lisibles après retrait du contenu : ce sont des faits d'admission immuables, pas des préférences à resynchroniser. Classer ces reçus minimaux `OPERATIONAL_RETAINED` avec justification dans `user_data_map`, à l'image des producteurs inachevés déclarés ; les jobs et leurs textes restent purgés. Les reçus fermés sont purgés après leur horizon opérationnel, jamais avant la fin de leur jour de contrôle ; les inconnus ne sont pas effacés par TTL. La facture durable reste dans le ledger natif `BILLING_RETAINED`. Cette séparation empêche un effacement d'article/compte de libérer une dépense déjà engagée ou de retenir les mots de la personne.

### Le reçu natif ferme la reprise comptable

L'inspection a confirmé une porte déjà présente : [freeze_usage / persist_tracker](../../../apps/api/src/domains/chat/tracking_persistence.py), [UsageBatchRepository](../../../apps/api/src/domains/chat/batch_repository.py) et [recover_usage_batch](../../../apps/api/src/infrastructure/scheduler/usage_batch_recovery.py). Le [sweeper natif](../../../apps/api/src/infrastructure/startup/scheduler_usage_batches.py) est déjà enregistré ; aucune seconde queue de facturation n'est nécessaire.

La composition de News vit en infrastructure, pas dans un domaine important un scheduler :

1. L'appel utilise une seule capture d'usage. Un `TrackingContext` sans auto-commit/collecteur concurrent reçoit les faits via `record_node_tokens`, en conservant prix, cache et instant d'appel ; `freeze_usage` produit l'enveloppe immuable.
2. Une transaction courte accepte cette enveloppe par `UsageBatchRepository.accept` et lie son UUID à l'appel News. Un conflit d'identité/payload refuse l'écriture. La réception des faits est alors durable, même si les livres de comptes ne sont pas encore mis à jour.
3. Après ce commit, `recover_usage_batch` applique l'enveloppe une seule fois : détails, résumé, statistiques personnelles et budget d'instance dans la même transaction. Le sweeper natif peut finir ce travail après crash. Aucun chemin de reprise n'appelle un fournisseur.
4. News observe `applied_at`, puis remplace conditionnellement sa borne par le réel. Avant ce rapprochement, `accounting_pending` reste visible et la borne est conservée. Un crash entre chaque étape est récupérable ; un crash avant réception durable reste honnêtement incertain.

Les **cinq tests d'intégration natifs** de [test_usage_batch_replay.py](../../../apps/api/tests/integration/domains/chat/test_usage_batch_replay.py) ont passé sur PostgreSQL/Redis jetables : accusé de commit perdu, rollback de session externe, rollback de tous les ledgers puis reprise concurrente, conflit d'enveloppe, statistiques modèle/parole concurrentes. Ils qualifient cette porte existante, pas encore son futur adaptateur News.

Le ledger d'instance lit `UsageBatch.received_at` ; le tarif et le log d'appel conservent l'instant de départ. Le budget News suit le jour natif de réception, sans déplacer celui-ci en reprise. Les réservations ouvertes comptent à travers les jours ; ainsi un appel envoyé avant minuit et reçu après ne bénéficie pas d'un oubli de réserve. Le calcul du cycle personnel reste celui de LIA.

### Frontières des états

| Situation | Autorité / dépense | Reprise |
|---|---|---|
| Appel planifié, non marqué envoyé | Borne engagée ; aucun fournisseur contacté | Reprise sûre sous nouveau token après abandon prouvé du claim |
| Marque d'envoi commitée, réponse pas encore connue | Aucun autre worker ne réémet cette unité | Un crash à cette frontière est conservativement incertain, même s'il est survenu juste avant le réseau |
| Résultat et usage connus | Clôture conditionnelle, facturation idempotente, publication sous fence courant | Pas de second appel ; écriture/relecture du reçu seulement |
| 429 ou connexion prouvée non partie | Refus typé suivant la politique centrale ; tout usage éventuellement déclaré est conservé | Replanification bornée autorisée seulement pour une absence certaine de génération ; `Retry-After`, jitter et limite existants |
| Timeout envoyé, perte de réponse, 5xx ambigu | Borne conservée, état incertain | Aucun retry automatique ; pas d'autre fournisseur ou d'autre forme d'appel |
| Annulation après envoi | Publication retirée, reçu financier toujours dû | La réponse tardive clôt la facture sans ressusciter le contenu |
| Changement de jour avant un appel non envoyé | Réadmission atomique des unités restantes, avec prix revalidés ; leur réserve figure déjà dans le total et n'est pas ajoutée deux fois | Refus possible avant envoi ; toutes les réservations ouvertes traversent minuit, coût réel au premier jour natif de réception |
| Réponse d'un ancien propriétaire | Pas de publication ni libération du claim récent | Le reçu financier de l'appel identifié est rapproché séparément, une fois |

La configuration du modèle de l'opération est immuable. Une réadmission de prix ne change pas le modèle ou le texte demandé ; si l'enveloppe/configuration n'est plus admissible, l'opération est différée ou refusée. Une expiration ne prouve pas qu'un worker est mort. Les lectures HTTP sans effet et les unités modèles envoyées n'ont pas la même politique de reprise.

Une baisse de plafond ne peut annuler une dépense déjà envoyée : elle arrête les admissions suivantes. Si le réel reçu dépasse exceptionnellement sa borne, il est comptabilisé intégralement, un dépassement est signalé et les admissions sont bloquées ; jamais de montant ramené au plafond pour faire paraître l'invariant respecté. T11/T15 éprouvent ces deux cas hors du modèle arithmétique nominal.

Les appels modèles empruntent `single_async_attempt` afin qu'un retry de SDK ne contourne pas le reçu durable. Les seuls retries sûrs sont décidés autour de l'appel, par la classification centrale, avec un reçu distinct et une nouvelle admission si nécessaire. Une unité incertaine exige résolution ou nouvelle demande explicite, liée à l'ancienne et disant le risque de dépense supplémentaire.

Le runbook de résolution est borné : accepter un usage fournisseur vérifié par la porte native, ou libérer une réserve avec preuve que l'appel n'est jamais parti/n'a rien facturé. Un simple timeout, un worker arrêté ou un clic « réessayer » ne constituent pas cette preuve. Sans preuve, le reçu reste incertain et son engagement visible ; une nouvelle demande explicite doit encore tenir sous les plafonds. Cette indisponibilité conservatrice est un état produit assumé, pas un succès ni un déblocage automatique caché.

### Réemploi précis, sans généralisation spéculative

- [WritingJobs](../../../apps/api/src/domains/writing/assist_jobs.py) démontre l'agrégation des travaux sous verrou et l'idempotence de commande. Son service documentaire et ses tables ne sont pas importés par News.
- [owner_lock.py](../../../apps/api/src/infrastructure/database/owner_lock.py), [single_attempt.py](../../../apps/api/src/infrastructure/llm/single_attempt.py), [usage_guard.py](../../../apps/api/src/infrastructure/llm/usage_guard.py) et les portes natives de reçus/comptabilité sont réutilisés tels quels. L'adaptateur News compose ces portes ; il ne recopie ni leur ingestion ni leurs compteurs.
- [finance_models.py](../../../apps/api/src/domains/proactive_discussions/finance_models.py) et [finance_repository.py](../../../apps/api/src/domains/proactive_discussions/finance_repository.py) ont des réservations liées aux runs/claims de Discussions. Aucun import de ce domaine dans News ; aucune copie de ses buckets.
- Une seule extraction est retenue : **l'arithmétique pure de borne tarifaire** vers `infrastructure/llm/cost_bounds.py`, avec tarifs, tokens, multiplicateur de cache et marge comme paramètres explicites. Le wrapper Discussions conserve son contrat et sa politique ; News sélectionne ses bornes depuis son snapshot de prix. Writing n'est pas reconfiguré par cette extraction.

**Preuve du réemploi arithmétique :** 144 combinaisons ont été confrontées à `upper_model_cost` réel, avec égalité exacte. Un contre-exemple supplémentaire montre pourquoi on ne peut pas copier aveuglément sa politique de cache court : pour une entrée synthétique de 100 000 tokens à 1 USD/million, sortie à coût nul, multiplicateur court 1,25 et long 2, la borne actuelle vaut 0,15625 USD alors qu'une écriture longue coûterait 0,20 USD. News prend le plus grand multiplicateur applicable et obtient 0,25 USD avec marge. Ce constat **ne prouve pas** qu'un appel Discussions actuel demande ce cache long ; il ferme le contrat de la nouvelle primitive et de son lecteur News.

### Preuve PostgreSQL et coût de l'agrégation

PostgreSQL 16.15, image locale épinglée, base `newsproof`, réseau externe absent, stockage `tmpfs`. Aucun accès à la base LIA. Quatorze scénarios ont passé, dont un contre-exemple volontaire :

1. Sans verrou, deux admissions à 60 dépassent un plafond de 100 : total 120. Le test détecte la course.
2. Avec verrou, vingt concurrents demandant 7 admettent quatorze demandes : total 98.
3. Vingt répétitions d'une commande n'admettent qu'une commande ; payload différent = conflit ; autre propriétaire = identité distincte.
4. Vingt demandes automatiques à 7 en admettent sept : 49 ; la lecture interactive à 51 reste possible.
5. La classe facultative respecte son plafond de 10 %.
6. Un plan de deux appels à 60 est refusé avant toute ligne d'appel sous un plafond de 100.
7. Un seul claim et un seul envoi gagnent ; le règlement répété ne compte pas deux fois ; borne restante et facture donnent 60 engagés.
8. L'issue inconnue garde sa borne et refuse un nouvel envoi.
9. Une annulation invalide le fence ; la facture tardive reste rapprochable et clôt le total réel à 45.
10. Minuit refuse un envoi sur une admission ancienne ; réadmission insuffisante refusée, suffisante acceptée ; les réels reçus aux deux jours restent à leur date native.
11. Une issue inconnue à 60 continue d'engager 60 au lendemain ; une nouvelle demande à 50 est refusée sous plafond 100 ; un reçu tardif à 20 clôt une seule fois.
12. La suppression SQL du job garde sa réserve factuelle, sans lien au contenu ; le reçu tardif reste rapprochable une fois par son propre ID.
13. Une connexion PostgreSQL terminée annule son insertion et libère son verrou transactionnel.
14. `pg_stat_activity` observe zéro transaction idle pendant l'attente contrôlée représentant le fournisseur.

Sur **200 000 lignes d'appels**, dont 20 000 du jour, 1 000 propriétaires, trente agrégations sous verrou ont donné **médiane 3,104 ms, p95 3,312 ms, maximum 3,728 ms** avec le schéma final minimal : compte/classe sur le reçu et index partiel des réservations ouvertes. La charge de mesure contient des appels réglés ; la tempête de réservations ouvertes reste un profil L11. La requête intermédiaire sans cet index et avec jointure atteignait un p95 de 29,321 ms : une requête/index adaptée suffit dans l'enveloppe éprouvée, sans buckets.

Ce n'est pas un benchmark de l'API intégrée ni une promesse à un volume supérieur ; une alerte sur l'admission et une mesure sous charge font partie de L11. Le coût sous verrou, le temps d'attente et le nombre d'engagements ouverts devront être mesurés ensemble.

## Artefacts et reproductibilité

- [Expérience d'admission et SQL](2026-12-01-news-evidence/admission_probe.py), [résultat](2026-12-01-news-evidence/admission-result.json).
- [Comparaison du calcul réel](2026-12-01-news-evidence/cost_probe.py), [résultat](2026-12-01-news-evidence/cost-result.log).
- [Expérience d'équité de planification](2026-12-01-news-evidence/fairness_probe.py), [résultat](2026-12-01-news-evidence/fairness-result.json).
- [126 tests unitaires existants](2026-12-01-news-evidence/existing-unit-tests.log), [stderr vide](2026-12-01-news-evidence/existing-unit-tests.stderr.log).
- [5 intégrations du ledger natif](2026-12-01-news-evidence/native-ledger-tests.log), [stderr vide](2026-12-01-news-evidence/native-ledger-tests.stderr.log).
- [Empreintes des sources propriétaires relues](2026-12-01-news-evidence/source-hashes.json), capturées après les expériences ; elles ne prétendent pas figer le dépôt entier.
- [Contrôle documentaire final](2026-12-01-news-evidence/document-validation.json), liens sur disque, traçabilité et concordance des chiffres sans opération Git.

Les scripts ne constituent pas une bibliothèque à reprendre dans le produit. Ils utilisent une base minimale de preuve, des montants synthétiques et un faux point d'attente fournisseur. Les transitions ORM, auth, migrations, comptabilité réelle, annulation de provider, crash du processus API, shutdown complet et UI restent les tests TDD de News. La preuve SQL ferme la faisabilité du mécanisme ; elle ne prétend pas fermer tous ces chemins.

Commande PostgreSQL exécutée :

```powershell
docker run -d --name lia-news-analysis-proof-20261201 --label lia.purpose=news-analysis-20261201 --network none --tmpfs /var/lib/postgresql/data:rw,size=768m -e POSTGRES_PASSWORD=news-proof-only -e POSTGRES_DB=newsproof pgvector/pgvector@sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b -c max_connections=35 -c shared_buffers=64MB -c fsync=on
```

L'expérience d'admission a été transmise sur stdin à un conteneur temporaire de l'image API locale `sha256:b372245ffaa15c64f3a883eea82817c67ee86b42d09f198b3598a592d24b1eb4`, `--entrypoint python`, `--network container:lia-news-analysis-proof-20261201`, sans montage de code ni secrets. L'expérience d'équité a tourné avec `--network none`. Le calcul réel a tourné dans un processus Python distinct du conteneur API dev, avec remplacement temporaire de son lecteur de prix par des tarifs synthétiques ; aucun client modèle n'a été construit.

Toutes ces commandes ont terminé avec le code 0. Le mot de passe ci-dessus appartient uniquement à la base jetable sans réseau externe ; ce n'est pas un secret de LIA. Le nettoyage du conteneur est vérifié à la clôture du journal.

Commandes de suites exécutées :

```powershell
docker exec -w /app lia-api-dev python -m pytest tests/unit/domains/writing/test_assist_jobs.py tests/unit/domains/proactive_discussions/test_spend_permit.py tests/unit/domains/usage_limits/test_instance_spend.py tests/unit/domains/usage_limits/test_cost_bearer_declaration.py tests/unit/infrastructure/llm/test_single_attempt.py tests/unit/infrastructure/llm/test_usage_guard_at_every_chokepoint.py tests/unit/infrastructure/llm/providers/test_retry_policy.py --no-cov -o addopts= -o cache_dir=/tmp/news-closure-pytest-20261201 -q

docker run -d --name lia-news-analysis-redis-20261201 --label lia.purpose=news-analysis-20261201 --network container:lia-news-analysis-proof-20261201 --tmpfs /data:rw,size=64m redis:7.4.11-alpine redis-server --save '' --appendonly no --bind 127.0.0.1

docker run --rm --name lia-news-native-ledger-tests-20261201 --label lia.purpose=news-analysis-20261201 --network container:lia-news-analysis-proof-20261201 --mount type=bind,source=D:/Developpement/LIA/apps/api,target=/app,readonly -w /app -e PYTHONDONTWRITEBYTECODE=1 -e TEST_DATABASE_URL=postgresql+asyncpg://postgres:news-proof-only@127.0.0.1:5432/newsproof -e TEST_REDIS_URL=redis://127.0.0.1:6379/15 --entrypoint python sha256:b372245ffaa15c64f3a883eea82817c67ee86b42d09f198b3598a592d24b1eb4 -m pytest tests/integration/domains/chat/test_usage_batch_replay.py --no-cov -o addopts= -o cache_dir=/tmp/news-native-ledger-pytest -o log_file=/tmp/news-native-ledger-profiling.log -q
```

L'image Redis effectivement utilisée est `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` ; une reproduction peut employer cet identifiant local. Les sorties stdout/stderr ont été capturées séparément. Résultats : **126 passés en 48,69 s**, 52 lignes WARNING applicatives de refus, aucune classe de warning pytest/ressource ; **5 passés en 6,37 s**, aucun warning. Les deux stderr sont vides ; le DEBUG de sélection asyncio après le résumé des unités était sur stdout. Une première collecte des cinq intégrations a échoué avant test, code 3, sur le journal de profilage en lecture seule ; sa redirection `/tmp` explique la relance réussie, sans modification de source ou d'oracle.

**Nettoyage effectué :** noms et label vérifiés par `docker inspect`, suppression des seuls `lia-news-analysis-redis-20261201` puis `lia-news-analysis-proof-20261201`, sortie 0 ; `docker ps -a --filter label=lia.purpose=news-analysis-20261201` ne renvoie plus aucun conteneur. Les runners éphémères avaient `--rm`. Aucun service LIA existant n'a été arrêté.

## Verdict de conception

Les trois choix sont fermés : **attribution personnelle, protection du budget interactif avec tour de rôle, travaux et appels comme seule réserve News**. Ils sont applicables sans nouveau framework ni modification des politiques de facturation des autres domaines.

Je suis satisfait de ces décisions au niveau de l'analyse : elles ont un contrat précis, des alternatives réellement comparées, des contre-exemples et des preuves exécutées. L'optimalité retenue porte sur le compromis entre simplicité, attribution correcte, disponibilité et coût ; elle n'est pas une affirmation de coût minimal absolu. La fiabilité de la fonctionnalité livrée dépendra encore de l'implémentation et des gates déjà prévues, qui restent obligatoires.

## Amendment R08/T32 — Preserve the person's language (2026-12-01)

The owner's explicit instruction supersedes unconditional model translation. The publication contract is now an admitted local view: original, translated or mixed. `local_words_v2` separates that policy from earlier cached translations. No database schema change or separate billing ledger is introduced.

One local classifier already existed (`infrastructure/web_content/language.py`). News now examines every bounded window of every source block. An identified target-language block is retained character for character. A short title can inherit the homogeneous detected language of its article; a publisher declaration alone never certifies it. A matching declaration can corroborate an otherwise uncertain classifier candidate under a separate named floor. This is a corroboration rule, not a reduction of the existing uncued detection or output-validation threshold. A synthetic Chinese sample reproduced a below-threshold candidate agreeing with its `zh-Hans` declaration; contrary and weaker candidates are explicitly refused. All source tags use the native canonicalizer without its default-language fallback, so Portuguese or Japanese can never silently become French.

Unknown content still needs translation, or remains honestly unavailable if no budget exists. These scores are classifier heuristics, not calibrated proof of linguistic fidelity. Proper names and very short multilingual fragments remain inherently ambiguous; provider and human corpus qualification remain separate. No positive foreign block is admitted under a misleading publisher tag.

Only blocks requiring translation enter the native prompt/token plan. Preserved blocks remain sealed alongside their immutable source evidence and are checked against it at admission and publication. A completely original view has no model configuration, no call row, no tariff lookup and no financial hold. It uses the same durable command identity, owner fence, saved-library byte limit, locale projection and after-commit invalidation as other views. A crash between commit and publication remains recoverable through the existing publication sweep. Revalidation at publication now uses the same current-locale/revision/automatic-visibility predicate as dispatch; an actual cancellation-and-language-change counterexample reproduced the missing check before correction.

The reader labels original, translated and mixed views in six languages, and settings describe conditional translation. The pending state says preparation rather than assuming a translation is necessary. A locale change never authorizes reuse of another locale's original view. Retained copies preserve the treatment and exact words independently of the original subscription.
