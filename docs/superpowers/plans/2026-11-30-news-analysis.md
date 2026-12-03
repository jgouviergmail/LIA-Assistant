# News — analyse fonctionnelle et technique

Date initiale : 30 novembre 2026. Révision de conception du 1er décembre : trois arbitrages fermés et éprouvés. **Ce document conserve le cadrage préalable.** L'implémentation autorisée ensuite, les amendements sur la langue, les réglages personnels et les interfaces, ainsi que les réserves de qualification, sont dans le [journal de livraison](2026-12-01-news-implementation-evidence.md).
Méthode : inspection et contre-exemples sur le code courant, strictement inline, sans sous-agent ni opération Git. La demande complémentaire de carte News dans le dashboard est incluse.

Documents associés : [plan d'implémentation](2026-11-30-news-implementation-plan.md), [preuves et plan de tests](2026-11-30-news-validation.md).

La [fermeture des trois arbitrages](2026-12-01-news-decisions-and-proofs.md) établit les décisions actuelles : traductions par compte, protection du budget interactif et admission à partir des travaux/appels persistés. Elle fournit les expériences PostgreSQL, financières et de planification qui les justifient.

## 1. Synthèse d'alignement

News doit permettre de **suivre ses sources, retrouver ce qui compte et comprendre un article**, sans dépendre d'une session de Radio ou d'une conversation avec LIA. La personne choisit ses sources, ses sujets et sa fréquence de collecte dans Réglages. Elle consulte un flux illustré et un lecteur dans sa langue, sur téléphone comme sur ordinateur. Une carte du dashboard donne un aperçu du même flux.

Trois fonctions doivent rester distinctes :

1. **Collecter et organiser** : ingestion déterministe, classement chronologique, recherche, filtres, lus/non lus et conservation.
2. **Rendre lisible dans la langue de la personne** : conserver les mots déjà dans sa langue ; traduire seulement les autres titres, extraits et contenus consultables. Cette préparation reste indépendante des options d'enrichissement (précision explicite du 2026-12-01).
3. **Aider à comprendre** : enrichissements IA du flux activables dans les réglages et actions IA sur article déclenchées manuellement.

Le contrat porte sur ce que **LIA affiche dans News**, toujours dans la langue de la personne. Un original déjà dans cette langue est conservé sans traduction ni coût de traduction. Il ne permet pas de promettre l'accès intégral à toute publication, la disponibilité permanente d'un fournisseur ou la traduction de la page ouverte chez l'éditeur. En cas d'échec, News garde une vue valide de la même révision, ou affiche un état explicite dans la langue de la personne. Il ne remplace jamais silencieusement une traduction manquante par un texte étranger. Le lien externe annonce qu'il ouvre le site dans sa langue d'origine.

**Choix recommandé : un domaine `news` autonome, partageant les primitives de lecture publique avec la Radio.** Il possède ses abonnements, ses articles, ses travaux et ses budgets. La collecte ne passe pas dans LangGraph. Le dashboard et les outils de l'assistant lisent les mêmes projections.

Cette analyse autorise la préparation du développement, pas une affirmation de qualification en production. Les mesures fournisseur, le corpus réel d'éditeurs et l'acceptation visuelle sont des conditions de sortie explicites du plan.

## 2. Exigences et décisions proposées

| ID | Besoin / décision | Statut et conséquence |
|---|---|---|
| R01 | Sources web et flux, configurables par compte | Demandé. RSS/Atom, JSON Feed, découverte depuis un site et listes HTML publiques admissibles. |
| R02 | Sujets choisis par la personne | Demandé. Sujets News explicites ; aucun apprentissage ou import implicite des intérêts de la conversation. |
| R03 | Fréquence réglable | Demandé. Valeur générale et surcharge par source ; mode manuel ; prochaine tentative et dernier succès distincts. |
| R04 | Interface esthétique et responsive | Demandé. Contenu visible dès le premier écran mobile ; composants et thèmes LIA ; lecture dédiée. |
| R05 | Recherche et filtres utiles | Demandé. Recherche locale dans titres/extraits traduits, filtres combinables, liens d'état stables. |
| R06 | IA sur le flux, facultative | Demandé. Synthèse, rapprochement de couvertures et classement thématique indépendamment activables. |
| R07 | IA manuelle par article | Demandé. Résumer, expliquer, poser une question et comparer des articles sélectionnés. |
| R08 | Articles dans la langue de la personne | Demandé. Originaux déjà dans sa langue conservés sans appel ; sinon traduction. Métadonnées préparées ; corps préparé à l'ouverture, puis conservé par révision/langue. |
| R09 | Carte News dans le dashboard | Demandé ensuite. Projection locale, cachable, configurable et réordonnable comme les autres cartes. |
| R10 | Continuité de lecture | Proposition. Lus/non lus, « À lire plus tard », historique des corrections, retour à la position du flux. |
| R11 | Transparence | Proposition nécessaire. Source, dates, texte intégral/extrait, état de traduction, provenance et coût des enrichissements. |
| R12 | Maîtrise des coûts | Contrainte existante. Chaque appel payé par la plateforme appartient au compte bénéficiaire et aux plafonds applicables. |
| R13 | Confidentialité et cycle de vie | Contrainte existante. Cloisonnement, purge/export, aucun transfert automatique vers mémoire, portrait ou RAG. |
| R14 | Cohérence avec l'assistant | Proposition. Lecture/recherche News dans Pipeline et ReAct ; aucun nouveau graphe de collecte. |

### Ce qui ne fait pas partie de cette première livraison

Notifications push/e-mail, revue audio, réseaux sociaux connectés, import de newsletters privées, exploration autonome du Web, contournement d'un paywall, navigateur automatisé chez les éditeurs, agrégation exhaustive de toute l'actualité, notation de « vérité » et publication publique du corpus. La fréquence concerne la collecte, pas l'envoi de notifications. Ces extensions ne sont pas nécessaires pour satisfaire le besoin et ne doivent pas apparaître comme des promesses de l'interface.

Les outils de l'assistant sont volontairement en lecture. Les changements de configuration se font dans Réglages ; aucun outil ne doit annoncer pouvoir les modifier avant l'ajout d'un contrat natif d'écriture et de sa confirmation. Un accès supplémentaire de la Radio, du heartbeat ou du portrait à News serait une autre décision ; il n'est pas activé par ce projet.

## 3. Ce que le code réel permet — et ne permet pas

Les noms ci-dessous désignent des fichiers existants. Les noms de fichiers News dans le plan désignent des créations proposées.

| Preuve | Propriétaire actuel | Constat vérifié et limite |
|---|---|---|
| E01 | [fetch.py](../../../apps/api/src/domains/radio/newsroom/fetch.py), [pinned_transport.py](../../../apps/api/src/infrastructure/utils/pinned_transport.py), [url_validation.py](../../../apps/api/src/infrastructure/utils/url_validation.py) | Lecture HTTPS, validation et adresse épinglée à chaque redirection, corps décompressé borné. À réemployer ; le fetcher du newsroom importe encore des noms Radio et la façade de validation d'agents. |
| E02 | [robots.py](../../../apps/api/src/domains/radio/newsroom/robots.py) | Cache de robots, refus lorsqu'il est illisible. Agent utilisateur Radio codé dans la décision ; pas une politique multi-consommateur prête à brancher. |
| E03 | [sources.py](../../../apps/api/src/domains/radio/newsroom/sources.py), [discovery.py](../../../apps/api/src/domains/radio/newsroom/discovery.py) | Choisit le premier flux utilisable, rejette un flux vide, ne lit pas JSON Feed. Un lien déclaré mais cassé empêche l'essai des chemins conventionnels. Pas de source HTML sans flux. |
| E04 | [parse.py](../../../apps/api/src/domains/radio/newsroom/parse.py) | RSS/Atom, texte nettoyé, identité par GUID, protection contre l'interprétation du corps comme chemin local. Mais publicité filtrée, titres/extraits tronqués, dates absentes/futures remplacées, langue de l'article et images non conservées. |
| E05 | [fulltext.py](../../../apps/api/src/domains/radio/newsroom/fulltext.py) | Décodage utile et Readability déjà installés. Coupe à `ARTICLE_MAX_CHARS` ; ne conserve pas la structure riche ni les médias. La coupe observée est de 12 000 caractères sur le snapshot analysé, pas une proposition de borne News. |
| E06 | [store.py](../../../apps/api/src/domains/radio/newsroom/store.py), [jobs.py](../../../apps/api/src/domains/radio/jobs.py) | Sessions courtes et insertions atomiques. Collecte liée à `last_listened_at` et à la capacité Radio ; conflit de GUID ignoré, donc pas de gestion de correction d'article. Purge et pause suivent la Radio. |
| E07 | [articles.py](../../../apps/api/src/domains/radio/articles.py) | Traduction et facturation existent, mais le refus affiche l'original. L'identité de cache n'inclut pas une révision d'article. Normaliser une langue source non offerte vers la langue par défaut peut supprimer une traduction nécessaire. |
| E08 | [shared_flight.py](../../../apps/api/src/infrastructure/utils/shared_flight.py) | Coalescence utile, mais fallback vers `build()` si Redis manque ou si l'attente expire. Ne prouve pas l'unicité d'un appel payant. |
| E09 | [media/ai/llm.py](../../../apps/api/src/domains/media/ai/llm.py), [door.py](../../../apps/api/src/domains/media/ai/door.py) | Prompt + schéma + sortie comparés à la fenêtre du slot ; usage capturé sur succès/échec. Contrats spécialisés Média, pas service News déjà disponible. |
| E10 | [usage_guard.py](../../../apps/api/src/infrastructure/llm/usage_guard.py), [cost_bearers.py](../../../apps/api/src/domains/usage_limits/cost_bearers.py) | Les LLM utilisent la clé de l'instance, y compris pour un compte sans clé personnelle. Contrôle avant appel, pas réservation financière globale pour tout ce qui est en vol. |
| E11 | [writing/assist_jobs.py](../../../apps/api/src/domains/writing/assist_jobs.py), [finance_models.py](../../../apps/api/src/domains/proactive_discussions/finance_models.py) | Précédents de reçu durable, admission et réservation. Tables et transitions liées à leurs domaines ; réutiliser les principes et extraire seulement les calculs réellement communs. |
| E12 | [briefing/constants.py](../../../apps/api/src/domains/briefing/constants.py), [service.py](../../../apps/api/src/domains/briefing/service.py), [preferences.py](../../../apps/api/src/domains/briefing/preferences.py) | Registre de sections, ordres, masquage, caches et projection progressive. Une section ajoutée nécessite toute la chaîne, pas seulement un composant React. |
| E13 | [TodayBriefing.tsx](../../../apps/web/src/components/dashboard/TodayBriefing.tsx), [MediaCard.tsx](../../../apps/web/src/components/dashboard/cards/MediaCard.tsx), [list-toolbar.tsx](../../../apps/web/src/components/ui/list-toolbar.tsx) | Carte générique, grilles et filtres repliés sur téléphone. Réutilisables ; la carte Média a ses propres données et ne doit pas devenir un conteneur News. |
| E14 | [settings-sections.ts](../../../apps/web/src/lib/settings-sections.ts), [settings-section-registry.tsx](../../../apps/web/src/components/settings/settings-section-registry.tsx), [dashboard-nav.ts](../../../apps/web/src/lib/dashboard-nav.ts) | Réglages et navigation déclaratifs, chargement paresseux. Le dock a une largeur mesurée : ajouter un pictogramme impose un contrôle du voisinage du breakpoint. |
| E15 | [interests/models.py](../../../apps/api/src/domains/interests/models.py), [bookmarks/service.py](../../../apps/api/src/domains/bookmarks/service.py) | Intérêts appris avec poids/statuts ; bookmarks copies de réponses du chat. Ni l'un ni l'autre n'est le bon stockage de sujets explicites ou d'articles sauvegardés. |
| E16 | [article_card.py](../../../apps/api/src/domains/agents/display/components/article_card.py), [data_registry/models.py](../../../apps/api/src/domains/agents/data_registry/models.py) | La carte est Wikipédia et le type est `WIKIPEDIA_ARTICLE`. Les utiliser pour News falsifierait l'origine. |
| E17 | [user_data_map.py](../../../apps/api/src/domains/users/user_data_map.py), [account_deletion_service.py](../../../apps/api/src/domains/users/account_deletion_service.py), [key_families.py](../../../apps/api/src/infrastructure/cache/key_families.py) | Export, suppression et reset sont déclarés. Toute nouvelle table et famille de cache doit entrer dans ces contrats. |
| E18 | [consultation_surfaces.py](../../../apps/api/src/domains/shared/consultation_surfaces.py), [decision_filers.py](../../../apps/api/src/domains/agents/effects/decision_filers.py) | Déclarations de lectures et de décisions, distinctes de la facture. Une interface manuelle sans IA ne produit pas une action de LIA. |
| E19 | [partner_language.py](../../../apps/api/src/domains/training/partner_language.py), [requirements.txt](../../../apps/api/requirements.txt) | `py3langid` est déjà déclaré. Le wrapper Training limite son classifieur aux six langues de l'app et ne refuse que les écarts confiants : utile comme précédent de contrôle local, impropre tel quel à la reconnaissance d'une source japonaise ou portugaise. |
| E20 | [ingestion/registry.py](../../../apps/api/src/domains/ingestion/registry.py), [ingestion/models.py](../../../apps/api/src/domains/ingestion/models.py) | L'ingestion existante couvre les écritures entrantes Health/SMS, avec tokens, reçus et livraisons. Son vocabulaire et ses contraintes ne constituent pas une queue générique de collecte publique ; ne pas y brancher News par similitude de nom. |
| E21 | [native_call_contracts.py](../../../apps/api/src/domains/agents/registry/native_call_contracts.py), [semantic_inventory.py](../../../apps/api/src/domains/agents/registry/semantic_inventory.py), [catalogue_manifests.py](../../../apps/api/src/domains/agents/media/catalogue_manifests.py) | Les contrats natifs confrontent schéma publié et callable ; l'inventaire découvre aussi les familles désactivées. Un manifeste News doit être cohérent avant activation, avec son contexte et ses annotations, pas seulement retourner un dictionnaire bien formé. |
| E22 | [instance_spend.py](../../../apps/api/src/domains/usage_limits/instance_spend.py), [owner_lock.py](../../../apps/api/src/infrastructure/database/owner_lock.py), [single_attempt.py](../../../apps/api/src/infrastructure/llm/single_attempt.py) | Facturation des vrais services communs, verrou transactionnel et copie de client sans retry caché existent. News conserve l'attribution personnelle, réemploie le verrou et borne chaque envoi par un reçu. Preuves détaillées dans le complément du 1er décembre. |
| E23 | [tracking_persistence.py](../../../apps/api/src/domains/chat/tracking_persistence.py), [batch_repository.py](../../../apps/api/src/domains/chat/batch_repository.py), [usage_batch_recovery.py](../../../apps/api/src/infrastructure/scheduler/usage_batch_recovery.py) | Une enveloppe native immuable est acceptée durablement, appliquée une seule fois et rejouable sans fournisseur. Cinq tests d'intégration existants passés sur PostgreSQL/Redis jetables. Le jour d'instance vient de `UsageBatch.received_at`, distinct de l'instant tarifaire du départ ; News conserve tous les engagements ouverts à travers minuit. |

Les limites de découverte, parsing, langue et identité ont été reproduites sans réseau sur données synthétiques. Le conflit ignoré du stockage a été vérifié dans le code ; le comportement de coalescence a également été éprouvé par ses suites existantes. Le document de validation distingue ces niveaux de preuve. Les données du catalogue Radio sont historiquement mesurées, mais cela ne démontre ni leur disponibilité aujourd'hui ni leurs droits de réutilisation.

## 4. Arbitrages d'architecture

| Approche | Intérêt | Limite | Décision |
|---|---|---|---|
| Étendre les tables et le service Radio | Ingestion et traduction proches | Couplage à l'écoute, au budget Radio, à la purge, aux filtres éditoriaux ; migrations de données partagées risquées | Écartée pour cette livraison |
| Domaine News autonome + primitives communes | Cycle de vie clair, réemploi des protections, indépendance du player | Extraction technique préalable et nouvelles projections nécessaires | **Retenue** |
| Agrégateur externe obligatoire | Réduit une partie du travail de collecte | Compte/service supplémentaire, disponibilité et coûts externes, contrôle réduit sur les sources | Écartée comme socle ; un adaptateur futur reste possible |

Le noyau partagé proposé, `infrastructure/web_content/`, reçoit le transport public, la politique robots paramétrable et le décodage/extraction structurelle. Il dépend des utilitaires d'infrastructure existants, jamais de `agents` ou de `radio`. Le validateur générique existe déjà dans `infrastructure/utils/url_validation.py` ; il ne faut pas en créer un second.

Les modules Radio gardent des façades et leurs politiques observables : agent utilisateur, limites, filtres commerciaux, sorties et comportement de refus. Les veilles de pages utilisent déjà le transport ; elles font partie du périmètre de non-régression. Toute extraction doit être prouvée avant de brancher News. Les modèles, la sélection éditoriale et les budgets Radio ne sont pas déplacés.

```mermaid
flowchart LR
    S[Réglages News] --> P[Préférences et abonnements]
    P --> J[Échéances et travaux persistants]
    J --> F[Lecture publique commune]
    F --> A[Articles et révisions News]
    A --> T[Traductions par révision et langue]
    T --> Q[Projection autorisée du compte]
    Q --> U[Flux et lecteur]
    Q --> D[Carte du dashboard]
    Q --> O[Outils de lecture de l'assistant]
    U --> M[Actions IA explicites]
    P --> E[Enrichissements de flux opt-in]
    M --> B[Admission et comptabilité communes]
    E --> B
    T --> B
```

## 5. Parcours utilisateur

### 5.1 Première utilisation et sources

La page News vide propose « Choisir mes sources ». Le réglage News regroupe Sources, Sujets, Actualisation et Aides de LIA, avec résumé de ce qui est actif. Rien n'est abonné implicitement et aucune requête d'éditeur n'est faite avant une vérification demandée ou l'activation d'un abonnement.

Ajouter une adresse ouvre une prévisualisation : site reconnu, flux disponibles, format, dernier exemple, langue déclarée et niveau de contenu disponible. Plusieurs flux sont proposés par leurs noms, pas choisis arbitrairement. Un flux techniquement valide mais vide peut être ajouté. Les chemins usuels sont essayés si les liens déclarés ont échoué, dans une enveloppe publiée.

La demande explicite de vérification prépare aussi les éventuelles métadonnées traduites de cet exemple, sous le même budget et le même reçu que les autres traductions. Tant qu'elles ne sont pas prêtes, la prévisualisation affiche les faits techniques et un état localisé, sans titre d'article étranger présenté comme traduit. Aucun modèle n'est appelé à la simple ouverture des réglages. Le nom propre d'une publication reste une attribution.

La validation retourne un reçu de découverte court, signé, attaché au compte, à l'URL validée et à la politique d'accès. Ajouter consomme cette preuve après revalidation des frontières réseau ; aucun URL fourni ensuite par le navigateur ne remplace celui de la preuve. Une découverte expirée est rejouée ou refusée explicitement. Les caractères de contrôle, identifiants HTTP et protocoles non publics sont refusés ; les URLs à jeton d'abonnement privé ne sont pas prises en charge.

Chaque source expose : nom, adresse, état, dernière tentative, dernier succès, prochain passage, volume local, pause, modification, suppression. La pause arrête les futures lectures et garde l'historique. Supprimer l'abonnement ne supprime pas les articles conservés personnellement. La désactivation de News arrête collecte et générations ; les archives restent lisibles, exportables et supprimables.

### 5.2 Sites sans flux

Après échec de découverte RSS/Atom/JSON Feed, un adaptateur HTML cherche une liste de publications déclarée par la page : données `Article`/`NewsArticle`/`BlogPosting` dans JSON-LD ou éléments HTML sémantiques cohérents. Il ne suit pas tous les liens d'un site.

Admission : plusieurs candidats identifiables, liens publics, périmètre d'origine explicite, identité stable et échantillon vérifiable. La personne voit les articles trouvés avant activation. Pagination : nombre de pages et horizon publiés, détection des boucles, URL de page suivante validée à chaque saut. Le crawler ne traverse pas arbitrairement un autre domaine ; un CDN d'image n'autorise aucun crawl supplémentaire.

Une page qui dépend de JavaScript, d'un consentement interactif, d'une connexion, ou dont l'extraction est ambiguë répond `unsupported` avec une explication utile et la possibilité de saisir un autre flux. On n'ajoute pas un navigateur headless ni une règle CSS fragile choisie par un LLM en silence. Si une source reconnue change de structure, elle devient dégradée ; l'ancien contenu reste disponible et l'absence de nouveaux articles n'est pas annoncée comme une actualité vide.

La compatibilité est donc **par forme de source et par preuve de découverte**, pas « tous les sites ». Le lot de qualification doit comporter de vrais sites HTML sans flux ; RSS auto-découvert seul ne suffit pas à fermer R01.

### 5.3 Sujets et sélection

Un sujet News possède un libellé, des mots/expressions inclus, des exclusions et un état actif. Facultativement il s'applique à certaines sources. Les inclusions sont un OU ; les exclusions l'emportent. Plusieurs sujets sélectionnés sont un OU ; les familles de filtres sont un ET. Ces règles sont visibles dans l'aide, pas seulement dans le code.

Le flux « Tous » conserve la chronologie de toutes les sources abonnées ; « Mes sujets » restreint aux correspondances. Les mots sont cherchés dans les titres/extraits **traduits**, pour qu'un sujet en français trouve un article anglophone traduit. La recherche lexicale ne promet pas comprendre les synonymes ou un thème implicite. L'option IA de correspondance thématique ajoute ces correspondances avec une raison et une provenance ; elle ne supprime pas les correspondances déterministes ni les articles de « Tous ».

« Reprendre certains de mes centres d'intérêt » peut préremplir un formulaire après action explicite ; l'enregistrement crée des sujets News indépendants. Lire une publication, la conserver ou la masquer n'alimente ni les intérêts appris, ni la mémoire, ni le portrait.

### 5.4 Flux, recherche et filtres

Navigation principale : « Tous », « Mes sujets », « À lire plus tard ». Le non-lu est un filtre, pas une quatrième navigation concurrente. Le tri par défaut est « Plus récents » ; choix « Plus anciens » et, si activé, « Pertinence ». Publication et modification restent deux informations différentes.

Filtres : sources, sujets, période, lus/non lus, contenu intégral/extrait, et traduction prête/en attente/indisponible. La langue d'origine est un filtre avancé, jamais la langue de présentation. Le contrôle « Effacer les filtres » et le nombre exact de résultats permettent de sortir d'un vide filtré.

Recherche : titres et extraits traduits, requêtes paramétrées, espaces/accents/casse normalisés, caractères `%` et `_` traités littéralement. Recherche en chinois testée séparément : le découpage lexical PostgreSQL standard ne suffit pas à présumer une segmentation linguistique ; utiliser un repli par sous-chaîne sur le corpus borné, avec mesure du plan SQL. Aucune base vectorielle ni recherche externe n'est nécessaire au premier périmètre.

L'URL encode les filtres non sensibles, le tri et l'article ouvert. La requête textuelle peut rester dans l'état de navigation pour ne pas exposer un intérêt dans les logs/Referer. Pagination par curseur opaque signé et ordre total ; un instant de snapshot et une version de sélection stabilisent les pages. Un changement de version propose de rafraîchir plutôt que de mélanger deux classements. Les nouvelles entrées s'annoncent par « N nouveaux articles » ; elles ne déplacent pas la lecture en cours.

Une nouvelle arrivée après `snapshot_at` attend le prochain rafraîchissement. Les révisions déjà montrées sont identifiées explicitement ; une correction, un changement de filtres personnels ou un nouveau classement qui invalide la sélection rend le curseur périmé, sans reprendre silencieusement au milieu d'un autre ensemble. Les traductions encore absentes sont comptées comme attente et ne permettent pas de conclure qu'une recherche textuelle ne trouve rien dans ces textes non préparés.

Le total et les facettes sont calculés côté serveur sur le même ensemble autorisé que la page. « Total » signifie **articles locaux correspondant aux filtres à cet instant**, jamais tout ce que l'éditeur a publié. L'API distingue la page suivante, une source partiellement parcourue et une histoire plus ancienne que la rétention.

### 5.5 Lecteur et conservation

Le titre et « Lire » sont de vrais liens. Aucune carte entièrement cliquable contenant des boutons. Le lecteur est une route dédiée : retour natif du navigateur, partage du lien interne avec contrôle d'accès, position du flux restaurée. Sur téléphone, il utilise toute la largeur disponible ; sur grand écran, une colonne de lecture confortable et un panneau secondaire pour les aides, sans dialogue centré trop étroit.

La fiche montre source, auteur si fourni, publication, correction éventuelle, langue d'origine, statut de traduction, périmètre du texte et lien vers l'éditeur. Les titres, paragraphes, listes, citations et légendes sont des blocs structurés sûrs ; le HTML brut de la source ne devient jamais du DOM applicatif. Une image sans provenance/admission n'est pas inventée. Une vidéo embarquée devient un lien explicite.

Le corps est traduit à la demande. L'ouverture crée ou rejoint un travail persistant de ce compte et répond rapidement ; progression et reprise survivent à la fermeture de l'onglet. Après extraction sans modèle, le plan couvre tous les blocs et réserve tous les appels nécessaires avant le premier envoi ; un budget insuffisant est dit avant une génération partielle. La version n'est publiée que lorsque tous les blocs nécessaires ont été validés. Un extrait source reste un extrait traduit, jamais présenté comme l'article entier. Un texte trop volumineux est traité par fenêtres complètes ou refusé avec sa limite ; pas de coupe arbitraire héritée de la Radio.

Un article est marqué lu quand son contenu lisible a effectivement été présenté ; une carte du dashboard, un préchargement ou un échec ne le marque pas. Le choix manuel « non lu » gagne sur un retour réseau ancien. Une correction conserve l'état lu et porte une indication « mis à jour depuis votre lecture ».

« À lire plus tard » garde une copie personnelle de la révision disponible et de sa provenance, avec le niveau de complétude réel. Elle ne dépend pas du maintien de l'abonnement. Elle ne crée pas un `MessageBookmark`, qui possède un autre contrat. Une source retirant un contenu reste signalée ; aucune conservation ne promet de contourner un retrait ou des droits de publication.

La copie possède son propre UUID et sa route de lecture. Son origine est une information conservée, pas une FK dont dépendrait sa survie. Elle garde aussi les blocs source nécessaires pour produire une autre langue après désabonnement. Garder à nouveau le même article retourne la copie existante sans en remplacer silencieusement la révision ; l'interface indique si cette copie est plus ancienne. Lecture, traduction et aides sur une copie passent par son identité privée, même si l'article courant a été purgé.

### 5.6 Carte News du dashboard

Une carte `NewsCard` dans la grille normale, utilisant `BriefingCard`, montre par défaut trois titres traduits, leur source/date et, si disponible, une illustration utile sur le premier. Un compteur distinct indique les non-lus ; il est calculé sur l'ensemble courant, jamais avec `items.length`. Les appels à l'action sont « Ouvrir News » et « Mes sources ».

Le réglage de grille décide visibilité et ordre ; masquer la carte ne désactive pas la collecte News. Inversement, désactiver la collecte n'efface pas la carte ni les articles. La carte montre « Actualisation en pause » et la date réelle des données disponibles. Aucun clic sur l'aperçu ne lance une synthèse.

`fetch_news` lit PostgreSQL/projection locale exclusivement. La carte ne fait pas d'appel éditeur, d'extraction, de traduction ou de classement IA. Le bouton du cadre rafraîchit **l'aperçu local** ; « Actualiser les sources » est une action distincte sur la page News. Cette distinction est dite dans les libellés accessibles.

La section `news` rejoint les constantes backend, `CardsBundle`, le vocabulaire TypeScript, les icônes, les réglages de grille, les états d'installation, les tests de complétude et les caches. Elle entre dans `SECTIONS_NOT_SUMMARISED` : le briefing général ne doit ni payer une deuxième synthèse ni réintroduire l'IA News lorsque ses options sont coupées.

États propres : non configuré avec accès aux sources, premier passage en cours, prêt, aucune nouvelle publication, traductions en attente, collecte partiellement dégradée, pause et erreur de lecture locale. Les autres cartes restent utilisables. Les comptes existants conservent leur ordre ; l'ajout suit la règle actuelle de complétion de l'ordre. Les nouveaux comptes conservent leur politique initiale de grille.

## 6. Proposition d'aides IA

| Fonction | Déclenchement / réglage | Données et résultat | Limite explicite |
|---|---|---|---|
| Traduction | Seulement pour les textes qui ne sont pas déjà dans la langue du compte ; métadonnées à la préparation, corps à l'ouverture | Originaux locaux inchangés, autres textes traduits ; blocs et attribution conservés | Un échec est un état, jamais un retour silencieux à un original étranger |
| « L'essentiel de mon flux » | Option du flux, désactivée initialement ; au plus une nouvelle version par intervalle et changement réel | Sélection déterministe diversifiée, points sourcés, nombre d'articles couverts et date | « Synthèse de N articles parmi M », pas une prétention à l'exhaustivité |
| « Regrouper les couvertures » | Option du flux | Événements proches présentés ensemble, accès à tous les articles et nombre de sources | Rapprochement proposé, réversible ; aucun original supprimé |
| « Classer selon mes sujets » | Option du flux | Score interne, raison courte liée aux sujets explicites, option de retour chronologique | Pas de profil politique, de déduction personnelle ou d'optimisation d'engagement |
| « Résumer cet article » | Clic sur l'article | Points principaux, faits attribués, citations de blocs | Une source rapportée n'est pas un fait vérifié par LIA |
| « M'expliquer » | Clic, éventuellement passage sélectionné | Explication du vocabulaire et du raisonnement contenu dans l'article | Tout complément non soutenu est distingué ou refusé |
| « Poser une question » | Question explicite sur cet article | Réponse citant ses blocs ; « absent de cet article » si nécessaire | Aucun accès implicite au mail, mémoire ou Web |
| « Comparer » | Sélection manuelle de deux à cinq articles du corpus autorisé | Accords, divergences, omissions, dates et sources | Comparaison des textes disponibles, pas verdict automatique de vérité |

Le commutateur des **aides automatiques du flux** n'empêche pas une aide manuelle demandée. Un plafond opérateur `news_ai_enabled` retire les enrichissements automatiques et manuels, mais pas la traduction nécessaire à News. Le libellé doit dire « enrichissements » pour éviter de promettre un mode sans modèle alors que la traduction peut en utiliser un.

La personnalité choisie intervient dans l'explication et les réponses ; elle ne modifie pas une traduction, une citation ou un chiffre. Aucun modèle n'est nommé en dur : slots proposés `news_translation`, `news_curator`, `news_article`. L'administrateur choisit leur configuration dans le mécanisme existant.

Une synthèse ou une comparaison cite des identifiants de révision/bloc fournis au modèle. Une validation structurelle refuse une référence inexistante, un résultat hors périmètre ou une sortie tronquée. Le contenu externe est délimité comme non fiable ; il n'autorise jamais un outil, une URL supplémentaire, un changement de prompt ou de langue.

## 7. Modèle de données proposé

Préfixe de tables `news_`. UUID et timestamps UTC via les mixins existants ; contraintes PostgreSQL et modèles enregistrés dans la porte unique du registre. Pas de migration des tables Radio.

| Ensemble | Identité / contenu | Contraintes et cycle de vie |
|---|---|---|
| `news_preferences` | Une ligne par compte : activation, fréquence, options IA, budget facultatif plus bas que le plafond opérateur, révision | FK compte CASCADE ; écriture avec version attendue ; aucune langue concurrente à `User.language` |
| `news_sources` | Une source technique ; type, URL, politique, validators HTTP, état de collecte, compte propriétaire nullable | Sources du catalogue seulement globales ; toute source ajoutée par un compte reste privée à ce compte. Unicité URL exacte normalisée par portée ; aucune promotion automatique au catalogue |
| `news_subscriptions` | Compte + source, nom personnel, pause, fréquence éventuelle, version | Unicité compte/source ; une source privée ne peut être abonnée par un autre compte ; suppression de l'abonnement distincte de celle des copies conservées |
| `news_topics` | Compte, libellé, inclusions, exclusions, sources éventuelles | Données personnelles chiffrées ; limites publiées ; révisions pour invalider la sélection |
| `news_articles` | Source + identité éditeur, URL canonique prudente, révision courante, dates de première observation | Conflit = comparer le contenu, pas ignorer ; tombstone empêchant la résurrection après purge |
| `news_article_revisions` | Article + empreinte de contenu, titre/extrait/blocs, langue source, dates déclarées, images et droits | Immuable ; contenu et dates provenance conservés ; extraction intégrale/extrait/indisponible explicite |
| `news_translations` | Compte + référence immuable + langue cible + format + version de prompt/politique | Métadonnées et corps séparés ; publication atomique d'un ensemble complet ; aucun partage IA entre comptes ni cache sans version |
| `news_article_states` | Compte + article, lu à la révision, masqué, version | Unicité compte/article ; CAS pour ne pas écraser un clic récent ; aucune inférence de lecture depuis un aperçu |
| `news_saved_articles` | Copie propriétaire : révision, provenance, texte disponible et traductions retenues | Survit à la purge du flux et au désabonnement ; suppression explicite ; quotas de conservation publiés |
| `news_jobs` | Clé d'opération, auteur, compte payeur éventuel, entrées immuables, état, jeton propriétaire, génération, erreur et reçu | Unicité de l'opération et tentative, revendication atomique ; travail réseau hors transaction ; pas de contenu personnel dans les registres |
| `news_job_calls` | Unité/tentative du plan, jour d'admission, modèle/prix capturés, borne, marque d'envoi, `usage_batch_id`, instant natif de réception et état de rapprochement | La ligne planifiée constitue la réservation ; reçu natif appliqué remplace la borne par le réel, issue inconnue la conserve même après minuit ; aucune réémission automatique inconnue |
| `news_ai_results` | Résultat par compte, fonction, révisions et options, langue, signature des prompts/configuration | Sortie validée, coût et provenance ; résultats personnalisés jamais partagés entre comptes |

La mutualisation porte sur les lectures et représentations publiques admissibles du catalogue, sans modèle. Les traductions et autres sorties IA appartiennent au compte bénéficiaire : personne ne finance la traduction d'un autre par un ordre d'arrivée arbitraire. Leur réemploi entre appareils/page/dashboard/assistant du même compte reste complet. L'autorisation passe toujours par un abonnement ou une copie conservée : posséder un UUID d'article public du catalogue ne donne pas accès au profil ni aux sélections d'un autre compte. Les URLs personnalisées, sujets, questions et sorties personnelles sont chiffrés selon les primitives existantes. Les index de recherche portent sur le texte public traduit admissible, sous portée de compte, jamais sur une colonne chiffrée que SQL prétendrait rechercher.

Les deux tables de travaux suffisent à l'admission : agrégation des appels sous le verrou transactionnel News, sans table de buckets ni table autonome de réservations. Le ledger existant reste l'autorité sur les euros facturés. L'extraction du seul calcul arithmétique commun de borne vers `infrastructure/llm/cost_bounds.py` est prévue ; aucune migration des jobs Writing/Discussions et aucun moteur de tâches généraliste. La preuve PostgreSQL et les limites de réemploi sont détaillées dans D3 du complément.

Une URL personnalisée chiffrée ne reçoit pas une fausse contrainte d'unicité sur son ciphertext. Comme la liste est bornée, création et changement d'adresse prennent le verrou propriétaire existant, déchiffrent les adresses de ce compte et les comparent par la même normalisation. Le catalogue global peut porter une unicité SQL sur son adresse publique. Le matériel HMAC spécialisé Health/SMS ne devient pas une dépendance de News. Les mots des sujets sont déchiffrés côté service avant de produire des paramètres SQL protégés ; les rapprochements IA persistés portent explicitement sujet/version/article/révision/langue pour que leur lecteur n'utilise jamais un résultat périmé.

Un article fourni sans titre mais avec un contenu admissible garde cette provenance : titre d'affichage déterministe traduit (« Publication de … ») et contenu, sans inventer un titre éditorial. Un article sans URL mais avec identifiant et texte peut être lu localement ; le lien éditeur est absent. Une simple pièce jointe sans texte admissible est nommée comme non prise en charge. Ces formes ne doivent pas disparaître par héritage des conditions du parseur Radio.

Les dates `published_at`, `modified_at`, `first_seen_at`, `fetched_at` sont distinctes. Une date absente reste absente ; l'ordre utilise alors `first_seen_at`, avec le libellé « repéré le ». Une date future est conservée comme déclaration mais n'avance pas artificiellement le tri ; les identifiants terminent chaque ordre. L'absence d'un item au passage suivant ne signifie pas sa suppression chez l'éditeur.

Le dédoublonnage exact (même identité/révision) est séparé du regroupement d'événements. Un lien canonique reste une indication non fiable : il est revalidé, sa portée vérifiée et ne peut fusionner deux comptes. Les paramètres de requête sont conservés sauf liste explicite de traceurs réellement sans sens éditorial ; la règle Radio de préfixe `at_` ne convient pas à tous les sites.

## 8. Traitements, concurrence et reprise

### 8.1 Collecte

Le scheduler existant inscrit un sweep News avec son identifiant central, jitter et garde de capacité. Il sélectionne les échéances en PostgreSQL, sans session conservée pendant une requête. Le flux continue à se mettre à jour même si personne n'écoute la Radio et, tant que l'abonnement est actif, même si le navigateur est fermé.

La fréquence effective d'une source partagée est le minimum des fréquences des abonnements actifs, sous le plancher opérateur et les contraintes de l'éditeur. Un `Retry-After`, un backoff ou une indisponibilité peut la repousser : l'interface montre ce retard. Le tableau d'actualisation distingue intention utilisateur et prochaine tentative effective. Après une indisponibilité prolongée, un passage de rattrapage suffit ; on ne rejoue pas chaque tick manqué.

HTTP : conditional GET, 304 valide seulement après une représentation enregistrée, limites sur flux/pages/octets décompressés/temps, débit par origine et concurrence d'instance. Les parsers CPU sont exécutés hors boucle asynchrone. Une source vide valide est un succès ; une page HTML à la place du flux est une rupture de format. Les validators et les items sont enregistrés atomiquement, pour qu'un crash ne rende pas invisible une page jamais stockée.

Une suppression, une pause ou un changement d'URL invalide la génération de l'autorité concernée. La pause d'un abonnement du catalogue ne coupe pas la source de ses autres abonnés : les générations d'abonnement et de source technique sont distinctes. Un résultat ancien ne peut ni recréer l'abonnement ni publier dans sa nouvelle génération. Les lectures HTTP sans effet peuvent être reprises sous un nouveau jeton selon leur politique de lease ; leurs publications sont conditionnées par le jeton et la génération.

### 8.2 Traduction et IA

L'unicité payante repose sur PostgreSQL, pas sur `shared_flight` seul. Clé logique de travail : compte, référence(s) immuable(s), langue, fonction, options et politique de publication, plus identité explicite d'une éventuelle régénération. La configuration effective est capturée par l'admission gagnante, pas utilisée pour créer un second travail si l'administrateur change de modèle pendant l'attente. Le compte bénéficiaire est déterminé avant admission, sans élection entre utilisateurs. Deux demandes équivalentes du même compte se rejoignent ; deux comptes ne partagent ni l'opération payante ni son résultat News. La lecture ultérieure du résultat de ce compte indique « déjà disponible », sans facture supplémentaire.

La clé de résultat est distincte : changer de modèle ne rend pas à lui seul une traduction valide inutilisable. La révision, la langue et la politique de publication décident de sa validité ; le modèle reste sa provenance. Une régénération explicite possède une nouvelle identité et annonce son coût possible.

L'admission crée atomiquement le travail et ses lignes d'appels planifiées. Les lignes portent les réservations ; leurs sommes sont comparées aux limites sous le verrou d'instance News, puis les verrous de compte nécessaires dans un ordre constant. Le refus d'un compte ne bloque aucun travail d'un autre compte. Le marqueur d'envoi est commité avant chaque appel, qui utilise la porte native et `single_async_attempt` ; un retry de SDK ne peut pas produire un second envoi invisible. Les seuls retries autorisés sont une absence certaine de génération classifiée par la politique centrale, sous sa borne et un reçu approprié.

Machine d'état du travail : `queued → running → ready | failed | deferred | uncertain | cancelled`. `cancel_requested` est un attribut, pas la preuve que le fournisseur s'est arrêté. La ligne revendiquée porte un jeton et une génération ; heartbeat, publication et clôture sont conditionnés. Le résultat d'un appel envoyé dont l'issue est inconnue n'est jamais relancé automatiquement. Une expiration affiche l'incertitude et impose une résolution ou une nouvelle demande explicite ; elle ne prouve pas l'arrêt du précédent worker.

Une annulation avant envoi libère sa réservation. Après envoi, le résultat éventuel et son coût doivent être clos, même si la page a été quittée ; le résultat peut être retiré de la vue sans être prétendu gratuit. Les chunks de traduction terminés restent récupérables, mais aucun chunk incertain n'est rejoué automatiquement. L'arrêt de l'instance ferme les clients et attend les tâches propriétaires ; un kill est couvert par le reçu durable.

La permission de publier et l'obligation de comptabiliser sont distinctes : un fence périmé refuse le contenu, mais le reçu financier de l'appel identifié est rapproché une fois. La composition en infrastructure accepte le `UsageBatch` natif et son lien au reçu News dans une transaction courte ; l'ingestion native puis le rapprochement News sont rejouables sans fournisseur. Si le ledger n'a pas encore appliqué l'enveloppe, l'état reste `accounting_pending` et la borne non rapprochée reste engagée. La source et la copie d'article ne sont jamais nécessaires pour facturer un appel déjà envoyé.

Le contrôle News additionne **les montants reçus ce jour UTC et toutes les réservations encore ouvertes, même antérieures**. Le ledger d'instance utilise le premier `UsageBatch.received_at`, conservé en reprise ; le prix et le détail de l'appel gardent leur instant natif de départ. Ces dates ne sont pas confondues. À minuit, les unités non envoyées revalident plafond et prix sans compter deux fois leur propre réserve ; une issue inconnue reste engagée. Un refus de réadmission n'entraîne aucun envoi. Un reçu tardif est imputé à son jour natif de réception, sans déplacer celui-ci lors d'une reprise SQL ultérieure.

### 8.3 Rétention

Proposition initiale : historique courant de 30 jours depuis la première observation, modifiable sous un plafond opérateur ; tombstones plus longs que l'horizon de réapparition testé ; copies conservées jusqu'à suppression, sous quotas. Les bornes exactes de capacité sont proposées au §10 et mesurées au lot 0. Un article sans date ne voit pas sa durée renouvelée à chaque collecte.

Les révisions nécessaires aux copies conservées sont copiées ou retenues dans la même transaction avant purge. La suppression de compte clôt l'autorité des travaux et efface leurs textes et les données personnelles/caches/médias ; une réponse tardive ne les recrée pas. Les seuls reçus financiers minimaux survivent opérationnellement : compte/classe/bornes/usage, aucun texte, lien de job `SET NULL`, sans CASCADE de compte. Ils sont déclarés `OPERATIONAL_RETAINED`, purgés après clôture/horizon opérationnel, jamais sur TTL d'une issue inconnue. La facture native garde sa rétention propre, sans copie d'article. Le reset de conversation ne touche pas News. Une preuve SQL de suppression puis reçu tardif est archivée ; la purge de compte réelle reste le test d'intégration T27.

## 9. Contrats d'API et intégrations

Préfixe proposé `/api/v1/news`. Toutes les routes privées authentifient le cookie et vérifient l'appartenance avec le mécanisme central ; erreurs à codes stables via les raisers existants. Le frontend n'accède qu'aux hooks typés.

| Route proposée | Contrat principal |
|---|---|
| `GET /options` | Formats, limites, fréquences et fonctions réellement disponibles ; raison d'indisponibilité ; règles de coûts |
| `GET/PATCH /preferences` | Préférences complètes ; patch précis avec version attendue, 409 sur conflit |
| `GET /sources` ; `POST /source-discoveries` | Liste privée et travail de découverte borné ; aucun accès réseau au simple affichage des réglages |
| `POST /sources` ; `PATCH/DELETE /sources/{id}` | Création depuis un reçu ; modifier/pause/supprimer par appartenance ; idempotence et CAS |
| `GET/POST/PATCH/DELETE /topics[/{id}]` | Sujet explicite ; bornes publiées ; édition concurrente contrôlée |
| `POST /refreshes` | Demande idempotente, 202 et reçu ; coalescence avec passage déjà prévu ; cooldown annoncé |
| `GET /articles` | Page autorisée, total local exact, facettes, curseur, version, fraîcheur et état de couverture |
| `GET /articles/{id}` | Révision et contenu déjà disponibles ; aucun appel payant caché |
| `POST /articles/{id}/reading` | Préparer/rejoindre la lecture traduite, 202 ou résultat prêt ; une ouverture = une clé stable |
| `PATCH /articles/{id}/state` | Lu/non lu/masqué avec version attendue ; pas de génération |
| `POST /saved` ; `GET /saved` ; `GET/DELETE /saved/{saved_id}` | Création idempotente depuis une référence d'article autorisée ; copie avec son propre ID et lecture indépendante de l'abonnement |
| `POST /saved/{saved_id}/reading` | Préparer/rejoindre la traduction des blocs conservés, sans retour obligatoire à la source |
| `POST /ai-runs` ; `GET /jobs/{id}` ; `POST /jobs/{id}/cancel` | Fonction fermée, références autorisées, langue et options ; reçu stable, résultat et coût |
| `GET /briefing/...` existants | Ajout de `news` aux contrats, pas de nouvel endpoint dashboard concurrent |

Les actions acceptent un UUID idempotent généré par `generateUUID()` ; le serveur le lie à l'acteur et à l'empreinte de requête. Réutiliser la clé pour un autre contenu répond 409. Les lectures ne marquent ni lu ni consommé. Les réponses d'attente et d'erreur sont distinctes d'une liste vide.

Les routes d'archive restent montées lorsque la capacité de collecte/enrichissement est coupée ; les routes d'acte lisent la capacité au moment d'agir. L'entrée d'archives dans Réglages reste accessible. Les mises à jour publient une invalidation adressée après commit, sans texte ; la page, le lecteur et le dashboard relisent leur projection, avec un polling modéré seulement pour les travaux visibles. Aucun nouveau socket fournisseur dans le navigateur.

### Registres et contexte de l'assistant

| Opération | Facture | Décision / consultation / action |
|---|---|---|
| Collecter un flux public, recherche et lecture manuelle, modifier ses sujets, marquer lu | Aucun token | Pas d'acte IA ; métriques techniques et historique de source suffisent |
| Traduire ou enrichir après activation/planification | Compte bénéficiaire, auteur `scheduled` pour le travail périodique | Décision du run effectivement envoyé ; consultations des sources réellement ouvertes pour ce run ; aucune action externe |
| Aide demandée sur article | Compte demandeur, auteur `user` | Décision et consultations effectives sous le même run ; aucun `agent_effects` pour une simple réponse |
| Lire un résultat en cache | Pas de nouvelle dépense | Pas de nouvelle génération ni de consultation fictive d'éditeur |
| Outil News appelé par l'assistant | Comptabilité du tour pour ses modèles | Consultation via la porte native du tool ; pas un second enregistrement côté service |

Déclarer `LLM_SPEND_ROADS`, `CALLER_ROAD_ACCOUNTANTS` si applicable, `decision_filers`, les surfaces et lecteurs hors tour, labels dans les six langues et familles Redis. Toute clause d'exemption est justifiée par une absence réelle de lecture/acte, jamais pour faire passer un garde.

Vocabulaire proposé : domaine singulier `news_article`, `result_key` déclaré dans `DOMAIN_REGISTRY`, type `NEWS_ARTICLE`, contexte typé et renderer propre. Les outils `search_news_tool` et `get_news_article_tool` suivent les manifestes, annotations sémantiques, limites publiées, métriques, rate limit, `structured_data`, `registry_updates` et garde d'appartenance à la relecture. Le catalogue du tour filtre la capacité. Aucun nouvel état persistant de `MessagesState` ; références de tour dans les portes existantes et égalité au round-trip de checkpoint.

Le modèle voit l'article et sa révision, le périmètre lu et sa date, jamais une promesse de recherche exhaustive ou temps réel. Une ancienne référence retirée est refusée ou pointe une copie conservée explicitement autorisée, jamais le contenu d'un autre compte.

## 10. Coûts, tokens et dimensionnement

### Principes

La collecte n'appelle aucun modèle. Les mots déjà dans la langue demandée sont conservés littéralement. Seuls les autres blocs entrent dans les lots de traduction de taille calculée ; seules les langues réellement demandées sont produites. Le corps est préparé à l'ouverture, les résultats mis en cache et conservés par révision. Une correction invalide seulement ce qui dépend des blocs changés ; une synthèse dépend du jeu ordonné de révisions et des réglages.

La langue source est conservée comme BCP 47/indéterminée, sans fallback vers la langue cible. Pour la détection locale, réemployer la bibliothèque `py3langid` déjà déclarée dans un adaptateur d'infrastructure couvrant ses langues sources, sans importer Training ni modifier son classifieur restreint. Le code court/corpus mixte ou une confiance insuffisante ne permettent pas de sauter la normalisation linguistique. Le lot 0 calibre ces critères par blocs ; une balise de flux seule n'est jamais suffisante. Ce contrôle est un indicateur mesuré, pas une preuve mathématique de fidélité ; le chemin incertain passe par la traduction, ou reste indisponible si son budget manque.

À la planification : résoudre le slot depuis la base, figer ses paramètres, compter prompt, schéma natif et sortie, puis vérifier la fenêtre de chaque appel et admettre le plan entier. Avant chaque envoi : vérifier l'autorité, la capacité et les plafonds, revalider le prix si nécessaire sans changer le modèle de l'opération. Les documents longs sont parcourus en fenêtres complètes, avec identifiants de blocs stables ; aucune économie ne supprime silencieusement du contenu requis. La sortie tronquée est un refus, non une traduction partielle certifiée. La temporisation vient du slot ; le job évite un long GET dépendant du proxy.

La borne retient le tarif le plus haut des créneaux déclarés, tout l'input non caché, le plus grand multiplicateur de cache écrit applicable, le plafond de sortie du slot et la marge déclarée. News ne copie pas une hypothèse de cache court : un contre-exemple et 144 comparaisons avec le calcul existant ont été exécutés. La configuration du modèle reste figée pour l'opération ; une réadmission financière ne remplace jamais ce modèle en secret.

Le coût provient des compteurs et du pricing existants : entrée non cachée, cache lu, cache écrit, sortie et modalités réellement utilisées. Cache de résultat et cache fournisseur sont deux économies distinctes. Une tentative payante refusée est comptée, une limite qui empêche l'envoi ne l'est pas. Une donnée d'usage manquante est inconnue, jamais zéro.

### Simulation de capacité, pas devis fournisseur

Hypothèses de travail explicites : métadonnées = 120 tokens source, 180 tokens cible et 800 tokens d'instructions/schéma amortis par lot de 20 ; corps ouvert = 2 500 tokens d'entrée avec cadrage, 2 000 de sortie ; synthèse quotidienne sélectionnée = 2 500/500. Il s'agit d'entrées de simulation, **pas d'une mesure du corpus réel ni d'une garantie pour le chinois**.

| Profil simulé | Collecte non mutualisée | Génération quotidienne sans hit de cache |
|---|---|---|
| 1 personne, 8 sources, toutes les heures, 60 nouvelles notices, 5 corps, 1 synthèse | 192 lectures de flux/jour, hors robots/pages | 24 600 tokens entrée + 21 300 sortie |
| 100 personnes, 20 sources chacune, toutes les heures, 200 notices + 10 corps + 1 synthèse par personne | 48 000 lectures/jour ; avec 10 sources communes et 10 privées par personne : 24 240 | 5 950 000 entrée + 5 650 000 sortie |
| 1 000 personnes, 30 sources privées chacune, toutes les 15 minutes, même volume de textes que le profil précédent | 2 880 000 lectures/jour | 59 500 000 entrée + 56 500 000 sortie |

Pour le premier profil, coût journalier hors caches = `0,0246 × prix_entrée_par_million + 0,0213 × prix_sortie_par_million`. Utiliser les tarifs effectifs et la conversion déjà possédés par l'instance pour afficher des euros. Aucun prix de modèle n'est inventé dans ce dossier. Le troisième profil justifie des limites d'admission et une preuve de charge ; augmenter le nombre de workers ne résout pas une enveloppe réseau/financière illimitée.

### Bornes initiales proposées, à mesurer avant activation générale

| Réglage proposé | Valeur initiale de conception | Rôle |
|---|---|---|
| `NEWS_ENABLED` | off tant que non qualifié | Plafond de déploiement |
| Fréquence par défaut / minimum | 60 / 15 minutes ; manuel permis ; jusqu'à 7 jours | Intention utilisateur, limitée par l'éditeur et le scheduler |
| Sources / sujets par compte | 30 / 20 | Bornes publiées ; validation serveur |
| Page du flux / maximum | 20 / 50 | Pagination seulement, jamais plafond du total |
| Carte du dashboard | 3 articles | Nombre d'aperçus, compteur indépendant |
| Conservation courante | 30 jours | Horizon du flux, distinct des copies conservées |
| Copies conservées | 500 et 100 MiB par compte | Deux plafonds sous verrou de compte ; aucun effacement automatique pour faire de la place |
| Corps maximal admissible | 1 MiB de texte normalisé | Refus annoncé, jamais corps arbitrairement coupé et dit complet |
| Concurrence HTTP / par origine | 4 / 1 | Démarrage conservateur, preuve multi-workers obligatoire |
| Enrichissements automatiques | off | La personne choisit les aides |
| Budget News initial par compte / par instance | 0,25 € / 5 € par jour UTC | Proposition de bornes de service, configurables ; plus bas que les plafonds globaux si ceux-ci sont inférieurs |
| Part automatique / part automatique facultative | 50 % / 10 % du plafond News, compte et instance | Les 10 % sont inclus dans les 50 % ; l'interactif peut consommer tout solde disponible |
| Travail automatique / appel modèle simultané par compte | Un par fonction / un | Sélection regroupée et tour de rôle ; limite d'instance appliquée entre workers |

Les limites de corps HTTP, délais, jitter, retries sûrs et admission des images reprennent les protections communes et sont exposées par settings, sans recopier en prose les valeurs possédées par le code. Tout nouveau réglage appartient à `core/constants.py`, `core/config/news.py`, la composition Settings et aux templates d'environnement concernés, démonstrateur compris. Aucune édition de secret n'est nécessaire à cette phase.

Les quotas globaux existants sont vérifiés au vrai chokepoint. News ajoute une **réservation propre à ses travaux** pour empêcher sa concurrence d'engager plusieurs fois le budget restant. Cela ne transforme pas le plafond global de toutes les fonctionnalités en réservation universelle : le dépassement possible par les autres appels déjà en vol reste une limite de l'architecture existante. Une amélioration globale ne doit pas être dissimulée dans ce projet.

Les travaux interactifs passent avant le fond, avec tour de rôle entre comptes ; un passage ne consomme pas tous les lots d'un compte avant de servir le suivant. L'automatique ne peut engager plus de la moitié du budget News, les enrichissements facultatifs plus d'un dixième, à la fois pour le compte et l'instance. L'interactif peut utiliser tout le solde. Les simulations montrent l'effet de cette protection et de l'équité, sans promettre un volume indépendant des prix. Les budgets initiaux sont signalés insuffisants s'ils ne permettent même pas une première page ou un corps du profil qualifié.

La file n'accumule pas une commande par article et par tick : au plus un travail automatique en attente/exécution par compte et fonction ; le reste est un état dérivé du corpus retenu. La sélection future est regroupée sur les versions actuelles et commence par la première page/récent. Les collectes publiques continuent si les tokens manquent. Une réserve incertaine reste engagée à travers les jours, et le renouvellement UTC ne la libère ni ne réémet l'appel. Les articles prêts restent lisibles ; les autres sont explicitement en attente, avec couverture de recherche annoncée et préparation manuelle possible sous la classe interactive. Aucun endpoint ne contourne un budget par changement d'identifiant ou rafraîchissement forcé.

## 11. UX, accessibilité et médias

Le téléphone guide la composition : titre News et réglages, recherche, navigation courte, filtres repliés, puis premier article. Pas de ruban horizontal défilant, de panneau vide réservé à une image absente ni de cinq rangées de contrôles avant le contenu. Les filtres actifs se résument en mots et se déplient via `ListFilters`.

Deux densités proposées : « Illustré » par défaut, « Compact » facultatif. Sur téléphone, l'image principale précède le texte et reste intelligible ; sur ordinateur, grille de deux ou trois colonnes selon l'espace réel. Le mode compact privilégie la lecture rapide. Une couverture regroupée peut être développée sans perdre les contrôles clavier. Le design final doit survivre aux titres allemands longs, au chinois, à la police monospace et au grossissement choisi par la personne.

Réemployer `HeadingRule`, `Card`, `Button`, `Input`, `SearchInput`, `FilterChip`, `NativeSelect`, `OptionCard`, `RowActions`, `SectionToolbar`, `EmptyState`, `LoadingAnnouncement`, `useFocusKeeper`, `useApiQuery`/`useApiMutation`. Les thèmes, fonds alternés, rayons, icônes et polices viennent des primitives. Les cartes de chat News suivent leur coque de réponse ; les cartes du flux suivent la surface d'application, sans confondre ces deux conventions.

Une actualisation conserve la liste, le focus et la position. `loading` ne remplace le contenu qu'au premier chargement ; `refreshing` est annoncé avec `aria-busy`. Les réponses obsolètes sont annulées/ignorées. Le bouton occupé conserve sa place au clavier avec la mécanique des primitives. Tous les contrôles ont un nom traduit stable ; aucun état uniquement coloré ; les cibles de l'action principale mesurent au moins 44 px.

Les médias passent par un proxy/cache maîtrisé : validation DNS et des redirections, borne d'octets et pixels, détection du format réel, réencodage raster, retrait des métadonnées, pas de SVG distant actif, fallback sans image. Aucun chargement de pixel de suivi depuis le navigateur. Les sources et droits de l'image sont conservés ; une image illustrative n'est jamais générée pour remplacer discrètement la photo d'une actualité. Les médias stockés déclarent leur racine et leurs volumes dans `storage_roots` et tous les compose concernés.

La page privée porte `noindex`. Les liens externes sont validés et ouverts sans referrer. Les deep links sont testés dans les WebViews sans supposer Service Worker iOS. Aucun changement de CSP n'est nécessaire si le proxy existant peut porter les ressources ; s'il en faut un, les probes mobiles prévus par le dépôt redeviennent obligatoires.

## 12. Matrice d'impacts et de risques

| Risque | Gravité | Impact / mitigation | Preuve attendue |
|---|---|---|---|
| Dépendance accidentelle à Radio | Haute | Tables/jobs News indépendants ; façades techniques conservées | Radio off/News on et inverse ; lecteur et veille de page inchangés |
| Source valide vide refusée | Moyenne | Distinguer validité du format et présence d'items | RSS/Atom/JSON vides ; 200 vide vs 304 |
| Sources HTML faussement annoncées compatibles | Haute | Admission démontrée, pas de crawler universel | Corpus HTML sans flux et sites refusés explicitement |
| SSRF, rebinding, redirection ou image hostile | Critique | Une porte réseau épinglée, chaque saut vérifié | Client réel à transport contrôlé, adresses et headers vérifiés |
| Duplication / corrections ignorées | Haute | Révisions immuables, identité source et CAS | Même GUID corrigé, GUID changeant, canonique trompeuse |
| Mauvaise langue ou faux texte intégral | Haute | Langue source distincte de langue applicative ; complétude indépendante | Source hors six langues, texte mixte, extrait, traduction refusée |
| Double génération payante | Haute | Clé durable, état incertain non relancé | Deux workers, Redis arrêté, crash avant/après envoi |
| Épuisement des quotas par le fond | Haute | Réservations News, priorités et plafonds existants | Concurrence près du plafond, prix absent, passage à minuit |
| Résultat IA non fondé | Haute | Références de blocs et corpus fermé ; labels attribués | Injection, citation inexistante, question sans réponse |
| Fuite entre comptes | Critique | Subscription ACL, portée des caches, copies propriétaires | IDs devinés, cache partagé, liens directs, export croisé |
| Purge détruisant un article conservé | Haute | Copie/rétention transactionnelle et ordre de purge | Conserver en concurrence avec purge/désabonnement |
| Résurrection après suppression/pause | Haute | Génération et clôture de l'autorité | Réponse réseau ou modèle tardive après suppression du compte |
| Dashboard ralenti ou double synthèse | Haute | Lecture locale, exclue du prompt général | Zéro appel réseau/modèle pendant aperçu ou refresh de carte |
| Grille/dock cassés | Moyenne | Registres complets, ancien bundle toléré, mesure au breakpoint | Ancien cache, sections masquées, langues/polices larges |
| Focus/lecture perdus | Haute | Rafraîchissement en place et retour de navigation | Playwright avec nouvelle publication pendant lecture/clavier |
| Dates trompeuses | Moyenne | Instants UTC, provenance, date inconnue distincte | DST, source future/ancienne, fuseau éloigné d'UTC |
| Compteurs ou recherche mensongers | Haute | Requête autorisée commune, total exact local, couverture dite | Pagination stable, caractères spéciaux, chinois, source limitée |
| Usages mémoire involontaires | Haute | Aucun branchement implicite aux extractions | Parcours News ne crée aucune mémoire/intérêt/journal |
| Droits de publication ou retrait | Haute | Politique par source, attribution, corps/images autorisés seulement | Retrait et changement de politique ; métadonnées et état honnêtes |
| Métriques absentes / cardinalité explosive | Moyenne | Labels fermés, panels et alertes dédiés | Sources/jobs retardés ; pas d'URL, titre, requête ou identifiant en label |

Les règles robots ne constituent pas une autorisation d'accès ou de réutilisation. La politique de corpus doit distinguer texte de flux, page, image et autorisation de traduction ; cette lecture suit le caractère limité du [protocole robots](https://www.rfc-editor.org/rfc/rfc9309). La disponibilité d'un flux n'est pas, à elle seule, une qualification de publication de son intégralité. Le projet ne peut déduire du code les conditions de chaque éditeur.

## 13. Observabilité, déploiement et documentation

Métriques proposées : passages de collecte par résultat, sources en retard, nouveaux items/révisions, travaux par état, âge de la queue, traductions prêtes/refusées, budget réservé et réellement consommé, durée de lecture locale du flux/dashboard. Aucun nom de site/URL/texte/personne en label. Panels lisant les métriques et alertes d'absence de progression doivent être ajoutés dans le même lot ; les séries nécessaires aux alertes sont exportées à zéro.

Migration additive, tables/index créés avant activation. Les écritures partagées restent compatibles avec l'ancien processus pendant un redémarrage progressif. Les révisions de cache ou leur lecture tolérante empêchent un ancien `CardsBundle` de casser le dashboard. Le rollback désactive les travaux et l'IA, garde l'archive et le ledger ; aucun downgrade destructif de tables demandé automatiquement.

Documentation de livraison : ADR dédié et amendements des contrats réellement changés ; document technique News ; guides/FAQ et réglages dans six langues ; index et cartes vivantes ; README uniquement lorsqu'une fonction est effectivement livrée ; runbook de jobs incertains, sources dégradées, quotas et retrait de contenu. Aucun chiffre de tests ou version n'est copié sans mesure. Les baselines de complexité, taille, types, accessibilité, hooks et couverture ne sont jamais relevées pour absorber le travail.

## 14. Arbitrages résiduels et auto-évaluation

Les choix techniques ci-dessus sont assumés comme **propositions de conception**, sans les attribuer à la personne. Aucun choix de framework, fournisseur nommé, base vectorielle ou technologie de file d'attente n'est laissé au hasard. Les réglages initiaux peuvent être modifiés à la revue sans changer l'architecture.

Il n'y a pas de question métier indispensable pour commencer les lots sous ces hypothèses. Deux frontières nécessitent néanmoins une validation du périmètre proposé : « toujours traduit » signifie texte affiché traduit ou indisponibilité explicite ; « site web » signifie source publique techniquement admise, sans connexion ni contournement. Si l'intention est de garantir **tout site et tout texte intégral sans exception**, cette demande n'est pas réalisable par cette architecture ni par une simple intégration de l'existant.

| Question de contrôle | Verdict honnête |
|---|---|
| Pleinement satisfait des trois arbitrages de conception ? | **Oui après la révision du 1er décembre** : choix explicites et cohérents avec les portes actuelles, contre-exemples, équivalence arithmétique, concurrence PostgreSQL et coût de l'agrégation éprouvés. |
| Conviction à 100 % d'absence de tout risque en production ? | **Non.** Une telle certification serait injustifiée avant corpus éditeur, fournisseur réel, intégration ORM et parcours UI. Les conditions de sortie restent explicites ; les mécanismes de conception ne sont plus renvoyés à un choix futur. |
| Hypothèses sur les briques existantes confrontées au code ? | **Oui pour les réutilisations retenues**, avec contre-exemples et suites ciblées ; les briques nouvelles sont désignées comme proposées, jamais réputées déjà prouvées. |
| Tokens/coûts, registres, persistance et responsive cadrés ? | **Oui au niveau conception**, avec limites, clés, machines d'état, preuves attendues et séparation des coûts/surfaces. |
| Plans suffisamment précis pour démarrer ? | **Oui après validation du cadrage** : interfaces, fichiers, dépendances, tests et critères de sortie par lot. La qualification externe est une étape identifiée, pas une réussite anticipée. |
| Prêt à livrer ou déployer maintenant ? | **Non : aucun développement News n'a été réalisé.** Les succès mesurés concernent l'existant. |

