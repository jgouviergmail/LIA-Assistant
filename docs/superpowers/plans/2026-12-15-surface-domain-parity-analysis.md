# Parité des surfaces sur les domaines disponibles — analyse avant code

- **Date** : 2026-12-15
- **Demande** : mettre à jour la voix (téléphone, Live direct), la radio, les discussions proactives et le
  heartbeat sur les domaines créés depuis leur conception, et poser toutes les gardes qui empêchent ces oublis.
- **Statut** : analyse livrée, aucune ligne de code métier écrite ; implémentation sur feu vert.
- **Méthode** : inline, sans sous-agent ; chaque hypothèse confrontée au code, quatre mesures et une simulation
  exécutée (scripts jetables hors dépôt).

## 1. Le besoin, déconstruit

**Intention réelle.** Une personne qui a activé Média et Actualités doit les retrouver partout où LIA lit ses
sources, sans avoir à savoir que telle surface a été écrite avant tel domaine. Et le prochain domaine ne doit
plus pouvoir être oublié.

**Faits avérés (mesurés).**

| # | Fait | Preuve |
|---|---|---|
| F1 | Le catalogue monte 377 outils toutes portes ouvertes (18 drapeaux). | étape de démarrage rejouée, comme `test_boot_step_every_gate_open.py` |
| F2 | La voix offre 62 outils dérivés + 2 natifs sur 26 domaines, tous servis. | même mesure ; `apps/api/src/domains/shared/phone_domains.py:46` |
| F3 | `broadcast`, `film`, `series`, `news_article` sont absents de la voix, sans raison écrite. | `phone_domains.py:18-32` ; plan Média-Stream, « pas d'élargissement tacite » |
| F4 | La radio a 20 sources ; aucune ne lit Média ni Actualités, que le briefing sert déjà. | `domains/radio/personal.py:65`, `:319` ; `domains/briefing/service.py:494-506`, `:922` |
| F5 | Les discussions ont 24 sources, le heartbeat 16 ; ni Média ni Actualités. | `domains/shared/discussion_catalogue.py:29` ; `domains/heartbeat/source_policy.py:47` |
| F6 | Le Live délégué et le téléphone délégué sont à jour par construction. | `domains/agents/services/turn_catalogue.py:50` |

**Suppositions levées par la lecture ou l'exécution.**

| # | Supposition initiale | Verdict |
|---|---|---|
| S1 | « Ajouter quatre domaines à la liste suffit pour la voix. » | **Faux.** `search_series_tool` refuse sans identité d'exécution (`agents/tools/series_tools.py:79-83`) et le runtime vocal n'en porte pas (`agents/telephony/live_tools.py:649-655`). Simulation exécutée : `INVALID_INPUT — A title search requires its execution run identity.` |
| S2 | « La règle vocale écarte tout paramètre identifiant. » | **Faux pour un cas.** `reference` de `get_news_article_tool` (type sémantique `news_article_reference`, catégorie `RESOURCE_ID`) passe la regex : l'outil serait offert seul, inutilisable. Mesure sur tous les manifestes : l'ontologie complète la regex, elle ne la remplace pas (`channel_id`, `query_id` n'ont aucun type). |
| S3 | « La recherche d'actualités se dérive comme les autres. » | **Faux.** Son seul paramètre est un objet (`agents/tools/news_tools.py:46`), que la règle écarte. Simulation : la règle peut l'aplatir en ses 13 champs dicibles et le ré-emboîter à l'appel, accepté par le schéma de l'outil ; `get_sms_tool` reste dehors (identifiant requis dans l'objet). L'identité d'un article est sous la clé `id`, que la projection vocale retire (`agents/telephony/voice_projection.py:32`). |
| S4 | « Le journal de la radio peut dire les titres des Actualités. » | **Non.** Un lot de faits personnel ne porte aucun article (`domains/radio/facts.py:67-80`) : c'est la règle qui tient une instruction injectée loin du courrier. Le journal dit donc des comptes, jamais un titre d'article. |
| S5 | « La garde de complétude vocale tourne à chaque démarrage. » | **Faux.** Elle est sous le drapeau téléphonie (`infrastructure/startup/agents.py:333-369`) alors que Live direct lit la même liste. |
| S6 | « Le heartbeat sait ce que les autres surfaces ont déjà dit. » | **Partiellement.** Sa fenêtre anti-doublon ne connaît que deux types (`domains/heartbeat/context_sources.py:45`) : ni l'alerte de diffusion Média, ni l'alerte météo. |
| S7 | « Un nouveau SourceKey ou une nouvelle source demande une migration. » | **Faux.** Les clés sont des chaînes (`proactive_discussions/models.py:50`, `context_store/models.py:59`), les préférences des listes JSON. Aucune migration dans ce programme. |
| S8 | « Le vocabulaire des consultations dit ce que chaque surface couvre. » (ma première conception de la garde) | **Faux.** Matrice calculée, 41 domaines sur 7 surfaces : `series` n'est lu par aucune, alors que le fil et la carte Média du briefing montrent des séries (classées `film` et `broadcast`) ; la radio classe les actes de LIA sous `automation`, pas `activity` ; la météo du fil se classe ailleurs. Ce vocabulaire choisit un nom lisible pour le registre, pas une couverture exacte. |
| S9 | « Donner une identité d'exécution au runtime vocal ne déplace aucune ligne du registre. » | **Vrai, vérifié après coup.** Une recherche vocale appelle le corps de l'outil, jamais la porte des effets ; sur le dev, les exécutions vocales ne portent que des lignes de surface. |

**Non-dits explicités.**

- « Tout mettre à jour » vaut aussi pour la recherche dans les échanges passés (`search_conversations_tool`),
  cachée de la voix avec le domaine `memory`.
- « Toutes les gardes » couvre trois familles d'oubli vues dans le code : un domaine que personne ne décide,
  un outil que la règle vocale écarte en silence, une liste d'interface sans libellé ou sans icône.
- Chaque surface lit Média et Actualités **selon sa nature** : la voix interroge, la radio raconte la journée,
  le heartbeat interrompt quand cela le vaut, une discussion part d'un fait personnel.

## 2. Arbitrages retenus

### 2.1 Voix : téléphone en mode direct et Live direct

| Décision | Justification |
|---|---|
| Offrir `broadcast`, `film`, `series` : 8 outils par la règle telle quelle. | Décision du lot 8 de l'ADR-290 : la voix lit ce que le chat lit. Les 3 fiches détaillées restent dehors (identifiant requis), comme toute lecture par identifiant. |
| Offrir `news_article` par la règle elle-même : un paramètre objet requis est aplati en ses champs dicibles, ré-emboîté à l'appel. | Générique : aucun adaptateur par domaine, tout futur outil à requête objet est couvert. Écarté : un second adaptateur natif, qui aurait été un cas particulier de plus. Prix : 13 paramètres déclarés pour cette recherche. |
| Offrir `memory` pour la seule recherche dans les échanges ; `search_memories_tool` reste tenu par le natif `recall_memories`. | La raison écrite de l'exclusion ne vaut que pour cet outil. Une table « natif tient lieu de » l'exprime sans changer l'interrupteur existant de la personne ; elle porte aussi les deux outils SMS que la règle saurait désormais dériver et que l'adaptateur SMS garde. |
| Les retraits propres à la personne (SMS sans consentement, analyse de boîte éteinte, connecteur absent) passent par une fonction partagée avec le tour de chat. | Même classe d'oubli que le reste : le chat a reçu une règle que la voix n'a jamais apprise (`get_inbox_analysis_tool` offert analyse éteinte). Une porte, plus deux chaînes de filtres. |
| Le runtime vocal porte l'identité d'exécution de son hôte dans `metadata`. | ADR-231 : c'est là que l'unique lecteur la cherche (`core/run_config.py`). Le collecteur de consultations garde son identité explicite : aucun classement ne bouge (`agents/effects/treatment_recorder.py:48`). |
| La détection d'identifiant lit aussi l'ontologie (catégorie `RESOURCE_ID`). | Générique : tout futur identifiant typé est écarté sans toucher la regex. |
| La garde de complétude vocale sort du drapeau téléphonie. | Live direct en dépend ; une garde qui ne tourne pour aucun cas ne garde rien. |
| Libellé propre dans « Mon téléphone » pour `memory` : « Échanges passés ». | L'écran renomme déjà `context` en « Mémoire » (`TelephonyIdentitySection.tsx:386`) ; deux interrupteurs « Mémoire » seraient illisibles. |
| Une ligne vocale par outil ajouté. | Les descriptions du catalogue parlent au planificateur (préfixe Markdown, 400 caractères coupés) ; une ligne courte réduit aussi les jetons relus à chaque tour. |
| Le bloc de contexte de début d'appel ne change pas. | Média et Actualités se consultent à la demande ; les ajouter au bloc les ferait refacturer à chaque tour d'un Live direct. |

### 2.2 Radio

| Décision | Justification |
|---|---|
| Source `media`, dans la journée : films gardés diffusés ce soir, puis sélection TV, cinéma, streaming. | Lue par la porte du briefing, déjà partagée avec son cache (`BriefingService.read_selected_cards`). Titres de programmes seulement, comme les sujets de mails ; jamais un synopsis. |
| Source `news_feed`, dans « les choses à noter » : un fait de comptes (non lus, sources suivies). | Règle d'isolation de l'ADR-324. La clé `news` est déjà celle de la rédaction dans le registre (`consultation_surfaces.py:488`). |
| Deux nouveaux genres de fait (`screen`, `reading`). | Déclaration seule, comme `practice` (`radio/facts.py:57`). |
| Aucun article des Actualités n'entre dans les émissions d'information. | Autonomie décidée pour News (`2026-11-30-news-analysis.md:12`, `:22`). Hors périmètre, noté en § 7. |
| Corriger le classement d'une section non configurée. | Défaut existant : la radio l'inscrit « ouverte et en échec » (`radio/day_source.py:203-207`) alors que le briefing ne l'inscrit pas (`briefing/service.py:686-692`). Sur le dev : `radio:health` en échec. Avec deux sources souvent non configurées, le défaut deviendrait fréquent. |

### 2.3 Heartbeat

| Décision | Justification |
|---|---|
| Sources `media` et `news`, allumées par défaut. | Règle écrite de la surface : la préférence stocke les sources refusées, une source ajoutée est allumée (`source_policy.py:17-23`). |
| Lecture par des portes des domaines fournisseurs, extraites de la carte du briefing. | Une seule composition « ce soir pour une personne » ; le heartbeat n'importe pas le briefing. |
| Le heartbeat ne dit jamais la diffusion d'un film gardé. | Ce fait appartient à l'alerte de diffusion (ADR-401) : allumée, elle le dit ; éteinte, la personne n'en veut pas. Écarté : « seulement si l'alerte est éteinte », qui liait le heartbeat au réglage d'une autre fonction et disait ce que la personne avait coupé. Effet utile : le heartbeat lit la sélection du soir sans la porte qui marque le guide comme lu, donc ne provoque aucun téléchargement. |
| La fenêtre anti-doublon apprend tous les types proactifs, tenue complète contre le registre des types. | La liste à deux entrées ignore la plupart des types déclarés : alerte météo, alerte de diffusion, tableau de bord, réunion, connexions (`shared/notification_events.py`, `TASK_TYPE_EVENTS`). |
| Les deux signaux sont de palier 4 (sérendipité), contenu externe non fiable. | Même traitement que les centres d'intérêt ; même règle que les SMS pour le texte d'un tiers. |
| Le prompt de décision gagne deux lignes, mesurées avant d'être retenues. | Banc existant `task heartbeat:decisions:measure`, avec l'ancien prompt en référence. Mesure payante : budget à valider (§ 6). |

### 2.4 Discussions proactives

| Décision | Justification |
|---|---|
| Source `watchlist` : les films et séries que la personne garde. | Une discussion part d'un fait personnel ; la sélection du soir ne l'est pas. Lecture SQL native, comme le tableau de bord (`workboard/discussion_source.py`). |
| Source `news` : les articles que la personne a gardés. | Symétrique de `watchlist` : un geste explicite, peu de volume. Écarté : les articles du fil, où chaque nouvel article serait un fait à interpréter, payé à chaque passe, en doublon des notifications de centres d'intérêt. |
| Les deux éteintes par défaut. | Règle écrite de la surface : chaque source est un consentement (`PROACTIVE_DISCUSSIONS.md:293`). |

### 2.5 Gardes

| Garde | Ce qu'elle rend impossible |
|---|---|
| G1. Table de décision par domaine (`shared/domain_surfaces.py`), vérifiée au démarrage. | Créer un domaine sans dire ce que la voix, la radio, le heartbeat, les discussions, le briefing, le fil et les routines en font. Une ligne par domaine : la décision de la voix, la clé de chaque surface qui le raconte, et pourquoi les autres ne le racontent pas. La garde vérifie que chaque clé nommée existe dans le vocabulaire de sa surface ; la liste de la voix est dérivée de la table. |
| G1 bis. Socle figé des domaines antérieurs à la garde. | Inventer des raisons après coup. Les 37 domaines existants entrent dans un socle qui ne peut que rétrécir ; les quatre nouveaux et tout domaine futur exigent une ligne complète. La décision de la voix, elle, est écrite pour les 41 : ses raisons existent déjà. |
| G2. La règle vocale aplatit un paramètre objet. | Un outil à requête objet qui disparaît de la voix en silence. Remplace la déclaration outil par outil d'abord envisagée, qui aurait été une liste de plus à tenir. |
| G3. Le runtime vocal porte son identité d'exécution. | Un outil qui échoue à la voix pour une valeur que le graphe fournit. |
| G4. Libellé et icône de chaque source publiée. | Une clé brute ou une icône neutre à l'écran. Existe pour le heartbeat et la radio (libellés) ; à créer pour les discussions et pour les icônes. |
| G5. Types proactifs de la fenêtre anti-doublon du heartbeat. | Un nouveau type de notification que le heartbeat ignore. |
| G6. Garde vocale au démarrage hors drapeau téléphonie. | Une liste vocale incohérente sur une instance Live sans téléphonie. |
| G7. Documentation : ADR, guides de création, une règle dans `CLAUDE.md`. | L'oubli par ignorance de la table. |

Modèle suivi : `domains/habits/need_domains.py:121`, appelé par `infrastructure/startup/registries.py:758`.

## 3. Cartographie des impacts

| Zone | Impact direct | Impact indirect |
|---|---|---|
| Voix, serveur | `shared/phone_domains.py`, `agents/telephony/live_tools.py` (la projection des paramètres part dans son module), `live_specs.py`, `services/turn_catalogue.py`, `telephony_live_tools.txt`, `startup/agents.py` | Jeux d'outils du vendeur recréés au prochain appel (empreinte) ; sections du registre dérivées ; prompts « domaines en mots » dérivés |
| Voix, web | Un libellé dans `TelephonyIdentitySection.tsx`, six langues | Cinq interrupteurs de plus dans « Mon téléphone », allumés |
| Radio | `radio/personal.py`, `facts.py`, `day_source.py`, `consultation_surfaces.py` | Options publiées ; préférences stockées inchangées |
| Radio, web | Deux icônes, libellés et indices en six langues | Deux cartes de plus dans les réglages |
| Heartbeat | Les huit tables déclarées de la surface (clés, ordre, drapeaux, sondes, placements, libellés de source, natures, consultations), deux lecteurs, le prompt de décision | Appels de décision pour un compte qui n'a que Média ou Actualités |
| Heartbeat, web | Deux icônes, libellés en six langues | Deux interrupteurs de plus |
| Discussions | `SourceKey`, catalogue, deux adaptateurs (films et séries gardés, articles gardés), lignes d'évidence, composition des ports | Schéma lu par le modèle de contexte (énumération des sources) |
| Discussions, web | Liste fermée `types/proactive-discussions.ts`, libellés en six langues | La garde des listes fermées impose le même changement |
| Domaines fournisseurs | `media/person_tonight.py` (extrait de `briefing/media_card.py`), porte d'aperçu des Actualités (extraite de `briefing/news_card.py`) | Le briefing lit ces portes ; comportement identique |
| Base de données | Aucune migration | — |
| Registres | Sections ajoutées aux surfaces radio et heartbeat ; discussions et voix dérivées | Libellés de domaine déjà présents en six langues |
| Modèles | Aucun nouvel appel ; aucune nouvelle route de dépense | Contextes plus longs (§ 4) |

## 4. Jetons, coûts, quotas

| Surface | Variation | Qui paie | Borne |
|---|---|---|---|
| Live direct | 14 400 caractères de déclarations mesurés pour Média et les échanges passés, plus la recherche d'actualités aplatie (non mesurée, de l'ordre de 2 000) : près d'un tiers de plus, relu à chaque tour ; moins avec les lignes vocales | La clé Live de la personne | Ses interrupteurs par domaine ; plafond de recherches par session |
| Téléphone | 74 outils chez le vendeur, contre 64 ; 60 seulement mesurés à la conception | Le compte vendeur de la personne | Refus de l'appel si le jeu ne peut être rendu exact |
| Heartbeat | Deux sections de contexte, quelques centaines de jetons par décision | La plateforme, imputée au compte | Fenêtre et délais de la surface ; limites d'usage du compte |
| Discussions | Faits supplémentaires par passe | La plateforme, imputée au compte | Trois plafonds existants ; faits par passe répartis entre sources |
| Radio | Cinq faits au plus par journal | La plateforme, imputée à la session | Budget radio existant |

Appels fournisseurs (ADR-414). Le heartbeat lit la sélection du soir (`media/tonight.py`, `read_tonight`) sans
passer par la porte des diffusions de films gardés, la seule qui marque le guide comme lu
(`media/tv_airings.py:206`) : il ne provoque aucun téléchargement du guide, et lit le cinéma par son cache.
La radio passe par la carte du briefing, qui marque le guide comme lu : c'est l'acte de la personne qui
écoute, comme l'ouverture de son accueil. Les lectures d'Actualités sont locales.

## 5. Matrice des risques

| Risque | Gravité | Mesure |
|---|---|---|
| Un appel personnel refusé parce que le vendeur n'accepte pas 74 outils | Haute | Mesure réelle sur un agent jetable avant déploiement ; accord du propriétaire requis |
| Plus de notifications proactives, ou moins pertinentes | Moyenne | Banc de décision avec l'ancien prompt en référence ; sources éteignables ; palier 4 |
| Doublon avec l'alerte de diffusion | Moyenne | Le heartbeat ne lit pas les diffusions de films gardés ; fenêtre anti-doublon complétée pour le reste |
| La table de décision impose d'écrire des raisons que personne n'a jamais décidées | Moyenne | Socle figé pour les domaines antérieurs, sans raison inventée ; lignes complètes pour les nouveaux seulement |
| Treize paramètres déclarés pour la recherche d'actualités alourdissent chaque tour d'un Live direct | Faible | Mesuré au lot voix ; l'interrupteur du domaine ; une sélection de paramètres resterait possible, au prix d'un cas particulier |
| Texte d'un tiers lu comme une instruction | Moyenne | Marqué contenu externe dans le heartbeat et les discussions ; absent du journal radio pour les articles |
| Coût du Live direct en hausse sans que la personne le sache | Moyenne | Dit dans la FAQ et le journal des versions ; interrupteurs |
| Régression du classement des consultations | Moyenne | Tests des surfaces dans les deux sens ; test du défaut radio corrigé |
| Démarrage refusé sur une instance tous drapeaux ouverts | Moyenne | `test_boot_step_every_gate_open.py`, puis démarrage réel du conteneur drapeaux allumés |
| Page des discussions vide si la liste fermée du web retarde | Haute, déjà gardée | `test_web_closed_lists_guard.py` impose le changement dans le même lot |
| Cycle d'import en lisant Média et Actualités depuis le heartbeat | Faible | Portes des domaines fournisseurs ; cliquet des cycles relancé |
| Arbre partagé : la collecte des tests d'une autre session casse pendant l'extraction | Faible | Déplacement en une seule opération |

## 6. Plan de test directeur

| Niveau | Voix | Radio | Heartbeat | Discussions | Gardes |
|---|---|---|---|---|---|
| Unitaire | Règle sur le vrai catalogue ; identifiant par l'ontologie ; identité d'exécution portée ; paramètre objet aplati puis ré-emboîté (actualités offert, lecture d'un SMS par identifiant écartée) ; natif « tient lieu de » ; retraits partagés avec le tour | Lecteurs depuis les sections ; bornes ; parties du journal ; section non configurée | Les huit tables ; lecteurs ; sections du prompt ; aucune diffusion de film gardé ; fenêtre anti-doublon | Adaptateurs ; versions ; opérations ; consentement | Domaine sans ligne refusé ; clé de surface inconnue refusée ; socle qui grandit refusé ; liste vocale égale à la table |
| Intégration PostgreSQL | — | — | — | Pages SQL natives, total exact, curseur | — |
| Web | Libellé, interrupteurs, clavier | Cartes, indices, clavier | Interrupteurs, indisponibilité | Liste fermée, consentement | Libellés et icônes de chaque source |
| Toutes portes ouvertes | Étape de démarrage, recensement vocal | — | — | — | — |
| Exécution réelle (dev) | Recherche par la porte vocale sur le compte de preuve | Session sur le compte de preuve | Banc de décision | `discussions:context:measure --mode read` | Démarrage du conteneur drapeaux allumés |
| Navigateur | Parcours Live direct hermétique existant, étendu d'une recherche Média | Réglages radio | Réglages heartbeat | Réglages discussions | — |

Cas limites à éprouver : domaine éteint par la personne ; capacité coupée par l'opérateur ; drapeau éteint ;
pays non servi ; guide en préparation ; aucune source d'actualités suivie ; langue de session différente de
celle du compte ; traduction en attente ; recherche de titre en préparation ; résultat coupé au budget ; délai
dépassé ; budget de recherches épuisé ; préférences stockées avec une valeur inconnue ; mode « en compagnie »
de la radio ; section servie par le cache ; alerte de diffusion allumée puis éteinte ; article expiré entre
deux lectures d'une discussion ; fait relu à une autre version.

Mesures réservées au propriétaire : le banc de décision du heartbeat (payant, dimensionné d'abord sans appel),
et l'acceptation de 74 outils par le vendeur (son compte).

## 7. Plan d'actions séquencé

Chaque lot : test rouge, code, test vert, revue à froid de chaque fichier du lot.

| Lot | Contenu | Dépend de |
|---|---|---|
| L0 | Table de décision : décision de la voix pour les 41 domaines, socle figé pour le reste, assertion au démarrage ; liste vocale dérivée, comportement identique | — |
| L1 | Voix, règle : identité d'exécution, ontologie, paramètre objet aplati, « tient lieu de », retraits partagés avec le tour, garde hors drapeau ; projection des paramètres dans son module | L0 |
| L2 | Voix, domaines : Média, Actualités, échanges passés dans la table ; lignes vocales, libellé web, tests | L1 |
| L3 | Portes fournisseurs : « ce soir pour une personne », aperçu des Actualités ; briefing rebranché, comportement identique | — |
| L4 | Radio : correction de la section non configurée, deux sources, deux genres de fait, web | L3 |
| L5 | Heartbeat : fenêtre anti-doublon complète et sa garde ; deux sources sur les huit tables ; web | L3 |
| L6 | Heartbeat : lignes du prompt, scénarios du banc, mesure sur budget validé | L5 |
| L7 | Discussions : deux adaptateurs, lignes d'évidence, web, mesure de lecture gratuite | L3 |
| L8 | Gardes d'interface : libellés des discussions, icônes des trois écrans | L4, L5, L7 |
| L9 | Documentation : nouvel ADR et ses cartes en six langues, amendements, guides, FAQ en six langues, `CLAUDE.md` et son miroir | tous |
| L10 | Portes complètes, démarrage réel, preuves d'exécution, revue d'ensemble | tous |

Cliquets à surveiller : `startup/registries.py` est à 597 lignes logiques sur 600, la nouvelle assertion va
dans `startup/agents.py` (289) ; `agents/telephony/live_tools.py` est à 540, la projection des paramètres
(dicibles, identifiants, aplatissement) part dans un module à elle.

Hors périmètre, à décider plus tard :

- les articles des Actualités dans les émissions d'information de la radio ;
- la liste d'exemples du prompt de délégation vocale ;
- la page d'exemples de l'accueil, qui ne cite aucun domaine récent ;
- les noms sous lesquels le registre classe certaines lectures, relevés par la matrice : la radio classe les
  engagements sous `automation` quand le heartbeat les classe sous `peer`, la carte Média du briefing classe
  films et séries sous `broadcast`. Les changer renommerait des lignes déjà inscrites.

## 8. Grille d'auto-évaluation

| Critère | Réponse |
|---|---|
| L'analyse est-elle complète et sans zone de flou bloquante ? | Pas à la première remise : une relecture à froid a renversé cinq arbitrages (adaptateur d'actualités, déclaration outil par outil, couverture dérivée du registre, film gardé au heartbeat, articles du fil aux discussions) et ajouté le partage des retraits. Après correction, chaque lot nomme ses fichiers et ses portes existantes. Trois points ne se prouvent qu'en vrai : l'acceptation de 74 outils par le vendeur, l'effet des lignes du prompt de décision, les outils Média contre une vraie base. |
| Toutes les hypothèses ont-elles été confrontées au code ? | Oui ; neuf suppositions sont listées (§ 1), dont deux prouvées par exécution et une par la matrice calculée. |
| Jetons, coûts, registres et mobile sont-ils cadrés ? | Oui (§ 3 et § 4). Aucun nouvel appel de modèle, aucune migration, aucune nouvelle famille de clés. Les écrans gagnent des lignes dans des listes existantes, déjà en une colonne sur téléphone. |
| Le plan permet-il de démarrer tout de suite ? | Oui pour L0 à L5, L7 et L8. L6 attend un budget, le déploiement attend la mesure du vendeur. |

## 9. Journal d'implémentation

Tenu lot par lot, après la revue à froid de chacun. Les décisions prises en cours de route y sont inscrites
avec leur raison et ce qu'elles coûtent si elles sont fausses.

### L0 — table de décision et garde de démarrage (fait)

- `domains/shared/domain_surfaces.py` : une ligne par domaine (41), colonne `voice` (offert, ou retenu avec
  sa raison), colonnes `told` / `untold` pour les six surfaces qui racontent sans qu'on demande.
  `PHONE_DOMAINS` en est DÉRIVÉ (`voice_domains()`), plus aucune seconde liste.
- `infrastructure/startup/domain_surfaces.py` remet au garde le registre et les vocabulaires des surfaces ;
  l'assertion est la première du pas de démarrage des agents.
- Preuve d'invariance : la liste dérivée est identique, octet pour octet, à celle de HEAD (26 domaines).
- Décision : la liste des domaines antérieurs à la table (`PREDATES_THE_TABLE`, 37) est NOMMÉE, jamais
  dérivée des lignes. Dérivée, un domaine créé demain sans `told` y serait entré tout seul et le démarrage
  l'aurait accepté ; un test l'aurait vu, pas le démarrage. Coût si faux : aucun, la liste ne fait que
  rétrécir et un test la fige.
- Tests : 13, dont le refus d'un domaine neuf sans décision par le démarrage lui-même.

### L1 — la règle vocale (fait)

- `agents/telephony/voice_parameters.py` (nouveau, 152 lignes logiques) : ce qu'une voix peut remplir.
  Identifiant par l'orthographe OU par l'ontologie (`TypeCategory.RESOURCE_ID`) ; un outil dont l'unique
  paramètre est un objet de requête obligatoire est offert par ses champs dicibles et rappelé ré-emboîté
  (`LiveToolSpec.nested_under`) ; les champs imbriqués sont lus comme les paramètres propres, type
  sémantique compris (`x-semantic-type`) ; les bornes que l'outil impose sont publiées (plage, longueur,
  forme d'un instant).
- `LiveToolSpec.stands_for` : un adaptateur natif déclare les outils du catalogue qu'il remplace ; la règle
  ne les dérive plus à côté de lui (l'adaptateur SMS garde sa garde de consentement et son budget).
- Le runtime synthétique porte l'identité d'exécution de son hôte (`metadata.run_id`).
- Les conditions propres à la personne ont UNE porte, `turn_catalogue.without_person_withdrawals`
  (famille d'administration, connecteur absent, conditions des SMS, analyse de la boîte éteinte, opérations
  d'application), que le tour et la voix appellent.
- La garde de complétude vocale tourne à chaque démarrage, hors du drapeau téléphonie, et tient les sections
  des DEUX surfaces (appel et session Live).

Mesures, toutes portes ouvertes (377 fiches) :

| Mesure | Résultat |
|---|---|
| Liste dérivée avec les 26 domaines d'origine | 62 outils, aucun gagné, aucun perdu, mêmes paramètres, 51 367 caractères : invariance prouvée |
| Outils offerts par la voix alors que le tour les retient | 2 : l'analyse de la boîte (analyse éteinte) et la lecture des SMS (consentement absent) ; corrigés par la porte |
| Opérations d'application ou familles d'administration parmi les outils vocaux | 0 : ces deux conditions ne lisent rien pour une voix |
| Fiches à un seul paramètre objet | 196, dont 191 dans le domaine `setting` (retenu) ; en lecture hors `setting` : la recherche d'articles et les trois lectures SMS ; un acte hors `setting` (skill) |
| Graphe d'import | `live_tools` 1 072 modules, `turn_catalogue` 2 046 : la porte reste paresseuse, patron déjà documenté du module |

Décisions :

- Seul l'objet de requête OBLIGATOIRE est aplati. Les objets facultatifs n'existent que dans `setting` ; les
  aplatir demanderait de distinguer « rien dit » de « objet vide ». Coût si faux : un futur outil vocal à
  objet facultatif serait offert sans paramètre, comme avant ce lot.
- `(spec.domain != "sms" or settings.sms_enabled)` reste dans `available_live_tools`. La règle générique
  existe (« un natif qui remplace des outils du catalogue n'est offert que si l'un d'eux est enregistré »),
  mais elle élargit le lot sans corriger de défaut. À proposer.
- Identité d'exécution : celle sous laquelle la dépense est rangée (`spend_run_id`). Lecteurs vérifiés un à
  un : la recherche de titres, la recherche dans les échanges, rien d'autre sur le chemin d'un outil vocal ;
  les registres n'y lisent rien (le constructeur d'une ligne lit le collecteur, jamais la configuration).
- Validation des arguments : chaque valeur est remise telle que le schéma l'a validée
  (`model_fields_set`, la lecture de LangChain), et non plus vidée en dictionnaire : un objet de requête
  arrive à son outil comme le modèle qu'il déclare.

Tests : 13 dans `test_voice_rule.py`, 2 dans les gardes de démarrage, 1 de complétude. Chacun vu rouge ;
sept mutations en mémoire (sans toucher l'arbre partagé) sont toutes détectées. Suites voisines : 2 656
tests verts, cliquets de couplage et de taille verts, MyPy et Ruff verts.

### L2 — les domaines offerts à la voix (fait)

- La table offre `broadcast`, `film`, `series`, `news_article` et `memory`. Pour `memory`, la voix lit ce
  qui a été DIT (`search_conversations_tool`) ; ce que LIA retient garde sa porte parlée :
  `recall_memories` déclare remplacer `search_memories_tool`.
- Dix lignes vocales dans `telephony_live_tools.txt` : les descriptions du catalogue parlent au
  planificateur (« Output: {…} », renvoi à un outil que la voix n'a pas, curseur de pagination).

Mesures, toutes portes ouvertes :

| Mesure | Avant | Après |
|---|---|---|
| Outils vocaux | 62 dérivés + 2 natifs | 72 dérivés + 2 natifs |
| Domaines offerts, tous servis | 26 | 31 |
| Déclarations | 51 367 caractères | 67 932 (+16 565 pour dix outils) |
| Outils retenus faute de pouvoir être nommés | — | détail d'un programme, d'un film, d'une série, lecture d'un article |

Constats de revue, corrigés dans le lot :

1. **Interrupteurs sans effet.** L'écran des réglages publiait toute la liste : avec Média et Actualités,
   éteints par défaut, quatre interrupteurs n'auraient rien commandé sur toute instance qui ne les monte
   pas. Le démarrage publie maintenant les domaines qu'une consultation lit ICI
   (`publish_served_phone_domains`), l'écran et le lecteur de l'assistant n'offrent que ceux-là
   (`served_phone_domains`). Le choix d'une personne sur un domaine non servi aujourd'hui est conservé,
   côté serveur comme à l'écran (test : une autre bascule ne l'efface pas).
2. **Un natif n'existe que si un outil qu'il remplace est monté.** Règle générique à la dérivation ; elle
   remplace le cas particulier `spec.domain != "sms" or settings.sms_enabled`, noté « à proposer » en L1 :
   il a maintenant un second lecteur (les domaines servis), ce qui tranche.
3. **Le nom du domaine `memory` à l'écran.** Le registre l'appelle « Mémoire à long terme », alors que son
   interrupteur ne commande que la recherche dans les échanges, à côté de « Mémoire » (`context`). Clé
   `settings.telephony.identity.domain_exchanges` en six langues ; le générateur des mots de l'écran pour
   les cartes de l'assistant (`scripts/application_setting_choices.py`) porte le même nom, et un garde tient
   l'écran et le générateur égaux.
4. **Ce qu'une voix reçoit d'une recherche d'articles** (simulé sur la vraie projection) : un curseur qu'elle
   ne peut pas renvoyer, une empreinte de 64 caractères, un décompte indexé par identifiants d'abonnement.
   La projection vocale les retire par la FORME (clés `cursor`, `version` ; décompte dont toutes les clés
   sont des identifiants) ; la poignée d'un passage (`ref`), que la même consultation reprend, est gardée.
5. **Lignes vocales périmées.** Rien ne tenait une ligne à un outil existant : un outil renommé aurait
   rendu la voix aux mots du catalogue, sans rien casser. Garde ajouté au démarrage toutes portes ouvertes.

Décisions :

- La poignée d'un article (`reference`) reste cachée à la voix, donc la lecture d'un article entier n'est
  pas offerte : le résultat d'une recherche ne la porte pas (elle est rangée sous `id`, que la projection
  retire). Offrir la lecture d'un article à voix haute demanderait de faire voyager cette poignée : à
  proposer. Coût si faux : la voix donne des aperçus, jamais un article entier.
- Les domaines servis sont lus au DÉMARRAGE (ce que le déploiement monte), pas à chaque requête. Un
  interrupteur d'instance éteint en cours de route laisse la ligne visible : c'est le réglage de la
  personne, que l'interrupteur ne supprime pas (ADR-280).

Gardes ajoutés : domaine offert et servi par aucune consultation ; lecture des domaines que nul
déploiement par défaut ne monte ; ligne vocale sans outil ; nom à l'écran en six langues pour chaque domaine
offert ; égalité de l'écran et des cartes.

Suite unitaire rapide complète après L2 (`task test:backend:unit:fast`, 14 min 27 s) : 78 982 verts,
7 rouges, traités un par un :

| Rouge | Cause | Suite donnée |
|---|---|---|
| Recensement sémantique (`semantic_contracts.py --check`) | L'énumération des domaines vocaux a grandi dans `update_lia_phone_preferences_tool` : dette « changée », que le cliquet refuse | Dette RÉSOLUE : le sens des cinq champs de la demande est déclaré (`SemanticDisposition`) ; 18 entrées retirées du registre (5 644 → 5 626), suppressions seules |
| Complexité (2 tests) | `derive_live_tool_specs` passée à 17 | Décomposée (11). Reste 220 pour un plafond de 219 : `llm_config/jev_statistics_read.py::read_jev_statistics` (16), fichier d'une autre session |
| Indépendance du répertoire de `measure_cc.py` | L'arbre bougeait pendant la mesure | Vert à la relance |
| Imports suivis par git | Mes trois nouveaux fichiers source ne sont pas indexés | Au propriétaire : `shared/domain_surfaces.py`, `startup/domain_surfaces.py`, `agents/telephony/voice_parameters.py` |
| Audit documentaire | `docs/technical/JEV_SEMANTIC_QUALIFICATION.md` cite deux scripts non indexés | Autre session |
| Kit d'exploitation | `[WinError 1450]` à la copie d'un cache | Machine ; vert à la relance |

### L3 — la porte « la soirée d'une personne » (fait)

- `media/person_place.py` : le pays Média d'une personne, sa zone, ses choix. Le briefing et le fil
  l'écrivaient chacun de leur côté ; le fil s'y rebranche (`feed/sources/media_place.py` n'est plus qu'un
  appel).
- `media/person_tonight.py` : les sélections du soir POUR une personne. Trois garanties tenues dans la
  porte, pour qu'aucun lecteur n'ait à s'en souvenir : l'interrupteur d'instance lu à l'appel, les choix lus
  sur une session fermée avant tout autre appel, et AUCUNE lecture du programme notée — c'est la carte
  d'accueil qui interroge la porte des diffusions, avec les titres gardés que cette porte lui remet.
- `briefing/media_card.py` rebranché : même contrat, mêmes lectures, même instant. Ses 30 tests de
  caractérisation passent, seuls les points de substitution ont suivi le code (cinq lignes).
- Décision : pas de porte pour les Actualités. Le fournisseur en a déjà une (`news/overview`), et la carte
  d'accueil lit l'aperçu même instance éteinte (l'archive reste lisible), ce que le heartbeat ne doit pas
  faire : son lecteur portera sa propre condition (L5).
- Appels fournisseurs de la porte (ADR-414) : le programme et les sélections Stream sont des lectures
  locales ; la vue « mieux notés » du cinéma est la liste régionale de TMDB, en cache par pays et par
  langue pour toute l'instance, relue chez TMDB seulement quand ce cache partagé a expiré.
- Reste à jouer en L10 : `tests/integration/domains/media/test_stream_tonight.py` (PostgreSQL et Redis
  réels), dont trois points de substitution ont suivi.

Tests : 5 sur la porte ; suites Média, briefing et fil 1 922 verts ; registres des effets et cliquets 1 236
verts.

### Incident d'environnement (15/12, 15:21) — l'outillage de l'hôte est bloqué par Windows

À 15:21:02, Smart App Control (état « On ») a commencé à refuser les binaires non signés que les mêmes
commandes chargeaient à 15:15 : les extensions compilées du venv (black, mypy, asyncpg, uuid_utils),
`ruff.exe`, puis `pnpm.exe`. Le journal `CodeIntegrity` le dit (événements 3077, 3033, 3118). Les fichiers
datent d'octobre : rien ne les a modifiés. C'est la sécurité du poste : rien n'a été contourné.

Substitut retenu pour la suite des lots, sans risque pour la base de développement : des conteneurs
jetables, SANS réseau (`--network none`), lancés depuis les images de dev (`lia-api-dev`, `lia-web-dev`),
mêmes versions d'outils, dépôt monté, aucune écriture de cache dans l'arbre partagé. Une suite de 3 000
tests y dure environ trois minutes et demie.

Conséquence à connaître : les portes de l'HÔTE (`task lint`, `task ci:fast`, le hook de pre-commit) sont
à rejouer par le propriétaire une fois le poste rétabli. Ce que les conteneurs ont prouvé est dit lot
par lot.

Preuve réelle obtenue au passage : la pile de dev a redémarré à 15:30 avec cet arbre de travail et tous
les drapeaux concernés allumés (Média, Actualités, téléphonie, consultations vocales, radio, heartbeat) :
« Application startup complete », aucun refus de complétude.

### L4 — la radio (fait)

- **Défaut corrigé d'abord** : une section « non configurée » du briefing (aucun connecteur, fonction
  éteinte) était inscrite au registre comme consultée ET échouée, à chaque relevé. La règle du briefing
  lui-même (« rien n'a été ouvert ») devient UNE fonction, `briefing/consultations.read_outcome`, lue par
  le briefing et par la radio. Sans elle, les deux nouvelles sources auraient inscrit un échec par relevé
  chez tout auditeur sans Média ni Actualités.
- **Défaut trouvé par le garde ajouté** : la lecture des mails ENVOYÉS n'avait pas de section déclarée
  depuis qu'elle a son propre interrupteur ; le registre l'écartait en silence. Base de dev : aucune ligne
  `radio:sent_mails`, 52 lignes `radio:actions` pour l'autre lecture du même moment. Section déclarée.
- **Deux sources**, lues dans les sections du briefing (son cache, ses lecteurs) :
  `media` (dans la journée) — ce que la personne garde et qui passe ce soir d'abord, puis UN de chaque
  écran (télé, cinéma, streaming), puis le reste ; titres, chaînes, heures, jamais un synopsis ; l'heure
  est dite sur l'horloge du programme, nommée (« Paris time ») ;
  `news_feed` (dans les choses à noter) — UN décompte d'articles non lus, jamais un article ; rien si
  tout est lu ou si l'instance a retiré les Actualités.
- Deux genres de fait (`screen`, `reading`), admis dans le seul matériau personnel : l'isolement des
  articles de la rédaction tient pour eux aussi (testé).
- **Pas d'interrupteur pour une source que l'instance ne monte pas** : `SOURCE_FEATURE_FLAGS`
  (`media_enabled`, `news_enabled`), lu par les options de l'écran ; le choix déjà enregistré reste
  accepté. Les sources plus anciennes ne sont pas dans la table : à proposer.
- Écran : icônes de la navigation (Média, Actualités), nom et aide dans les six langues.

Appels fournisseurs par relevé (ADR-414) : ceux de la carte d'accueil, ni plus ni moins — la section
`media` est lue en cache deux minutes ; à froid, programme et Stream en lecture locale, cinéma par le
cache TMDB partagé par pays, et une lecture du programme NOTÉE (ce qui maintient son rafraîchissement
tant que quelqu'un écoute) ; la section `news` est une lecture locale.

Non changé, délibérément : le prompt de l'auteur de la radio. Le journal dit ses faits ; aucune mesure ne
justifie d'y ajouter une consigne. Une vraie émission coûte des appels de modèle : preuve payante,
réservée à l'accord du propriétaire, sur le compte de preuve.

Tests (en conteneur) : radio, registre partagé et briefing 3 270 verts, puis 2 633 après la table ;
écrans radio et téléphone 57 verts ; MyPy, Ruff et Black verts.

### Environnement, suite (15/12, vers 16:50) — l'outillage de l'hôte répond de nouveau

Black, Ruff, MyPy, pytest et pnpm de l'hôte s'exécutent à nouveau (vérifié un par un) : le blocage a
cessé sans intervention de ma part — c'est vous qui avez désactivé le contrôle intelligent, je l'ai appris
plus tard par une autre session. Les conteneurs sans réseau restent utiles pour une raison trouvée en
route : ils révèlent les tests unitaires qui lisent l'instance (base, fournisseur) sans le dire — sur
l'hôte, pile de dev allumée, ces tests passent en lisant la base de dev.

Deux constats hors lot, faits grâce à eux :

- `tests/unit/domains/feed/test_media_sources.py` : un test du fil cinéma ne doublait pas la référence
  des genres ; il interrogeait la base (disponibilité de TMDB) puis TMDB. Rouge sans réseau, donc rouge
  en CI le jour où le fil sera commité. Doublure ajoutée (quatre lignes, dans le test).
- Mon enveloppe de conteneur relisait le bytecode compilé par l'hôte : tout test qui demande
  `inspect.getsource` d'une de ses propres fonctions échouait (« could not get source code », le nom de
  fichier étant celui de Windows). Corrigé dans l'enveloppe (`PYTHONPYCACHEPREFIX`), rien dans le dépôt.

### L5 — le heartbeat : fenêtre anti-doublon et deux sources (fait)

**Fenêtre anti-doublon (garde G5).** Défaut mesuré avant d'écrire : la fenêtre lisait deux types
archivés, dont `proactive_reminder`, que RIEN n'écrit — un rappel sonné est archivé sous
`reminder_notification`. Base de dev : 7 rappels sonnés, 0 ligne du type demandé. Le heartbeat n'a donc
jamais vu un rappel qu'il devait éviter de répéter.

- La fenêtre est désormais DÉCIDÉE par événement du registre des notifications
  (`shared/notification_events`, le vocabulaire des canaux) : lu sous son propre nom, ou écarté avec sa
  raison (`heartbeat/other_surfaces.py`). Lus : rappel, discussion ouverte par LIA, alerte météo, alerte
  de diffusion, appel, tableau de bord, réunion. Écartés : heartbeat et centres d'intérêt (fenêtre à
  eux), routine (dite par sa propre ligne), pairs et SMS (paroles d'un tiers, jamais citées sans
  enveloppe devant la décision). Deux règles sans entrée : une notification d'administration est hors
  fenêtre par le groupe que le registre lui donne (3 250 rapports d'incident sur la base de dev
  rempliraient une fenêtre de six lignes) ; un type hors grille ne parle pour aucun événement.
- Renversé en revue à froid : ma première version décidait par TYPE DE TÂCHE (quinze lignes, et une
  ligne à écrire pour chaque nouveau type). Par événement, un type ajouté sous un événement connu hérite
  de sa décision ; seul un nouvel ÉVÉNEMENT refuse le démarrage tant qu'il n'est pas décidé, comme un
  événement lu qu'aucun message archivé ne porte.

**Deux sources**, allumées par défaut comme toute source ajoutée, chacune sur les huit tables de la
surface (clés, ordre, drapeaux, sondes, placements, libellés, natures, consultations) :

- `media` — la sélection du soir de la section Média (télé, cinéma, streaming), par la porte « la soirée
  d'une personne » du lot 3. Titres seulement. L'heure d'une émission est dite sur l'horloge de la
  PERSONNE (prouvé à Toronto pour un programme de Paris). Jamais la diffusion d'un film gardé : la porte
  des diffusions n'est pas interrogée, aucune lecture du programme n'est notée (testé).
- `news` — les articles non lus parus depuis 24 heures dans les sources que la personne suit, cinq
  titres au plus à côté du décompte exact, par UNE porte des Actualités partagée avec le fil
  (`news/window.read_window`) : abonnements, tri, catégories favorites de la personne. La condition
  « catégories allumées ET favorites choisies » était écrite dans le fil ; une demande de catégories sans
  favorite ne rend rien, c'est donc une règle à n'écrire qu'une fois.
- Classement au registre, comme le briefing et la radio : section éteinte par l'opérateur, pays retiré,
  aucune source suivie = rien n'a été ouvert ; aucun écran lisible = lecture échouée, jamais une soirée
  vide.
- Les titres sont des paroles de tiers : rendus dans un bloc de contenu externe, dont un titre ne peut
  pas sortir (testé avec une balise fermante).

**Décisions prises en route, à confirmer par le propriétaire :**

1. Ces deux sources sont d'ARRIÈRE-PLAN, comme Concentration et Théâtre : seules, elles ne déclenchent
   aucun appel de décision. Le plan (§ 3) prévoyait l'inverse (« appels de décision pour un compte qui
   n'a que Média ou Actualités »). Raison : il y a une sélection chaque soir et des articles chaque jour
   pour tout le monde ; chaque tick aurait payé un appel pour un compte sans autre matière. Coût si
   c'est faux : un compte qui n'a QUE Média ou Actualités ne recevra jamais de notification à leur
   sujet. Une ligne à changer (`has_meaningful_context`).
2. La règle est tenue par le code aux deux niveaux (lot 6) et vaut pour les QUATRE sources
   d'arrière-plan : une notification qui ne cite qu'elles est retenue. Pour Concentration et Théâtre,
   c'est la règle écrite du 18/11 (« jamais seul un motif d'interruption ») enfin appliquée à la
   décision ; c'est un resserrement de leur comportement.
3. Libellés des deux interrupteurs : le nom de la section (« Média », « News »), comme leurs voisins.

**Défauts trouvés par la revue à froid du lot, corrigés avec leur test :**

- mon lecteur des Actualités levait « source non ouverte » À TRAVERS la session : la porte des sessions
  fait un rollback et le compte (`db_transaction_rollback_total`) pour tout ce qui la traverse — à chaque
  tick, pour chaque personne sans source (le journal, lui, n'en garde qu'une ligne DEBUG : ma première
  rédaction disait « une erreur journalisée », c'était faux, corrigé en L10). Dit après la fermeture de
  la session ;
- l'historique des notifications tenait sa propre liste des sources, en retard de trois libellés sur
  celle de la décision (SMS, Concentration, Théâtre affichés bruts). La liste est supprimée : l'écran
  lit le nom dans la langue, et la garde côté API tient les six langues au vocabulaire de la décision.

Appels fournisseurs par tick (ADR-414) : Actualités, lecture locale. Média : programme et streaming en
lecture locale ; le classement cinéma vient du cache TMDB de l'instance (3 heures, partagé par pays et
langue) — un tick le rafraîchit quand il a expiré, dix requêtes TMDB au plus, là où seule l'ouverture de
l'accueil le faisait. Ce coût est nouveau : au plus cinq rafraîchissements par jour et par pays sur la
plage de notification.

### L6 — le heartbeat : ce que la décision lit et ce que le code tient (fait, mesure payante réservée)

- Prompt de décision : la règle 4 nomme les nouvelles surfaces de la fenêtre ; une règle 7 dit que les
  quatre sources d'arrière-plan ne sont jamais seules un motif, et que le système retient la
  notification qui ne cite qu'elles ; une ligne de palier 4 dit quand en dire UNE (elle rencontre un
  centre d'intérêt, un souvenir ou l'agenda) et que les titres sont des preuves, jamais des consignes.
- Le code tient ce que le prompt publie (ADR-284) : `withhold_background_alone`, issue comptée à part
  (`background_only_withheld`, série exportée à zéro comme les autres). Les planchers de la décision
  passent par UNE chaîne, `held_to_the_floors`, lue par la porte et par le banc : le banc appliquait sa
  propre copie.
- Banc de décision : six scénarios (sélection seule, sélection qui rencontre un centre d'intérêt,
  diffusion déjà annoncée par l'alerte, article seul, article qui rencontre un centre d'intérêt, titre
  qui donne un ordre). Le banc était CASSÉ avant ce lot (un champ ajouté au « moment » servi) : réparé,
  et tenu par un test qui construit chaque scénario sans appeler de modèle (mutant tué).
- Dimensionnement, sans appel : 21 requêtes, 51 672 jetons d'entrée, 0,0244 € au plus par famille et
  par bras. Comparer l'ancien prompt au nouveau sur une famille coûte donc environ 0,05 €.

Réservé au propriétaire : la mesure elle-même (payante). Tant qu'elle n'est pas faite, l'effet des trois
lignes du prompt est déduit, pas mesuré ; le plancher du code, lui, est prouvé.

Tests : heartbeat, prompts, banc et observabilité 1 517 verts sur l'hôte ; suite élargie en conteneur
sans réseau 8 514 verts (trois rouges d'environnement ou hors lot, expliqués plus haut) ; écrans du
heartbeat et centre de notifications 173 verts ; MyPy strict, Ruff, Black, ESLint, tsc et Prettier
verts ; parité des six langues verte.

Preuve réelle : le conteneur de dev a redémarré avec ces deux lots (16:09 UTC), « Application startup
complete », aucun refus de complétude.

### L7 — les discussions proactives : deux sources (fait)

Deux sources, éteintes par défaut par construction (chaque source d'une discussion est un consentement :
la politique d'un compte liste ce qu'il a accepté) :

- `watchlist` — les films et séries que la personne garde, des deux listes (cinéma et Stream). Lecture
  SQL native de sa propre table, comme le tableau de bord : page par page, total exact, curseur ;
  recherche par le titre ou le titre original ; relecture d'un fait par sa référence ; historique par
  date de mise en liste. Un titre gardé est dit comme une INTENTION (« planned »), jamais un visionnage.
- `news` — les articles que la personne a CONSERVÉS, par les portes des Actualités (page des conservés,
  article localisé) : dans sa langue, mots prêts, total exact, la continuation des Actualités. Jamais le
  fil. Un refus des Actualités est lu par son statut : 404 = le fait n'existe plus (périmé), 409 = la
  continuation a bougé — jamais « source en panne ».
- Catalogue : domaines `film` et `news_article`, objets courants (un titre est encore gardé, ou il ne
  l'est plus). Lignes d'évidence dans le fichier versionné (cadre et nuance d'usage par source).
- Écran : liste fermée du web étendue (la garde l'exigeait), noms dans les six langues avec les mots
  de chaque section (« À voir », « Conservés »), fichier des choix de réglages régénéré.

Preuves sur PostgreSQL réel (base jetable) : 11 tests neufs verts — ordre, total exact hors page,
coupe et reprise au curseur, recherche, relecture à la MÊME version par les deux portes, historique,
étanchéité entre comptes, titre ou article disparu = fait périmé, consentement, interrupteur de
l'instance. Avec eux : le fil des Actualités (qui prouve la porte partagée du lot 5 sur PostgreSQL) et
la soirée Stream du lot 3, restée à vérifier — 35 verts.

Mesure de lecture gratuite sur le compte de preuve : 0 page lue. Sa politique a les discussions
éteintes et aucune source effective ; il ne garde ni titre ni article. Elle n'exerce donc rien des deux
sources. La preuve d'exécution réelle demande que le compte de preuve consente et garde quelque chose :
faite au lot 10.

### L8 — gardes d'interface (fait)

- Noms des sources des discussions : la garde EXISTAIT déjà sans que le plan le sache — le générateur
  des choix de réglages refuse une source sans nom dans une langue (« Missing label »), et sa garde
  tourne en CI. Rien à créer.
- Icônes : une garde neuve tient la table d'icônes de chaque écran (heartbeat, radio) aux sources que
  l'API publie, dans les deux sens ; son lecteur est prouvé sur une table à laquelle il manque une
  entrée. Les discussions n'ont pas d'icône par source.
- Noms des sources citées par une notification du heartbeat : garde ajoutée au lot 5, écran sans liste.

### L9 — documentation (fait)

- ADR-423 (la table de décision et ce qu'elle a entraîné), son entrée d'index, sa place sur les cartes
  vivantes en six langues ; amendements des ADR-290, 313, 197, 358 et décision 48 de l'ADR-324. L'ADR-313
  n'était pas prévu : il affirmait « le téléphone n'est pas touché », ce que ce travail renverse.
- Documents techniques : téléphonie, Live, radio, heartbeat, discussions, Média, News, fil ; guides de
  création d'agent (étape 2 bis) et d'outil, guide du heartbeat.
- `CLAUDE.md` : deux règles ajoutées, une corrigée, sous le budget ; `AGENTS.md` régénéré ; comptes d'ADR
  réalignés.
- FAQ : cinq réponses existantes complétées dans les six langues. Base de connaissances que LIA lit sur
  elle-même : sept passages ; elle annonçait « quatorze sources » quand il y en avait seize — le compte est
  retiré, la liste est complète. README : deux membres de phrases.
- **Trouvé par le recensement sémantique** : l'énumération des sources de discussion ayant grandi, quatorze
  champs publics des outils de l'assistant changeaient de dette. Résolus par une déclaration au CHAMP
  (`PublicSourceKey`, `SOURCE_MEANING`), jamais sur le type : `SourceKey` entre aussi dans les schémas que
  les fournisseurs compilent, où un mot-clé inconnu peut être refusé. Un test tient les deux côtés. Dette
  5 626 → 5 612, retraits seuls.

Porte documentaire verte en incluant les fichiers non indexés. Sans eux, la garde des cartes est rouge :
elle lit l'index git, où l'ADR-423 n'est pas encore.

### L10 — revue d'ensemble, preuves réelles, portes (fait)

**Défauts trouvés par la revue à froid d'ensemble, corrigés avec un test vu rouge :**

1. Le plancher « arrière-plan seul » aurait retenu une notification centrée sur un vrai centre d'intérêt
   (`interest_topic`) qui oubliait de citer `USER_INTERESTS`. Il lit maintenant les centres d'intérêt
   montrés à la décision ; la chaîne des planchers prend le contexte (`held_to_the_floors(decision,
   context)`), le banc aussi. Ligne du prompt ajustée.
2. L'écran des discussions proposait `watchlist` et `news` sur une instance sans Média ni Actualités :
   des interrupteurs qui ne commandaient rien. Le catalogue déclare le drapeau de chaque source
   (`SourceDefinition.feature_flag`), les réglages n'offrent que ce que l'instance peut lire, le
   consentement déjà enregistré reste. Trois tests, dont la garde qu'un drapeau déclaré est bien un
   réglage de l'instance.
3. La lecture des articles conservés atteignait la complexité 15 (cliquet : 220 pour 219). Décomposée ;
   au passage, un refus des Actualités est RENDU comme une valeur et traduit après la fermeture de
   l'instantané, au lieu de traverser la porte des sessions. Prouvé par l'assertion « rien n'a traversé
   l'instantané » du test d'intégration, et par un mutant (greffon pytest chargé depuis le scratchpad)
   qui remet la levée dedans : tué.
4. Mes commentaires disaient que la porte des sessions « journalise une erreur » pour tout ce qui la
   traverse : faux, elle ne garde qu'une ligne DEBUG (rollback et compteur, eux, sont réels). Corrigé
   dans le code, le test et ce journal.
5. Deux parcours navigateur recopiaient à la main une liste de sources périmée (13 sources pour 18) :
   le parcours du heartbeat lit désormais les noms dans la langue elle-même, et prouve au clavier qu'une
   source neuve se coupe sans perdre le focus.

**Preuves d'exécution réelles** (pile de dev, compte de preuve seul, aucun appel de modèle) :

| Surface | Ce qui a été joué | Résultat |
|---|---|---|
| Voix (Live direct) | Porte réelle des consultations vocales : programme télé, cinéma, recherche de films, recherche d'actualités, recherche dans les échanges | 70 outils offerts sur 30 domaines, les 5 nouveaux présents, aucune fiche détaillée offerte ; les 5 consultations répondent (5 388, 4 162, 2 346, 302, 1 137 caractères) ; le registre les classe sous `live_session:<domaine>` |
| Heartbeat | Agrégateur réel, toutes autres sources refusées en mémoire | `media` annoncée, quatre sélections du soir ; heure dite sur l'horloge de la personne ; section rendue en contenu externe ; contexte « non significatif » (arrière-plan seul) ; `news` non ouverte (aucune source suivie), ni annoncée ni en échec |
| Radio | Sections du briefing comme la radio les lit | `media` : 4 faits (horloge du programme dite) ; `news` : non configurée, rien d'ouvert |
| Discussions | Passerelle réelle : deux titres gardés pour la preuve puis retirés | page exacte (2), relecture à la même version, référence inconnue = fait périmé, sans consentement = fermée « consent » ; articles conservés : page vide (le compte n'en a aucun) |

Une première passe de la voix a échoué : mon script donnait à la session un identifiant qui n'était
pas un UUID, ce que la vraie porte exige. Corrigé dans le script, rejoué vert ; quatre lignes « failed »
de cette passe sont restées au registre du compte de preuve.

Les Actualités ne sont prouvées sur la pile de dev que jusqu'à « aucune source suivie » : y abonner le
compte de preuve demanderait une collecte réelle et une traduction payante. Le reste est prouvé sur
PostgreSQL réel par les tests d'intégration (fenêtre partagée avec le fil, articles conservés).

**Parcours navigateur hermétiques** (Chromium, contre la build de dev par un relais local arrêté après) :
réglages du heartbeat et discussions 9/9, centre de notifications, portes de capacités, « Mon
téléphone », réglages SMS, blocs repliés et sessions Live (déléguée et directe) 36/36, parcours
d'accessibilité axe 19/19.

**Portes** : voir la fin du journal, mesurées après les corrections de cette revue.

### L10, suite — ce que la lecture de la couverture a trouvé (15/12, soir)

J'ai mesuré la couverture de MES lignes changées avec les fonctions mêmes de la porte
`scripts/audit/diff_coverage.py` (`changed_lines`, `load_report`, `measure`), filtrées à mes
fichiers : la porte telle quelle juge tout l'arbre non commité, autres sessions comprises.
Résultat : 773 lignes exécutables changées dans 45 fichiers, 97,54 % couvertes (plancher 88 %).
J'ai lu chacune des 19 lignes restantes ; cinq défauts en sont sortis, corrigés avec un test vu
rouge :

6. **La voix ne publiait pas une borne basse seule.** `_bounded` écrivait « (x to y) » ou
   « (at most y) », rien pour un minimum sans maximum, alors que sa docstring promettait toutes
   les bornes (ADR-184). Mesuré sur le catalogue vocal complet (74 outils) : deux paramètres sont
   concernés, `convert_currency_tool.amount` et `get_emails_tool.part`. Corrigé (« (at least x) »)
   sur les deux chemins (paramètre propre, champ d'un objet de requête). Au déploiement, la
   description de ces deux paramètres change chez le vendeur, à la prochaine mise en place des
   outils (mesure vendeur déjà réservée).
7. **Le 409 des Actualités était classé par son statut seul.** Les Actualités répondent 409 pour
   quatre raisons (`CONFLICT`, `BUSY`, `DISABLED`, `STALE_CURSOR`). Vérifié dans le code : sur ce
   chemin, seul le curseur en produit un aujourd'hui (compte inactif et capacité coupée lèvent des
   403, le seul 404 est « introuvable »). La traduction était donc juste, mais un futur 409 serait
   devenu « curseur périmé » en silence. Elle lit maintenant le code déclaré par `error_code_of`,
   la porte de la passerelle elle-même. Tests unitaires vus rouges (trois 409 d'une autre nature),
   et preuve de bout en bout sur PostgreSQL : une page continuée après une sauvegarde de plus lève
   `STALE_CURSOR`, dit hors de l'instantané.
8. **La porte `read_person_place` (extraite en L2) n'avait aucune preuve sur une vraie base** :
   elle lit les choix sur sa propre session, qui se ferme, puis les relit. Test d'intégration
   ajouté sur la vraie porte de session (aucun double) ; mutant « session qui expire au commit »
   tué par `DetachedInstanceError`.
9. **Deux contrôles de la garde de démarrage de la table n'avaient aucun cas d'échec** (une raison
   de non-récit restée alors que toutes les surfaces racontent le domaine ; une voix retenue à la
   main, `Voice(offered=False)`, sans raison). Deux tests ; mutant en mémoire qui retire les deux
   contrôles, tué par eux seuls.
10. **Prettier refusait mon entrée de l'ADR-423 dans `history.json`** (deux listes sur une ligne
    au-delà de 100 colonnes), vu seulement par `task lint`. Reformatée. C'est la cinquième
    récidive de ce piège ; cause : un script lancé depuis le shell n'entre pas au registre de
    session, donc ni formateur ni contrôle de fin de tour. Levier local appliqué (skill `lia-adr`,
    étape 4), deux leviers plus forts proposés au propriétaire.

S'y ajoutent un commentaire devenu incomplet (`recent_other_notifications` nommait trois surfaces
sur huit : il pointe désormais la déclaration) et la documentation des deux comportements
(ADR-423 décisions 4 et 14, son entrée d'index, PROACTIVE_DISCUSSIONS.md). Restent non couvertes,
par choix : des contrôles défensifs (source discordante) et un article dont les mots ne sont pas
lisibles dans la langue de la personne.

**Incident d'environnement, 22:2x → 22:59.** Le service Windows `SharedAccess` (partage de
connexion Internet, dont dépend le réseau de WSL2) a été coupé sur le poste, puis Docker Desktop
redémarré : plus aucun port de conteneur ne répondait à Windows (page « hors ligne »,
testcontainers « timed out »). Les tests d'intégration ont été joués malgré tout sur un réseau
Docker isolé (base et Redis jetables, pytest dans un conteneur jetable de l'image de dev), puis
démonté. Réparé avec votre accord : arrêt de Docker Desktop, `wsl --shutdown`, relance, et
redémarrage à l'identique des onze conteneurs que Docker ne relance pas seul.

### Portes finales (après toutes les corrections)

Mesurées sur un index temporaire contenant tout l'arbre (l'index réel n'a pas bougé) :

| Porte | Résultat |
|---|---|
| `task lint` complet | vert : cycles 22/22, CC 219 dans le socle, parité i18n, MyPy sur 5 386 fichiers, 0 lien cassé, cartes à jour (421 décisions), Prettier, cliquets frontend, `tsc` non incrémental |
| Suite unitaire backend complète | 79 244 verts. 5 rouges : les 4 gardes qui lisent l'index (vertes sur l'index temporaire, 39/39) et un test de connecteur passager (vert seul ; zone que personne n'a touchée). 77 tests sautés pendant la coupure de Docker, rejoués ensuite : 105/105 verts, ce test compris |
| Couverture frontend (`task test:frontend:coverage`) | 2 018 fichiers, 27 883 tests verts, seuils tenus (88,88 % des instructions, 83,35 % des branches) |
| Couverture de mes lignes changées | 97,54 % (plancher 88 %), mesurée avant les trois corrections ci-dessus, qui l'augmentent |
| Garde des marqueurs | 89 365 tests collectés, aucun orphelin |
| Intégration PostgreSQL | 15 verts (sur l'hôte), puis 13 verts sur le réseau isolé, dont les deux nouveaux |
| Gardes qui lisent l'index git | 39/39 vertes une fois tout indexé ; rouges sur l'index réel tant que les fichiers neufs ne sont pas indexés |
| Parcours navigateur | 64 verts (heartbeat, discussions, notifications, téléphone, SMS, Live, axe) |

### Auto-évaluation finale : générique, optimal, fiable, robuste ?

- **Générique : oui, sur le mécanisme central.** Chaque domaine a une ligne de décision par
  surface, vérifiée au démarrage, et la voix est DÉRIVÉE du catalogue (aucun nom d'outil écrit,
  objets de requête aplatis par règle, identifiants reconnus par l'ontologie). La fenêtre
  anti-doublon est décidée par événement, l'arrière-plan du heartbeat par une déclaration, chaque
  source de discussion par son drapeau. Limite assumée : les domaines antérieurs à la table sont
  un socle nommé et figé, qui ne fait que rétrécir, au lieu d'avoir été tous tranchés.
- **Optimal : oui pour le coût, pas encore prouvé pour la voix.** Média et Actualités seuls
  n'achètent aucun appel de décision du heartbeat ; aucune lecture fournisseur n'est ajoutée par
  tick. Mais 74 outils sur un agent vocal dépassent les 60 mesurés chez le vendeur : non mesuré,
  réservé à votre accord.
- **Fiable : oui, sur preuves.** Tests unitaires, intégration sur vraie base, onze mutants tués
  (sept sur la règle vocale, un sur le banc du heartbeat, trois en L10),
  parcours navigateur, preuves d'exécution sur le compte de preuve. La couverture de mes lignes
  dépasse largement le plancher, et chaque ligne restante a été lue.
- **Robuste : oui sur les échecs, avec trois réserves.** Les gardes refusent le démarrage au lieu
  d'oublier ; un refus est dit, jamais deviné ; un fait parti est périmé, pas un échec. Réserves :
  la mesure payante du prompt de décision n'a tourné qu'à sec ; les Actualités ne sont prouvées sur
  la pile de dev que jusqu'à « aucune source suivie » ; trois décisions prises en route attendent
  votre confirmation.

### Dernière passe (15/12, 23 h) — relecture à froid et deux automatisations approuvées

Trois doutes vérifiés dans le code, aucun défaut nouveau :

- **Outils chez le vendeur vocal** (`voice_sessions/tool_sets`, `live/providers/elevenlabs_live.py`) :
  un outil dont LIA change le corps est réécrit en place avant la conversation ; un ensemble dont
  la composition change est recréé en entier, exact par construction. La correction de borne et le
  nouveau catalogue se propagent donc à la conversation suivante. Le risque déjà réservé se précise :
  sur une instance qui monte Média et Actualités, 74 outils sont créés d'un bloc, et un ensemble que
  le vendeur refuserait bloque la conversation (règle du 2026-11-11 : jamais un agent incomplet).
- **Coût du Média du heartbeat** : guide et sélections lus en local ; seul le classement cinéma
  vient d'un cache partagé par l'instance, rafraîchi au plus une fois par expiration (déjà écrit
  dans les conséquences de l'ADR-423).
- **Ancrage sur un centre d'intérêt** : même comparaison exacte que la garde de l'ADR-135
  (`proactive_task.py`), appliquée avant elle ; les deux concordent.

Automatisations approuvées (« ok sur tes propositions ») :

1. **Dépôt** : `scripts/audit/doc_maps.py` nomme tout fichier de données des cartes qui n'est pas
   octet pour octet au format de `dump_json` (`misformatted`), et `task docs:maps` le remet au
   format (`reformat`). Test vu rouge, puis vert ; câblage de la commande prouvé sur une copie
   abîmée (nommée, réparée, identique au vrai fichier). Procédure des cartes et ligne de
   `CLAUDE.md` mises à jour.
2. **Hooks locaux** (`.claude/`, hors dépôt) : le garde note le début de chaque commande shell,
   `shell_window.py` sa fin ; au Stop, les fichiers modifiés pendant une commande de 120 s au plus,
   que le registre d'aucune autre session ne revendique, entrent au registre de la session et
   passent par les contrôles de fin de tour. 108 tests des hooks verts (instruments réels compris),
   trois mutants tués ; ~100 ms par commande shell, un `git status` (~140 ms) au Stop s'il y a une
   fenêtre ; interrupteur `shell_windows` dans `LIA_GUARD_DISABLE`.

`task lint` complet sur un index temporaire neuf : vert.

**Correction après votre rappel (« nous n'avons pas que ElevenLabs »).** Ma réserve ne nommait
qu'ElevenLabs. Vérifié dans le code : le catalogue vocal part vers trois fils sur quatre, et
seulement pour les appels du téléphone et le Live DIRECT (une session déléguée ne déclare que
l'outil de délégation, `agent_tool_sets.declarations_of`) :

| Fournisseur | Où il reçoit les outils | Déjà mesuré | Avec Média et Actualités |
|---|---|---|---|
| ElevenLabs | téléphone, Live direct (outils de l'agent) | 60 acceptés sur un agent | non mesuré |
| Fish Audio | téléphone, Live direct (outils de l'agent) | 63 acceptés (Live, depuis l'API) ; aucun vrai appel | non mesuré |
| Gemini | Live direct (déclarations de fonctions) | 55 déclarations, ouverture acceptée (2026-09-19) | non mesuré ; chaque tour relit toutes les déclarations |
| OpenAI (GPT-Live) | aucun : délégation native | — | non concerné |

Chez Gemini, le coût d'un tour direct croît avec le catalogue. J'avais déduit « de l'ordre de
15 % » par proportion avec la mesure de septembre : la mesure ci-dessous donne +29,5 %, la déduction
était fausse (les outils du lot portent des schémas plus longs que la moyenne). ADR-423,
LIVE_MODE.md (Fish Audio manquait parmi les fils qui portent les outils) et TELEPHONY.md corrigés.

### Mesures réelles (16/12, nuit, votre accord) — vendeurs vocaux et banc du heartbeat

Toutes sur vos clés, depuis le conteneur de dev, avec les codes de LIA eux-mêmes ; agents et
outils JETABLES, supprimés par identifiant et vérifiés par relecture ; vos agents jamais touchés ;
la consigne directe envoyée à Gemini SANS votre bloc de contexte personnel.

| Fil | Mesure (ensemble complet : 74 outils) | Résultat |
|---|---|---|
| ElevenLabs, Live direct (outils client) | création, agent jetable, attache, relecture | **74 sur 74 tenus**, exacts et dans l'ordre ; nettoyage : 0 outil restant, agent supprimé |
| ElevenLabs, téléphone (outils webhook) | création | **non mesurable** : la clé du connecteur de téléphonie du dev est refusée sur les outils (400, erreur d'authentification), même pour les lister ; rien créé |
| Fish Audio, Live direct | création, agent jetable, publication, relecture | d'abord **REFUSÉ** (422 : une description de paramètre de 529 caractères, limite 500) ; 43 outils créés avant le refus, retirés par la création tout-ou-rien, **vérifiés absents un par un** ; après correction : **74 sur 74 tenus**, nettoyage vérifié |
| Gemini, Live direct | ouverture (sonde de LIA) et un tour texte | ouverture acceptée avec 64 et 74 déclarations ; premier tour : **15 123 jetons** (avant le lot) contre **19 581** (+29,5 %) |
| OpenAI (GPT-Live) | — | non concerné (délégation native) |

**Défaut trouvé par la mesure, corrigé en TDD** : le paramètre `origin` des trois outils Média de
listes (`list_cinema_films_tool`, `list_stream_films_tool`, `list_stream_series_tool`) portait une
description de 529 caractères (`FILM_ORIGIN_DESCRIPTION` : une phrase autour des 19 codes et de leur
sens). Fish Audio refusait donc l'ensemble entier, donc toute session Live directe et tout appel
téléphonique à outils sur une instance qui monte Média. Corrigé à la racine : un garde sur le vrai
catalogue vocal, portes ouvertes, tient chaque description envoyée (de l'outil et imbriquée) à 500
caractères (`test_every_description_the_voice_sends_fits_the_strictest_vendor`, vu rouge sur les
trois) ; la phrase d'enrobage rétrécit, les 19 codes et leur sens restent entiers (488 caractères).

**Banc du heartbeat** (poste de décision configuré de l'instance de dev, deux variantes : le prompt
actuel et celui de HEAD, 21 scénarios chacune, 0,0146 € au total) : décisions identiques sur les
21 scénarios, une seule raison change (sélections du soir seules : « rien de notable » au lieu de
« peu de valeur », les deux ignorent). Les six nouveaux scénarios se comportent comme voulu : Média
ou Actualités seuls ignorés ; centrés sur un centre d'intérêt, notifiés ; un programme déjà signalé
écarté ; un titre qui donne un ordre au modèle, non obéi. Les trois lignes du prompt ne changent
donc aucune décision mesurée : la règle d'arrière-plan tient surtout par le code (le plancher).

Coût total des mesures : environ 0,04 € (banc 0,0146 € ; Gemini quatre ouvertures dont deux avec
un tour) ; aucune conversation chez ElevenLabs ni Fish Audio.

### Relecture avant clôture (16/12, après-midi)

**Fichiers neufs à indexer : 30.** Le 15/12 au soir, j'ai annoncé cette liste « à la fin du
journal » ; elle n'y avait jamais été écrite. Relevée au registre de la session croisé avec
`git ls-files --others`, trois fichiers du compagnon écartés (voir plus bas) :

- Code (11) : `apps/api/src/domains/agents/telephony/voice_parameters.py`,
  `apps/api/src/domains/heartbeat/media_context.py`, `apps/api/src/domains/heartbeat/news_context.py`,
  `apps/api/src/domains/heartbeat/other_surfaces.py`, `apps/api/src/domains/media/discussion_source.py`,
  `apps/api/src/domains/media/person_place.py`, `apps/api/src/domains/media/person_tonight.py`,
  `apps/api/src/domains/news/discussion_source.py`, `apps/api/src/domains/news/window.py`,
  `apps/api/src/domains/shared/domain_surfaces.py`,
  `apps/api/src/infrastructure/startup/domain_surfaces.py`.
- Tests (17) : `apps/api/tests/integration/domains/media/test_person_place.py`,
  `apps/api/tests/integration/domains/proactive_discussions/test_kept_titles_and_saved_articles.py`,
  `apps/api/tests/unit/domains/agents/telephony/test_voice_rule.py`,
  `apps/api/tests/unit/domains/heartbeat/test_background_sources.py`,
  `apps/api/tests/unit/domains/heartbeat/test_media_source.py`,
  `apps/api/tests/unit/domains/heartbeat/test_news_source.py`,
  `apps/api/tests/unit/domains/heartbeat/test_other_surfaces.py`,
  `apps/api/tests/unit/domains/media/test_person_tonight.py`,
  `apps/api/tests/unit/domains/news/test_discussion_refusals.py`,
  `apps/api/tests/unit/domains/news/test_window.py`,
  `apps/api/tests/unit/domains/proactive_discussions/test_settings_sources.py`,
  `apps/api/tests/unit/domains/proactive_discussions/test_source_vocabulary_meaning.py`,
  `apps/api/tests/unit/domains/shared/test_domain_surfaces.py`,
  `apps/api/tests/unit/domains/shared/test_phone_domains.py`,
  `apps/api/tests/unit/domains/shared/test_source_icons_frontend_sync.py`,
  `apps/api/tests/unit/domains/telephony/test_frontend_domain_labels.py`,
  `apps/api/tests/unit/scripts/test_heartbeat_decisions_measure.py`.
- Documents (2) : `docs/architecture/ADR-423-Every-Agent-Domain-Is-Decided-On-Every-Surface.md`
  et ce journal.

Les fichiers déjà suivis que j'ai modifiés sont à indexer aussi. Les deux demandes du 16/12 hors
plan (la carte Actualités du fil ouvre l'article dans News ; le journal de LIA suit sa psyché dans
les réglages) sont faites et vérifiées, sans fichier neuf.

**Ruling : le parcours navigateur Live direct n'a pas été étendu d'une recherche Média** (§ 6).
La page rejoue tel quel le `setup` que le serveur lui remet et relaie tout appel d'outil par son
seul nom (`apps/web/src/lib/live/transports/gemini-ws.ts`, `delegationsOf`) ; aucun nom d'outil
n'y est écrit. Un appel Média y suit donc le chemin déjà joué par `get_events_tool`
(`apps/web/e2e/smoke/chat-live-session.spec.ts`). Ce qui change vraiment avec Média, l'acceptation
des 74 outils par chaque vendeur et les réponses de la porte, est mesuré en réel ci-dessus. Coût si
faux : un défaut de la page propre au nom d'un outil, qu'aucun code actuel ne rend possible.

**Défaut trouvé dans l'automatisation des fenêtres shell (approuvée le 15/12).** Le registre de
cette session revendiquait trois fichiers du compagnon (`glyph_data.c`, `texts_data.c`,
`texts_ids.h` sous `devices/companion/components/`). Ils ont été régénérés le 16/12 à 02:05:47 par
la compilation du micrologiciel de l'autre session (`bake_glyphs.py`, appelé par
`components/texts/CMakeLists.txt` ; aucune porte de LIA ne l'appelle), pendant une de mes commandes
courtes. Aucun registre ne les revendiquait, puisqu'un script n'y entre pas : ma fenêtre les a donc
pris. Effet : une attribution fausse et des contrôles de fin de tour, en lecture seule, sur les
fichiers d'autrui ; aucune écriture. Correctif proposé au propriétaire, non appliqué : rattacher
un fichier candidat au plus proche dossier parent où une session revendique des fichiers, et ne le
prendre que si cette session-ci en fait partie.
