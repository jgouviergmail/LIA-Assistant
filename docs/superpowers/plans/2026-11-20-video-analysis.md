# Vidéo dans LIA — analyse fonctionnelle et technique préalable

Date : 20 novembre 2026. Statut : proposition de conception et planification, sans implémentation métier.

Le [plan TDD](2026-11-20-video-implementation-plan.md) et la [spécification de référence](../specs/2026-11-20-video-domain-design.md) accompagnent cette analyse. Le développement n’est pas engagé par ce document.

## 1. Alignement et décisions prises pendant l’analyse

L’objectif est un espace **Vidéo** dans l’en-tête de LIA permettant de découvrir, rechercher, choisir et retrouver des programmes TV, films et séries, avec une sélection personnelle, des rappels et une assistance éditoriale. Les mêmes faits et opérations doivent être accessibles à l’assistant en Pipeline et en ReAct.

Le prototype est une référence fonctionnelle avancée, pas un service à connecter tel quel. Le dépôt privé [Video](https://github.com/jgouviergmail/Video/tree/0875b4c5d8d46bc2e5309c30ffb6e1c12d0fd0a1) a été inspecté à une révision figée : `0875b4c5d8d46bc2e5309c30ffb6e1c12d0fd0a1`. Ses fichiers texte pertinents ont été conservés uniquement dans le répertoire de travail jetable de cette analyse.

Les dernières instructions du propriétaire sont déterminantes :

1. **TMDB remplace AlloCiné et les catalogues fabriqués par Gemini** pour le cinéma, les œuvres et les offres streaming. Le premier accord donné pour AlloCiné a été remplacé par ce choix.
2. La clé est **une clé serveur de l’instance dans le .env**, pas une clé demandée aux utilisateurs. `TMDB_API_KEY` a été ajoutée au .env local et testée. Sa valeur n’est reproduite ni ici, ni dans les scripts de sondage, ni dans les exemples.
3. **Tout contenu affiché hors titres d’œuvres doit être dans la langue de l’utilisateur.** Les traductions natives de TMDB sont utilisées lorsqu’elles existent ; les textes manquants passent par la traduction LLM. Une interface traduite avec des synopsis étrangers ne satisfait pas la demande.
4. Après examen des postes de traduction existants, le propriétaire a finalement choisi des **postes Vidéo spécifiques**, pour régler séparément modèle, volumétrie et fréquence. La proposition finale est `video_translation`, `video_curator` et `video_editorial`.
5. Exécution ultérieure strictement INLINE ; aucune opération Git ni délégation à un sous-agent.

Le .env est la seule configuration applicative modifiée pendant cette analyse. Aucun serveur n’a été redémarré, aucune migration appliquée, aucun appel LLM effectué. L’ajout de la clé ne constitue pas une intégration TMDB active dans l’application.

## 2. Périmètre fonctionnel et critères d’acceptation

| Parcours | Comportement cible | Frontière réelle |
|---|---|---|
| Découvrir | Sélections TV, streaming et cinéma ; recherche, genres, humeur, dates et pays ; rafraîchissement en place | Une sélection éditoriale n’est pas un inventaire exhaustif des plateformes |
| Guide TV | Chaînes dynamiques, direct, aujourd’hui/demain, horaires et progression ; détail et rappel | XMLTV France fournit le guide du prototype ; TMDB ne fournit pas de grille TV linéaire |
| Streaming | Films et séries, fournisseurs disponibles pour le pays, abonnement/gratuit/publicité/location/achat distingués | La présence sur une plateforme ne prouve pas les droits du compte ni tous les épisodes disponibles |
| Cinéma | Sorties et films à l’affiche selon le pays, dates de sortie, affiches et informations sourcées | TMDB ne fournit pas les séances des salles locales ni un service de réservation |
| Fiche | Synopsis, genres, durée connue, distribution, réalisation, classification, dates, offres, sources, bande-annonce | Aucun défaut inventé pour une donnée absente ; une note TMDB n’est pas une note de presse |
| Ma sélection | Favoris, œuvres à voir plus tard et rappels réellement armés. Chaque catégorie possède son filtre. | Une œuvre peut être favorite et à voir. Enlever une marque conserve l’autre. Un élément sauvegardé garde son instantané. |
| Mes préférences | Genres, plateformes déclarées, chaînes, pays du catalogue, filtres, avance du rappel | Les abonnements sont déclaratifs ; pas d’authentification Netflix/Prime ni de vérification de paiement |
| Curateur | Demande libre, affinages, contraintes de durée/format/âge, suggestions et parcours de soirée | Un résultat sans candidat compatible est un résultat légitime ; aucune contrainte dure relâchée en silence |
| Choix à plusieurs | Deux à quatre personnes saisies manuellement, souhaits et compromis expliqués | Pas de consultation des profils privés de ces personnes ni de session vidéo partagée |
| Comparateur | Deux ou trois candidats, avantages, limites, verdict et absence éventuelle de gagnant | Les identifiants proposés doivent appartenir à la sélection comparée |
| Fiche éditoriale | Lecture LIA des faits disponibles, raisons d’intérêt, prolongements ; citations des éventuels enrichissements | Réception critique, prix et disponibilité ne sont jamais déduits du seul modèle |
| Goûts vidéo | Synthèse explicable à partir des préférences et favoris explicites | Aucun portrait psychologique automatique, historique de visionnage inventé ou « rentabilité » de tout un abonnement sur une petite sélection |
| Briefing | Texte court sur les programmes retenus ; lecture audio sur demande ; texte disponible si la voix échoue | Réutilisation de la voix et du comptage natifs ; pas de nouvelle chaîne Gemini TTS |
| Dictée | Saisie de la demande par les fonctions STT existantes | Permission refusée, API absente et WebView dégradent vers la saisie |
| Assistant | Lecture du catalogue, détails, préférences, sélection, alertes et résultats IA ; opérations équivalentes à celles de la page | Les nouvelles capacités rejoignent les tools dans le même lot, pas dans une phase ultérieure |

Les titres restent les titres officiels de la source, avec titre original conservé. Une variante officielle localisée fournie par TMDB peut être affichée ; le LLM ne traduit ni ne réécrit le champ titre. Les marques, identités de personnes, identifiants et liens restent des identités ; leurs libellés, fonctions, descriptions et explications sont localisés.

Le périmètre ne comprend pas l’hébergement de longs-métrages, le contournement des DRM, la connexion aux comptes des plateformes, une billetterie, ni une grille TV internationale dont aucune source n’a été fournie. La langue chinoise est prise en charge même lorsque le pays de disponibilité choisi n’est pas couvert.

## 3. Faits vérifiés, propositions et limites

### 3.1 Mesures des sources

Sondes réalisées le 20 novembre, sans modèle ni requête payante LLM. Les mesures sont des observations datées, pas des garanties de couverture future.

- XMLTV : réponse de 6 073 042 octets décodés, 30 chaînes, 8 243 diffusions, dates de début du 19 au 28 novembre. Le flux observé déclare une DTD et est servi compressé. Le parseur doit lire le document sans charger de DTD externe ; le plafond doit porter sur les octets **décompressés**. Le prototype réduit lui-même la fenêtre à aujourd’hui/demain.
- TVmaze : le calendrier du 20 novembre contient 132 épisodes associés à plusieurs pays ou à des chaînes globales. Son endpoint n’est pas une preuve d’accès en France. Cette source n’est plus nécessaire dans l’architecture cible TMDB ; aucune chaîne de secours TVmaze/Gemini n’est conservée.
- AlloCiné : l’ancien parseur a produit 26 puis 15 fiches sur deux pages lues ; ces comptes ne constituaient pas des comptes de séances locales. Cette collecte est **hors architecture finale** après le choix TMDB.
- TMDB : une sonde finale de 21 requêtes a répondu HTTP 200 sur les 21 requêtes, avec authentification valide, configuration d’images, fournisseurs, genres chinois, classifications, fiches film/série, six langues et six requêtes cinéma régionales.
- L’appel de détail film accepte effectivement les sous-ressources testées avec `append_to_response` : crédits, sorties/classifications, vidéos, fournisseurs, traductions et identifiants externes. Le détail de série accepte les sous-ressources testées correspondantes. Cela ne justifie pas de charger toutes ces données pour chaque carte.
- Une contre-sonde a confirmé une limite importante : une recherche streaming annonce 20 001 films et 1 001 pages, mais la page 500 répond et la page 501 est refusée (HTTP 400, code fournisseur 22). Le total annoncé doit rester distinct de l’ensemble effectivement accessible ; l’interface et l’assistant publient cette coupe et proposent d’affiner les filtres. Le streaming séries observé dépasse également cette borne de pagination.
- La fenêtre `now_playing` observée allait jusqu’au 25 novembre, après la date de la sonde. Une carte « déjà sorti » vérifie donc la date de sortie régionale et son type ; le nom de l’endpoint ne suffit pas. Un détail série réel renvoyait une liste de durées vide : aucune durée par défaut n’en est déduite.

| Langue LIA | Locale TMDB testée | Pays testé | Cinéma : requête acceptée | Pays annoncé par TMDB pour les offres streaming |
|---|---|---|---|---|
| fr | fr-FR | FR | Oui | Oui |
| en | en-US | US | Oui | Oui |
| es | es-ES | ES | Oui | Oui |
| de | de-DE | DE | Oui | Oui |
| it | it-IT | IT | Oui | Oui |
| zh, backend zh-CN | zh-CN | CN | Oui | **Non** |

La sonde de classification cinéma ne renvoie pas non plus de table CN. Une réponse cinéma valide pour CN ne démontre ni une offre streaming chinoise ni une classification locale. Une fiche connue dans les six langues ne démontre pas que tous les synopsis du catalogue sont traduits.

La langue et le pays sont donc deux paramètres indépendants. La langue suit le compte/l’interface. Le pays est une préférence Vidéo explicite ; son initialisation peut reprendre le pays de la locale de l’application, déjà déclaré dans la table de formats, puis il reste modifiable indépendamment. Le chinois peut servir un catalogue FR. Le pays CN reste sélectionnable pour le cinéma ; le streaming dit « couverture indisponible pour ce pays », sans bascule tacite vers US/FR. Le guide conserve son libellé et sa couverture **TV française**.

### 3.2 Réutilisations LIA contre-vérifiées

| Brique | Source propriétaire inspectée | Ce qu’elle couvre / ce qu’elle ne couvre pas |
|---|---|---|
| En-tête | [dashboard-nav.ts](../../../apps/web/src/lib/dashboard-nav.ts), [offered-destinations.ts](../../../apps/web/src/components/dashboard/offered-destinations.ts) | Une table alimente bureau, menu mobile et liens applicatifs ; lire le verdict effectif de capacité, pas le seul flag |
| Identité des domaines | [program_domain_configs.py](../../../apps/api/src/domains/agents/registry/program_domain_configs.py), [ADR-371](../../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md) | Un domaine existe par ses manifests/tools ; aucun nouveau builder/nœud LangGraph « video_agent » |
| Catalogue | [program_manifests.py](../../../apps/api/src/domains/agents/registry/program_manifests.py), [turn_catalogue.py](../../../apps/api/src/domains/agents/services/turn_catalogue.py) | Extension par les agrégateurs existants ; pas de branches Vidéo dans les nœuds génériques |
| Modèles | [constants.py](../../../apps/api/src/domains/llm_config/constants.py), [factory.py](../../../apps/api/src/infrastructure/llm/factory.py) | Postes administrables, capacités, contexte, raisonnement, tarifs et overrides ; aucun modèle Gemini codé dans Vidéo |
| Traitement hors chat | [door.py](../../../apps/api/src/domains/tool_assists/door.py) | Modèle de comptabilité, collecte, coût sur échec et annulation ; sa liste fermée d’assists et ses sources ne sont pas un service Vidéo prêt à appeler |
| Traduction existante | [articles.py](../../../apps/api/src/domains/radio/articles.py), [translation.py](../../../apps/api/src/domains/world/translation.py) | Patterns utiles ; la radio traduit aussi le titre et peut revenir à l’original, le monde traite la correspondance : ces services ne satisfont pas directement le nouveau contrat |
| Rappels | [service.py](../../../apps/api/src/domains/reminders/service.py), [models.py](../../../apps/api/src/domains/reminders/models.py), [timezone_propagation.py](../../../apps/api/src/infrastructure/scheduler/timezone_propagation.py) | Scheduler serveur, occurrence et délivrance natives ; la ligne Reminder est supprimée lorsqu’elle n’a plus d’occurrence future ; les rappels actuels suivent volontairement l’heure murale lors d’un changement de fuseau, ce qui exige une extension explicite pour une diffusion |
| Contextes | [workboard/context.py](../../../apps/api/src/domains/agents/workboard/context.py), [trust.py](../../../apps/api/src/domains/agents/data_registry/trust.py) | Exemple complet contexte + registry ; un simple context_domain sur le tool serait insuffisant |
| Web et HTTP | [instance_search.py](../../../apps/api/src/domains/connectors/instance_search.py), [url_validation.py](../../../apps/api/src/infrastructure/utils/url_validation.py), [bounded_read.py](../../../apps/api/src/infrastructure/utils/bounded_read.py) | Requêtes natives, adresses validées/pinnées, décompression bornée ; pas de proxy à URL arbitraire ni de redirection vérifiée après coup |
| Audio | [text_readout.py](../../../apps/api/src/domains/voice/text_readout.py) | Voix native, plafonds, coût et vrai MP3 ; pas de base64 PCM déclaré WAV arbitrairement |
| Persistance personnelle | [user_data_map.py](../../../apps/api/src/domains/users/user_data_map.py), [account_deletion_service.py](../../../apps/api/src/domains/users/account_deletion_service.py) | Chaque nouvelle table doit être classée, exportée/purgée ou exclue avec raison |
| Invalidation | [state_resources.py](../../../apps/api/src/domains/agents/application/state_resources.py), [useApplicationResourceSync.ts](../../../apps/web/src/hooks/useApplicationResourceSync.ts) | Vocabulaire typé à étendre et signal après commit ; ne pas inventer un second bus |
| Auth longue | [session_dependencies.py](../../../apps/api/src/core/session_dependencies.py), [tool_assists/router.py](../../../apps/api/src/domains/tool_assists/router.py) | Authentification détachée déjà utilisée pour des réponses JSON longues ; aucune session DB autour d’un appel réseau |

La lecture du MEMORY.md local et des notes ciblées a confirmé les directives de parité page/tools, de conservation du contexte utile et de dimensionnement des sorties à ce que la personne verra. Elles ont été confrontées aux sources ci-dessus. Les modifications concurrentes Météo, groupe de navigation et autres chantiers sont conservées.

### 3.3 Défauts du prototype caractérisés

Dix-huit sondes exécutent des fonctions inchangées extraites par AST TypeScript : six comportements nominaux et douze caractérisations d’écarts. Un test de caractérisation « vert » signifie que le défaut a été **reproduit**, pas corrigé.

Écarts constatés : mode famille acceptant un catalogue exclusivement adulte ou non classifié ; durée maximale abandonnée sur catalogue clairsemé ; format cinéma revenant au streaming ; mode direct conservant une diffusion future ; quatre minutes de chevauchement annoncées « sans chevauchement » ; erreurs de jour autour des deux changements d’heure ; JSON modèle malformé transformé en objet vide ; timeout laissant continuer le travail sous-jacent ; durée cinéma absente remplacée par 108 minutes et classification inconnue remplacée par « Tout public ».

Autres limites établies par lecture : alertes dépendantes d’une page ouverte, données personnelles en localStorage sans identité de compte, favoris ne contenant que des ids de catalogue, caches IA incomplets par rapport à leurs paramètres, notes d’affinité forcées dans une plage favorable, titres/slug utilisés pour fusionner des œuvres, traductions françaises et modèles SDK codés en dur, absence de comptabilité native LIA. Ces règles ne sont pas portées telles quelles.

### 3.4 Relecture du dernier correctif publié et conséquences pour LIA

Le 20 novembre, la branche principale et la comparaison GitHub ont confirmé la même tête que celle épinglée au premier cadrage. La relecture porte sur les **13 fichiers modifiés** entre `b412915` et `0875b4c`, puis sur leurs appelants inchangés. Les 16 tests du dépôt, son contrôle TypeScript et huit sondes supplémentaires ont été exécutés sur les sources de cette tête. [Correctif source](https://github.com/jgouviergmail/Video/compare/b4129153ce1fac6f4caa790d15a2a9193a63d7d8...0875b4c5d8d46bc2e5309c30ffb6e1c12d0fd0a1)

| Sources du correctif | Comportement observé | Contrat repris dans LIA et lot TDD |
|---|---|---|
| `ProgramDetailModal.tsx`, `server.ts` | La fiche envoie enfin l’identifiant attendu par le serveur. Une traduction peut être déclenchée par un champ court. L’appelant conserve le titre. | Lots 2 et 6. La page et les tools demandent des champs par référence et révision. Le serveur relit la source. Toute fiche envoyée comme texte libre ou déjà périmée est refusée avant dépense. |
| `language.ts`, `personalization.ts` | La détection commune examine synopsis, sous-titre, catégorie et pays. Les sondes retrouvent aussi des erreurs sur « Canada », « Hello » et une phrase française citant un titre chinois. | Lot 6. Utiliser les codes pays/genre, la preuve de langue et un état par champ. Préserver les titres identifiés dans une phrase. Éprouver les six langues et les écritures mixtes. |
| `translationService.ts` | Déduplication, lots concurrents bornés, reprise des traductions en cache, file restante et interruption sur 429. Une réponse limitée au synopsis peut néanmoins valider toute la fiche. | Lot 6. Plafonds par vue et par appel, priorité à la fiche ouverte, progression par champ et arrêt des nouveaux lots sur refus typé. Preuve attendue du modèle pour chaque champ demandé. |
| `epgService.ts`, `streamingService.ts`, `cinemaService.ts`, `atomicFileCache.ts` | Les trois catalogues répercutent la traduction par identifiant en conservant le titre. Les écritures sur un chemin sont sérialisées dans le processus. Les routes IA peuvent aussi réchauffer les sources avec le client Gemini. | Lots 2, 3 et 6. Publication conditionnée par la révision entre workers, variante par langue et source canonique intacte. La lecture ou l’actualisation ordinaire fait zéro appel LLM. |
| `CinemaView.tsx`, `cinemaService.ts` | Genres dérivés des films reçus, décomptés une fois par film. Une restriction ou un avertissement explicite est mieux extrait. Le défaut « Tout public » subsiste. | Lot 2. Facettes par identifiant TMDB avec portée de comptage affichée, ordre localisé et accès aux autres genres. Classification régionale et avertissement sourcé sont deux faits différents. Sans preuve, classification inconnue. |
| `DiscoveryView.tsx`, `server.ts` | Le bouton fonctionne avec le seul cinéma ou le seul streaming. Le chargement serveur attend encore l’EPG dans le constructeur de contexte. | Lots 3 et 7. Conditionner l’action à un candidat effectivement compatible sur une source demandée. Décider sur les sources déjà prêtes, signaler celles en attente et garder les contraintes lors de l’affinage. |
| `MySelectionView.tsx`, `ProgramDetailModal.tsx`, appelant `App.tsx` | Les contrôles d’avance disparaissent sans horaire. La sélection sait présenter une œuvre gardée, mais les confirmations individuelle et groupée peuvent encore annoncer une alerte. | Lots 4 et 5. Même reçu par élément pour la fiche, le message de confirmation, la sélection et le chat. Un film sans horaire est enregistré dans « À voir ». Seule une diffusion horodatée arme un rappel. |
| `core.test.ts` | Les nouveaux cas épinglent les libellés courts, la préservation du titre, la restriction d’âge et des écritures concurrentes dans un même processus. | Conserver ces contrôles de comportement et ajouter les oracles propres à LIA sur PostgreSQL, Redis, le navigateur et les deux moteurs conversationnels. |

## 4. Architecture retenue

### 4.1 Frontières et alternatives

L’intégration native FastAPI + Next.js réutilise l’authentification, les primitives, les modèles et les registres de LIA. Un service Express autonome imposerait une seconde autorité pour les comptes, rappels, quotas et modèles. L’import direct du SPA Vite conserverait ses états globaux et sa navigation propre. Le coût de ces deux alternatives ne répond pas au besoin d’un espace pleinement exploitable par l’assistant.

Le domaine métier proposé est `domains/video/`. Le domaine de l’assistant est le singulier `video`, avec `agent=video_agent`, `result_key=videos`. « Agent » est ici un nom de catalogue, pas un nouveau moteur d’exécution. Le frontend se place sous `app/[lng]/dashboard/video/`.

TMDB est interrogé par un client HTTP asynchrone natif de LIA ; aucun nouveau SDK n’est nécessaire. XMLTV conserve un adaptateur distinct pour la télévision. Une traduction, recommandation ou fiche LIA travaille sur des données normalisées, jamais sur l’arbre fournisseur complet.

### 4.2 Représentation des informations

- `VideoRef` contient l’UUID stable de l’œuvre et, facultativement, celui d’une diffusion persistée. Une offre streaming se relit avec son pays, son fournisseur, son type d’accès et sa portée. Une sortie se relit sur sa preuve régionale. Film TMDB 123 et série TMDB 123 sont distincts.
- `VideoProgram` : faits de l’œuvre, noms source et original, genres par identifiant, métadonnées connues, provenance et révision.
- `VideoAvailability` : union typée diffusion TV / offre streaming / sortie cinéma. Pays, type d’accès, portée série/saison/épisode lorsque connue, dates et source sont séparés.
- `VideoLocalization` : langue demandée, provenance de chaque champ, empreinte du texte source et résultat traduit. Les faits et la traduction n’écrasent jamais l’original.
- `VideoPage` : éléments, unité du compte, total exact quand la source le donne, limites de pagination, sources, couverture, date de vérification, âge et état de rafraîchissement.
- `SourceState` : used, empty, disabled, unavailable, not_covered ou not_requested. La fraîcheur est un axe séparé.
- Une source en chargement peut présenter sa dernière observation datée. Au premier chargement, son verdict reste en attente. Découverte demande les sources indépendamment. Le chat précise la couverture disponible à l’expiration de son délai de lecture.
- Les valeurs inconnues restent nulles. `include_adult=false` n’est pas une classification familiale. Les notes gardent leur échelle, leur nombre de votes et leur source.

Une correspondance entre EPG et TMDB ne s’effectue pas sur le titre seul. Identifiant externe commun, correspondance confirmée ou absence de lien ; plusieurs candidats restent plusieurs candidats. Un cache ne peut pas attribuer l’affiche d’un homonyme.

TMDB est paginé **à la demande** et filtré par les paramètres réellement servis : pas de moisson de tous les catalogues de tous les pays. Les listes publiques gardent les totaux du fournisseur, datés de la réponse. Un filtre local supplémentaire ne conserve pas un total fournisseur devenu faux. Les sélections et alertes privées utilisent une seule requête filtrée pour la page et les agrégats. Tout ordre finit sur une identité stable ; une page vide après la dernière page conserve un total correct.

### 4.3 Persistance et concurrence

Les tables proposées sont :

| Table | Contenu et cycle de vie |
|---|---|
| video_programs | Identités source stables et dernier instantané public valide ; pas de fusion par slug |
| video_broadcasts | Diffusions XMLTV séparées de l’œuvre, instants UTC, chaîne et révision source |
| video_preferences | Préférences explicites par compte, pays séparé de la langue, version de concurrence |
| video_selections | Une marque par compte, œuvre et type (`favourite` ou `watch_later`), avec instantané. La révision de collection reste disponible sur la ligne du propriétaire même lorsque la collection est vide. |
| video_alert_links | Diffusion, intention horaire et reçu de commande par compte. La suppression du rappel natif met sa référence à NULL. Le reçu empêche qu’une ancienne tentative ne le recrée. |
| video_ai_requests | Requête idempotente par compte, session Vidéo, opération, résultat et provenance ; textes personnels chiffrés |

Les offres et les pages publiques sont des caches à durée bornée, avec schémas validés, famille déclarée et empreinte complète du filtre. Elles ne deviennent pas des droits d’accès persistants. La traduction publique peut être partagée entre comptes si elle ne contient aucune préférence ni donnée personnelle. Les résultats personnalisés sont toujours cloisonnés par compte.

Les résultats IA sont conservés pour une durée proposée de trente jours, publiée à l’utilisateur et configurable ; l’effacement explicite reste immédiat. Les tombstones nécessaires à l’idempotence ne portent aucun texte et ne sont pas réutilisés pour relancer une génération inconnue. Le registre de facturation garde son cycle de vie natif.

La première demande explicite au curateur ou à la rédaction ouvre une session. Chaque affinage référence cette session et la dernière demande connue. Deux onglets affinant simultanément la même réponse obtiennent une admission et un conflit explicite, sans dépense pour la demande refusée. L’historique réunit les affinages dans l’ordre et l’effacement couvre leurs textes. Les traductions ordinaires de cartes n’encombrent pas cet historique.

Le nettoyage de rétention retire les charges textuelles expirées, y compris lorsque la création Vidéo est désactivée. Il ne transforme pas une tentative inconnue en tentative rejouable. L’export utilise les déclarations de colonnes chiffrées/déchiffrement du builder existant et exclut jetons de propriété et bookkeeping internes ; le simple classement FULL ne garantit pas à lui seul un export intelligible.

Chaque session SQL est courte. Les fetchs et modèles ne tiennent aucun verrou/transaction ouvert. Les mises à jour de préférences sont conditionnées sur leur version ; les favoris utilisent une unicité et un résultat explicite. La publication d’un rafraîchissement est atomique et conditionnée sur sa révision : une réponse plus ancienne ne remplace pas une plus récente. Une erreur conserve le dernier état valide avec son âge.

La mutualisation locale et inter-workers réutilise les helpers existants. Attention : `shared_flight` peut reconstruire après panne Redis/timeout ; ce n’est **pas** une garantie d’exécution unique d’un appel payant. Les requêtes IA disposent donc d’une identité durable, d’un propriétaire et d’une transition conditionnelle avant l’appel. Même identifiant avec paramètres différents : conflit ; même demande en cours : rejoindre/lire ; réponse perdue : lire la même demande, jamais refaire automatiquement le POST sous une nouvelle identité.

Un arrêt après l’envoi au fournisseur a un résultat potentiellement inconnu. Aucun timeout ne vaut autorisation de rejouer. Une suppression de compte ou de résultat interdit toute republication tardive : fin de traitement par UPDATE conditionnel sur la ligne et l’autorité encore présentes, jamais par réinsertion.

### 4.4 Rappels

Le rappel de diffusion passe par ReminderService, la récurrence « once » et le dispatcher existants. Le navigateur n’est pas l’horloge de délivrance. Le clic de la page est l’instruction ; dans le chat, une confirmation montre œuvre, chaîne, date, fuseau et avance avant l’exécution.

**Limite native contre-vérifiée :** `recalculate_all_for_user` déplace aujourd’hui les rappels, même uniques, pour conserver leur heure murale lorsque le compte change de fuseau. Ce comportement est intentionnel et couvert par [test_timezone_recalculation.py](../../../apps/api/tests/unit/domains/reminders/test_timezone_recalculation.py). Une diffusion reste, elle, un instant absolu : Paris→Tokyo ne doit pas faire sonner son rappel plusieurs heures plus tôt. Réutiliser le service sans extension serait donc incorrect.

Arbitrage proposé : une politique temporelle native typée `timezone_policy = follow_user | fixed`, conservée sur Reminder et copiée dans l’occurrence pour les reports. Les lignes existantes et créations ordinaires restent `follow_user`. Une alerte Vidéo est `fixed`, avec sa récurrence unique ancrée en UTC ; la propagation du fuseau ne déplace pas cet instant. L’affichage convertit toujours dans le fuseau courant du compte. La politique ne se déduit ni d’un titre ni d’une requête vers le domaine Vidéo, et n’introduit aucun moteur de récurrence supplémentaire. Une politique fixe reste limitée à une occurrence dans ce périmètre ; le serveur, les réponses et l’édition native publient cette contrainte. Migration, schémas de lecture, copie/report et tests natifs appartiennent au lot rappels, avec justification dans l’ADR de l’intégration.

Le rappel natif et ses occurrences établissent l’activité et la délivrance. Quand le rappel disparaît, son reçu minimal reste jusqu’à expiration de la commande. Le rejeu d’une réponse perdue retrouve cette issue. Une nouvelle programmation après annulation exige une nouvelle commande. Deux fenêtres demandant le même rappel actif convergent vers la même ligne. Changer l’avance modifie cette ligne en place avec contrôle de version.

Une date de sortie cinéma ne donne aucune heure de séance. Un geste « À voir » enregistre uniquement cette marque. Pour une soirée mixte, l’aperçu distingue œuvres à garder et diffusions à programmer. La page et l’assistant dérivent des reçus les nombres exacts enregistrés, programmés, déjà présents et refusés. Une demande explicite à une heure choisie pour un film sans diffusion peut ouvrir le parcours de rappel ordinaire.

Une modification depuis l’écran natif reste visible dans Vidéo : l’instant réel du Reminder fait autorité ; l’instant demandé et la diffusion restent des preuves séparées. Si l’avance diffère après une modification manuelle, elle est signalée comme telle, sans prétendre que l’horaire initial reste armé.

L’horaire enregistré est présenté comme tel. Une grille modifiée ne déplace pas silencieusement le rappel sur un autre programme. Avec identité de diffusion stable et changement établi, la page propose une modification explicite. Sans preuve de correspondance, l’ancien instantané est conservé et son actualité signalée. Pas de réarmement déduit d’un titre. Un rappel déjà commencé ou sans diffusion datée exige un choix explicite ; pas d’alerte streaming « programmée » sans instant.

Les rappels déjà demandés restent des rappels natifs lorsque la création Vidéo est retirée. Aucun nouveau scheduler de notifications Vidéo n’est introduit.

## 5. Langues, pays et traduction complète

Ordre de traitement : libellés du produit dans les six locales ; métadonnées natives TMDB dont la provenance de traduction est établie ; traduction LLM des champs textuels restants ; message d’indisponibilité localisé si le texte ne peut pas être servi dans la langue demandée.

Une chaîne non vide n’est pas une preuve de traduction : vérifier les entrées de traduction et leur langue, plutôt que supposer que le paramètre language a suffi. Les contenus XMLTV français sont également concernés pour les cinq autres langues.

Le payload du traducteur ne contient que les champs autorisés avec leurs identifiants stables. **Aucun champ titre modifiable** dans son schéma. Ids, chiffres, dates, URLs, sources et listes de personnes viennent de la donnée canonique, pas de la sortie du modèle. Une réponse doit couvrir exactement les champs demandés, sans doublon ni ajout, et préserver les faits. Les fonctions/genres/pays courants passent d’abord par des tables localisées appropriées.

Le cache de traduction comprend empreinte du texte, langue cible canonique, version de prompt et configuration effective du traducteur. Un changement de synopsis, langue ou modèle invalide la traduction correspondante. Les champs personnels n’entrent jamais dans ce cache global.

On traduit ce qui sera lu : cartes visibles puis fiche ouverte, avec lots bornés au poste résolu et dédoublonnage. Aucune prétraduction générale en six langues de tout TMDB, ni synthèse de résumés pour raccourcir le texte demandé. Le modèle ne perd pas un contexte utile pour réduire la facture.

Les traductions natives ne consomment pas de tokens. Une traduction LLM déclenchée par l’ouverture d’une page est une dépense réelle pour ce compte : quota, comptage et visibilité du coût obligatoires. La lecture catalogue déterministe et le POST de localisation sont séparés ; les rafraîchissements ordinaires ne déclenchent pas de recommandation. Si un quota ou un fournisseur empêche la traduction, le texte étranger ne se substitue pas discrètement au résultat : état localisé, reprise explicite, source originale conservée au backend.

Un appel de localisation traite un lot de champs dont le budget complet tient dans le poste résolu. Les autres lots sont des demandes distinctes, identifiées et récupérables, pas des appels cachés dans un timeout dimensionné pour une seule invocation. Chaque tool déclare la séquence réelle de postes qu’il peut appeler ; le texte d’une fiche n’est pas tronqué pour rentrer artificiellement dans le lot.

Les filtres de classification, prix/offres, dates de sortie et catalogues utilisent le **pays demandé**, pas le pays du langage du modèle. Un défaut de couverture n’est ni un filtre sans résultat ni une erreur de connexion.

L’API reçoit la référence, la révision attendue, les champs visibles et l’identité de la commande. Elle résout elle-même le texte source. Un champ est disponible dans la bonne langue, en attente, indisponible ou absent à la source. Une réponse incomplète ne valide jamais la fiche entière. Les titres d’œuvres identifiés au sein d’une phrase sont protégés puis restaurés à l’identique, avec contrôle du nombre de références. Une sonde a effectivement laissé « Medical Drama » et « United States » sur une fiche marquée traduite par le prototype.

La fiche ouverte passe avant les cartes hors écran. Une vue déduplique les champs, borne son nombre de lots et leur parallélisme, affiche ce qui reste et permet de continuer. Une réouverture ou une lecture par l’assistant réutilise la variante publiée. Deux comptes peuvent partager un lot public strictement identique. Les champs, les sources, leurs empreintes, les références protégées, la langue et la configuration effective du poste définissent son identité. Le contenu privé et le reçu financier du premier compte restent privés.

## 6. Modèles, tokens, coûts et quotas

| Poste nouveau | Usage | Fréquence et besoin |
|---|---|---|
| video_translation | Champs textuels non traduits nativement, XMLTV inclus | Fréquent, déterministe, lots de textes ; sortie complète, aucun titre |
| video_curator | Recherche guidée, affinages, classement, choix à plusieurs, comparaison, goûts | Interactif, raisonnement sur des candidats et contraintes vérifiables |
| video_editorial | Fiche enrichie et script de briefing à partir de faits/sources | À l’ouverture ou au clic, réponse éditoriale structurée et bornée à ce qui sera montré |

Les trois postes sont de vrais lecteurs de la configuration : registre + defaults + Literal + métadonnées admin + tarifs/seeds/migration utile + prompts versionnés + six traductions. Les appels prennent les paramètres résolus, le contexte du poste, son timeout et la politique de raisonnement native. Aucun modèle, fournisseur ou délai propre au prototype n’est imposé. Le poste vocal/STT existant est réutilisé.

La mesure locale du JSON de 42 candidats synthétiques, sans instruction/schéma/sortie, donne :

| Fixture | cl100k_base | o200k_base |
|---|---:|---:|
| Texte français représentatif | 4 371 tokens | 3 951 tokens |
| Texte chinois représentatif | 9 747 tokens | 6 219 tokens |
| Titres adverses non bornés | 171 110 tokens | 170 900 tokens |

Ces nombres prouvent qu’un nombre de candidats ou de caractères ne suffit pas. Ils ne sont ni un benchmark d’un modèle configuré ni une facture.

Avant tout appel : compter prompt complet, schéma, candidats, sources, historique et réserve de sortie/raisonnement ; comparer au contexte effectif du poste. La sortie ne dépasse pas ce que la personne consultera : quelques choix, un comparatif court, une fiche ou le texte oral demandé. Les identités et sources utiles ne sont pas sacrifiées à un budget arbitraire. Une requête trop large est recherchée/évaluée par fenêtres déclarées ou affinée ; pas de couverture exhaustive inventée.

L’unité de coût publiée est : une carte réellement traduite, une fiche ouverte, un comparatif demandé, une proposition de soirée ou un briefing réellement généré. Formule du coût : tokens d’entrée non cachés × tarif entrée, lectures de cache × tarif cache, écritures de cache × tarif écriture, sortie × tarif sortie, puis conversion native ; STT/TTS en sus selon leur unité native. Les vrais euros dépendront des modèles choisis et des tarifs actifs. Aucun forfait fictif n’est annoncé.

Les clés LLM étant celles de la plateforme, **les plafonds compte et instance s’appliquent**, même sans clé personnelle. TMDB n’est pas une clé utilisateur. Les routes ont un rate limit compte ; la clé TMDB partagée a une limitation de rafale inter-workers, des appels de lecture bornés et des reprises adaptées aux 429/Retry-After. La documentation fournisseur indique une limite susceptible de changer ; elle ne devient pas une constante de débit prétendument garantie.

Cache réussi : aucun nouvel appel ni nouvelle consultation fictive. Génération échouée après dépense : coût conservé. Annulation : capture close, résultat non publié sans autorité. Une vraie panne de recherche n’est jamais transformée en « pas d’information ».

La vérification du budget d’instance consulte les dépenses déjà comptabilisées. Le mécanisme de réservation des discussions proactives est propre à ces discussions. Pour Vidéo, l’admission durable borne les envois concurrents du compte et de l’instance. Un reçu de dispatch est validé **avant** l’envoi. Une panne Redis, un onglet rouvert ou une annulation après envoi ne déclenchent pas de seconde génération. Une consommation partielle reçue est comptabilisée une fois. Sans mesure du fournisseur, le coût est indiqué comme inconnu. La qualification mesure les appels en vol près du plafond avec d’autres usages de LIA actifs. [Budget natif](../../../apps/api/src/domains/usage_limits/instance_budget.py) et [enregistrement des appels modèle](../../../apps/api/src/infrastructure/observability/callbacks.py)

## 7. Assistant, registres et mémoire

### 7.1 Catalogue proposé

| Tool | Rôle et politique |
|---|---|
| get_video_programs_tool | Rechercher/lister/détailler ; mêmes pays, filtres, faits et total que la page ; read |
| get_video_channels_tool | Chaînes et couverture du guide ; read |
| get_video_preferences_tool | Préférences du compte ; read |
| update_video_preferences_tool | Modifier les préférences explicites ; reversible avec justification |
| get_video_selection_tool | Lire les favoris et les œuvres à voir, avec leurs instantanés et le filtre de collection demandé. Politique read. |
| update_video_selection_tool | Ajouter ou retirer la marque choisie, avec révision de collection et reçu idempotent. Politique reversible. |
| get_video_alerts_tool | Rappels vidéo actifs et instants enregistrés ; read |
| create_video_alert_tool | Prévisualiser puis créer un rappel natif ; confirm, une confirmation |
| update_video_alert_tool | Changer l’avance sur le rappel actif après relecture de la diffusion et de la version. Politique confirm. |
| cancel_video_alert_tool | Prévisualiser puis annuler ; confirm |
| get_video_recommendations_tool | Modes du curateur, mêmes contraintes et service que la page ; read, coût déclaré |
| get_video_editorial_tool | Fiche/briefing textuel, traduction et sources ; read, coût déclaré |
| get_video_sessions_tool | Résultats IA du compte et contexte d’affinage ; read |
| delete_video_session_tool | Effacer le résultat personnel et son contexte conservé après confirmation. Politique confirm. |

Les tools créatifs ne s’appellent pas entre eux pour effectuer une opération métier : ils délèguent aux mêmes services que le REST. Les paramètres acceptés par le modèle publient les mêmes limites que les schémas. L’outil conserve l’utilisateur du runtime ; il n’accepte pas un user_id fourni par le modèle.

Chaîne de contexte complète : RegistryItemType VIDEO, classification EXTERNAL, ContextTypeDefinition, schéma borné, registry_updates, context_key videos, correspondance de types, rendu sémantique/HTML déterministe, références affichées et reconstruction après checkpoint. Les images, base64 audio et arbres TMDB ne rejoignent pas les prompts. Une action relit la source canonique et les droits ; une carte seule n’autorise rien.

Les appels internes de ces tools qui font appel aux nouveaux postes sont déclarés dans TOOL_LLM_SLOTS. Les mêmes manifests sont offerts à Pipeline, ReAct et à un tour délégué Live. Le mode Live direct/téléphonie n’est pas étendu implicitement : sa liste de domaines et son admission de lectures nécessitent une qualification dédiée si ce canal est ajouté.

### 7.2 Traçabilité

- Chat : conserver le run et le tracker ambiants ; pas de seconde facture ou seconde décision pour l’appel imbriqué.
- Page : ouvrir une identité propre, facturer le bénéficiaire et fermer la décision depuis le résultat réel.
- Consultation déterministe par la personne : déclarer explicitement le lecteur natif et sa raison lorsqu’il ne constitue pas une lecture de capacité par LIA ; ne pas inventer une décision IA pour un catalogue ouvert sans modèle. Un traitement IA ultérieur possède sa propre traçabilité.
- Registre des consultations : déclarer les lectures Vidéo et les recherches web réellement faites, y compris hors chat ; cache servi sans nouvelle lecture signalé comme tel.
- Registre des actions : les mutations de l’assistant passent par la politique de confirmation et le gate natif. Un clic humain déterministe reste un geste humain, pas une action autonome prétendue.
- Déclarer spend roads, decision filers, surfaces/recorders et éventuels clients directs ; ne pas fermer un cycle domains/agents par un import local.
- Les préférences Vidéo sont explicites ; aucun apprentissage/portrait/mémoire longue automatique à partir d’un clic, d’une humeur ou d’un nom de participant.
- Le reset d’une discussion ne supprime ni favoris ni préférences. L’effacement du compte purge les données privées et leurs clés, et la facturation conserve son régime déclaré.
- Logs au niveau INFO : comptes, tailles, ids techniques, codes ; pas de clé, URL portant api_key, synopsis, goûts, noms de participants ou texte modèle.

## 8. UX/UI et intégration mobile

Une entrée **Vidéo**, icône adaptée dans la table existante, rejoint le header bureau et le menu mobile via la même déclaration. Le groupe « Dévelop. personnel », l’entrée Météo ajoutée en parallèle et les destinations présentes sont préservés.

La page réutilise PAGE_FRAME_RAIL, les tokens, Card, Dialog, tabs, FormSection, SectionToolbar, RowActions, EmptyState et les annonces de chargement disponibles. La direction visuelle conserve l’intérêt du prototype pour les affiches et la programmation, dans les surfaces et couleurs de LIA. Aucun second thème global ni barre de navigation applicative fixe issue d’Ondes.

Sur téléphone : onglets accessibles sans entasser six actions en bas ; fiche en dialogue/panneau adapté ; filtres repliables sans perdre la recherche ; guide TV sous forme de liste par chaîne/heure, avec grille étendue optionnelle. Aucune fonction importante accessible seulement par survol, glisser ou scroll horizontal sans alternative. Cibles tactiles natives, champs au moins 16 px, safe areas, clavier, dock et retour au bon onglet/scroll inclus.

L’URL conserve onglet/filtres non sensibles et identité de fiche. Les préférences et résultats restent liés au compte. Une question à LIA prépare un brouillon et une référence canonique ; elle n’envoie pas automatiquement une commande et ne remplace pas une discussion choisie.

Le premier chargement emploie le squelette de la forme réelle. Un rafraîchissement conserve contenu, valeurs et focus ; aria-busy signale le travail. Les requêtes anciennes ne publient pas après changement de pays, langue, compte, filtre ou démontage. useApiMutation fournit le transport, mais les hooks Vidéo doivent encore garantir l’identité de l’opération et du compte pour les retours tardifs.

Tous les noms accessibles et messages d’erreur sont traduits. Navigation clavier, focus/retour de dialogue, lecteurs d’écran, contraste, reduced motion, zoom et reflow font partie de l’acceptation.

Les bandes-annonces viennent des vidéos TMDB vérifiées, puis d’un lien de recherche explicitement présenté comme recherche si nécessaire. La lecture intégrée se fait au geste ; jamais d’autoplay sonore à l’ouverture d’une fiche. Le CSP actuel n’autorise pas YouTube : tout ajout se fait dans csp.ts avec ses tests, et les probes mobiles des deux moteurs sont obligatoires. Vérifier COEP et Referer ; conserver une sortie externe utilisable si le lecteur embarqué est refusé. Ne pas assimiler un simple id YouTube à une bande-annonce officielle.

Les affiches utilisent les tailles déclarées dans la configuration TMDB et un chargement borné. Les URL sont reconstruites à partir de chemins fournisseur validés ; la clé API n’atteint jamais le navigateur. Un visuel manquant montre une absence propre, pas une fausse affiche d’un autre film.

## 9. Impacts et risques

| Risque | Gravité / probabilité | Mesure et preuve exigée |
|---|---|---|
| Confondre langue, pays et couverture CN | Haute / avérée | Sélecteurs distincts, not_covered, fixtures six langues et pays non couvert |
| Contenu étranger malgré interface traduite | Haute / élevée | Provenance par champ, traduction dédiée, absence localisée sur échec, corpus multilingue |
| Fuite de clé serveur | Haute / évitable | SecretStr, jamais NEXT_PUBLIC, logs/trace/erreurs et build vérifiés ; exemples vides |
| Faux accès par abonnement ou replay supposé | Haute / avérée au prototype | Offres TMDB par pays/type, inconnu explicite, pas de replay déduit d’une chaîne |
| Homonymes / film et série de même id | Haute / élevée | Identité typée, candidats multiples et tests de désambiguïsation |
| Faux « Tout public », durée ou presse | Haute / avérée au prototype | Valeurs nulles, classifications pays, note/votes TMDB explicitement nommés |
| Erreur d’heure, minuit ou DST | Haute / avérée au prototype | Instants UTC, zones déclarées, dates civiles et tests hors UTC aux deux changements |
| Déplacement du rappel TV lors d’un changement de fuseau du compte | Haute / comportement natif vérifié | Politique fixe déclarée, migration conservant follow_user pour l’existant ; tests mixtes Paris/Tokyo, édition et report |
| Doubles rappels ou doubles dépenses | Haute / élevée | Unicité PostgreSQL, commandes idempotentes, propriété/fencing, lecture après réponse perdue |
| « Alerte programmée » sans instant ou après une annulation | Haute / reproduite sur le premier cas | Reçus typés par élément, conservation après suppression native, même conclusion sur tous les écrans et dans le chat |
| Dépassement par demandes concurrentes à l’approche de la limite | Haute / mécanisme natif constaté | Admission bornée et test avec plusieurs workers et de la dépense extérieure au domaine. Mesurer séparément l’encours et le montant enregistré. |
| Découverte indisponible alors que le cinéma répond | Moyenne / observée sur l’ancienne condition | Dépendances de sources indépendantes et éligibilité après tous les filtres. Tester chaque source seule, hors service, lente ou entièrement filtrée. |
| Cache multi-compte/langue/pays incomplet | Haute / élevée | Clé sur identité complète, champ source, révision, prompt, modèle ; collision A/B testée |
| Rafraîchissement détruisant le dernier état valide | Haute / élevée | Publication atomique, échecs conservant le snapshot, tests réponse tardive/crash |
| Effacement suivi d’une republication | Haute / élevée | Owner lock, autorité vérifiée à la publication, pas de réinsertion ; vrai PostgreSQL |
| Sortie IA vide/tronquée/inventée | Haute / élevée | Structured-output natif, ids autorisés, absence de gagnant permise, pas de réparation silencieuse |
| Surcoût traductions ou tokens cachés | Haute / élevée | Traduire les champs lus, dédupliquer par contenu, comptage natif/cache, plafonds doubles, budget de rafale |
| Pagination faussement exhaustive | Moyenne/haute | Totaux du fournisseur, bornes publiées, aucune somme de pages présentée comme catalogue complet |
| En-tête concurrent ou trop dense | Moyenne / avérée | Repartir de la table actuelle, tests bureau/mobile six langues, mesures à la largeur minimale |
| Lecteur YouTube / WebView / CSP | Moyenne / élevée | Qualification réelle, sortie externe, aucun affaiblissement global du CSP |
| Injection par synopsis/revue | Haute / possible | EXTERNAL, sources séparées, sortie validée, rendu React/markdown natif |
| Dépendance TMDB/JustWatch et droits d’usage | Moyenne/haute | Attribution TMDB/JustWatch, conditions du fournisseur respectées, retrait configurable ; aucune autorisation commerciale déduite de la seule présence d’une clé |
| Impact sur les systèmes existants | Haute / maîtrisable | Pas de nouveau moteur, gates natifs, contrats partagés, tests transverses et ratchets shrink-only |

Impacts directs : nouveau domaine API, modèles et migrations, politique temporelle native des rappels, config, catalogue/tools, contextes, postes LLM, locales, page/hooks et tests. Impacts indirects : admin des capacités/modèles, registres, invalidations, compte/export/effacement, cache inter-workers, sécurité HTTP/médias, CSP, documentation et living maps. Aucun nouveau service Express, volume média, stockage de vidéo ou dépendance SDK n’est justifié.

## 10. Plan de test directeur

| Niveau | Preuves à produire pendant le développement |
|---|---|
| TU métier | Identités, normalisation, règles de durée/âge/format, jours civils, chevauchements, offres et portée, traductions par champ, schémas IA |
| TU clients | URLs/paramètres exacts, api_key masquée, pagination, append ciblé, 401/403/404/429/5xx, Retry-After, timeout, JSON/XML malformé, DTD/entités, gzip trop grand, redirections |
| TU LLM | Trois postes réellement lus, budget prompt+schéma+sortie, ids inconnus/dupliqués, refus/troncature, capture sur échec/annulation, pas de retry indéterminé |
| Intégration PostgreSQL | Migration vide→head, suppression de compte, FK réelles, favoris concurrents, CAS, rappel+liaison atomiques, migration/propagation des politiques temporelles, édition/report, retry après commit perdu, rollback, suppression pendant modèle |
| Intégration Redis | Deux workers, propriétaire expiré, stale publisher, panne Redis, cache vide valide, langue/pays A/B, invalidation après commit, quotas de rafale |
| Flux assistant | Pipeline et ReAct réels sous fournisseurs contrôlés, recherche→fiche→comparaison→confirmation rappel, référence ambiguë, checkpoint/reprise, FOR_EACH, échec structurel, capacité retirée |
| Frontend | Hooks et mutations contre transport contrôlé ; compte/langue/pays changés pendant appel ; filtre vide, refresh conservant saisie/focus, état de traduction, coût, suppression/rappel |
| E2E hermétique | Navigation complète, paramètres d’URL, six langues dont zh, pays CN, guide, favori persistant, rappel, affinage, comparateur, groupe, audio refusé et reprise, clavier + axe |
| Multi-moteurs et appareils | Chromium, Firefox, WebKit ; 320/390/768/1024/1920 px, zoom/reflow, iOS/Android réels, VoiceOver/NVDA, CSP/COEP/Referer, écran verrouillé pour push |
| Capacité/coût | Profils nominaux et rafales, plusieurs comptes, source froide/chaude, cache traduit/non traduit, quotas atteints, coûts par unité visible et absence d’amplification par workers |

Simulations prioritaires explicites : catalogue entier indisponible ; une seule source en panne ; marché non couvert ; clé absente/invalide ; session expirée ; pays/langue changé en plein traitement ; traduction manquante alors que le synopsis non vide est dans une autre langue ; quota atteint entre deux lots ; travail terminé après fermeture de l’onglet ; idempotency key rejouée avec autre payload ; réponse fournisseur perdue ; worker arrêté après appel ; mémoire Redis effacée ; source passée à vide ; série sans durée ; date de sortie sans heure ; classification absente ; œuvres homonymes et ids identiques entre types ; film commencé ; rappel dont l’avance est déjà passée ; programmation modifiée ; invitation de groupe malformée ; texte source contenant des instructions ; liens/images malveillants ; sortie chinoise nettement plus coûteuse ; données très longues ; sélection toujours visible après disparition de la source.

Les mocks ne remplacent pas les oracles PostgreSQL/Redis là où l’atomicité est le sujet, ni le flux réel des deux moteurs. Aucun test ne s’auto-désactive sur absence de clé fournisseur. Les tests du produit utilisent des réponses contrôlées ; les sondes TMDB réelles restent une qualification séparée.

Les oracles supplémentaires issus du correctif couvrent l’égalité fiche/liste/chat après traduction, le dernier champ encore en attente, une seule attribution de dépense lors d’un lot public simultané, le changement de langue pendant la réponse, le rejet d’une ancienne révision après ajout puis retrait d’une marque et les reçus d’une soirée mixte où une seule action échoue. Un retrait de capacité pendant l’exécution doit préserver la lecture et l’effacement des données conservées. Le parcours de bibliothèque reste joignable depuis la gestion du compte.

## 11. Vérifications déjà exécutées

| Vérification | Résultat et portée |
|---|---|
| Sondes AST du prototype | 18/18 ; six contrôles nominaux et douze reproductions d’écarts ; aucun correctif appliqué |
| Suite d’origine et typage du prototype épinglé | 16 tests réussis dans 6 suites, puis TypeScript réussi. Les deux commandes ont terminé avec le code 0 sur les dépendances du verrou du dépôt. |
| Sondes complémentaires sur les modules entiers du prototype | 8 sur 8, code 0. Trois parcours React et cinq cas langue/traduction. Sur 25 fiches, deux lots de dix sont traités, cinq restent en attente. Une réouverture ne rappelle pas le modèle simulé. Un 429 simulé arrête les nouveaux lots. La réponse partielle reproduit le faux état « traduit ». |
| Contre-vérification complémentaire de LIA | 38 tests existants réussis, code 0, sur la concurrence inter-workers simulée, le budget d’instance et son alimentation par le suivi de consommation. Ils caractérisent les briques actuelles. |
| Socle backend LIA ciblé | 82 tests passés, exit 0 ; single-flight, plafonds des dépenses, vocabulaire des postes, registre des capacités et porte d’assistance |
| Contre-vérification des rappels natifs | 13 tests passés, exit 0, 1,55 s ; déplacement des rappels uniques/récurrents, fenêtres échues, isolation transactionnelle et édition ; le déplacement actuel est confirmé, l’extension fixe n’est pas encore implémentée |
| Première sélection frontend | 38 passés, 2 échecs sur 40 ; attentes de dashboard-nav encore sans l’entrée Météo apparue pendant l’analyse ; pas un échec introduit par du code Vidéo |
| Sélection frontend finale | 40 tests passés sur 40, 5 fichiers, exit 0 ; la session concurrente a réaligné ses attentes Météo ; aucune correction de ces sources par cette analyse |
| Sondes publiques | XMLTV/TVmaze et ancien parseur AlloCiné caractérisés ; aucune garantie de production dérivée |
| TMDB final | 21 réponses HTTP 200/21, six localisations de fiche, six requêtes cinéma régionales, absence de couverture streaming CN confirmée |
| Contre-sonde TMDB | Trois lectures supplémentaires : page 500 acceptée, page 501 refusée comme attendu, traductions natives des six langues présentes pour la fiche témoin |
| Tokens locaux | Trois fixtures sous deux tokenizers ; aucun modèle ou prix runtime simulé comme mesure réelle |
| Configuration secrète | Une seule entrée TMDB_API_KEY dans .env, présence vérifiée sans afficher la valeur ; aucun exemple/versionné contenant la clé |
| Livrables documentaires | Auditeurs natifs appliqués aux trois livrables et à leur entrée d’index : liens et chemins conformes, contrôle négatif de lien détecté, spécification en anglais, secret absent des livrables/sondes ; vue filesystem sans inventaire Git, pas un lint global |

Commandes backend ciblées : depuis apps/api, `.venv/Scripts/python -m pytest tests/unit/infrastructure/utils/test_single_flight.py tests/unit/infrastructure/llm/test_usage_guard_at_every_chokepoint.py tests/unit/infrastructure/llm/test_every_spend_site_is_bounded.py tests/unit/test_llm_slot_vocabulary_guard.py tests/unit/domains/feature_switches/test_capability_registry.py tests/unit/domains/tool_assists/test_door.py -q --no-cov -p no:cacheprovider -o addopts=`. Cache tiktoken local déjà disponible utilisé. Les deux premiers essais sous sandbox Windows ont été interrompus ; une trace montre un blocage dans socket._fallback_socketpair avant exécution. La même sélection hors de cette restriction a terminé en 3,03 s, sans avertissement de ressources dans le résultat observé.

Contre-vérification native : depuis apps/api, `.venv/Scripts/python -m pytest tests/unit/domains/reminders/test_timezone_recalculation.py tests/unit/domains/reminders/test_update_preview.py -q --no-cov -p no:cacheprovider -o addopts=`. Treize tests passés ; un log WARNING attendu provient de la simulation de flush échoué, sans avertissement de ressources dans le résultat observé. Ces tests documentent les contrats existants à préserver, pas la future politique fixe.

Commande frontend initiale : `task test:frontend -- src/lib/__tests__/dashboard-nav.test.ts src/lib/__tests__/dashboard-nav-icons.test.tsx src/components/dashboard/__tests__/DashboardHeaderNav.test.tsx src/components/dashboard/__tests__/DashboardMobileNavMenu.test.tsx src/hooks/__tests__/useApiQuery.lifecycle.test.tsx`. Son exit remonté par Task était non nul.

Pour la relecture du correctif, les commandes du prototype étaient `bun run test`, `bun run lint` (le script exécute le typage TypeScript) et `node node_modules/tsx/dist/cli.mjs --tsconfig tsconfig.json --test ../paths.test.mjs`. Les sondes utilisent React, jsdom et un fournisseur contrôlé. Les sources et manifestes ont été comparés aux identités de fichiers GitHub avant exécution. Dans LIA, la sélection complémentaire était `.venv/Scripts/python -m pytest tests/unit/infrastructure/utils/test_shared_flight_liveness.py tests/unit/domains/usage_limits/test_instance_budget.py tests/unit/domains/chat/test_tracking_context_instance_budget.py -q --no-cov -p no:cacheprovider -o addopts=`.

Les logs, sondes, mesures JSON et sources épinglées se trouvent dans le répertoire jetable .tmp/video-analysis-20261120/. La qualification des migrations, des appels LLM réels, de la charge inter-workers du futur domaine et des appareils interviendra pendant les lots correspondants.

## 12. Arbitrages résiduels et auto-évaluation

Les choix demandés sur la source et les postes LLM sont clos : TMDB, clé de l’instance, trois postes dédiés, textes localisés. Les modèles exacts pourront être paramétrés dans LIA ; ils ne sont pas un blocage de conception. La couverture CN et celle du guide TV sont des limites fournisseur établies, avec un comportement produit défini.

| Critère | Verdict honnête |
|---|---|
| Périmètre, parcours et valeur compris | Oui, prototype dépouillé et changements de besoin intégrés |
| Réutilisations confrontées au code réel | Oui pour les sources nommées ; aucun service existant déclaré à tort comme intégration complète |
| Tokens/coûts/registres cadrés | Oui au niveau conception, avec mesures locales et contrats de comptage ; les vrais coûts nécessitent les modèles choisis |
| Responsive et accessibilité cadrés | Oui, critères et matrice définis ; pas de validation matérielle anticipée |
| Plan démarrable | Oui pour les lots séquencés, après revue de cette proposition ; aucun achat ou fournisseur additionnel requis pour le cœur TMDB |
| Conviction « 100 % » de bon fonctionnement avant implémentation | Non : ce serait confondre analyse, preuve d’implémentation et qualification de fournisseurs/appareils |
| Zone floue risquant de bloquer le démarrage | Pas de décision métier majeure laissée sans proposition ; l’extension à d’autres grilles TV/séances locales resterait un nouveau périmètre à sourcer |
| Condition de livraison | Tous les gates applicables du snapshot final, qualification multilingue et mobile, absence de régression mesurée ; jamais la seule réussite des tests ciblés ci-dessus |

La première version sous-spécifiait trois parcours observables du prototype corrigé. La fiche pouvait sembler entièrement traduite, l’enregistrement d’un film pouvait être annoncé comme un rappel, et une dépendance au guide pouvait retarder la découverte. Les lots 2 à 7 possèdent désormais leurs scénarios de régression. La généricité repose sur les contrats de source, de langue, de capacité et de modèle. L’efficience se jugera sur la latence à froid et à chaud, le coût par unité affichée et les refus sous charge avec les modèles réellement retenus.

La revue de conception reste le point d’entrée du développement demandé séparément. Elle ne remplace pas les validations du plan ni la qualification du résultat.

## Sources externes vérifiées

- [TMDB : langues](https://developer.themoviedb.org/docs/languages) : localisation des métadonnées et limites.
- [TMDB : offres d’un film](https://developer.themoviedb.org/reference/movie-watch-providers) et [régions disponibles](https://developer.themoviedb.org/reference/watch-providers-available-regions) : pays, types d’accès, liens et attribution JustWatch.
- [TMDB : découverte de films](https://developer.themoviedb.org/reference/discover-movie) : filtres, région et types d’accès.
- [TMDB : sorties et classifications](https://developer.themoviedb.org/reference/movie-release-dates) : types de sortie distincts.
- [TMDB : limites de débit](https://developer.themoviedb.org/docs/rate-limiting) et [FAQ](https://developer.themoviedb.org/docs/faq) : limites susceptibles de changer, usage et attribution.
- [XMLTV France](https://xmltvfr.fr/) : source du guide français ; [TVmaze API](https://www.tvmaze.com/api) : sens réel du calendrier étudié dans le prototype.
- [YouTube : lecteur embarqué](https://developers.google.com/youtube/terms/required-minimum-functionality) : identification/Referer et contraintes du lecteur.
