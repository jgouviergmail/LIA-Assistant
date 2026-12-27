# Documents entiers — analyse mesurée et plan d'exécution

> **Pour l'agent qui exécute :** exécuter ce plan lot par lot, INLINE, avec
> `superpowers:executing-plans` — jamais de sous-agent (règle du propriétaire). Chaque tâche a une
> case `- [ ]` ; le **journal** en fin de document est la vérité de l'avancement. Si tu reprends ce
> chantier dans une autre session, lis d'abord la section **Reprendre**. Rien n'est codé à la date
> de ce document (23/12/2026) : seules des mesures et des simulations ont été faites, et chaque
> choix de conception ci-dessous porte la mesure qui le fonde.

**But :** quand une demande porte sur le contenu ENTIER de documents des espaces de connaissances
(« toutes les valeurs », « pour toutes les périodes », « résume chacun »), LIA identifie ces
documents, en traite tout le contenu, et dit sur quoi sa réponse ou son artefact s'appuie. Une
question précise reste servie par quelques passages, comme aujourd'hui. La personne ne choisit rien :
LIA arbitre.

**Architecture :** la recherche continue de trouver ; ce qu'elle rend dit sa couverture. Un outil
identifie des documents (par sujet : classement exact ; par conteneur : liste exacte) et donne les
premiers mots de chacun. Un lecteur lit plusieurs documents en entier par fenêtres. Pour un tableau,
une page ou un fichier bâti sur tout ce que contiennent des documents, une transcription document
par document, dans UN type d'enregistrement, est contrôlée par le code contre chaque document. Les
artefacts lisent ce jeu de données par référence ; une page générée est exécutée avant d'être montrée.

**Pile :** FastAPI, SQLAlchemy 2 async, PostgreSQL + pgvector, LangGraph (ReAct et pipeline), le
service navigateur existant (`infrastructure/browser`, ADR-059), Next.js pour les libellés.

---

## 1. Le défaut mesuré

Production, lecture seule, un tour ReAct du 23/12/2026 : la personne demande une page présentant
« toutes » les valeurs et remarques d'un ensemble de 13 documents à tableaux (138 passages,
99 059 caractères, 247 valeurs décimales distinctes).

| Instant | Fait |
|---|---|
| Recherche automatique | 24 candidats, 3 sous le plancher JEV, **5 passages servis** (limite), venus de 4 documents sur 13 |
| Analyseur | `has_cardinality_risk=true`, domaines `interactive_page` + `document` ; lu par personne sur ce chemin |
| 1er appel du modèle | directement l'outil de page, avec 2 449 caractères de matière RETAPÉE par la boucle |
| Passe de rattrapage | 5 recherches demandant 10 extraits ; servis 6, 3, 6, 1, 5 (au plus 25 textes jugés par JEV, plancher, puis budget de 2 000 jetons hérité de l'injection et jamais dit) |
| Fin | `still_unresolved` ; la page ne peut pas être refaite (`_recovery_guard` n'exécute que des lectures) |

Ce n'est pas une panne : aucun composant n'a échoué. Une demande sur un ensemble a été servie par un
mécanisme fait pour trouver quelques passages.

**Le défaut se reproduit à volonté.** Le fil du tour ayant été réinitialisé depuis (plus de point de
contrôle), le tour a été reconstruit avec les constructeurs de la boucle elle-même (demande relue
dans l'historique des échanges, catalogue de la personne, les 5 mêmes passages : bloc de 5 539
caractères, identique au caractère près) et rejoué sur les créneaux de production, inchangés depuis
le tour. Trois tirages complets : une page bâtie sur 2 200 à 3 000 caractères retapés, qui montre
**4 documents sur 13 et 11 valeurs sur 247**, les chiffres mêmes de l'incident.

## 2. Ce que les mesures établissent

Toutes jouées d'abord sur le dev. En production : lecture seule, appels de modèles hors registres,
rien d'écrit dans l'instance, comptes et identifiants seulement. Les créneaux utilisés sont ceux de
l'instance, lus en base à chaque mesure. Sondes, journaux et pages produites (hors dépôt) :
`C:\Users\jgouv\LIA-sauvegardes\2026-12-23_espace-page-partielle\` et son dossier `mesures_soir\`.

### 2.1 Identifier les documents

| # | Mesure | Résultat | Conséquence |
|---|---|---|---|
| I1 | Seuil 0,62, vraie question | 850 passages et 214 documents au-dessus | un seuil ne définit pas un ensemble |
| I2 | Classement exact par document, 7 vraies questions | les 13 bons documents sont les 13 premiers, 7 fois sur 7 | le classement par meilleur passage est fiable sur une famille isolée |
| I3 | Coût du classement exact | 0,9 à 1,5 s sur 42 329 passages | à la demande, pas à chaque tour |
| I4 | Mots bruts de la demande | 5 bons documents dans les 13 premiers | chercher sur le sujet, jamais sur la consigne |
| I5 | Autres espaces réels du compte, sujets écrits par un modèle d'après leurs documents | 4 sur 5, 4 sur 7, 65 à 77 sur 90 dans les premiers | un espace n'est pas un sujet : un conteneur se LISTE |
| I6 | Règle « plus forte chute de score », deux personnes au même gabarit | prend les documents des deux | aucune règle de rang : c'est un jugement |
| I7 | La boucle choisit dans la liste, corpus fictif de deux personnes aux noms de fichiers indiscernables | sans les premiers mots de chaque document : 9 bons + 1 de l'autre personne (1 tirage) ; avec : 9 sur 9 et aucun autre (11 tirages) ; deux fournisseurs : 12 sur 12 et aucun autre (2 tirages) | la liste donne les premiers mots de chaque document |
| I8 | Cas réel, 13 chaînes jouées | 13 documents retenus sur 13, aucun autre, 13 fois | |

### 2.2 Ce que fait la boucle selon ce qu'on lui donne (cas réel, production)

Premier appel du modèle, 6 tirages alternés par variante :

| Variante | Page écrite d'emblée | Cherche d'abord | Liste les documents d'abord |
|---|---|---|---|
| Aujourd'hui | 3 | 3 | — |
| Couverture dite, les faits seuls | 1 | 5 | — |
| Couverture dite, avec ce qu'elle signifie | 0 | 6 | — |
| Consigne d'ensemble seule | 0 | 6 | — |
| Nouveaux outils seuls | 0 | 0 | 6 |
| Couverture + outils (avec ou sans consigne) | 0 | 0 | 6 |

Chemin complet, 3 tirages par variante :

| Variante | Ce qui se passe |
|---|---|
| Aujourd'hui | page bâtie sur 2 200 à 2 700 caractères retapés, 3 fois ; 2 fois sans même déclarer de manque |
| Prompt seul (couverture + consigne, outils d'aujourd'hui) | la boucle lit les 12 à 13 documents EN ENTIER, puis ne retape que 4 400 à 11 600 caractères sur 99 000 ; 8 itérations, 2 minutes, 216 000 à 230 000 jetons |
| Nouveaux outils sans rien dire de la couverture | 2 fois la chaîne voulue, 1 fois la page d'emblée |
| Couverture + outils | identifier → extraire (13 sur 13) → page par référence, 3 fois sur 3 |

Conséquences : **un prompt seul ne corrige rien** (la boucle résume ce qu'elle retape) ; les outils
seuls ne suffisent pas ; la couverture dite et les outils, ensemble, suffisent — la consigne
d'ensemble n'ajoute rien sur les cas mesurés.

### 2.3 La chaîne complète, jugée sur ce que la page AFFICHE (cas réel, production)

| | Documents représentés | Valeurs décimales affichées | Remarques de référence affichées | Durée |
|---|---|---|---|---|
| Aujourd'hui (3 tirages) | 4 sur 13 | 11 sur 247 | 6 sur 109 | 95 à 109 s |
| Chaîne, extraction restreinte à la demande (3 tirages) | 13 sur 13 | 237 à 238 sur 247 | non mesuré | 286 à 423 s |
| **Chaîne, transcription entière (5 tirages, dont 2 sans consigne)** | **13 sur 13** | **246 à 247 sur 247** | **109 sur 109** | 289 à 426 s |

Les « remarques de référence » viennent d'une extraction indépendante des remarques (109
textes) : l'oracle des lignes longues, lui, mêle remarques, descriptifs et mentions du gabarit.
Le tirage à 246 est celui où la transcription a manqué une ligne : l'outil l'a dit, et la boucle
l'a déclaré dans sa réponse.

### 2.4 Le jeu de données transcrit et son contrôle

| # | Mesure | Résultat | Conséquence |
|---|---|---|---|
| E1 | Rédacteur de page nourri des 13 documents ENTIERS | 75 % des valeurs, 30 % des phrases longues ; 157 s, 0,39 € | passer le texte ne suffit pas : le rédacteur résume |
| E2 | Extraction restreinte à la demande, formulée par la boucle | 266 à 270 lignes de valeurs sur 285 ; 194 à 226 phrases longues sur 629 ; le contrôle ne sait plus distinguer « hors demande » de « oublié » | l'extraction ne se restreint PAS à la demande |
| E3 | Transcription entière, le type d'enregistrement vu sur un extrait de chaque document, les mots de la personne transmis | 285 lignes de valeurs sur 285, 5 fois sur 6 (284 une fois) ; 146 à 184 s, 20 à 24 appels, 0,09 à 0,10 € | le tri selon la demande se fait APRÈS |
| E4 | Corpus fictif à vérité exacte, configuration de production | fiches 90 enregistrements sur 90 (6 tirages), factures 65 sur 65 (2), relevés longs 270 sur 270 (2) | généralise aux documents à enregistrements |
| E5 | Réponses lues en JSON libre | 1 à 2 réponses illisibles sur 13 au premier appel, dans 3 extractions sur 7 | passer par la porte de sortie structurée |
| E6 | Passe de reprise sans garde | un modèle « déclare hors demande » pour finir, et perd des enregistrements | une reprise n'est gardée que si elle tient au moins autant et n'invente pas davantage |
| E7 | Valeurs absentes telles quelles de la source, par champ | champs d'enregistrement : exacts (aux accents et à la ponctuation près) ; remarques hors tableau : 39 sur 101 reformulées | règle à trancher au lot 3 ; les ôter fait perdre 41 lignes de valeurs |
| E8 | Documents en prose (comptes rendus fictifs, autres espaces réels) | 6 à 138 lignes non placées pour 5 à 6 documents ; l'outil le dit | l'extraction est pour les documents à enregistrements ; la prose se LIT en entier |
| E9 | Demande étroite sur corpus fictif (« toutes les valeurs d'une rubrique ») | 18 valeurs attendues sur 18, 5 fois ; la boucle lit les 9 documents en un appel, ou extrait puis trie | |
| E10 | Faux manques du contrôle | une ligne d'en-têtes de colonnes comptée comme phrase | une rangée de cellules courtes n'est pas une phrase (corrigé, 0 faux manque ensuite) |

### 2.5 La page

| # | Mesure | Résultat | Conséquence |
|---|---|---|---|
| P1 | Le navigateur de LIA exécute une page hors réseau (dev, 4 pages fictives) | atteint en 51 ms ; page complète, page dont les contrôles lèvent une erreur, page partielle, page qui tente de sortir : chacune reconnue, 0,4 s | le contrôle est faisable avec l'existant |
| P2 | 9 pages sur données réelles (production), contrôlées dans le navigateur de l'instance | 5 affichent 100 % de leurs données du premier coup ; les 4 autres sont corrigées par UNE reprise guidée par les faits du contrôle : 9 sur 9 au final | contrôler, reprendre une fois |
| P3 | Corpus fictif, vérité exacte | fiches 89 valeurs sur 89 et 99 textes sur 99 (4 pages) ; factures 118 sur 118 (2) ; relevés 836 sur 836 (2, dont 1 reprise) | |
| P4 | Comparaison des nombres par leurs caractères | 3 « manques » qui n'en étaient pas (« 14,50 » affiché « 14,5 ») | comparer les valeurs, pas les caractères |
| P5 | Durée du contrôle sur le matériel de production | 3 à 21 s avant l'arrêt dès que tout est vu | à remesurer au lot 5 |
| P6 | Taille des données d'une page | 57 à 124 Ko pour 13 documents ; plafond d'une page 204 800 octets | décision D-D |

Correction d'une mesure de l'après-midi : la page « données injectées » dite alors à 20 valeurs sur
308 en affiche 308 sur 308 (le lecteur de la sonde collait les cellules voisines) ; l'autre page est
bien en erreur à chaque clic.

### 2.6 L'arbitrage et le mode pipeline

| # | Mesure | Résultat | Conséquence |
|---|---|---|---|
| A1 | Signal de l'analyseur (`has_cardinality_risk` + domaine `document`), 30 demandes inventées et étiquetées | reconnaît 12 demandes d'ensemble sur 14 (dev), 22 sur 28 (production) ; aucune fausse alerte sur 48 | un renfort, jamais la seule porte |
| A2 | Demandes que le signal manque, sans consigne | « résume ce document en entier » : lu en entier 2 fois sur 2 ; « compare mes trois devis » : 15 valeurs sur 15, 3 fois | la couverture dite suffit à ces cas |
| A3 | Moteur des tours qui ont utilisé un outil de documents (60 jours, production) | 27 sur 30 dans la boucle, 2 dans le pipeline | le centre de gravité est la boucle |
| A4 | Planificateur du pipeline, catalogue d'aujourd'hui (12 plans) | page ou tableau bâtis sur des extraits de recherche ; « résume chacun » ne lit que le premier document | même défaut dans le pipeline |
| A5 | Planificateur avec les manifestes des outils conçus (12 plans) | identifier → extraire → artefact par référence, 10 fois ; 2 demandes de factures parties vers l'e-mail ; tous les plans valides | la chaîne se planifie ; le choix entre documents voisins, lui, ne peut pas se faire entre deux étapes (D-E) |

### 2.7 Constat voisin (hors de ce chantier)

Une réponse qui écrit dans son bloc `<unresolved>` qu'« aucun point n'est non résolu » compte comme
un manque et déclenche une passe de rattrapage inutile (ADR-310, `declared_unresolved`) : observé
plusieurs fois sur des tours réussis, une lecture de documents en plus à chaque fois.

## 3. Décisions

Prises par le propriétaire le 23/12/2026 :

- Mesures, tests et simulations sans limite de budget ; qualité et fiabilité d'abord ; lever les
  limites par le réel avant de partir.
- La sélection des documents : le modèle choisit dans la liste classée ; une règle automatique
  seulement sur preuve. **Mesuré : pas de règle de rang ; le modèle choisit juste dès qu'il lit
  les premiers mots de chaque document.**
- ADR-336, décision 6 (la passe de rattrapage ne fait que lire) : inchangée.
- Plancher JEV : suivre la proposition de la session « RAG des espaces ». Hors de ce chantier.

Prises par le GO du propriétaire le 23/12/2026 à 20 h 15 (« GO, on peut continuer dans cette
session », en réponse à la question posée avec ces six recommandations pour décisions) :

- **D-A (lot 3)** : le créneau de la transcription. Recommandation : un créneau neuf
  `document_extraction` ; mesuré sur le créneau `response` (0,09 € et 2 min 30 pour 13 documents).
- **D-B (lot 5)** : contrôler par exécution TOUTES les pages générées. Recommandation : oui.
- **D-C** : contrat de l'analyseur. Recommandation : inchangé — la consigne d'ensemble n'apporte
  rien de mesurable, on ne câble donc rien sur le signal.
- **D-D (lot 4)** : combien de données une page peut porter (aujourd'hui 204 800 octets en tout,
  soit une vingtaine de documents de ce genre). Recommandation : une borne propre aux données,
  fixée après mesure de ce que coûtent l'archive, le registre et le flux ; au-delà, refus chiffré.
- **D-E (lot 6)** : en pipeline, personne ne choisit entre deux étapes. Recommandation : la liste
  par espace quand la demande en nomme un, par sujet sinon, et la réponse nomme les documents
  utilisés ; les demandes d'ensemble restent, en mode auto, à la boucle.
- **D-F (lot 5)** : rigueur du verdict de page. Recommandation : une reprise dès qu'une donnée
  manque à l'affichage (0,17 € et 80 s, quatre pages réelles sur neuf), verdict dit dans tous les cas.

## 4. Conception

Sept mécanismes. Les noms de fonctions et de fichiers sont à revérifier dans le code au début de
chaque lot : le dépôt bouge.

1. **Un résultat de recherche dit sa couverture.** Le bloc injecté et le résultat de l'outil
   portent : passages montrés, passages qui correspondaient, et pour chaque espace touché ses
   totaux de documents et de passages ; une phrase dit ce que cela signifie (un échantillon pour
   une question précise, jamais le contenu entier). Chaque passage dit sa place dans son document
   (« partie k sur n ») : un document d'un seul passage est tenu entier. UN rendu pour le bloc et
   pour l'outil. L'outil de recherche prend le budget d'un résultat d'outil du créneau (ADR-286)
   et publie les marqueurs que lit ADR-336 (`truncated`). Compter à la source.
2. **Identifier des documents.** Outil de lecture neuf `list_user_documents_tool` : avec un sujet
   (écrit par le modèle, jamais la demande brute), classement exact par meilleur passage, dans
   l'instantané de la recherche ; avec un espace ou un fragment de nom, liste exacte
   (`search_ready_for_user`). Chaque document vient avec son identifiant, son nom, son espace, sa
   taille et **ses premiers mots** (240 caractères mesurés). Total exact, page dite. Le modèle
   retient ; l'outil ne coupe pas à sa place.
3. **Lire plusieurs documents en entier.** `read_user_document_tool` accepte plusieurs
   identifiants : un seul texte, chaque document annoncé par son nom, par les fenêtres existantes
   (`agents/tools/text_window`). C'est le chemin de la prose et des demandes étroites.
4. **Un jeu de données transcrit des documents, contrôlé contre eux** (`extract_documents_data_tool`,
   lecture) :
   - un appel décide UN type d'enregistrement : la demande dit quel GENRE de chose est un
     enregistrement, le type tient tout ce que les documents en donnent ; il voit un extrait de
     chaque document (jusqu'à 12) et les mots mêmes de la personne ;
   - un appel par document TRANSCRIT tout le document dans ce type, par la porte de sortie
     structurée, sur un schéma bâti du type décidé ; en parallèle borné, par fenêtres au-delà de
     30 000 caractères ;
   - le code compare chaque transcription à son document : toute ligne portant des nombres a ses
     nombres, toute phrase s'y retrouve (une rangée de cellules courtes n'est pas une phrase),
     toute valeur transcrite est écrite dans le document ;
   - UNE reprise par document incomplet, avec les lignes manquantes sous les yeux ; elle n'est
     gardée que si elle tient au moins autant de lignes et n'invente pas davantage ; une ligne de
     mobilier de page (en-tête, adresse, pagination, légende) peut être déclarée telle ;
   - le résultat dit, par document : ce qu'il est (ses champs d'identité), ses enregistrements, ses
     remarques, ses lignes non placées, chaque compte sous son nom ; il rend les enregistrements
     eux-mêmes quand ils sont peu (12 000 caractères mesurés), sinon une référence et un échantillon.
   L'outil ne restreint jamais à la demande : le tri se fait après, par qui consomme le jeu.
5. **Un artefact lit ses données par référence.** L'outil de page et l'outil de document reçoivent
   `source_dataset` : la page lit un élément de données que l'hôte remplit (le contrat est une
   ligne du prompt versionné) ; le document fait dessiner ses tableaux par son rendu (ADR-274).
   Le résultat de l'outil dit sur quoi l'artefact est bâti (documents, lignes non placées). La
   lecture est inscrite au registre des consultations.
6. **Une page générée est exécutée avant d'être montrée.** Par une méthode du pool navigateur
   (un contexte hors réseau, fermé) : chargement, chaque contrôle actionné, erreurs de script,
   requêtes tentées, et part des données que les vues montrent (nombres comparés par leur valeur).
   Un manque donne UNE reprise au rédacteur avec les faits du contrôle, jamais un contenu. Le
   résultat dit le verdict.
7. **L'arbitrage ne se câble pas.** La boucle arbitre d'après ce qu'elle sait de sa couverture et
   ce que disent les outils ; aucune clé d'état, aucun appel de modèle en plus, aucune dépendance
   au signal de l'analyseur (qui manque une demande d'ensemble sur cinq). Dans le pipeline, les
   manifestes suffisent au planificateur. *(Corrigé le 25/12 par les tours réels : ils suffisent
   quand l'analyse les fait offrir. Ce que la recherche du tour a trouvé rejoint donc l'analyse, et
   « auto » laisse à la boucle ce qui se bâtit sur des documents ; journal du 25/12, 0 h 10.)*

**Écarté, avec la mesure qui l'écarte :** corriger par le prompt seul (2.2) ; remettre les textes
entiers au rédacteur (E1) ; restreindre l'extraction à la demande (E2) ; une règle de rang pour
choisir les documents (I6) ; retrouver un espace par similarité (I5) ; une consigne d'ensemble
câblée sur le signal de l'analyseur (2.2, A1).

**Ce que coûte chaque déclencheur (ADR-414), mesuré sur 13 documents.** Identification avec sujet :
un appel d'embedding et une requête d'environ une seconde ; par espace : aucun appel fournisseur.
Lecture : aucun. Transcription : 20 à 24 appels du créneau, 0,09 à 0,10 €, 2 min 30 à 3 min. Page :
un appel du rédacteur, 0,13 à 0,17 € et 60 à 90 s ; une reprise quatre fois sur neuf, 0,17 € et
80 s. Chaîne entière : environ 0,40 € et 5 à 7 minutes, contre 0,10 € et 1 min 40 pour la page
partielle d'aujourd'hui. Tout passe par les portes de dépense existantes, au compte de la personne.

## 5. Contraintes globales

Règles du dépôt (`CLAUDE.md`, `.claude/rules/areas/files-and-documents.md`, `agent-turn.md`,
`models.md`) et du propriétaire.

- Inline, sans sous-agent. Aucune action git. Arbre de travail de `main`, sans commit ; tenir la
  liste des fichiers neufs à indexer. **La production tourne l'arbre de travail** : ne rien laisser
  d'inachevé dans l'arbre à la fin d'une séance.
- TDD : test rouge, code, test vert ; revue adversariale à froid de chaque fichier en fin de lot.
- `rag_spaces/retrieval.py` et `rag_spaces/repository.py` sont près du plafond de taille : tout
  code neuf va dans des modules neufs.
- Jamais raisonner sur un modèle nommé : toute borne se dérive du créneau configuré.
- Aucune donnée personnelle dans le code, les tests ou ce document. Le corpus de preuve est fictif.
- Production : lecture seule, toute sonde jouée d'abord en dev.
- Fichiers partagés avec d'autres sessions actives le 23/12 : `core/constants.py`,
  `rag_spaces/jev_rerank.py`, `rag_spaces/retrieval.py`, l'appel de
  `agents/tools/documents_tools.py`. Se prévenir avant d'y écrire.
- Aucune migration prévue, sauf le créneau neuf (D-A) s'il est retenu.

## 6. Lots

### Lot 0 — Oracle et preuve rouge

- [x] Verser au dépôt le corpus fictif des mesures, dans un module NEUF de
      `apps/api/scripts/rag_bench/` (le banc existe : son `corpus.py` et son `common.py` sont à la
      session « RAG des espaces », ne pas y toucher) : fiches de deux personnes au même gabarit sur
      trois mises en page, factures de deux fournisseurs, comptes rendus en prose, relevés longs,
      trois devis, documents isolés, et ses oracles exacts.
- [x] La chaîne des mesures devient un banc maison, à côté de `scripts/react/measure_*.py`
      (`scripts/rag_bench/measure_whole_documents.py` : de vrais tours, par la porte des tours
      hors navigateur ; les outils de la chaîne, eux, arrivent avec leurs lots).
- [x] Tour réel sur le dev, compte de preuve, les deux moteurs : la preuve est ROUGE aujourd'hui
      (tableau au journal).

### Lot 1 — La couverture dite

- [x] Module neuf `rag_spaces/coverage.py` : la couverture d'une recherche, comptée dans son instantané.
- [x] Le bloc injecté la rend, avec la place de chaque passage dans son document (lignes dans
      `prompts/v1/rag_context_format.txt` ; la section de `response_context_sections.txt` reste
      telle quelle, voir le ruling du lot 1).
- [x] `search_user_documents_tool` : budget du créneau, passages qui correspondaient, `truncated`.
- [x] Tests : mêmes passages servis qu'avant pour une question précise ; 10 demandés, 10 servis
      sous le budget ; une coupe rend la lecture `partial` pour ADR-336.
- [x] Preuve : premier appel du cas de référence, 6 tirages alternés — plus de page d'emblée
      (3 sur 6 → 0 sur 6).

### Lot 2 — Identifier et lire en entier

- [x] Requête de classement par document, sur vrai PostgreSQL : instantané, espaces en pause,
      plusieurs générations d'embedding, autre compte.
- [x] `list_user_documents_tool` avec les premiers mots de chaque document ; manifeste, ontologie
      (`knowledge_document_id` en liste), libellés en 6 langues, surface vocale.
- [x] `read_user_document_tool` à plusieurs identifiants.
- [x] Preuve : deux personnes au même gabarit, deux fournisseurs — aucun document de l'autre
      (18 tours sur 18).

### Lot 3 — Le jeu de données contrôlé

- [x] Décision D-A, puis le créneau (`TOOL_LLM_SLOTS`, routes de dépense et d'identité).
- [x] Prompts versionnés du type et de la transcription ; schéma de sortie bâti du type décidé,
      hérité de `OutputSchema`, par la porte structurée.
- [x] Le contrôle (module pur, testé seul sur le corpus) ; la reprise unique et sa règle de garde.
- [x] La règle des remarques reformulées (E7), tranchée par une mesure.
- [x] L'outil, son résultat, le jeu gardé comme donnée du tour ; aucune session tenue pendant un
      appel de modèle (ADR-304). L'inscription au catalogue se fait au lot 4, d'un seul geste
      avec les outils qui lisent un jeu (ruling du 24/12, 4 h 01).
- [x] Preuve : 100 % des enregistrements des quatre familles (tableau au journal, 5 h 20) ; la
      prose est tenue ligne à ligne, à une limite près, écrite au journal.

### Lot 4 — Les artefacts lisent par référence

- [x] Page : `source_dataset`, élément de données rempli par l'outil, ligne de contrat du prompt.
- [x] Document généré : tableaux dessinés par le rendu depuis le jeu (une ligne modèle par
      tableau, ruling du 24/12, 8 h 40).
- [x] Décision D-D, la borne (512 Ko de données) et son refus chiffré.
- [x] Mode pipeline : la référence passe par `$steps` ; type sémantique de la référence.

### Lot 5 — Une page s'exécute avant d'être montrée

- [x] Méthode du pool navigateur pour un contexte hors réseau, comptée et fermée.
- [x] Décisions D-B et D-F ; le contrôle, son arrêt dès que tout est vu, la reprise unique.
- [x] Le verdict dans le résultat de l'outil ; métrique et panneau.
- [x] Preuve : durée du contrôle sur le matériel de production.

### Lot 6 — Preuve de bout en bout

- [x] Preuve VERTE du lot 0 sur les deux moteurs, pour chaque configuration de créneaux que le
      propriétaire désigne (`green_4`, 25/12 : dix tours sur dix ; configuration du dev, la seule
      jouée).
- [x] Décision D-E pour le pipeline (rulings du 25/12, 0 h 10 : liste par sujet, documents
      nommés, « auto » laisse ces demandes à la boucle par une raison déclarée).
- [x] Formulations comparées par essais ALTERNÉS (six par bras) là où un doute reste : aucun
      doute de formulation n'est resté, les trois échecs avaient une cause de code.

### Lot 7 — Documentation et gardes

- [x] ADR neuf (428), cartes vivantes en 6 langues, règles de zone,
      `task docs:sync-agents`, FAQ en 6 langues.
- [x] Gardes : un résultat de recherche sans couverture est refusé ; un seul rendu de la couverture.

## 7. Plan de test directeur

| Niveau | Ce qui est prouvé |
|---|---|
| Unitaire | couverture, budget de l'outil, marqueurs ADR-336, fenêtres sur plusieurs documents, contrôle ligne à ligne et règle de garde, résolution par référence, comparaison des nombres par valeur |
| Intégration (vrai PostgreSQL) | classement par document, instantané, périmètre, autre compte, document en cours d'indexation |
| Agents | chaîne ReAct et chaîne pipeline avec modèles factices |
| Flux réel (dev) | corpus fictif, deux moteurs, page contrôlée dans le navigateur de LIA |

Cas limites à éprouver : aucun document identifié ; un seul ; ensemble au-delà de la borne ;
document de 60 000 caractères (le plus long du compte mesuré) ; document supprimé entre la liste et
la lecture ; deux personnes au même gabarit ; trois mises en page dans un même ensemble ; document
en prose ; embedding en panne (dit, jamais « rien trouvé ») ; limite de débit ; plafond de dépense ;
réponse illisible ; reprise qui ne suffit pas (couverture dite, jamais arrondie) ; page de plus de
200 Ko ; page dont un contrôle échoue ; demande en chinois.

## 8. Risques

| Risque | Parade |
|---|---|
| Régression des questions précises | mêmes passages servis qu'avant, mesuré sur `rag_bench` |
| Coût et durée d'une demande exhaustive (0,40 € et 5 à 7 min mesurés) | étapes montrées dans la trace ; bornes par créneau ; parallélisme à mesurer |
| Ensemble trop grand | refusé avec les chiffres, jamais échantillonné en silence |
| Document d'une autre personne dans l'ensemble | premiers mots à l'identification, champs d'identité au jeu |
| Extraction d'un document en prose | lignes non placées dites ; la boucle lit en entier |
| Page générée défaillante | lot 5 |
| Écritures concurrentes d'autres sessions | se prévenir, fichiers neufs plutôt que partagés |

## 9. Ce qui reste non prouvé

Mis à jour le 25/12/2026. Levés depuis la première version : le contrôle de page passe par le pool
navigateur et sa durée est mesurée sur le matériel de production ; les plans du pipeline sont
exécutés ; les tours sont réels, par la porte des tours hors navigateur, avec les outils du dépôt.

- **La chaîne livrée n'a pas tourné sur les données réelles.** En production, le 23/12, elle l'avait
  été avec des outils prototypes (13 documents sur 13, 246 à 247 valeurs sur 247) ; depuis, les
  tours réels portent sur le corpus fictif. Le code n'est pas déployé.
- **Une seule configuration de créneaux est mesurée**, celle du dev.
- **Un ensemble de plus de 50 documents** (plusieurs appels de transcription dans un même jeu) est
  tenu par des tests, jamais par un tour réel.
- **La réduction des durées** (parallélisme plus large, reprises évitées) n'est pas mesurée.
- **Une demande dans une autre langue que le français** n'a pas été jouée en tour réel ; le contrôle
  du chinois est tenu par des tests.

## Reprendre

1. Lire ce document en entier, puis `.claude/rules/areas/files-and-documents.md` et `agent-turn.md`.
2. Vérifier dans le code chaque nom cité au lot que tu commences.
3. Les sondes de mesure sont le point de départ du lot 0 :
   `C:\Users\jgouv\LIA-sauvegardes\2026-12-23_espace-page-partielle\mesures_soir\sondes\`.
4. Reprendre à la première case non cochée ; écrire au journal avant de quitter.

## Journal

- 23/12/2026, après-midi — Diagnostic en production et premières simulations. Rien de codé.
- 23/12/2026, soir — Limites levées par le réel : rejeu du tour reconstruit, chaîne complète jugée
  sur l'affichage, fiabilité des pages, corpus fictif à vérité exacte, signal de l'analyseur,
  planificateur, autres espaces. Trois choix de conception changés par la mesure : l'extraction
  transcrit tout, l'identification donne les premiers mots, rien n'est câblé sur le signal.
  Document réécrit, à INDEXER par le propriétaire.
- 23/12/2026, 20 h 15 — GO du propriétaire : exécution de tous les lots dans cette session, D-A à
  D-F décidées selon les recommandations. Sessions voisines prévenues : « RAG des espaces » écrit
  la première dans `retrieval.py` (mot-clé `unasked`), « Boîte e-mail » tient la tête Alembic, les
  six fichiers de langue et `core/constants.py` : n'y écrire qu'en la prévenant.
- 23/12/2026, 20 h 58 — « RAG des espaces » a fini : `retrieval.py`, `response_context.py`,
  `documents_tools.py` et la règle de zone sont libres. Son changement est dans l'arbre : une
  recherche DEMANDÉE ne perd plus de passage au plancher (`unasked`), le bloc injecté si. La
  ligne de base du dev n'est donc plus exactement celle de la production sur ce point.
- 23/12/2026, 21 h 26 — **Lot 0 : corpus, banc et ligne de base.** Fichiers neufs (à INDEXER) :
  `apps/api/scripts/rag_bench/whole_documents_corpus.py` (54 documents fictifs, 3 espaces, 7
  demandes, oracles), `apps/api/scripts/rag_bench/measure_whole_documents.py` (le banc),
  `apps/api/tests/unit/scripts/test_whole_documents_corpus.py` et
  `test_whole_documents_measure.py` (31 tests). Ligne de base ROUGE jouée sur le dev (compte de
  preuve, tours réels) ; les tours gardés sont dans `apps/api/.tmp/whole-documents/`
  (`red_1.json`, `red_2a.json`, `red_2b.json` : réponses et pages, données fictives).
  Ce que montre la ligne de base (un tirage par cas, jugée sur la SOURCE des pages) :

  | Demande | Pipeline | Boucle |
  |---|---|---|
  | Page de toutes les notes de 9 fiches | aucune page : une question de précision (1 tirage), ou une réponse en texte sur 5 fiches et 18 notes sur 90, sans un seul outil de documents (1 tirage) | page bâtie sur 6 fiches sur 9, 18 notes sur 90, 13 appréciations sur 99 (2 tirages concordants) |
  | Tableau d'une discipline (9 fiches) | 6 fiches sur 9, 12 valeurs sur 18 | 9 sur 9, 18 sur 18 |
  | Page de toutes les lignes de 12 factures | une question de précision (2 tirages) | page sur 6 factures sur 12 ; la réponse écrite, elle, tient les 12 |
  | Toutes les décisions de 6 comptes rendus | 6 sur 6, 23 décisions sur 24 | 6 sur 6, 24 sur 24 (lus en entier, 7 lectures) |
  | Page de tous les mouvements de 3 relevés | une question de précision (2 tirages) | 3 sur 3, 836 valeurs sur 836 (lus en entier puis retapés) |
  | Comparer trois devis | 3 sur 3, 15 sur 15 | 3 sur 3, 15 sur 15 |
  | Résumer un compte rendu en entier | 1 sur 1, 4 décisions sur 4 | 1 sur 1, 4 sur 4 |

  Les « questions de précision » du pipeline sont celles de son validateur (« pour tous les
  éléments concernés, ou pour un seul ? ») : la demande d'ensemble n'y est pas servie.

  Le défaut de production se retrouve tel quel sur le corpus fictif (page bâtie sur des extraits,
  puis réponse plus complète que la page, qui ne peut pas être refaite), et il dépend du nombre
  de documents : trois relevés passent, neuf fiches ou douze factures non.
  Mesuré au passage, 34 recherches du banc : l'outil demande 10 extraits et en reçoit 6 à 9
  (budget de 2 000 jetons hérité de l'injection), la réserve de 30 candidats est pleine à
  chaque fois.
- Ruling (lot 0) : le banc juge la page ET la réponse écrite, séparément — un tour peut faire
  une page partielle puis écrire le reste — ; si faux : une page correcte passerait pour
  incomplète parce que la réponse ne répète pas ses données.
- Ruling (lot 0) : une page est lue depuis sa SOURCE en attendant le lot 5. Mesuré : une page
  range ses montants en centimes dans son script et les formate à l'affichage ; lue depuis sa
  source elle paraît vide alors qu'elle montre six factures. Les pages rouges sont GARDÉES et
  seront rejugées à l'affichage dès que le lot 5 saura exécuter une page ; si faux : les
  chiffres « page » de la ligne de base ci-dessus sont des minorants.
- Ruling (lot 0) : un document est dit « utilisé » d'après ce que LUI SEUL écrit (un texte long,
  ou deux nombres qu'aucun autre document ne porte), et un texte reformulé est reconnu à ses
  mots propres ; les chiffres des fiches sont tirés sans doublon entre fiches pour que ce soit
  possible. Si faux : un document compté à tort (hasard d'un nombre calculé par la page).
- Ruling (lot 0) : le corpus n'est JAMAIS laissé sur le compte de preuve entre deux séances
  (`--keep-corpus` dans une même séance, puis `--remove-corpus`) : les autres sessions le
  retrouveraient dans leurs tours.
- 23/12/2026, 22 h 17 — **Lot 1 : la couverture dite.** Fichiers neufs (à INDEXER) :
  `apps/api/src/domains/rag_spaces/coverage.py` (les tailles lues dans l'instantané de la
  recherche, la couverture, ses mots), `apps/api/src/domains/rag_spaces/retrieved_context.py`
  (les types du résultat, sortis de `retrieval.py` : 569 → 534 lignes logiques),
  `apps/api/tests/unit/domains/rag_spaces/test_coverage.py`, `test_retrieval_coverage.py`,
  `apps/api/tests/integration/domains/rag_spaces/test_search_coverage.py`. Modifiés :
  `retrieval.py`, `agents/tools/documents_tools.py`, `agents/documents/catalogue_manifests.py`,
  `prompts/v1/rag_context_format.txt`, le harnais et trois fichiers de tests.
  Ce qui change : le bloc injecté et l'outil de recherche disent ce qu'ils montrent de ce qui
  correspondait, ce que tient chaque espace touché et la place de chaque passage ; l'outil
  prend le budget d'un résultat d'outil (plus les 2 000 jetons de l'injection) et publie
  `truncated`.
  **Preuve sur le cas réel** (production, lecture seule, bloc rendu avec les libellés exacts du
  produit : 5 539 → 6 048 caractères, +132 jetons ; premier appel de la boucle, 6 tirages
  alternés par bras, créneaux de l'instance) : aujourd'hui la page est écrite d'emblée 3 fois
  sur 6 ; avec le bloc du lot 1, 0 fois sur 6 (la boucle cherche d'abord, 1 à 4 recherches).
  Dépense 0,017 €, dans aucun écran de coût de LIA.
  **Sur le dev** (corpus fictif, tours réels, code du lot 1) : la page des fiches passe de 6
  fiches sur 9 et 18 notes sur 90 (2 tirages) à 9 sur 9, avec 90, 90 et 53 notes sur 90
  (3 tirages) ; la boucle lit maintenant les fiches en entier avant d'écrire, 2 fois sur 3.
  Les appréciations, elles, ne se lisent plus à la SOURCE de la page (0 sur 99 contre 13).
  **Corrigé le 24/12 à 0 h 55 : ce chiffre ne prouve pas qu'elles manquent.** Sur un tirage du
  lot 2 relu à la main, la page bâtit ses phrases par morceaux que son script assemble
  (`'… pour Camille, ' + coul + ' ; ' + gain`) : chaque mot y est, aucune phrase entière, et
  l'affichage les montre. Le juge à la source est donc aveugle aux textes longs ; ils se
  jugeront à l'AFFICHAGE (lot 5), comme le ruling du lot 0 l'annonçait pour les montants.
  Un tirage sur 3 porte une fiche de l'autre nageuse (lot 2 : les premiers mots).
  Le tableau d'une discipline en pipeline passe de 6 fiches sur 9 à 9 sur 9.
  Vérifications : 75 tests unitaires et 11 sur un vrai PostgreSQL ; 32 mutations en mémoire,
  31 attrapées à la fin et 1 sans objet (deux ont d'abord survécu : le point de sauvegarde,
  prouvé depuis par un test, et un prédicat qu'aucun état ne pouvait exercer, retiré — c'est
  la mutation sans objet).
- Ruling (lot 1) : ce que la couverture SIGNIFIE (« un échantillon pour une question précise »)
  est dit par la ligne de couverture elle-même, pas par la description de la section
  `<UserDocuments>` : c'est un fait du bloc, et c'est l'endroit mesuré (0 page d'emblée sur 6) ;
  un seul libellé sert alors au bloc et à l'outil. Si faux : deux formulations à tenir.
- Ruling (lot 1) : « correspondaient » = les passages que la recherche a ADMIS (au plus sa
  réserve, trois fois la limite) ; réserve pleine, le chiffre est dit « au moins ». Un compte
  exact de tout ce qui dépasse le seuil coûterait environ une seconde à chaque tour. Si faux :
  le modèle sous-estime l'ampleur — les totaux de l'espace, eux, sont exacts.
- Ruling (lot 1) : les tailles viennent de `rag_documents.chunk_count` (2 836 documents prêts
  de production : égal au nombre de passages pour tous, indices contigus), lues sous un point
  de sauvegarde dans l'instantané ; une lecture en échec laisse la recherche servir, sa
  couverture dit alors ce qu'elle a compté elle-même et rien des espaces.
- Ruling (lot 1) : la couverture et la place des passages s'ajoutent APRÈS que le budget a
  choisi les passages : une question précise reçoit les mêmes passages qu'avant (le bloc
  grossit d'environ 130 jetons hors budget). La base de connaissances de l'application
  (`<AppKnowledge>`) ne dit aucune couverture.
- Ruling (lot 1) : dans l'outil, l'en-tête (nos mots) porte les comptes et leur sens ; le nom
  d'un espace reste dans les données, jamais dans l'en-tête.
- 23/12/2026, 22 h 50 — **Portes des lots 0 et 1, sur l'arbre tel qu'il est.**
  `task lint:backend` sortie 0 (Ruff ; MyPy strict : 5 452 fichiers de `src`, 437 des tests
  typés) ; `lint:cc`, `lint:cycles`, `lint:mypy-debt`, `lint:hygiene`, `semantic:check` sortie 0 ;
  suite `tests/agents` : 1 064 verts ; suite unitaire rapide : 82 629 verts, 4 rouges dont
  AUCUN ne vient de ces lots — trois sont le chantier en cours de la session « Boîte e-mail »
  (liens vers ses documents non indexés, deux modules non classés, une brique de carte), le
  quatrième est `test_tracked_imports_resolve_guard` : il liste les fichiers neufs que git ne
  tient pas encore (`coverage.py`, `retrieved_context.py` et ceux de l'autre session) et
  restera rouge jusqu'à leur indexation par le propriétaire. L'API du dev redémarre saine
  avec le nouveau manifeste.
  Revue à froid des deux lots : chaque fichier relu en entier ; corrigés en revue — les
  espaces du banc ne sont supprimés que s'ils portent sa marque (un homonyme n'est jamais
  touché), un moteur inconnu est refusé, la lecture des tailles tient au compte (un document
  d'un autre compte, même nommé, ne dit rien), un test typé importait les types depuis leur
  ancien module.
- 24/12/2026, 1 h 35 — **Lot 2 : identifier et lire en entier.** Fichiers neufs (à INDEXER) :
  `apps/api/src/domains/rag_spaces/document_listing.py` (la liste exacte et le classement par
  sujet), `apps/api/src/domains/agents/documents/list_manifest.py` et `read_manifest.py` (un
  manifeste et sa formulation par outil : le fichier commun dépassait 600 lignes logiques),
  `apps/api/tests/integration/domains/rag_spaces/test_document_listing.py`,
  `apps/api/tests/unit/domains/agents/documents/__init__.py` et `test_documents_family.py`,
  `apps/api/tests/unit/domains/agents/orchestration/test_for_each_whole_collection_read.py`.
  Modifiés : `rag_spaces/retrieval.py` (la lecture en instantané devient `read_consistently`,
  partagée par la recherche et le classement ; sa fonction principale redescend de 19 à 17,
  sous sa valeur d'origine), `rag_spaces/document_text.py`, `agents/tools/text_window.py`,
  `agents/tools/documents_tools.py`, `agents/documents/catalogue_manifests.py`,
  `agents/registry/program_manifests.py`, `agents/effects/treatment_labels.py`,
  `prompts/v1/telephony_live_tools.txt`, `agents/orchestration/plan_predicates.py` et
  `for_each_rules.py`, `core/constants.py`, `core/config/rag_spaces.py`, `.env.example`,
  `.env.prod.example`, les six `apps/web/locales/*/translation.json` (une clé), et des tests.
  Ce qui change : `list_user_documents_tool` rend les documents d'un espace ou de tous les
  espaces actifs (liste exacte, par espace puis nom), ou TOUS les documents classés par leur
  meilleur passage pour un sujet (calcul exact, aucun seuil), chacun avec son identifiant, sa
  taille en parties et ses premiers mots, le total exact et la page suivante ;
  `read_user_document_tool` lit un ou plusieurs documents en entier comme UN texte, chacun
  annoncé par son nom, par fenêtres, et dit ce qu'il n'a pas pu lire. Les deux forment une
  unité de liaison : la boucle les offre ensemble ou pas du tout.
  **Preuve sur le dev** (corpus fictif, tours réels sur le compte de preuve ; créneaux de
  l'instance tels que configurés ce soir, lus en base : boucle, réponse et analyse sur
  `claude-haiku-5-5` en raisonnement bas ou nul, rédacteurs de page et de document sur
  `claude-sonnet-5-6`, planificateur au défaut du code ; 18 tours jugés) :

  | Demande | Boucle | Pipeline (mode forcé) |
  |---|---|---|
  | Page des notes de 9 fiches | lister → lire → page, 3 tirages : 9 fiches sur 9 et 90 notes sur 90, 3 fois | chercher → lire → page : 8 sur 9, 80 sur 90 |
  | Page de 12 factures | lister → lire → page, 3 tirages : la réponse tient 12 sur 12 et 118 montants sur 118 deux fois ; deux pages rangent leurs montants sous une forme illisible à la source | chercher → lister → lire → page : la réponse tient 10 sur 12 |
  | Tableau d'une discipline | lister : 9 sur 9, 18 sur 18 | chercher → lister : 9 sur 9, 18 sur 18 |
  | Décisions de 6 comptes rendus | lister → lire : 6 sur 6, 24 sur 24 | chercher → lister → lire : 6 sur 6, 22 sur 24 |
  | Page de 3 relevés | lister → lire → page : 3 sur 3, 836 sur 836 | une seule recherche, pas de page : 7 sur 836 |
  | Comparer trois devis | lister → lire : 3 sur 3, 15 sur 15 | chercher → déléguer : 3 sur 3, 15 sur 15 |
  | Résumer un compte rendu | lister → lire : 1 sur 1, 3 décisions sur 4 redites | chercher → lire : idem |

  **Aucun document de l'autre personne ni de l'autre fournisseur, 18 tours sur 18** (après le
  lot 1, un tirage sur trois portait une fiche de l'autre nageuse). Les appréciations ne se
  jugent pas à la source (voir la correction du lot 1) : lot 5.
  Vérifications : 41 tests des outils, 16 de la famille et de l'identité du document, 9 de la
  règle « pour chaque », 18 sur un vrai PostgreSQL ; 85 mutations en mémoire, toutes attrapées
  à la fin (quatre ont d'abord survécu, chacune a durci son test) ; `lint:backend`, `lint:cc`,
  `lint:cycles`, `lint:mypy-debt`, `lint:hygiene`, `semantic:check` à 0 ; l'API du dev
  redémarre saine.
  Suite unitaire rapide, sur l'arbre partagé tel qu'il est à 1 h 44 : 82 798 verts, 13 rouges
  et 3 erreurs de collecte. UN seul tient à ce chantier, attendu :
  `test_tracked_imports_resolve_guard` liste les fichiers neufs que git ne tient pas encore
  (les miens et ceux des autres sessions). Les autres, lus un par un : le chantier en cours
  de la boîte e-mail (trois modules de test qui n'importent plus, un appel de modèle non
  déclaré dans `lia_mailbox_sweep.py`, une brique de carte, des liens), celui du Workboard
  (six tests, une requête qui rend trois colonnes pour quatre attendues), celui du guide
  utilisateur (une règle de zone dont le motif ne couvre encore aucun fichier suivi), un
  modèle `UserSkillState` introuvable au démarrage à froid d'un module, et un dossier
  temporaire disparu pendant un sous-processus de test.
  Suite `tests/agents` (hors suite rapide) : 1 064 verts. Coût de l'unité de liaison, rejoué
  sur douze demandes avec le sélecteur réel : un outil de plus lié dans un tour qui ne parle
  pas de documents (81 outils contre 80 à la médiane, +289 jetons de schémas, soit 0,9 %) ;
  en échange, aucun classement ne sépare plus la liste de son lecteur, ni n'écarte la
  recherche (elle sortait de la liaison pour une question d'une autre famille dès que la
  famille comptait trois outils libres). Les six fichiers de langue : parité à 0, et aucune
  des lignes que le formateur signale n'est la clé ajoutée.
- Ruling (lot 2) : la liste porte sur les espaces ACTIFS du compte (ce que sa discussion
  cherche), par espace puis nom, et non sur `search_ready_for_user` comme le plan le
  suggérait (cette porte sert le « + » du compositeur et liste aussi les espaces en pause).
  Si faux : un espace en pause n'est pas listable par l'assistant — comme il n'y est pas
  cherchable.
- Ruling (lot 2) : le lecteur prend UN paramètre, `document_ids` (un ou plusieurs) ; l'ancien
  `document_id` disparaît, sans alias : deux façons de dire la même chose auraient deux
  précédences. Si faux : un plan suspendu avant un déploiement et repris après échoue sur sa
  lecture, et le dit.
- Ruling (lot 2) : plus de documents qu'un appel n'en prend est REFUSÉ avec la borne, jamais
  coupé en silence ; la borne (`RAG_SPACES_DOCUMENT_PAGE_MAX`, 50) est celle de la page d'une
  liste : une page se lit en un appel. Les premiers mots font
  `RAG_SPACES_DOCUMENT_OPENING_CHARS` (240, la valeur mesurée). Deux réglages.
- Ruling (lot 2) : la liste rend aussi les identifiants de sa page en UNE liste
  (`document_ids`) : le planificateur ne sait passer une collection entière que par une
  référence à une liste (`$steps.step_1.document_ids`), les jokers lui sont interdits. Coût :
  une cinquantaine d'identifiants en double dans un résultat plein.
- Ruling (lot 2) : `truncated` est publié par la liste (il reste des documents) et par le
  lecteur (le texte continue) : une demande ancrée sur « tous » n'est alors pas satisfaite
  (ADR-336). Rien pour les documents non lus : aucune passe de rattrapage ne peut les rendre.
- Ruling (lot 2) : la formulation de la recherche, de la liste et du lecteur vit en UNE
  constante chacune, lue par le manifeste ET par le schéma lié (la boucle lit le schéma) ;
  celle de la recherche renvoie désormais à la liste pour une demande d'ensemble. Avant, la
  boucle lisait la docstring de la recherche, pas son manifeste.
- Ruling (lot 2) : deux règles du validateur du pipeline arrêtaient tout avant le premier
  appel ; corrigées ici parce qu'aucune preuve en pipeline n'était possible sans.
  (a) « Une écriture que personne n'a demandée » refusait toute page, image ou document
  généré : l'analyse lit ces demandes sans intention de modifier des données (c'est sa
  définition), et l'outil est classé écriture. Mesuré sur l'analyse et le planificateur
  réels, 18 plans sur 18, **dev et production** ; au registre de production, 5 artefacts faits
  en pipeline en six semaines, aucun depuis le 21/12. Un artefact n'est plus jugé sur ce
  drapeau ; il reste dans le filet qui demande avant d'exécuter un plan non convergé.
  (b) Une demande « pour chaque » exigeait un `for_each` même quand une LECTURE reçoit toute
  la collection en un appel ; elle n'en doit plus, à condition que le plan n'agisse sur aucune
  donnée. Si faux : (a) un artefact que personne n'a demandé n'est plus arrêté par cette
  règle-là ; (b) aucun acte n'est concerné, la règle reste entière dès qu'un plan agit.
- Ruling (lot 2) : un test d'intégration de la session « RAG des espaces » était resté sur la
  règle d'avant sa dernière décision (le plancher ne retire un passage admis que d'un contexte
  ajouté d'office) : corrigé pour dire les deux cas (`test_lexical_search.py`).
- Constats voisins, NON traités : les trois autres lecteurs à fenêtres (document du Drive,
  article, page du navigateur) ne publient aucun marqueur quand leur texte continue ; les
  corrections que `for_each_rules.py` adresse au planificateur sont de la prose dans le code ;
  réviser une page dans le tour même où elle vient d'être créée échoue (`NOT_FOUND`) ; en
  pipeline, le planificateur identifie encore par la recherche plus souvent que par la liste
  (5 plans sur 14) et l'analyse lit parfois « une page avec le total de chaque mois » comme
  « une page par mois » : c'est la décision D-E du lot 6.
- À reprendre au lot 4 (lu sur le tour « relevés » en pipeline) : quand le plan passe à la
  page une référence SEULE à une collection (`source_data: $steps.step_1.documents`), la
  valeur résolue est une liste et l'outil, qui attend un texte, la refuse en 1 ms ; la
  réponse le dit (« la page n'a pas pu être générée ») et dit ce que la recherche couvrait
  (« 10 passages sur au moins 30 ») : honnête, mais sans page. La donnée par référence du
  lot 4 doit couvrir ce chemin.
- Le juge du banc compte 3 décisions sur 4 pour un résumé qui les redit toutes les quatre en
  les reformulant : pour un résumé, ce compte est un plancher, pas un manque.
- 24/12/2026, 2 h 05 — **Lot 3 ouvert : repères pour reprendre.** Rien de codé encore.
  Le prototype mesuré à PORTER (ne pas réinventer) est dans
  `C:\Users\jgouv\LIA-sauvegardes\2026-12-23_espace-page-partielle\mesures_soir\sondes\mm_common.py` :
  `SCHEMA_SYSTEM` (un type d'enregistrement décidé sur un extrait de 1 800 caractères de 12
  documents au plus, pris par taille), `FILL_SYSTEM` et `REPAIR_NOTE` (transcription d'UN
  document, fenêtres de 30 000 caractères, 4 en parallèle), `control` et `is_sentence` (toute
  ligne à nombres a ses nombres ; une phrase = 8 mots, un nombre au plus, une cellule de 6
  mots ; retrouvée à 50 % de ses suites de 6 mots ; une valeur transcrite est écrite dans le
  document, ou à 80 % de ses suites de 4 mots), la reprise UNIQUE gardée seulement si elle
  tient au moins autant de lignes et n'invente pas davantage, `dataset_of`, et côté page
  `DATA_CONTRACT` et `page_material` (lot 4).
  Gabarit du créneau neuf = `document_ocr` : `domains/llm_config/constants.py` (registre,
  défauts, catégorie de l'écran d'admin), la liste des créneaux de
  `infrastructure/llm/factory.py`, `spend_roads.py` et `identity_roads.py` (par MODULE qui
  appelle), `orchestration/step_timeouts.TOOL_LLM_SLOTS`, `prompt_loader.PromptName`, les clés
  `settings.admin.llmConfig.types.*` des six langues (fichiers partagés : annoncer), et une
  migration qui amorce la ligne du créneau sur celle de `response` (le créneau des mesures),
  à chaîner sur la tête lue à ce moment-là (`ef8167a574bf` à 0 h 40, session Workboard).
  Sortie structurée : par la porte `get_structured_output`, schéma hérité de `OutputSchema`
  (les réponses en JSON libre étaient illisibles 1 à 2 fois sur 13).
- 24/12/2026, vers 2 h 15 — **Lot 3, pièce 1 faite : le contrôle pur.** Fichiers neufs (à
  INDEXER) : `apps/api/src/domains/rag_spaces/datasets/__init__.py` et `control.py`
  (`check_transcript`, `Transcript`, `Remark`, `Check`, `sentences_of`),
  `apps/api/tests/unit/domains/rag_spaces/datasets/__init__.py` et `test_control.py`
  (19 tests) ; six constantes `RAG_DATASET_*` dans `core/constants.py`. Le code du lot vit
  dans le sous-paquet `rag_spaces/datasets/` : aucun domaine neuf, donc aucune brique de
  carte à ajouter.
- Ruling (lot 3) : le contrôle juge une phrase CELLULE par cellule (8 mots ou plus, un
  nombre au plus), là où le prototype jugeait la ligne entière et laissait donc sans
  contrôle la remarque logée dans une ligne à plusieurs nombres — exactement la forme d'une
  ligne de tableau. Même seuil de mots, même part de suites retrouvées. Si faux : des lignes
  dites manquantes à tort déclenchent une reprise de plus, jamais un « complet » à tort.
  À revalider sur le cas réel (lecture seule, comptes seulement) avant de clore le lot.
- Ruling (lot 3) : les mots se comptent dans toute écriture (un caractère vaut un mot dans
  une écriture sans espaces) : le prototype ne lisait que l'alphabet latin, et une phrase en
  chinois n'était jamais une phrase.
- 24/12/2026, vers 2 h 30 — **Lot 3, pièce 2 faite : le type d'enregistrement et son schéma.**
  Fichiers neufs (à INDEXER) : `apps/api/src/domains/rag_spaces/datasets/record_type.py`
  (`RecordType`, `FieldSpec`, `usable` qui rend les noms sûrs, `transcript_schema` qui bâtit
  UNE classe par type et la garde, `transcript_of`, `merged`, `TranscriptAnswer` = la base de
  tout schéma bâti) et `tests/unit/domains/rag_spaces/datasets/test_record_type.py`
  (7 tests). Aucune borne dans ces schémas (rien à déclarer à la garde des bornes) ; le
  schéma bâti est un modèle générique paramétré à l'exécution puis renommé d'un nom simple
  (un fournisseur nomme la réponse d'après son schéma et refuse les crochets) : MyPy strict
  sans `Any` ni `type: ignore`.
- 24/12/2026, 2 h 55 — **Lot 3, pièces 3 et 4 faites : fenêtres, prompts, créneau, service.**
  Fichiers neufs (à INDEXER) : `apps/api/src/domains/rag_spaces/datasets/windows.py`
  (lignes repliées, fenêtres de lignes entières, extraits par taille), `prompting.py` (rendu
  des deux appels par `single_call_messages`), `transcription.py` (`decide_record_type`,
  `transcribe_documents`, `window_chars`, `Source`, `Transcription`, `Untranscribed`) ; quatre
  prompts dans `apps/api/src/domains/agents/prompts/v1/` : `document_dataset_type_prompt.txt`,
  `document_dataset_transcription_prompt.txt`, `document_dataset_repair_note.txt`,
  `document_dataset_lines.txt` ; tests `tests/unit/domains/rag_spaces/datasets/test_windows.py`
  (8), `test_prompting.py` (3), `test_transcription.py` (17).
  Existants modifiés : `core/constants.py` (bloc `RAG_DATASET_*`, `DOCUMENT_EXTRACTION_LLM_TYPE`),
  `core/config/rag_spaces.py` (7 réglages `rag_dataset_*`), `.env.example`, `.env.prod.example`,
  `domains/llm_config/constants.py` (registre, défaut, catégorie « création »),
  `infrastructure/llm/factory.py`, `spend_roads.py` (route TURN), `identity_roads.py`
  (UNNEEDED), `prompts/prompt_loader.py` (4 noms), et quatre gardes :
  `test_output_schema_census_guard.py` (`DYNAMIC_SITES`), `test_model_output_bounds_guard.py`
  (`WRAPPERS`), `test_prompt_cache_hygiene.py` (`MARKER_REQUIRED`, `ALLOWED_BEFORE_MARKER`).
- Ruling (lot 3) : la reprise se fait PAR FENÊTRE (celle qui tient les lignes manquantes),
  là où le prototype reprenait le document entier coupé à deux fenêtres : la liste des lignes
  manquantes ne peut plus dépasser la fenêtre, et le réglage du nombre de lignes listées
  disparaît. Pour un document d'une fenêtre (les treize du cas réel), rien ne change. Si
  faux : une reprise de plus par fenêtre fautive, jamais une donnée perdue (la règle de garde
  compare le contrôle du document entier).
- Ruling (lot 3) : les appels passent un par un sous la barrière (et non un document à la
  fois) : les fenêtres d'un long document se transcrivent en parallèle, et tous les premiers
  passages précèdent les reprises. À court de temps, chaque document a sa transcription
  avant qu'aucune ne soit reprise.
- Ruling (lot 3) : l'outil ne lance aucun appel qu'il ne pourrait finir avant la borne de
  son étape (`launch_until` = borne − marge − durée d'un appel du créneau) ; ce qui n'a pas
  démarré est rendu « non transcrit, faute de temps », et l'outil sait compléter un jeu
  existant (même type d'enregistrement). Raison : la boucle n'accorde à un outil que le
  plancher de sa famille, et un outil tué par l'horloge perd tout ce qu'il a payé.
- Ruling (lot 3) : la ligne du créneau est amorcée sur celle de `response` (le créneau des
  mesures), avec une durée d'appel d'au moins 300 s (celle des créneaux de documents) et
  sans pénalité de répétition (une transcription répète ses noms de champs). Le budget de
  sortie reste celui de la ligne copiée : la fenêtre s'y plie (1,25 caractère par jeton).
- OUVERT, à fermer avant la fin du lot : la fenêtre de 30 000 caractères n'a jamais été
  atteinte par les mesures (les documents réels faisaient 4 000 à 9 000 caractères) ; la
  durée d'un appel sur une pleine fenêtre est à mesurer sur le banc (relevés), et le défaut
  à ramener à ce qui tient dans la durée d'appel du créneau si besoin.
- Reporté au lot 5 (un seul passage sur les tableaux de bord) : le compteur des issues de
  transcription et son panneau, avec celui du verdict des pages.
- 24/12/2026, 3 h 25 — **Lot 3, pièces 5 à 7 faites : migration, jeu, rangement, outil.**
  Migration `af3477b1ab03` (`2026_12_24_0310-af3477b1ab03_document_extraction_slot.py`,
  données seules, chaînée sur `ef8167a574bf`) : **EN DEV** depuis 3 h 08, tête du dev,
  annoncée aux sessions Workboard et Branche 2. Ligne amorcée lue en base : même fournisseur
  et modèle que `response`, pénalités 0, durée d'appel 300 s, budget de sortie hérité.
  Fichiers neufs (à INDEXER) : `datasets/dataset.py` (`Dataset`, `DocumentData`,
  `document_data`), `datasets/store.py` (Redis, clé `rag:dataset:{compte}:{référence}`,
  durée `rag_dataset_ttl_seconds`, famille `rag` déjà déclarée), 
  `agents/tools/asked_documents.py` (ce que partagent les outils à `document_ids`),
  `agents/tools/documents_dataset_tools.py` (`extract_documents_data_tool`),
  `agents/documents/dataset_manifest.py` ; tests `datasets/test_dataset.py` (8),
  `agents/tools/test_documents_dataset_tools.py` (18).
  Existants modifiés : `agents/tools/documents_tools.py` (l'outil de lecture passe par
  `asked_documents`, 60 lignes en moins), `tests/.../test_documents_tools.py` (cible des
  doublures), `orchestration/step_timeouts.py` (famille de l'outil + `TOOL_LLM_SLOTS`),
  `datasets/control.py` (`Check.checked` : les lignes contrôlées, chacune une fois),
  six `apps/web/locales/*/translation.json` (clé `settings.admin.llmConfig.types.document_extraction`).
- Ruling (lot 3) : **l'outil n'est PAS encore inscrit au catalogue** (ni `tool_registry`,
  ni `program_manifests`, ni la liste de l'agent, ni les libellés) : il le sera au lot 4,
  avec `source_dataset` sur la page et le document généré. Raison : la production tourne
  l'arbre de travail, et un jeu que personne ne sait lire ferait retaper les données au
  modèle, ce qui est le défaut d'origine. Entre les deux lots l'arbre est sûr : le module
  n'est importé par rien. Si faux : rien, c'est un ordre de câblage.
- Ruling (lot 3) : une référence de jeu inconnue ou expirée est refusée APRÈS la lecture
  des documents en base (lecture gratuite) et AVANT tout appel de modèle ; un seul contrôle
  du compte par appel.
- Ruling (lot 3) : la borne de rafale de l'outil est celle des outils de documents
  (`document_generation_rate_limit_*`, 10 appels par 5 minutes), pas celle des opérations
  « coûteuses » (2 par 5 minutes) qui bloquerait l'ajout de documents à un jeu.
- 24/12/2026, 4 h 05 — **Lot 3 : première preuve sur le banc, et deux corrections qu'elle a
  dictées.** Créneau du dev lu à l'exécution : `anthropic` / `claude-haiku-5-5`,
  raisonnement bas, 100 000 jetons de sortie, 300 s par appel, fenêtre 30 000 caractères,
  4 appels à la fois (dépense hors registre : aucun tour n'est ouvert, elle n'apparaît pas
  dans les écrans de coût de LIA). Script neuf (à INDEXER) :
  `apps/api/scripts/rag_bench/measure_documents_dataset.py` et son test
  `tests/unit/scripts/test_documents_dataset_measure.py` (6).
  Résultat (`.tmp/whole-documents/ds_full_1.json`, puis `ds_prose_2.json` après correction) :

  | Demande | Documents | Enregistrements | Valeurs | Remarques | Lignes tenues | Appels | Reprises | Durée |
  |---|---|---|---|---|---|---|---|---|
  | fiches | 9 | 90/90 | 690/690 | 9/9 | 252/252 | 10 à 11 | 0 à 1 | 22 s |
  | une seule discipline demandée | 9 | 90/90 | 690/690 | 9/9 | 252/252 | 10 | 0 | 31 s |
  | factures | 12 | 65/65 | 260/260 | — | 161/161 | 13 | 0 | 15 s |
  | comptes rendus | 6 | 24/24 | 72/72 | — | 78/78 | 7 | 0 | 13 s |
  | relevés | 3 | 270/270 | 1080/1080 | — | 279/279 | 4 | 0 | 28 s |
  | devis | 3 | 15/15 | 30/30 | — | 33/33 | 4 | 0 | 7 s |

  La demande qui ne nomme qu'UNE discipline transcrit quand même les 90 enregistrements :
  la transcription ne se restreint pas à la demande.
- Correction 1 (contrôle) : au premier passage les comptes rendus et les devis gardaient 11
  et 6 lignes « non résolues », toutes fausses : le transcripteur avait réparti une ligne
  d'en-tête sur plusieurs champs (« Client : X - Objet Y » → deux champs, l'étiquette
  devenant le nom du champ), et la règle des suites de six mots d'un seul tenant ne la
  retrouvait pas ; une barre oblique de date coupait aussi la ligne en fausses cellules.
  Chaque faux manque coûtait une reprise (8 reprises pour 9 documents). Règle corrigée :
  une phrase est tenue quand 70 % de ses MOTS sont dans les valeurs transcrites, par une
  suite de six mots qu'une valeur écrit aussi, ou par une valeur que la ligne écrit en
  entier ; une barre oblique ne sépare des cellules qu'entourée d'espaces. Après : 0 ligne
  non résolue, 0 reprise sur ces deux familles, et la reprise utile fonctionne toujours
  (fiches : 1 reprise gardée, 252/252). Une remarque reformulée en son milieu reste
  signalée (57 % de ses mots), comme avant.
- Décision E7 (remarques reformulées), sur la mesure du plan (les ôter faisait perdre 41
  lignes de valeurs) : **on garde toute valeur transcrite, on compte et on dit celles que
  le document n'écrit pas** (`unwritten`, par document), et une reprise n'est jamais gardée
  si elle en ajoute. À confirmer par le rejeu du contrôle sur le cas réel.
- Ruling CORRIGÉ (lot 3) : un manifeste « en attente » n'existe pas. Le recensement
  sémantique (`semantic_inventory.collect_static_manifests`) lit TOUT fichier de `domains/`
  qui déclare un `ToolManifest` et exige l'outil inscrit ; mon manifeste posé sans
  inscription l'a rougi pour toutes les sessions de 3 h 40 à 4 h 01 (signalé par la session
  Workboard). L'objet manifeste est sorti de l'arbre (copie complète dans mon bloc-notes,
  `dataset_manifest.full_lot4.py`) ; `agents/documents/dataset_manifest.py` ne garde que les
  formulations que lit l'outil. Au lot 4 : remettre l'objet, inscrire l'outil
  (`tool_registry`, `program_manifests`, liste de l'agent, `treatment_labels`, ligne vocale,
  libellé des six langues, type sémantique `document_dataset_id`), d'un seul geste.
- 24/12/2026, 4 h 15 — **Lot 3 : le contrôle rejoué sur le cas RÉEL (production, lecture
  seule, aucun appel de modèle, comptes seulement).** Sonde `p31_check_replay.py` (bloc-notes
  de la session) : elle embarque deux versions du contrôle (avant et après la correction du
  jour) et leur donne les textes des 13 documents réels et les 12 transcriptions gardées de
  la mesure du 23/12 (`p18_dataset.json`). Répétée sur le dev d'abord. Harnais `mm_run.py`
  complété d'une option `--module NOM=FICHIER` (le source voyage avec la sonde et se charge
  dans SON processus, rien n'est écrit sur l'instance).
  Résultat, 12 documents appariés, 2 904 lignes, 1 129 valeurs transcrites :

  | Règle | Lignes à chiffres tenues | Phrases tenues | Lignes manquantes | Valeurs non écrites |
  |---|---|---|---|---|
  | avant | 630 / 696 | 475 / 496 | 87 | 13 |
  | après (barre oblique « espacée » seulement) | 630 / 696 | 489 / 533 | 110 | 13 |

  75 lignes manquent sous les deux règles ; 12 ne manquent plus ; **35 manquent en plus**,
  dont au moins 31 de la même forme (10 mots, aucun chiffre, une barre oblique non espacée) :
  une ligne répétée que l'ancienne règle coupait en cellules courtes. La correction de la
  barre oblique était donc trop large : elle règle la date du corpus fictif et dégrade le cas
  réel. Règle à poser : une barre oblique sépare des cellules SAUF entre deux chiffres (date,
  fraction). À rejouer ensuite.
- Mesure E7 sur ce même rejeu (valeurs que le document n'écrit pas, à la règle du contrôle :
  exacte, ou aux accents et à la ponctuation près, ou 80 % de ses suites de quatre mots) :
  champs de document 1 sur 79, champs d'enregistrement 1 sur 984, **remarques 11 sur 66**.
  La décision tient : tout garder, compter, dire.
- 24/12/2026, 4 h 30 — **Lot 3 : la barre oblique tranchée sur le cas réel, la fenêtre
  mesurée pleine.**
  Règle posée : une barre oblique sépare des cellules, espacée ou non, SAUF entre deux
  chiffres (date, fraction). Rejeu sur les 12 documents réels : 630 / 696 lignes à chiffres
  tenues (inchangé), **487 / 496 phrases tenues (475 avant), 75 lignes manquantes (87
  avant), 0 ligne manquante en plus, 13 valeurs non écrites (inchangé)**. Les 12 lignes qui
  ne manquent plus sont des cellules de 8 à 11 mots que la transcription avait réparties sur
  deux valeurs (6 mots + 2, 7 + 3, 4 + 4) ou dont une valeur tient 6 mots sur 8 : toutes
  couvertes à 73 % ou plus par des valeurs que la ligne écrit en entier.
  Fenêtre pleine (`.tmp/whole-documents/ds_long_1.json`, même créneau) : un relevé de 450
  mouvements (26 728 caractères, une fenêtre) transcrit en UN appel de 85,6 s, 450 / 450 ;
  un relevé de 1 000 mouvements (59 384 caractères, deux fenêtres de 29 404 et 29 999
  caractères) en 99,3 s en tout, les deux appels en parallèle (83,9 et 85,3 s), 1 000 / 1 000,
  contrôle 1 003 / 1 003 lignes. Le point OUVERT est fermé : la fenêtre de 30 000 tient
  dans le tiers de la durée d'appel du créneau mesuré.
- Ruling (lot 3) : la fenêtre se plie au créneau sur DEUX bornes, pas une : son budget de
  sortie (un caractère par jeton, et non plus 1,25 : la famille la plus dense du banc écrit
  0,6 à 0,8 jeton par caractère lu, et la réflexion compte dans le budget sur certaines
  familles) et sa durée d'appel (100 caractères par seconde, soit 30 000 pour 300 s : un
  modèle trois fois plus lent que celui mesuré finit encore dans son appel). Jamais sous
  2 000 caractères. Si faux : des fenêtres plus petites qu'il ne faudrait, donc plus
  d'appels, jamais un appel perdu.
- Ruling (lot 3) : le contrôle tourne hors de la boucle d'événements (`asyncio.to_thread`) :
  mesuré 3,6 ms pour une fiche, 49 ms pour une fenêtre pleine, 127 ms pour deux.
- Ruling (lot 3) : un type d'enregistrement de plus de 60 champs (document et
  enregistrement confondus) est refusé avant toute transcription (`FIELDS_MAX`) ; les types
  mesurés en nomment 6 à 20. Pas de borne dans le schéma envoyé au modèle (rien à déclarer
  à la garde des bornes) : c'est le code qui refuse.
- 24/12/2026, 5 h 20 — **Lot 3 : une règle essayée puis RETIRÉE sur mesure, et la limite
  qu'elle laisse.** Le banc a montré un essai où les décisions des comptes rendus étaient
  transcrites sans leur amorce (« renouveler l'adhésion… » au lieu de « Le bureau décide de
  renouveler l'adhésion… ») sans que le contrôle le voie : la ligne porte une date, donc
  trois nombres, donc elle est lue comme une rangée de chiffres et ses MOTS ne sont pas
  contrôlés. Règle candidate : « une cellule qui écrit huit mots d'affilée sans nombre est
  une phrase ». Rejouée sur le cas réel : neutre (496 phrases, 75 manques, aucune ligne
  jugée autrement). Rejouée sur le banc : elle attrape l'amorce ôtée, mais elle lit comme
  manquante la ligne de mentions légales de chaque facture (« Règlement à 30 jours…
  Indemnité forfaitaire de recouvrement : 40 euros », pourtant donnée en entier à trois
  champs dont les noms sont ses libellés) : 4 lignes dites manquantes à tort et 5 reprises
  pour rien sur 12 factures, 6 reprises de plus sur 6 comptes rendus. **Retirée.** La règle
  en place est celle rejouée sur le cas réel à 4 h 30.
  Limite connue, écrite dans le code et tenue par un test : **une cellule qui écrit
  plusieurs nombres n'est tenue que par ses nombres** ; le texte d'une phrase datée n'est
  pas contrôlé. Pour la lever proprement il faudrait reconnaître les libellés (« X : »)
  d'une ligne et ne pas les compter : constat laissé au propriétaire, non traité.
- Tableau final du banc (`.tmp/whole-documents/ds_full_4.json`, créneau du dev inchangé) :

  | Demande | Documents | Enregistrements | Valeurs | Remarques | Lignes tenues | Non résolues | Appels | Durée |
  |---|---|---|---|---|---|---|---|---|
  | fiches | 9 | 90/90 | 690/690 | 9/9 | 252/252 | 0 | 10 | 25 s |
  | une seule discipline demandée | 9 | 90/90 | 690/690 | 9/9 | 252/252 | 0 | 13 (3 reprises gardées) | 30 s |
  | factures | 12 | 65/65 | 260/260 | — | 161/161 | 0 | 13 | 13 s |
  | relevés | 3 | 270/270 | 1080/1080 | — | 279/279 | 0 | 4 | 30 s |
  | devis | 3 | 15/15 | 30/30 | — | 33/33 | 0 | 4 | 7 s |
  | comptes rendus (prose) | 6 | 24 décisions présentes, 0 à 24 sans leur amorce selon l'essai | 48 à 72 entières, le reste « en partie », aucune absente | — | 78/78 | 0 | 7 | 11 s |
  | relevé long, 450 mouvements | 1 | 450/450 | 1800/1800 | — | 453/453 | 0 | 2 | 90 s |
  | relevé long, 1 000 mouvements | 1 | 1000/1000 | 4000/4000 | — | 1003/1003 | 0 | 3 | 99 s |

  Sur sept essais des fiches (deux demandes confondues) : 630 enregistrements sur 630.
  Le juge du banc distingue désormais une valeur « en partie » (un morceau mot pour mot)
  d'une valeur absente (`values_in_part`).
- Revue à froid du lot 3, trouvé et corrigé (chaque point avec son test) : (1) une réponse
  en JSON libre qui écrit un chiffre en nombre, une valeur à `null` ou qui omet le bloc
  `document` faisait jeter toute la transcription : lecture tolérante, envoi toujours à
  forme fixe ; (2) un document de plus de fenêtres qu'on ne peut en lancer dans le temps de
  l'outil (appels simultanés × 3 tours, soit 12 fenêtres, 360 000 caractères par défaut)
  aurait été abandonné « faute de temps » à CHAQUE essai, ses appels payés pour rien : il
  est refusé avant tout appel (`too_long`) et le message dit de le lire en entier ;
  (3) des documents tous vides faisaient décider un type d'enregistrement sur rien ;
  (4) une ligne déclarée « mobilier » sans avoir été listée ne compte pas (un modèle qui
  remplace un enregistrement par un autre et déclare la ligne perdue hors sujet) ;
  (5) le remplissage des fenêtres perdait un caractère par ligne ; (6) la branche
  « plafond » de la famille de temps de l'outil était redondante : retirée.
- Constat à garder (non traité, YAGNI) : une réponse coupée à son budget rend le document
  « refusé » ; couper la fenêtre en deux et redemander chaque moitié serait une demande
  DIFFÉRENTE (donc permise), à faire si le banc montre des coupes. Aucune vue à ce jour.
- 24/12/2026, 6 h 30 — **Lot 3 CLOS : portes et mutations.**
  - Mutations en mémoire (greffon pytest, aucune écriture dans `src`) : 99 mutants sur les
    modules du lot (contrôle, type, fenêtres, messages, transcription, jeu, rangement, outil,
    porte commune des documents demandés, temps de l'outil), 99 attrapés, rejoués après le
    dernier découpage. Deux fonctions dépassaient la complexité 15 (`check_transcript` 16,
    `extract_documents_data_tool` 19) : découpées (13 et 8), comportement tenu par les tests.
  - Portes, sur l'arbre tel qu'il est : Ruff `src tests` vert ; Black : un seul fichier à
    reformater, `tests/unit/domains/workboard/test_service.py` (session Workboard) ; MyPy
    strict sur tout `src` : aucun défaut, 5 477 fichiers ; `lint:cc` 212 fonctions ≥ 15, dans
    la base ; `lint:cycles`, `lint:hygiene`, `semantic:check`, `lint:i18n`, `lint:mypy-debt`
    (72) verts ; gardes du lot (taille, schémas de sortie, bornes, horloge des appels, une
    requête par appel, prompts, contenu des journaux, familles de clés Redis, gabarits
    d'environnement) : 1 155 verts.
  - Suite unitaire rapide complète : **83 394 verts, 6 rouges, 31 sautés, 22 min 53 s**.
    Les six, qualifiés un par un : (1) `test_constants::test_default_count` — À MOI, le
    créneau neuf porte le compte de 89 à 90 : corrigé, vert ; (2)
    `test_tracked_imports_resolve_guard` — 116 lignes, dont les miennes : des modules suivis
    importent des fichiers neufs que git ne tient pas encore ; il verdit quand le
    propriétaire indexe les fichiers neufs (liste en fin de séance) ; (3) à (6) gardes de
    documentation, aucune ligne à moi : liens vers ADR-429 et vers les documents de la boîte
    e-mail, du parcours d'accueil et du guide, comptes d'ADR à réaligner, deux règles de zone
    web, une brique de carte pour `lia_mailbox`.
  - Suite agents (`task test:backend:agents`) : **1 064 verts**, 33 désélectionnés, 12 min 16 s.
  - Limites assumées du lot, à lire avant d'y revenir : une cellule à plusieurs nombres
    n'est tenue que par ses nombres (entrée de 5 h 20) ; les compteurs Prometheus des issues
    de transcription arrivent au lot 5 avec leur panneau ; Redis en panne au moment de garder
    le jeu rend une erreur d'outil ; l'outil n'est pas encore au catalogue.
  - Fichiers neufs du lot (à INDEXER) : `apps/api/src/domains/rag_spaces/datasets/`
    (`__init__`, `control`, `record_type`, `windows`, `prompting`, `transcription`,
    `dataset`, `store`) ; `apps/api/src/domains/agents/tools/asked_documents.py` et
    `documents_dataset_tools.py` ; `apps/api/src/domains/agents/documents/dataset_manifest.py` ;
    quatre prompts `document_dataset_*` de `prompts/v1/` ; la migration
    `2026_12_24_0310-af3477b1ab03_document_extraction_slot.py` (EN DEV) ;
    `apps/api/scripts/rag_bench/measure_documents_dataset.py` ; les tests
    `tests/unit/domains/rag_spaces/datasets/` (7 fichiers),
    `tests/unit/domains/agents/tools/test_documents_dataset_tools.py`,
    `tests/unit/scripts/test_documents_dataset_measure.py`.
- 24/12/2026, 8 h 40 — **Lot 4 : les artefacts lisent par référence. Code posé, preuve
  réelle faite ; portes et mutations en cours.**
  - **Ce qui est bâti.** (1) L'outil `extract_documents_data_tool` est INSCRIT (manifeste,
    registre des outils, agent `document_agent`, unité de liaison de la lecture, libellés en
    six langues, domaine de consultation) ; son résultat publie `data_bytes`. (2) Un type
    sémantique `document_dataset_id` et sa classe `DocumentDataset` : la référence passe
    d'une étape à l'autre (`$steps.<étape>.dataset`), et le planificateur se la voit
    PROPOSER pour `source_dataset`. (3) La PAGE : paramètre `source_dataset` ; le rédacteur
    écrit UN élément de données (`<script type="application/json" id="lia-data">`), l'hôte
    le remplit (`interactive_pages/data_slot.py`), le rédacteur n'apprend que la FORME des
    données (type, échantillon du document le plus riche, une ligne par document), ou le jeu
    entier quand il est petit (un seul seuil, celui du résultat de l'outil). (4) Le DOCUMENT
    généré : paramètre `source_dataset` ; le rédacteur écrit UNE ligne modèle par tableau
    (`{champ}`, `{document.champ}`, `{remark.text}`, `{file}`, et `{champ=valeur}` pour ne
    garder qu'une partie), le rendu l'écrit pour chaque enregistrement
    (`document_generation/dataset_tables.py`), AVANT la normalisation : colonnes typées,
    totaux, sommaires et graphiques se calculent sur toutes les lignes. (5) Une porte
    commune de lecture du jeu par sa référence (`agents/tools/dataset_reading.py`) : compte
    de l'appel seulement, faits du résultat tirés du jeu, un seul chiffre de poids.
  - **Décision D-D, mesurée puis prise** (`dd_measure.py`, pile du dev, données fictives) :
    l'élément de registre d'une page pèse 1,07 à 1,12 fois la page ; une page de 200 Ko
    portant 512 Ko de données fait 776 Ko, gardée sous le budget d'archive d'un message
    (1 Mo, `widget_persist_max_bytes`) ; 640 Ko → 915 Ko, encore gardée ; sérialisation du
    point de reprise 1 à 2 ms. Borne retenue : **512 Ko de données**
    (`INTERACTIVE_PAGE_DATA_MAX_BYTES`, réglage publié dans la description du paramètre),
    soit ce que donne un appel de 50 documents de la densité du cas de référence (57 à
    124 Ko pour 13). Au-delà : refus AVANT de payer le rédacteur, avec les chiffres. Et quelle
    que soit la borne, une page qui pèserait plus que ce qu'un message garde est refusée
    (`PageRefusal.TOO_HEAVY`) : montrée une fois, elle aurait disparu au rechargement.
  - **Preuve réelle** (`scripts/rag_bench/measure_dataset_artefacts.py`, vrais rédacteurs du
    dev, corpus fictif, dépense hors registre : elle n'apparaît pas dans les écrans de coût).
    Créneaux du dev au moment de la mesure : transcription `anthropic` / `claude-haiku-5-5`,
    raisonnement bas ; page et document `anthropic` / `claude-sonnet-5-6`, raisonnement
    moyen ; 100 000 jetons de sortie et 300 s chacun.

    | Demande | Jeu | Page | xlsx | pdf | pptx |
    |---|---|---|---|---|---|
    | fiches | 9 documents, 90 enregistrements, 39 Ko | porte et lit ses données, 0 chiffre recopié sur 360, code 18 Ko, 59 s | 90/90, remarques 63/63 | 90/90, 63/63 | 90/90, 63/63 |
    | factures | 12, 65, 17 Ko | idem, 0/111, 12 Ko, 41 s | 65/65, remarques 0/14 | 65/65, 0/14 | 65/65, 0/14 |
    | relevés | 3, 270, 40 Ko | idem, 0/540, 10 Ko, 32 s | 270/270, 0/6 | 270/270, 6/6 | 270/270, 0/6 |
    | une seule discipline | 9, 90, 39 Ko | idem, 1/360, 4 Ko, 20 s | 9/90 (la discipline demandée) | 9/90 | 9/90 |

    Seize artefacts, aucun refus de page, tous les enregistrements demandés. Les remarques
    que la demande ne nomme pas (mentions des factures) ne sont pas reprises, et le résultat
    de l'outil le dit (« 0 of its 14 remark(s) »). Rendu : 0,01 à 1,2 s. Une réponse de
    diaporama rejetée par son schéma puis redemandée par la porte (une fois sur douze).
    Révision réelle d'une page (les données relues dans la page, sans jeu nommé) : le
    rédacteur a lu 19 802 des 57 777 caractères (fiches) et 10 259 des 50 474 (relevés),
    la page révisée porte toujours ses données, 29 à 53 s.
  - **Ruling — la ligne modèle plutôt qu'un champ de schéma.** Premier jet : un champ
    `rows_from` sur `TableSheet`. Il portait le schéma des diaporamas à 51 propriétés, pour
    une limite de 50 tenue par `test_no_family_approaches_the_property_limit` (rester loin
    du mur des 100 du mode strict). Limite laissée où elle est ; aucun champ ajouté : la
    déclaration vit dans une LIGNE du tableau, lue seulement quand un jeu est là. Coût si
    j'ai tort : un rédacteur qui n'écrit pas de ligne modèle livre un document sans les
    données, et le résultat le dit (« 0 of its N record(s) ») ; non observé sur seize essais.
  - **Ruling — le filtre `{champ=valeur}`.** Mesuré : sans lui, la demande « toutes les
    notes d'UNE discipline » recevait les 90 lignes dans chaque format (le plan dit que le
    tri revient à qui consomme le jeu ; un tableau déclaratif n'avait aucun moyen de trier).
    Avec lui : 9 lignes sur 90 dans les trois formats, du premier coup. Comparaison sans
    casse ni accent ; une condition sur un champ inconnu ne filtre rien et le champ est dit
    inconnu (un tableau vide passerait pour « aucun »).
  - **Ruling — `source_data` reçoit du texte, quoi que l'étape ait rendu.** Mesuré avec la
    coercition de l'exécuteur : en pipeline l'outil est appelé sans validation de types
    (`tool.coroutine(**args)`), donc `source_data: $steps.x.resultats` remet une LISTE à un
    paramètre texte ; le plafond comptait alors des éléments et la coupe n'était jamais
    dite. Corrigé à l'entrée des deux outils (`agents/tools/source_material.py`). Défaut
    antérieur à ce chantier, sur le chemin exact de la chaîne.
  - **Écarts de ma part, à connaître.** (a) 6 h 50 à 6 h 56 : le recensement sémantique a
    rougi pour toutes les sessions, parce que j'ai nommé `document_dataset_id` dans un
    manifeste AVANT de déclarer le type. (b) Une minute vers 7 h 35 : le prompt des
    documents nommait `{data}` avant que le service ne le produise. Ordre à tenir : le type
    avant le manifeste, le producteur avant le marqueur. (c) Une écriture de fichier par un
    script Python en ligne (`material.py`), que la règle réserve à Edit et Write ; fichier
    vérifié (UTF-8, LF), pas refait depuis.
  - **Revue à froid, trouvé et corrigé** (chacun avec son test) : une page dont l'élément
    de données tient autre chose qu'un jeu perdait ce contenu à la révision (elle est
    maintenant remise entière au rédacteur) ; des données relues d'une page écrite par
    d'autres pouvaient faire échouer la description (valeurs non textuelles) ; la phrase
    du résultat affirmait « tout est dans les données » même quand le contrôle du jeu
    n'est pas connu ; une référence remise sous une autre forme qu'un texte faisait
    échouer l'outil au lieu de le faire refuser ; les doubles accolades d'un rédacteur
    restaient autour des valeurs ; l'outil de document dépassait la complexité (19 → 14).
  - **Point de conception pour le lot 5, à ne pas perdre.** Une page répond à la DEMANDE :
    pour une demande étroite elle montre une partie des données, à dessein. Le contrôle par
    exécution ne peut donc pas exiger « toutes les données affichées » sans savoir ce que
    la page est censée montrer ; à trancher au lot 5 (le rédacteur déclare ce que sa page
    montre, ou le verdict ne déclenche de reprise que sur une page en erreur).
- 24/12/2026, 12 h 15 — **Lot 4 CLOS.**
  - Suite unitaire rapide complète sur l'état du lot : **83 645 verts, 9 rouges, 31 sautés,
    22 min 52 s**. Les neuf, lus un par un, aucun de ce chantier hors le premier : (1)
    `test_tracked_imports_resolve_guard` — les fichiers neufs que git ne tient pas encore
    (les miens et ceux des autres sessions) : il verdit à l'indexation ; (2) et (3) les deux
    tests de `test_doc_audit_adr_link_guard` — liens vers ADR-427, ADR-429, la boîte e-mail,
    le parcours d'accueil, le guide, l'élagage des points de reprise, le Workboard ; (4)
    `test_answer_text_door_guard` — `lia_mailbox_sweep.py` ; (5) `test_evidence_recipes` —
    deux alertes de la boîte e-mail ; (6) `test_label_writers_guard` —
    `lia_mailbox/disconnection.py` ; (7) `test_version_surface_consistency_guard` — le compte
    des questions de la FAQ (697 cité, 707 mesuré : sections neuves d'autres sessions) ; (8)
    `test_claude_md_budget_guard` — règles de zone `mail`, `web-ui`, `web` ; (9)
    `test_doc_maps_guard` — la brique `lia_mailbox`.
  - **Mutations en mémoire : 108 sur 108 attrapées.** Trois survivantes au premier passage,
    toutes trois du code en trop, retiré : une troisième règle de `kind_of` que les deux
    premières couvraient (un nom que portent un enregistrement et une remarque est celui de
    l'enregistrement : test ajouté) ; un test de « mots autour » dans `_Cell.lost` (une
    cellule qui ne nomme que des champs absents est retirée, avec ou sans mots autour :
    les mêmes mots sur chaque ligne à côté de rien se liraient comme une donnée) ; un cas
    particulier de `_filled` pour les tableaux sans ligne modèle. Six tests ajoutés avant de
    jouer la série (accent écrit tel quel dans l'élément de données, `id` voisin sans
    guillemets, données sans document, référence remise sous une autre forme, mode qui
    n'écrit rien, poids gardé jamais sous ce que compte l'archive).
  - Portes sur l'état final : Ruff (`src`, `tests`, mes bancs), Black, MyPy strict (5 486
    fichiers), `lint:cc` (212, dans la base), cycles (22), hygiène, sémantique (`errors: []`),
    i18n, dette MyPy (72) : verts. Suite agents : **1 064 verts**, 10 min 42 s. Les dossiers
    du lot rejoués après les dernières simplifications : 1 735 verts.
  - Fichiers neufs du lot 4 (à INDEXER) : `rag_spaces/datasets/material.py`,
    `interactive_pages/data_slot.py`, `agents/tools/dataset_reading.py`,
    `agents/tools/source_material.py`, `agents/interactive_page/page_data.py`,
    `document_generation/dataset_tables.py`, les prompts `interactive_page_data_prompt.txt`
    et `document_generation_data_prompt.txt`, `scripts/rag_bench/measure_dataset_artefacts.py`,
    et leurs tests (`test_material`, `test_data_slot`, `test_dataset_reading`,
    `test_source_material`, `test_page_data`, `test_dataset_chain_plan`,
    `test_dataset_tables`, `test_service_dataset`, `test_dataset_artefacts_measure`). La
    liste complète du chantier, tirée de `git status`, est tenue à jour en fin de journal.
- 24/12/2026, 12 h 20 — **Lot 5, conception arrêtée après sonde** (`p30_frame_probe.py`,
  hors dépôt ; Chromium 156 du service navigateur du dev, pages fictives, rien d'écrit).
  - **Mesuré.** Une page s'exécute hors réseau DANS le cadre même du chat : document hôte,
    cadre `sandbox="allow-scripts allow-forms"`, document composé par `page_frame` (politique
    puis runtime puis page). Le cadre se charge, s'évalue, a une origine opaque ; le stockage
    en mémoire du runtime marche, un cookie lève (comme dans le chat). Le document hôte
    ENTEND ce que le chat entend : 4 erreurs pour 4 clics cassés, 1 pour une erreur au
    chargement, 1 pour une promesse rejetée, `connect-src` et `img-src` pour une page qui
    tente de sortir (aucune requête n'atteint même la route). Le texte RENDU (`innerText`)
    ignore les panneaux cachés (836 caractères contre 3 559 pour tous les nœuds de texte) :
    c'est lui qui dit ce qu'une vue montre. Un contrôle qui fait naviguer le cadre se
    reconnaît (une requête de document, refusée). Coût : 0,45 à 1 s par page, contexte
    compris ; 50 documents × 60 enregistrements (437 Ko) parcourus en 0,5 s, 50 états.
  - **Ruling — ce qu'une page est tenue de montrer se DÉCLARE** (réponse au point laissé au
    lot 4 ; précise D-F sans la contredire). L'élément de données porte `data-shows`, dans la
    grammaire des lignes modèles du document : absent = tout (chaque champ de chaque
    enregistrement, chaque remarque) ; `{champ} {champ=valeur}` = ces champs, pour les
    enregistrements que les conditions gardent ; `part` = une partie que le code de la page
    choisit ou des chiffres qu'il calcule, rien de brut n'est promis. Le contrôle tient la
    page à sa déclaration, champ par champ ; « dès qu'une donnée manque » (D-F) s'entend de
    ce que la page déclare montrer. Une page qui déclare `part` n'est tenue qu'à s'exécuter
    sans erreur, et le résultat le DIT avec la part réellement affichée. Coût si j'ai tort :
    un rédacteur qui déclare `part` à tort échappe au contrôle de complétude ; le résultat
    le dit à la boucle, qui connaît la demande.
  - **Ruling — la comparaison se fait en Python, sur le texte rendu.** Le navigateur ne fait
    qu'actionner les contrôles et rendre le texte de chaque état ; les nombres se comparent
    par leur valeur et les textes comme au contrôle de transcription, avec les mêmes
    fonctions. Aucun jumeau en JavaScript, tout se teste sans navigateur. L'arrêt anticipé
    est décidé en Python, entre deux balayages.
  - **Ruling — le contexte hors réseau porte une marque à échéance.** Le service navigateur
    garde les contextes d'un worker mort (ADR-059 (i)) et le balayage ne ferme que les
    contextes marqués : un contexte de contrôle laissé par un worker tué vivrait jusqu'au
    redémarrage du service. Il porte donc sa marque (un autre témoin que celui des
    sessions), avec son échéance ; le balayage de n'importe quel worker le ferme une fois
    l'échéance passée, jamais avant.
  - **Preuve à vrai Chromium.** Les tests `*_real_browser.py` ne tournent ni sur l'hôte
    Windows (Playwright sous pytest y lève `NotImplementedError`) ni par pytest dans
    `lia-api-dev` (refus du garde-fou, non contourné) : ils tourneront en CI. La preuve
    locale passe par un banc dans le conteneur, sur la même table de pages que le test.
- 24/12/2026, 13 h 50 — **Lot 5 : une page s'exécute avant d'être montrée. Code posé et
  câblé, preuve réelle faite ; métriques, test CI, mesure sur le matériel de production,
  revue à froid et mutations restent à faire.**
  - **Ce qui est bâti.** (1) Le pool navigateur prête un contexte hors réseau
    (`infrastructure/browser/offline.py`, mixin de `BrowserPool`) : ouvert hors ligne, toute
    requête et tout socket refusés par le contexte, compté (une place par worker par
    défaut, `BROWSER_OFFLINE_MAX_CONCURRENT_RUNS`), jamais arrêté comme inutilisé sous une
    exécution, fermé à la fin, à l'échec et à l'annulation ; il porte une marque à échéance
    que le balayage de n'importe quel worker ferme une fois passée
    (`handover.close_orphans`). `pool.py` reste à 600 lignes logiques. (2) L'exécution
    encadrée (`infrastructure/browser/framed_run.py`) : le document hôte, le cadre du chat,
    les mêmes messages que le pont du chat ; chaque contrôle actionné, le texte RENDU de
    chaque vue remis à l'appelant ; chaque contrôle essayé comme contexte des autres tant
    que tout n'est pas vu ; un contrôle qui montre encore du neuf est actionné de nouveau
    (page suivante). (3) Ce que la page est tenue de montrer (`run_check.py`), les nombres
    par leur valeur (`figures.py`), le verdict et son vocabulaire fermé (`verdict.py`, neuf
    défauts), la note au rédacteur (`run_note.py`, lignes versionnées), l'orchestration
    (`page_run.py`), la reprise unique dans le service (`service._run_and_corrected`), le
    verdict dit dans le résultat de l'outil (`agents/interactive_page/run_said.py`).
    (4) La grammaire des références est sortie de `dataset_tables.py` vers une porte
    commune (`domains/shared/artefact_fields.py`), lue par les tableaux d'un document et
    par le contrôle d'une page.
  - **La déclaration vit dans un ÉLÉMENT, pas dans un attribut** (précise le ruling de
    12 h 20) : `<script type="text/plain" id="lia-shows">…</script>`. Un attribut aurait
    cassé au premier `>` ou guillemet d'une valeur, et allongé la balise au-delà de la
    borne de lecture de l'élément de données (300 caractères, ADR-326).
  - **Preuve réelle, vrais rédacteurs** (`measure_dataset_artefacts`, dev, corpus fictif,
    dépense hors registre ; créneaux : transcription `anthropic` / `claude-haiku-5-5`
    raisonnement bas, page `anthropic` / `claude-sonnet-5-6` raisonnement moyen) :

    | Demande | Première exécution | Page montrée |
    |---|---|---|
    | fiches (9 documents, 90 enregistrements) | incomplète (`missing`), 2,3 s | corrigée en UNE reprise : 546 valeurs sur 546, aucun document absent, 0,8 s |
    | factures (12, 65) | nette | déclare 13 champs, 217 valeurs sur 217, 17 contrôles |
    | relevés (3, 270) | nette | tout, 895 sur 895 |
    | une seule discipline (9, 90) | nette | déclare ses champs ET la condition `{discipline=…}` : 27 sur 27, les 9 documents représentés |

    Le rédacteur déclare de lui-même ce que sa page montre, condition comprise pour la
    demande étroite : le point de conception laissé au lot 4 est tranché par le réel.
  - **Preuve à vrai Chromium, sans modèle** (`measure_page_runs`, 17 pages à défaut semé,
    2 passages) : 17 sur 17 « comme la table le dit » — page saine sous quatre formes
    (onglets, panneaux cachés, vue à deux pressions, pagination), champs déclarés ou non,
    condition, partie déclarée, deux premiers enregistrements, deux premiers documents
    (2 absents), champ inconnu, erreur au clic (24 erreurs entendues), erreur au
    chargement, sortie tentée (`connect-src`, `img-src`), navigation, gel, débordement.
    Durées sur le dev : 0,4 à 0,9 s par page ; 13 documents × 40 enregistrements : 0,6 à
    1,4 s ; 50 × 60 (437 Ko, 4 019 valeurs) : 1,7 à 4,4 s ; une page gelée coûte son
    budget (22 s). La comparaison en Python pèse 31 à 56 ms pour 13 × 40.
  - **Défaut du lot 4 trouvé et corrigé** : les espaces insécables des nombres
    (« 1 234,56 ») n'étaient pas lues par `plain_number` — je les avais tapées, elles ont
    été écrites comme des espaces ordinaires, et le cas de test faisait de même. Motif et
    tests écrits par leurs points de code. Trouvé en réécrivant le fichier.
  - **Écarts de ma part.** (a) 12 h 30 à 12 h 33 : API de dev arrêtée, un correcteur
    automatique (`ruff --fix`) ayant retiré d'un module de `src` un nom qu'un autre module
    y lisait encore ; règle tenue depuis : jamais de correcteur automatique sur un fichier
    de `src`, seulement sur les tests. (b) Plusieurs fois, l'usage écrit avant son import
    ou sa constante (une fois au niveau du module, `step_timeouts.py`, quelques secondes) :
    l'ordre « l'import d'abord » est à tenir à chaque édition de `src`.
- 24/12/2026, 16 h 10 — **Lot 5 : suite complète, mesure sur le matériel de production,
  revue à froid, mutations. Un défaut de MON outil de mutation trouvé, qui touche les
  lots 2 à 5 : tout est rejoué avec l'outil corrigé.**
  - **Défaut de l'outil de mutation (trouvé à 15 h 05).** Le mutant voyageait dans UNE
    chaîne `<module>::<ancien>::<neuf>` découpée sur `::`. Un ancien texte finissant par
    « : » (toute ligne `if …:`) était coupé un caractère trop tôt : le module muté ne
    compilait plus, pytest sortait en erreur interne, et l'outil lisait « code de sortie
    non nul » comme « attrapé ». Un mutant jamais appliqué passait donc pour prouvé.
    Comptés : 0 sur 31 au lot 1, 2 sur 66 au lot 2, 3 sur 22 au lot 2b, 24 sur 99 au
    lot 3, 20 sur 108 au lot 4, 38 sur 155 au lot 5. Les « 108 sur 108 » et « tous
    attrapés » écrits plus haut dans ce journal n'étaient donc PAS prouvés pour ces
    mutants-là. Second défaut du même outil : une classe servant de base à une autre (le
    prêt de contexte, mixin du pool) était reconstruite sans que sa classe fille la
    voie ; ses mutants paraissaient « survivants ».
  - **Outil corrigé** (hors dépôt, `scratchpad\mutation\`) : le mutant voyage dans un
    FICHIER ; « attrapé » exige que la mutation ait été appliquée ET qu'un test ait
    échoué (code de sortie 1 de pytest) ; un module qui ne compile plus, une erreur
    interne ou de collecte se lit « cassé », jamais « attrapé » ; une classe fille reçoit
    la classe reconstruite comme base. Validé sur cinq témoins avant tout rejeu (deux
    attrapés attendus, un survivant, un refusé, un cassé : les cinq verdicts attendus).
  - **Rejeu.** Lot 5 : 161 mutants, tous attrapés, après quinze survivants réels traités
    (ci-dessous). Lots 2 à 4, les 52 mutants jamais appliqués (onze recalés là où leur
    code vit maintenant, `shared/artefact_fields.py` et `tools/asked_documents.py`) :
    50 attrapés d'emblée, 2 survivants réels, attrapés après deux cas de test ajoutés
    (une donnée relue qui est un nombre ou un booléen JSON ; un champ du document écrit
    sous le préfixe d'un autre objet). Le rejeu COMPLET des listes des lots 1 à 4 avec
    l'outil corrigé est lancé à 16 h 10 : son verdict est écrit à l'entrée suivante.
  - **Ce que les survivants du lot 5 ont révélé.** Deux défauts de CODE : (1) les nombres
    d'une valeur étaient cherchés dans l'union de toutes les vues, si bien qu'une date
    dont le jour était dans une vue et l'année dans une autre se lisait « montrée » ; ils
    sont maintenant cherchés dans UNE vue (test rouge d'abord) ; (2) une condition
    redondante dans la lecture d'un nombre groupé, retirée. Seize cas de test manquants,
    écrits : condition testable jamais dite inconnue, valeur entourée d'espaces comptée
    une fois, page complète seulement avec chaque texte ET chaque nombre, document sans
    valeur propre jamais compté absent, deux nombres côte à côte lus des deux façons,
    marques de deux sortes jamais lues comme un seul nombre, ce que la page dit « refusé »
    n'est rapporté que si c'est le nom d'une directive (ce texte vient de la page et
    rejoint le résultat lu par le modèle : filtre de sécurité, désormais prouvé), reprise
    non exécutée jamais préférée à une première version même cassée, faits du verdict
    (toutes les erreurs comptées, seuls les champs incomplets nommés, rien des données
    pour une page sans données), noms inconnus bornés dans la note, première vue coupée
    jamais oubliée, documents absents dits seulement quand il y en a.
  - **Revue à froid, seconde passe : trois corrections.** (a) La borne d'étape de
    l'outil de page attendait deux exécutions de 20 s, alors qu'une exécution peut durer
    son budget PLUS la grâce donnée pour obtenir sa place au navigateur (30 s) : dans le
    pire cas l'étape aurait coupé le second appel du rédacteur avant le délai de son
    créneau. Un seul chiffre maintenant, `interactive_page_run_wall_seconds` (propriété
    des réglages), lu par l'exécution et par la borne d'étape ; l'horloge murale est
    passée de la couture au code testé (`run_page`), avec son test. (b) Une exécution
    coupée d'une page SANS données disait « 0 valeur sur 0 » : phrase corrigée. (c) La
    docstring de `page_run.py` citait des durées de sonde, pas celles de l'exécution
    complète : remplacée par les mesures ci-dessous.
  - **Mesure sur le matériel de production** (14 h 35, lecture seule, pages fictives ;
    les modules du lot, non déployés, sont portés par la sonde et chargés en mémoire dans
    le conteneur de l'API, rien n'y est écrit ; un contexte hors réseau ouvert et fermé
    par page dans le navigateur de l'instance, aucun contexte visible avant ni après ;
    répétée d'abord sur le dev) : les 19 pages à défaut semé « comme la table le dit ».
    Durées : 0,5 à 1,1 s par page de 4 documents ; 13 documents × 40 enregistrements
    (76 Ko, 925 valeurs) : 1,0 à 1,8 s, dont 0,1 s de comparaison ; 50 × 60 (435 Ko,
    4 019 valeurs) : 3,6 à 6,6 s, dont 1,2 à 2,2 s de comparaison ; une page gelée coûte
    son budget (22 s) ; une vue plus longue que la borne de lecture : 3,4 s. Le matériel
    de production n'est pas plus lent que le dev sur cette charge.
  - **Suite unitaire rapide complète** (14 h 24) : 84 126 verts, 9 rouges. De mon fait
    et corrigés : le garde des routes (mon faux contexte portait un attribut `routes`,
    renommé) et les compteurs dérivés (métriques 716 → 720, panneaux 992 → 996, alignés
    par `bump_surfaces.py --counts-only`, miroir `AGENTS.md` régénéré). De l'état non
    indexé : `test_tracked_imports_resolve_guard`. D'environnement : le chien de garde
    des tests bloqués (dossier temporaire d'un autre outil disparu pendant la collecte ;
    vert rejoué seul). Des autres sessions : liens et chemins de l'ADR-427, de l'ADR-429
    et de leurs documents, règles de zone, brique des cartes, surface d'un skill (phase
    rouge de TDD de sa session, verte depuis).
  - **Portes sur l'état final** (16 h 05) : Ruff (`src`, `tests`), Black, MyPy strict
    (5 506 fichiers), complexité (212, dans la base), cycles (22), dette MyPy (72),
    hygiène, observabilité (35 tableaux de bord, 124 règles, chaque série a un
    producteur), 803 tests de gardes (tailles, imports lourds, contenu des journaux,
    compteurs, gabarits d'environnement, horloges des appels, marqueurs de prompts,
    métriques) : verts. Les 19 pages rejouées sur le vrai Chromium du dev avec le code
    final : 19 sur 19.
  - **Coût par déclencheur (ADR-414).** Un appel de l'outil de page qui écrit : un appel
    du rédacteur, un second au plus quand l'exécution trouve la page en défaut ; aucune
    reprise de reprise. L'exécution elle-même : aucun appel fournisseur, un contexte du
    navigateur du worker. Les modes qui montrent une page existante : ni rédacteur ni
    exécution.
  - **Limites, dites.** (1) L'exploration est bornée (1 500 pressions, 20 s) : une page
    de plus d'une trentaine de contrôles à laquelle il MANQUE quelque chose finit « non
    établie » plutôt que « incomplète » (dit au modèle, jamais lu comme « nette ») ;
    quand rien ne manque, l'arrêt anticipé la rend nette en un balayage. (2) Un contrôle
    qui recharge le cadre se lit « ne répond plus », pas « a quitté la page ». (3) Entre
    l'ouverture d'un contexte et sa marque (quelques millisecondes), un worker tué
    laisse un contexte que le balayage ne ferme pas : même fenêtre qu'avant ce lot pour
    les sessions de navigation.
  - **Écart de ma part.** 15 h 28 à 15 h 34 : l'API de dev a enchaîné cinq rechargements
    (mes écritures de `src` à quelques dizaines de secondes d'intervalle), indisponible
    pendant ce temps ; session voisine prévenue avant. À tenir : grouper les écritures
    de `src` d'un même changement dans la même minute.
  - **Fichiers neufs du lot 5 (à INDEXER), 25.** Source : `domains/shared/artefact_fields.py`,
    `domains/interactive_pages/` (`figures.py`, `run_check.py`, `verdict.py`,
    `run_note.py`, `page_run.py`), `domains/agents/interactive_page/run_said.py`,
    `domains/agents/prompts/v1/interactive_page_run_lines.txt`,
    `infrastructure/browser/` (`offline.py`, `framed_run.py`),
    `infrastructure/observability/metrics_interactive_pages.py`. Bancs :
    `scripts/rag_bench/page_run_corpus.py`, `measure_page_runs.py`. Tests :
    `tests/unit/domains/shared/test_artefact_fields.py`,
    `tests/unit/domains/interactive_pages/` (`test_figures`, `test_run_check`,
    `test_verdict`, `test_run_note`, `test_page_run`),
    `tests/unit/domains/agents/interactive_page/test_run_said.py`,
    `tests/unit/infrastructure/browser/` (`test_offline_runs`, `test_framed_run`,
    `test_page_run_real_browser`, ce dernier pour la CI),
    `tests/unit/scripts/` (`test_page_run_corpus`, `test_page_runs_measure`).
- 24/12/2026, 22 h 10 — **Reprise après un arrêt de la session (17 h 11 → 22 h 04). Ce qui
  a été fait de 16 h 10 à 17 h 11 et n'était pas écrit, ce que l'arrêt a laissé, lot 6 en
  cours.**
  - **Mutations, verdict complet avec l'outil corrigé** (16 h 43). Lots 1 à 4 rejoués en
    entier : 326 mutants, 296 attrapés tels qu'écrits, 30 refusés parce que leur code a
    bougé depuis ; ceux-là recalés là où le code vit maintenant (28 mutants,
    `scratchpad\mutation\retarget_mutants.py`) et tous attrapés, après deux cas de test
    ajoutés. Aucun survivant, aucun « cassé ». Lot 5 : 161 sur 161. La réserve de l'entrée
    de 16 h 10 est donc levée : plus aucun « attrapé » de ce chantier n'est non prouvé.
  - **Le banc de bout en bout juge une page sur ce qu'elle AFFICHE** (lot 6, 16 h 15 ;
    lève le ruling du lot 0). `measure_whole_documents` exécute la page dans le navigateur
    de l'instance (le cadre du chat, hors réseau, chaque contrôle actionné, sans arrêt
    anticipé) et juge le texte rendu de ses vues contre ce que le corpus dit des
    documents ; une page bâtie sur un jeu porte toutes ses données dans son code, sa
    source ne prouverait donc plus rien. Ajouts : `--rejudge` (rejuger les pages de tours
    gardés, sans rien jouer), le mode `auto` (c'est le routeur qui choisit, la ligne dit
    qui a tourné), la configuration des créneaux dite au départ de chaque banc, les
    documents nommés par leur nom de fichier dans une réponse (D-E).
  - **Les pages rouges du lot 0, rejugées à l'affichage : mêmes chiffres.** Fiches : 6
    sur 9, 18 notes sur 90, 13 appréciations sur 99 ; factures : 6 sur 12, 62 valeurs sur
    118 ; relevés : 3 sur 3, 836 sur 836. La ligne de base rouge n'était pas un artefact
    de la lecture par la source.
  - **Créneaux du dev au moment des mesures** (faits de configuration, dits par le banc) :
    analyse de la demande, planificateur et validateur sémantique `anthropic` /
    `claude-haiku-5-5` sans raisonnement ; boucle, réponse et transcription `anthropic` /
    `claude-haiku-5-5`, raisonnement bas ; rédacteurs de page et de document `anthropic` /
    `claude-sonnet-5-6`, raisonnement moyen ; 100 000 jetons de sortie. Aucune autre
    configuration n'a été désignée par le propriétaire : les preuves valent pour celle-ci.
  - **Premier verdict de bout en bout, la demande d'origine** (16 h 43, tours réels, compte
    de preuve). Boucle : VERT — liste, transcription, page ; la page affiche 9 fiches sur
    9, 90 notes sur 90, 99 appréciations sur 99, les 9 nommées, en 2 min 55. Pipeline :
    pas de page, une réponse en texte sur 39 notes sur 90.
  - **Cause du pipeline, établie sur le tour rejoué avec une sonde** (16 h 47). Le
    planificateur écrit bien la chaîne (liste → transcription → page par référence), mais
    `"document_ids": ["$steps.step_2.document_ids"]` : une référence vers une LISTE
    enveloppée dans une liste. Résolue, elle donne une liste dans une liste, la
    transcription la refuse en 2 ms (`INVALID_INPUT`), et la page, qui en dépend, n'est
    jamais faite. Le planificateur suit sa règle « un paramètre tableau veut un tableau :
    enveloppe une référence scalaire » et l'applique aussi à une référence qui est déjà un
    tableau. Deux plans sur deux. Les douze plans du 23/12 (A5) avaient été validés, jamais
    exécutés : la forme passait la validation.
  - **Ruling — réparation mécanique à la construction du plan** (16 h 56), à côté du
    bornage des nombres et sous la même doctrine (ADR-184). Module neuf
    `agents/services/planner/wrapped_arrays.py`, un appel dans
    `SmartPlannerService._build_plan` (aucune complexité ajoutée au point chaud) : un
    paramètre qui dit prendre un tableau de valeurs simples, donné comme un tableau d'UN
    seul élément qui est une référence vers un résultat déclaré `array`, reçoit la
    référence telle quelle. Laissé tel qu'écrit : plusieurs éléments (quels tableaux
    joindre n'est pas à la réparation de le décider), un paramètre dont les éléments
    peuvent être des tableaux ou des objets, un paramètre qui ne dit rien de ses éléments.
    Compté (`planner_wrapped_array_references_total`, lu par le panneau « Plan repairs »
    du tableau de bord du pipeline) et journalisé. Écarté : réparer à l'admission de
    l'outil (sa doctrine écrite refuse de réparer une valeur) ; changer la règle du prompt
    du planificateur (fichier commun à tout plan, à ne toucher que sur essais alternés ;
    la réparation rend la forme enveloppée valide, rien d'appliqué n'est donc non publié).
    Coût si j'ai tort : un tableau de tableaux légitime déclaré « tableau de valeurs
    simples » dans un manifeste serait aplati ; la condition lit le manifeste, un tel
    manifeste serait déjà faux. Vérifié : 23 tests, 13 mutants sur 13, MyPy, complexité et
    tailles dans leurs bases, compteur de métriques réaligné (721), miroir régénéré.
  - **L'arrêt de 17 h 11.** Le rejeu du tour en pipeline avec le correctif était en cours
    (sonde lancée à 17 h 05) ; la commande a été tuée avec l'onglet. Constaté à la reprise
    (22 h 04) : le conteneur de l'API a été recréé depuis (aucun processus de sonde),
    aucune discussion de banc ni de sonde sur le compte de preuve, les fichiers gardés
    intacts. **Écart : le corpus du banc (3 espaces actifs, 54 documents fictifs) est resté
    sur le compte de preuve de 16 h 38 à 22 h 07**, contre le ruling du lot 0 ; retiré à
    22 h 07, les sessions actives prévenues. Une seule dit avoir joué des tours pendant ce
    temps avec ces espaces présents (« Notifications proactives », dix tours de 18 h 20 à
    18 h 45) : elle rejoue ce banc de toute façon. À tenir : un banc lancé sans
    `--keep-corpus` retire son corpus même s'il échoue ; `--keep-corpus` ne se justifie que
    pour enchaîner deux commandes dans la même minute.
  - Fichiers neufs du lot 6 à ce stade (à INDEXER) :
    `apps/api/src/domains/agents/services/planner/wrapped_arrays.py`,
    `apps/api/tests/unit/domains/agents/services/planner/test_wrapped_arrays.py`.
- 25/12/2026, 0 h 10 — **Lot 6 : vingt tours réels de bout en bout, leurs trois échecs
  expliqués, cinq corrections (tests rouges d'abord). Reste le banc de confirmation.**
  - **Banc complet** (`green_2.json`, 24/12, 22 h 09 à 22 h 38 ; sept demandes, deux
    moteurs, corpus retiré à la fin, vérifié en base). Page jugée sur ses vues, réponse
    jugée à part :

    | Demande | Boucle | Pipeline |
    |---|---|---|
    | fiches (la demande d'origine) | 9/9, 90/90, 99/99, 280 s | 9/9, 90/90, 99/99, 221 s |
    | une discipline (texte) | 9/9, 18/18, 78 s | 9/9, 18/18, 165 s |
    | factures | 12/12, 118/118, 123 s | question de précision : non jugé |
    | décisions (texte) | 6/6, 18/18, 24/24, 42 s | 6/6, 18/18, 23/24 (l'absente est dite), 168 s |
    | relevés | 3/3, 836/836, 80 s | **page vide** : 0/3, 1/836 |
    | trois devis (texte) | 3/3, 15/15, 52 s | 3/3, 15/15, 232 s |
    | un compte rendu | 8/8, 3/4 (reformulé, à la relecture : complet), 42 s | 8/8, 4/4, 22 s |

    La boucle est juste sept fois sur sept ; le pipeline cinq fois sur sept, dont une
    réponse à laquelle manque une décision, et qui le dit.
  - **Sonde complémentaire** (`green_3.json`, 23 h 17 à 23 h 38 ; trois demandes, pipeline
    et mode auto). Relevés : 3/3 et 836/836 dans les deux cas, mais « auto » a choisi le
    PIPELINE (aucune propriété de boucle jugée présente). Factures : même question en
    pipeline ; « auto » a choisi la boucle, 12/12 et 118/118. Fiches : 9/9, 90/90, 99/99 en
    pipeline ; **en « auto », la demande d'origine a ÉCHOUÉ** : pipeline choisi, aucune page.
  - **Cause A — la source d'un identifiant écartée faute de place** (factures, deux tours
    sur deux). L'analyse nomme quatre domaines ; dix places, toutes tenues par des outils
    qu'une règle de couverture protège, huit d'entre eux notés 0,010 ou moins. La
    transcription, deuxième outil le plus pertinent (0,223), est offerte ; la liste des
    documents, seule source des identifiants qu'elle exige, est abandonnée
    (`catalogue_closure_capped`). Aucun plan valable n'existe, le validateur refuse trois
    fois, la personne reçoit une question à laquelle aucune réponse ne peut servir.
    **Ruling (amende ADR-183)** : le plafond filtre par pertinence, une source n'en a pas à
    elle ; elle prend la place d'un outil de remplissage et, quand aucun ne peut partir,
    s'assied au-delà du plafond, l'excédent étant dit au journal (`over_cap`). Il est borné
    par les ajouts de la clôture. Écarté : évincer un « deuxième » de domaine (il peut être
    la source d'un autre). Coût si j'ai tort : un ou deux outils de plus dans un menu.
  - **Cause B — le plan ignore ce que le tour a trouvé** (relevés une fois sur deux, fiches
    en « auto »). L'analyse nomme les domaines d'après les mots, qui disent rarement où est
    la donnée : « page » seule, ou « page » et « mémoire ». La recherche du tour, lancée à
    côté de l'analyse pour ce message même, avait trouvé dix passages des documents ; la
    boucle les a sous les yeux, le planificateur non, et le rédacteur d'une page ne les
    voit jamais. Trois analyses sur quatorze pour les demandes de page des trois bancs ; une
    des trois tournait dans la boucle, qui a tout de même tout trouvé. **Ruling** : module neuf
    `agents/services/found_documents.py` ; quand le tour fabrique quelque chose qui se
    bâtit sur un jeu de documents (lu dans les déclarations : un paramètre du type
    `document_dataset_id`) et que sa recherche a servi des passages, le domaine `document`
    rejoint l'analyse, avant le choix du moteur et la notation des outils. Aucun appel de
    modèle, aucune recherche de plus, aucune clé d'état ; contrat de l'analyseur inchangé
    (D-C). Ceci corrige le point 7 de la conception (« dans le pipeline, les manifestes
    suffisent ») : ils suffisent quand l'analyse les fait offrir. Coût si j'ai tort : des
    outils de documents offerts à une page qui n'en a pas besoin (contrôle négatif à jouer).
  - **Cause C — « auto » ne laissait pas ces demandes à la boucle**, contre la
    recommandation D-E (« restent » n'était pas mesuré). **Ruling (amende ADR-390)** :
    quinzième raison `built_on_documents` ; ce qui se bâtit sur les documents de la
    personne va à la boucle, parce que choisir lesquels en font partie se juge après avoir
    lu la liste. Mesuré : sur les relevés, le pipeline transcrit les 50 documents du
    classement en 260 à 320 s, la boucle les 3 bons en 80 s. Un moteur demandé reste obéi.
  - **Cause D — une page sans donnée annoncée comme bâtie sur les relevés.** La page
    disait elle-même « aucun relevé n'a été fourni » ; la réponse, qui ne lit que les mots
    de l'outil, affirmait le contraire. **Ruling** : le résultat d'un artefact neuf bâti sur
    aucun jeu dit ce que son rédacteur a reçu, la taille du texte, ou rien, et ce qui est
    dû à une personne qui attendait ses données (`source_material.handed_said`, les deux
    outils). Une révision et un affichage n'en disent rien.
  - **Cause E — un résultat chaîné dans `source_data` était refusé avant l'outil** (fiches
    en « auto », troisième étape, 6 ms). Les manifestes disent au planificateur de chaîner
    `$steps.step_1.web_searches`, qui est une LISTE ; l'exécuteur tient l'entrée d'un outil
    natif à sa déclaration, un texte (`INVALID_INPUT: source_data: string_type`). Tout plan
    « cherche ceci, puis fais-en une page ou un document » échouait. **Mon constat du lot 4
    était FAUX** (« l'exécuteur appelle la coroutine sans valider le type ») : je l'avais
    prouvé en appelant la coroutine à la main. **Ruling** : `SourceMaterial` déclare ce qui
    est reçu (n'importe quelle valeur JSON) et publie toujours un texte aux modèles ; pas
    d'union nommant une liste, l'exécuteur découperait un texte à ses virgules (attrapé par
    le test : « 16,28 » devenait deux nombres). Les tests jouent maintenant l'étape par la
    porte de l'exécuteur. La lecture tolérante d'une référence de jeu (`reference_of`),
    inatteignable pour la même raison, est retirée.
  - **L'oracle du banc corrigé** : « un document non demandé » dans la page des fiches était
    un hasard (12,48 est une moyenne calculée, 7,8 une variation ; deux valeurs sur les dix
    propres à la fiche, aucune de ses onze appréciations). Un document non demandé compte
    maintenant s'il montre la MOITIÉ de ses valeurs propres, ou un de ses textes longs. La
    page n'avait donc aucun intrus.
  - **D-E, la réponse nomme ses documents** : les noms sont dans les données du résultat
    (`files`) et ses mots demandent de les dire. Lu sur quatre réponses : relevés « n° 01 à
    03/2025 », factures une à une avec leur numéro et « les devis ne sont pas inclus »,
    fiches désignées par leur nature. Le compteur du banc par nom de FICHIER reste à zéro :
    une réponse nomme un document par ce qu'il est, c'est la lecture qui fait foi.
  - **Arrêt de la pile de développement à 23 h 54** (tous les conteneurs, sortie propre),
    par quelqu'un d'autre ; je ne la relance pas. Restent à jouer quand elle tournera : les
    deux tours rouges rejoués, « auto » sur les trois demandes de page, les contrôles
    négatifs (une page qui n'a besoin d'aucun document).
  - **Vérifié** : 8 651 et 5 863 tests verts sur les dossiers touchés (orchestration, outils,
    nœuds, pages, documents ; registre avec ses contrats natifs, services, sémantique),
    MyPy strict sur 403 fichiers, Ruff, Black.
  - Fichiers neufs depuis l'entrée précédente (à INDEXER) :
    `apps/api/src/domains/agents/services/found_documents.py`,
    `apps/api/tests/unit/domains/agents/services/test_found_documents.py`,
    `apps/api/tests/unit/domains/agents/services/catalogue/test_closure_over_a_full_cap.py`,
    `apps/api/tests/unit/domains/agents/orchestration/test_artefact_material_from_a_step.py`,
    `apps/api/tests/unit/domains/rag_spaces/test_search_coverage_guard.py` (garde du lot 7).
- 25/12/2026, 1 h 10 — **Lot 7 fait ; lot 6 : tout est prouvé sauf le banc de confirmation,
  qui attend la pile de développement.**
  - **Mutations de la seconde partie du lot 6 : 45 sur 45.** Quatre avaient d'abord survécu,
    chacune a donné un cas de test : un excédent nul sous le plafond, l'unique outil d'un
    domaine gardé dans le catalogue de secours, un fabricant reconnu au TYPE de son paramètre
    et non à son nom, un intrus reconnu à un de ses textes. Une cinquième faisait ATTENDRE le
    test du routeur sans fin au lieu de l'échouer : test borné, et l'outil de mutation arrête
    maintenant un essai à 180 s.
  - **Recensement du dépassement** (vrai registre, 1 500 tours au hasard) : aucun excédent 94
    fois sur 100, un à trois outils sinon, quatre au plus.
  - **La vue « Code » d'une page qui porte ses données, mesurée** (point ouvert du lot 4 ;
    Chrome, le colorateur de l'application, pages fictives). Couleurs JavaScript non
    chargées : 512 Ko de données n'ajoutent rien (0,19 s contre 0,16). Chargées par un autre
    bloc de la conversation, elles font un élément de chaque mot : 0,8 s à 100 Ko, 2,9 s à
    532 Ko, onglet figé, sur un ordinateur. **Ruling** : au-delà de 100 000 caractères, un bloc
    de code se dessine sans couleur (0,1 s), entier et copiable
    (`components/chat/CodeBlock.COLOURED_MAX_CHARS`, test rouge d'abord). Coût si j'ai tort :
    un long texte sans couleur.
  - **Documentation (lot 7).** ADR-428 ; amendements des ADR-183, 370 et 390 ; index ; cartes
    vivantes dans les six langues ; `docs/technical/WHOLE_DOCUMENTS.md` (neuf),
    `INTERACTIVE_PAGES.md`, `DOCUMENT_GENERATION.md`, `SMART_SERVICES.md`,
    `GUIDE_RAG_SPACES.md`, `docs/INDEX.md` ; règles de zone `files-and-documents` et
    `agent-turn` ; aide de l'application : une question de plus aux « Espaces de
    connaissances », six langues, et sa page de `docs/knowledge` ; README ; compteurs dérivés
    et miroir `AGENTS.md`. Contrôles verts : liens, faits cités, cartes, langue, budget, parité
    des langues, 379 tests web de l'aide.
  - **Garde (lot 7)** : `test_search_coverage_guard.py`, 15 tests. Un seul module construit le
    résultat d'une recherche et le coupe à son budget, un seul en rend la couverture.
  - **Contrôles négatifs ajoutés au banc** : « un jeu de morpion » et « une liste de courses
    dans un Word », joués corpus déposé, jugés sur ce qu'ils ne doivent PAS porter.
  - **Suite unitaire rapide complète** (0 h 30 à 1 h 05, machine partagée avec trois autres
    suites) : **85 049 verts, 12 rouges, 31 sautés.** Les douze, lus un par un, aucun du code
    de ce chantier : `test_tracked_imports_resolve_guard`, deux gardes de liens et celle des
    cartes attendent l'indexation (ADR-427, 428, 429 et fichiers neufs) ; le budget des
    règles de zone, de même, sauf mes deux lignes, qui nomment maintenant aussi un fichier
    suivi ; le miroir `AGENTS.md`, en retard d'une règle éditée par une autre session,
    régénéré ;
    `resident_mind.py` et `heartbeat_wake_sweep.py` non déclarés (autres sessions) ; la
    question JEV du reclassement (session « veille Hindsight », en cours d'écriture) ; un
    délai de Redis (pile arrêtée) ; deux du chien de garde des tests bloqués (dossier
    temporaire d'un autre outil).
  - Vrai PostgreSQL : couverture et classement, 29 verts, rejoués APRÈS la salve de la session
    « veille Hindsight » sur `retrieval.py`. MyPy strict : 5 537 fichiers. Complexité 212,
    cycles 22, dette MyPy 72, hygiène, sémantique, observabilité : dans leurs bases.
  - **Constats voisins, NON traités.** (1) Un `null` écrit par le planificateur pour un
    paramètre texte facultatif (`filename`, `source_dataset`) est refusé par la validation des
    outils natifs, et l'étape avec lui ; jamais observé, à surveiller. (2) En pipeline forcé,
    les lignes « non rattachées » comptent celles des documents que la demande ne visait pas :
    la réponse alerte alors à tort (159 lignes sur la page des fiches, complète). (3)
    `step_execution_completed` ne dit pas le code d'un échec : la raison du refus de la page
    n'était dans aucun journal, il a fallu la reproduire.
  - **RESTE, dès que la pile de développement tourne** (arrêtée à 23 h 54 par quelqu'un
    d'autre ; la relancer ne me revient pas) :
    `python -m scripts.rag_bench.measure_whole_documents --requests statements,invoices,sheets,game,shopping --engines pipeline,auto --out /app/.tmp/whole-documents/green_4.json`,
    sans `--keep-corpus`, en s'annonçant à la session « Notifications proactives », qui tient
    le compte de preuve. Attendu : les deux tours rouges verts, « auto » dans la boucle pour
    les trois pages de documents, aucun document dans les deux contrôles. La case « preuve
    VERTE » du lot 6 se coche sur ce résultat, pas avant.
  - Fichier neuf (à INDEXER) : `docs/architecture/ADR-428-What-A-Set-Of-Documents-Gives-Is-Read-From-Whole-Documents.md`,
    `docs/technical/WHOLE_DOCUMENTS.md`.
- 25/12/2026, 7 h 25 — **Preuve verte du lot 6, et défauts voisins corrigés dans le lot**
  (directive du propriétaire du 16/11 : un défaut identifié se corrige).
  - **Banc `green_4`** (dev, corpus fictif, 2 h 48 à 3 h 12) : **dix tours réussis sur dix.**
    Relevés : 3 documents sur 3 et 836 nombres sur 836, en pipeline (213 s) et en « auto », parti
    en boucle (81 s). Factures : 12 sur 12 et 118 sur 118 (252 s, 127 s). Fiches : 9 sur 9, 90
    notes sur 90, 99 coefficients sur 99 (246 s, 176 s). Morpion et liste de courses : aucun
    document ajouté, quatre tours. Compte de preuve vérifié en base après le banc : aucun espace,
    aucune discussion de banc. Créneaux : ceux du dev, une seule configuration.
  - **Lecture des réponses** : exactes sur le fond ; deux excès de prudence en pipeline (« rien ne
    garantit qu'elle soit complète » alors que tout y est ; « sans lister tes propres données »
    sur une liste de courses). Repris plus bas dans ce journal.
  - **G, le code d'un échec au journal d'étape** : `step_execution_completed` porte `error_code`,
    et le résultat d'étape son `failure_code` ; la raison d'un refus se lit sans la reproduire.
  - **F, un `null` écrit par le planificateur** pour un paramètre facultatif d'un outil natif
    faisait refuser l'étape. Il est retiré à la construction du plan
    (`services/planner/parameter_repairs.py`), compté (`planner_parameter_repairs_total{repair}`).
    Ruling : ce module remplace `wrapped_arrays.py` ; premier niveau seul, outils natifs seuls,
    jamais un `null` issu d'une référence.
  - **B, la complétude d'une lecture par fenêtres** : une seule lecture de ce qu'un résultat dit de
    lui-même (`core/tool_outcome.declared_completeness`) ; une page suivante annoncée n'est plus
    lue comme un tout.
  - **A, « rien ne manque » pris pour un manque** par la passe de reprise de la boucle : grammaire
    positive en six langues (`nodes/react_recovery`), prompt inchangé ; dans le doute, la ligne
    reste un manque. Rejeu du vrai lecteur sur 33 blocs déclarés : 16 se taisent, 17 restent.
  - **C, les boucles « pour chaque » du pipeline.** Relues parce que « pour chacun de mes
    documents » en dépend ; quatorze défauts, dont plusieurs muets. Porté à 7 h 12 min 01, 48
    fichiers en une écriture.
    - *Règles du validateur* : toute boucle « pour tous » était refusée depuis la v1.27.7 (la
      cardinalité « tous » comparée à une copie périmée de sa constante) ; un nombre au-delà de
      la borne du schéma était réclamé tel quel ; le PDF et le tableur d'un seul jeu passaient
      pour une boucle écrite à la main. Ruling : une correction ne demande que ce qu'un plan peut
      tenir, et un test l'applique pour vérifier qu'elle lève le refus.
    - *Ce qui est approuvé s'exécute* : la question annonçait 25 éléments, la boucle en traitait
      10. Le plafond par défaut cède au nombre mesuré ; un nombre demandé reste.
    - *Une boucle est une étape comme une autre* : elle attend sa source, ce qu'elle lit et ce
      après quoi elle est ordonnée (« supprime après la sauvegarde » supprimait avant), reste
      repliée dans une branche non prise, se déplie seule quand vient son tour. Une source en
      échec, un champ absent, une étape inconnue font un échec dit, jamais une boucle disparue.
    - *« S'arrêter à la première erreur » n'arrêtait rien* : les éléments restants partaient à la
      vague suivante. Corrigé, de même que la boucle « une seule page » du navigateur, qui
      continuait après une question posée à la personne.
    - *Un plan entier ne tombe plus pour une étape* : étape qui lit son propre résultat,
      `depends_on` vers une étape absente, plan écrit dans le désordre, exception d'une étape,
      champ de boucle `null`.
    - *Ce qui n'a pas été fait est dit* : éléments laissés d'une liste (trouvés, laissés, raison),
      étapes jamais lancées faute de temps, éléments restés après la confirmation d'un acte ; la
      complétude d'une boucle est celle de TOUS ses éléments, plus celle du dernier.
    - *Journaux* : le résultat entier d'une étape nommée `search` et le texte des erreurs d'une
      boucle ne s'écrivent plus.
    - Rulings : la marque d'une coupe est lue strictement, un outil tiers pouvant écrire la même
      clé ; une étape jamais lancée part à la passe suivante quand la personne est interrogée ; un
      plan fini en retard n'est ni coupé ni compté ; quatre fichiers de tests qui ne vérifiaient
      rien du code sont réécrits ou réduits.
    - **Limite connue, non changée** : la limite de débit des outils qui agissent. Une boucle
      approuvée qui la dépasse voit ses actes en trop refusés avant d'agir, et dits en échec.
  - Contrôles sur le dépôt : boucles 150 verts, orchestration et nœuds 3 665, services 3 966 ;
    MyPy strict sur 98 fichiers. Suite des contrôles : entrée suivante.
  - Fichier neuf (à INDEXER) :
    `apps/api/tests/unit/domains/agents/orchestration/test_loops_of_one_plan.py`.
- 25/12/2026, entrée écrite à 21 h 14 pour le travail de 7 h 25 à 12 h 30 — **Six autres défauts
  corrigés dans le lot, suite unitaire entière jouée, mutations** (même directive que l'entrée
  précédente).
  - **Le doute sans raison d'une réponse** : constat (2) de 1 h 10 et lecture de `green_4`.
    Porté à 8 h 15, documents à 8 h 27.
    - *Cause.* Le résultat d'une page parlait de TOUS les documents transcrits. Un plan
      transcrit avant de savoir lesquels serviront : 50 documents pour 12 factures demandées,
      donc les lignes laissées des 38 autres passaient pour un manque de la page.
    - *Règle.* Ce qu'une page montre est ÉTABLI par son exécution (`run_check.Seen`), jamais
      déclaré, et son résultat ne parle que de ces documents (« Built on 12 of the 50 »). Un
      document est montré par un mot que lui seul porte, sinon par plus de la moitié de ses
      valeurs et de ce qu'il a en propre. Mesuré sur dix-huit vraies pages : un document que
      personne ne montrait n'a jamais dépassé 27 %, un document montré n'est jamais descendu
      sous 69 %. Une page dont chaque valeur des documents montrés est lue dans ses vues n'est
      plus dite douteuse.
    - *Coût mesuré.* Seule une page qui déclare une PARTIE est explorée jusqu'au bout : de 0 à
      2 s de plus sur huit pages sur dix, 5 s sur une, 14 s sur la dernière (vingt-six
      contrôles), arrêtée à la borne des 1 500 pressions et dite non explorée jusqu'au bout.
    - *Un artefact bâti sur aucun document* dit ce que son rédacteur a reçu, en caractères, ou
      qu'il n'a rien reçu (`source_material.handed_said`) : une liste de courses n'est plus
      présentée comme privée des données de la personne.
    - Rejoué par le code du produit sur les quinze pages gardées : toutes dites juste. Coût si
      j'ai tort : un document dont toutes les valeurs sont aussi à d'autres est dit montré
      quand elles sont sur la page (écrit dans l'ADR-428).
  - **Une ligne que la transcription ne savait pas placer était comptée puis PERDUE.** Porté à
    9 h 35, documents à 9 h 39.
    - *Constat.* 331 lignes sur 9 581 vérifiées, en quatorze tours, l'essentiel dans des
      documents que la demande ne visait pas. Hors ceux-là, une soixantaine, dont quarante fois
      le taux d'une taxe que le type d'enregistrement ne prévoyait pas. Le contrôle disait vrai,
      mais ne disait pas LAQUELLE : la boucle a relu douze factures entières pour la chercher,
      en vain, et sa réponse l'avouait.
    - *Règle.* La ligne est gardée mot pour mot parmi les remarques du document, une seule fois
      si le document la répète, et ses premières lignes sont citées dans les données du résultat,
      jamais dans sa phrase. Un document qui n'a donné que des lignes non placées est nommé.
    - *Poids.* 3,2 % des données d'une page au plus (7,5 Ko sur 233), rien pour la plupart ;
      aucune des quinze pages gardées ne change de verdict avec ces lignes ajoutées.
    - *Borne.* Une « ligne » fait 1 000 caractères au plus, coupée à une espace, rien de perdu :
      en production (lecture seule, des comptes et rien d'autre), 129 lignes sur quelque 740 000
      atteignent 950 caractères.
  - **D, une page révisée dans le tour qui la crée** échouait (« aucune page »), ou révisait sans
    le dire une page plus ancienne. Porté à 10 h 20, documents à 10 h 30. Une page voyage avec son
    message, archivé à la FIN du tour ; son fichier, lui, est en base avant le retour de l'outil.
    `find_page_source` demande donc d'abord la dernière page rangée par CE tour, sinon celle des
    messages, comme avant (ADR-370, amendement du 25/12). Écartés : dater le tour du dernier
    message de la personne (une note ajoutée pendant la réponse en est un), l'état du graphe
    (aucun des deux moteurs ne le donne à un outil). Aucun des 32 tours gardés n'appelait deux
    fois le générateur : défaut trouvé en revue, pas au banc.
  - **L'horloge d'un plan.** Quand son temps s'écoulait dans une boucle « l'un après l'autre »
    placée en dernier, la personne était avertie, mais le compteur
    `lia_parallel_execution_global_timeout_total` restait à zéro. Le plan porte maintenant UNE
    horloge (`_PlanClock`) qui retient ce qu'il n'a pas lancé, et le compte se fait une fois, à
    la fin. Porté à 10 h 47.
  - **La consigne du planificateur** promettait une pagination qui n'existe pas, et des docstrings
    de `tools/decorators.py` annonçaient des limites de débit fausses : corrigées.
  - **`BROWSER_CONTROL.md`** disait lister tous les réglages du navigateur : il renvoie à leur
    source et ne garde que ceux qui se règlent, valeurs égales au code.
  - **La phrase datée, ÉTUDIÉE et laissée comme elle est.** Une phrase qui porte plusieurs nombres
    n'est tenue que par eux. Sur 1 479 longues valeurs retirées une à une de 409 transcriptions,
    la règle en remarque 1 286 ; 107 des 193 autres se perdraient en silence, dont une douzaine
    de décisions de comptes rendus. Trois règles plus sévères essayées : elles rattrapent de 31 à
    46 de ces cas FABRIQUÉS, ne trouvent aucune vraie perte et accusent de 37 à 57 lignes bien
    transcrites. Ruling : règle inchangée, limite écrite dans l'ADR-428.
  - **Deux gardes neuves contre des listes qui avaient dérivé** : les raisons du mode « auto »
    (référence des métriques et tableau de bord 07), les créneaux de `GETTING_STARTED.md`.
  - **Ratchets abaissés** par leurs outils : complexité 212 → 209 ; quatre plafonds de taille.
  - **Contrôles sur le dépôt.** Suite unitaire ENTIÈRE, en douze parts (10 h 51 à 11 h 12) :
    **86 039 tests, 86 005 verts, 29 sautés, 5 rouges**, les cinq lisant l'index git (deux gardes
    de liens, celle des cartes, le budget des règles de zone, les imports de fichiers suivis) :
    rouges tant que les fichiers neufs de TOUTES les sessions ne sont pas indexés, vertes par
    `--include-unstaged`. Suite des agents sur Redis jetables, en trois parts : 1 049 verts.
    Intégration ciblée sur PostgreSQL et Redis jetables : 54 verts. MyPy strict : 5 547 fichiers.
    Complexité, cycles, hygiène, dette MyPy, observabilité, documentation, parité des langues :
    dans leurs bases.
  - **Mutations sur le code ajouté depuis 1 h 10 : 157 mutants, 157 tués.** Seize avaient
    d'abord survécu : treize ont donné un cas de test, deux une simplification (`without_steps`
    supprimée, `_source_missing` allégée), un tenait à un fichier de test oublié de ma liste.
  - **Mes écarts.** `ADR_INDEX.md`, fichier partagé, écrit à 7 h 23 sans prévenir les autres
    sessions. Une dizaine de mes tests rouges dans l'arbre partagé de 7 h 41 à 8 h 17 (l'étape
    rouge du TDD), vus par une autre session : depuis, le rouge se joue sur une copie.
- 25/12/2026, 22 h 16 — **Ce qu'ont montré le vrai tour du propriétaire (12 h 29) et onze
  tours réels de plus : une cause en amont, et huit défauts corrigés.**
  - **La cause en amont : un tableau de PDF aux cellules fusionnées était lu cellule par cellule.**
    - *Constat.* Dans la page obtenue à 12 h 29, toutes les valeurs étaient bien dans les
      documents, mais la plupart de celles des quatre documents les plus récents étaient rangées
      sous le mauvais intitulé, et rien ne le disait. Le modèle n'y était pour rien : le texte
      qu'il lisait avait perdu ses lignes.
    - *Cause.* `Table.extract()` rend une case vide pour chaque emplacement recouvert par une
      cellule fusionnée. Un tel tableau passait pour une grille presque vide, et la page était
      lue cellule par cellule, pour la recherche comme pour la transcription.
    - *Règle* (`document_ocr/page_tables.page_text`). Un tableau se juge sur ses cellules réelles,
      et chaque ligne reste une ligne. En production (lecture seule, des comptes) : 68 tableaux de
      plus sur 250 seront lus en lignes ; 27 petites boîtes ou cadres redeviennent du texte simple.
    - *Preuve, à partir des passages maintenant enregistrés sur le dev (22 h 15).* Les 13
      documents transcrits de nouveau : 266 lignes, réparations comprises, aucune sous un
      mauvais intitulé (255 justes, 11 que l'oracle ne juge pas) ; avec l'ancienne lecture,
      51 fausses sur 296.
    - *Reste à faire après le déploiement.* Les passages déjà indexés gardent l'ancien texte :
      `python -m scripts.rag.reread_pdf_tables` (compte rendu), puis `--apply`. En production, 15
      PDF, 276 passages, quelque 60 000 jetons d'indexation. Sur le dev, fait à 21 h 42 :
      13 PDF, 138 passages remplacés par 152, aucune erreur, et un second compte rendu ne
      sélectionne plus rien.
  - **La consigne du propriétaire de 14 h 12 : aucun code propre à ses documents.** Les exemples
    que lit un modèle viennent maintenant de plusieurs domaines, et deux contrôles mesurés sur ses
    seuls documents ont été écartés. Ruling : « valeur rangée dans le mauvais enregistrement »
    ABANDONNÉ, il ne se tenait que sur une forme de document ; coût si j'ai tort, le contrôle
    prouve que chaque valeur est dans le document, pas qu'elle est au bon endroit (écrit dans
    l'ADR-428). Ruling : « valeur recomposée » REJETÉ, il accusait des transcriptions justes.
  - **Trois phrases d'un résultat d'outil que la réponse retournait contre la personne.** Un total
    dit de tout un lot était attribué aux documents demandés ; un document bâti sur la réponse
    précédente était annoncé vide (8 fois sur 8), et ne l'est plus ; une page non explorée jusqu'au
    bout faisait douter d'un contenu juste (1 réponse sur 8 avec l'ancienne phrase, 0 sur 16 avec
    la nouvelle, à texte exact). Ruling : un fait que la personne n'a pas à entendre se donne comme
    une DONNÉE dans les mots de l'outil ; « ne le dis que si… » est répété une fois sur deux.
  - **La question d'une boucle à approuver** disait « 50 éléments » sans les nommer, et, pour un
    message à chacun de plusieurs contacts, N lignes identiques. Elle nomme chaque élément, dit
    l'acte de chaque étape, et sa grammaire est juste dans les six langues.
  - **Une étape écrite de travers par le planificateur faisait tomber tout le plan** : 19 formes sur
    24 essayées. Ce qui se répare sans inventer d'intention est réparé avant la validation
    (`services/planner/parameter_repairs.py`), le reste reste une erreur. Jamais vu en sept jours
    (0 plan refusé sur 56) : défaut trouvé en revue.
  - **Un rappel demandé à propos d'un document daté tombait dans la mauvaise année** : 4 bonnes
    dates sur 28 au rejeu fidèle, puis « Invalid reminder configuration. » APRÈS l'accord de la
    personne. Porté à 20 h 24, documents à 20 h 33 (ADR-346, amendement (b)).
    - *Deux causes.* Le modèle recopie l'année de la date d'exemple que porte la description du
      paramètre ; et l'année nommée à côté, dans la demande.
    - *Règles.* Une description montre un FORMAT, jamais une date entière (gardé par un test sur
      tous les outils) : 36 sur 56. Un plan dont un déclenchement est déjà passé est refait avant
      d'être exécuté, par une règle sans modèle (`plan_instant_check`) : 60 sur 60. L'outil refuse
      en disant l'instant, le présent et le fuseau.
    - *Rulings.* Donner l'heure au validateur sémantique, REJETÉ par mesure : il refusait « hier »
      et « vendredi prochain » demandés à raison (0 approuvé sur 16, contre 14). Mes mots
      d'explication à côté du format, REJETÉS : 9 sur 28, nommer la faute l'attire. Aucune
      réparation automatique de l'année : ce serait inventer l'intention.
    - *Voisin.* Une date ET « une seule fois » était refusé comme deux façons de dire quand (8 plans
      sur 20) : c'est la même chose, accepté.
    - *Limite.* Une mauvaise année dans un événement d'agenda n'est vue que sur la carte à
      confirmer.
  - **La question d'un LOT d'actions de LIA ne disait pas lesquelles** : vingt fois « Action : Créer
    un rappel » (vrai tour de 20 h 30). Chaque ligne lit maintenant la carte déclarée de son
    opération (`cards/door.operation_line` : le titre, puis ses premiers faits), et ce dont les
    cartes avertissent (« Cette suppression est définitive. ») est dit une fois sous la liste. 144
    opérations concernées. Porté à 21 h 30 (ADR-410, amendement du 25/12), vérifié par un vrai
    tour à 21 h 33 : chaque ligne donne le texte et la date de son rappel.
  - **Un test rouge en parallèle et vert seul**, trouvé en rejouant la suite : deux tests
    laissaient derrière eux un service partagé construit sur un faux modèle
    (`test_item_filter.py`), et celui qui tombait gardait lui aussi le sien. Chacun rend
    maintenant le service tel qu'il l'a trouvé.
  - **Vu et NON corrigé, dit au propriétaire.** Un tour en mode « auto » a rendu du code au lieu
    d'une page : l'analyse avait nommé un domaine inexistant. Rejouée 40 fois, juste 40 fois ; zéro
    cas en domaine principal sur 236 analyses réelles en sept jours. Et vingt appels d'un même outil
    par minute et par personne : dans une boucle approuvée de cinquante actes, trente sont refusés
    avant d'agir, et le compte rendu le dit.
  - **Mutations** sur le code écrit après midi : 49 puis 30 mutants, neuf survivants, d'où sept cas
    de test et une condition redondante retirée ; puis 22 sur la ligne d'un lot, un survivant
    (une opération que personne n'a déclarée), d'où un cas de test.
  - **Contrôles rejoués sur le dépôt.** Suite unitaire entière en quatre parts, de 20 h 29 à 22 h
    10 : 19 383, 14 806, 15 620 et 52 794 verts (des dossiers comptés deux fois). Sept rouges sur
    la dernière : les cinq gardes qui attendent l'indexation git, et les deux cas d'un test minuté
    (`test_hung_test_watchdog_guard`), verts rejoués seuls, le poste étant chargé. Les tests
    `*_real_browser.py` demandent Chromium, absent de l'hôte : ils sont à la CI. Suite des agents
    sur Redis jetables : 1 063 verts. Intégration sur PostgreSQL et Redis jetables (espaces,
    pièces jointes, agents, rappels, relecture des PDF) : 752 verts. Web (blocs de code, pages,
    rendu des réponses) : 450 verts. MyPy strict : 5 553 fichiers. Complexité 208 (elle était à
    212), 22 cycles, dette MyPy, hygiène, contrats sémantiques, métriques, tableaux de bord,
    documentation, cartes, miroir et parité des six langues : dans leurs bases.
  - **Une seule configuration de créneaux mesurée**, celle du dev, relue à 20 h 28.
  - **Fichiers neufs du chantier, à INDEXER : 103** (remplace les listes précédentes).
    - `apps/api/alembic/versions/` (1) :
      `2026_12_24_0310-af3477b1ab03_document_extraction_slot.py`
    - `apps/api/scripts/rag_bench/` (6) : `measure_dataset_artefacts.py`,
      `measure_documents_dataset.py`, `measure_page_runs.py`, `measure_whole_documents.py`,
      `page_run_corpus.py`, `whole_documents_corpus.py`
    - `apps/api/src/domains/agents/documents/` (3) : `dataset_manifest.py`, `list_manifest.py`,
      `read_manifest.py`
    - `apps/api/src/domains/agents/interactive_page/` (2) : `page_data.py`, `run_said.py`
    - `apps/api/src/domains/agents/orchestration/` (2) : `plan_instant_check.py`,
      `validator_lines.py`
    - `apps/api/src/domains/agents/prompts/v1/` (7) : `document_dataset_lines.txt`,
      `document_dataset_repair_note.txt`, `document_dataset_transcription_prompt.txt`,
      `document_dataset_type_prompt.txt`, `document_generation_data_prompt.txt`,
      `interactive_page_data_prompt.txt`, `interactive_page_run_lines.txt`
    - `apps/api/src/domains/agents/services/` (1) : `found_documents.py`
    - `apps/api/src/domains/agents/services/planner/` (1) : `parameter_repairs.py`
    - `apps/api/src/domains/agents/tools/` (4) : `asked_documents.py`, `dataset_reading.py`,
      `documents_dataset_tools.py`, `source_material.py`
    - `apps/api/src/domains/document_generation/` (1) : `dataset_tables.py`
    - `apps/api/src/domains/interactive_pages/` (6) : `data_slot.py`, `figures.py`, `page_run.py`,
      `run_check.py`, `run_note.py`, `verdict.py`
    - `apps/api/src/domains/rag_spaces/` (3) : `coverage.py`, `document_listing.py`,
      `retrieved_context.py`
    - `apps/api/src/domains/rag_spaces/datasets/` (9) : `__init__.py`, `control.py`, `dataset.py`,
      `material.py`, `prompting.py`, `record_type.py`, `store.py`, `transcription.py`,
      `windows.py`
    - `apps/api/src/domains/shared/` (1) : `artefact_fields.py`
    - `apps/api/src/infrastructure/browser/` (2) : `framed_run.py`, `offline.py`
    - `apps/api/src/infrastructure/observability/` (1) : `metrics_interactive_pages.py`
    - `apps/api/tests/integration/domains/attachments/` (1) : `test_newest_generated_db.py`
    - `apps/api/tests/integration/domains/rag_spaces/` (2) : `test_document_listing.py`,
      `test_search_coverage.py`
    - `apps/api/tests/unit/domains/agents/documents/` (2) : `__init__.py`,
      `test_documents_family.py`
    - `apps/api/tests/unit/domains/agents/interactive_page/` (2) : `test_page_data.py`,
      `test_run_said.py`
    - `apps/api/tests/unit/domains/agents/orchestration/` (6) :
      `test_artefact_material_from_a_step.py`, `test_dataset_chain_plan.py`,
      `test_for_each_rules_are_satisfiable.py`, `test_for_each_whole_collection_read.py`,
      `test_loops_of_one_plan.py`, `test_plan_instant_check.py`
    - `apps/api/tests/unit/domains/agents/registry/` (1) :
      `test_descriptions_hold_no_whole_date_guard.py`
    - `apps/api/tests/unit/domains/agents/services/catalogue/` (1) :
      `test_closure_over_a_full_cap.py`
    - `apps/api/tests/unit/domains/agents/services/planner/` (1) : `test_parameter_repairs.py`
    - `apps/api/tests/unit/domains/agents/services/` (1) : `test_found_documents.py`
    - `apps/api/tests/unit/domains/agents/tools/` (3) : `test_dataset_reading.py`,
      `test_documents_dataset_tools.py`, `test_source_material.py`
    - `apps/api/tests/unit/domains/document_generation/` (2) : `test_dataset_tables.py`,
      `test_service_dataset.py`
    - `apps/api/tests/unit/domains/interactive_pages/` (6) : `test_data_slot.py`,
      `test_figures.py`, `test_page_run.py`, `test_run_check.py`, `test_run_note.py`,
      `test_verdict.py`
    - `apps/api/tests/unit/domains/llm_config/` (1) : `test_getting_started_slots.py`
    - `apps/api/tests/unit/domains/rag_spaces/datasets/` (8) : `__init__.py`, `test_control.py`,
      `test_dataset.py`, `test_material.py`, `test_prompting.py`, `test_record_type.py`,
      `test_transcription.py`, `test_windows.py`
    - `apps/api/tests/unit/domains/rag_spaces/` (3) : `test_coverage.py`,
      `test_retrieval_coverage.py`, `test_search_coverage_guard.py`
    - `apps/api/tests/unit/domains/shared/` (1) : `test_artefact_fields.py`
    - `apps/api/tests/unit/infrastructure/browser/` (3) : `test_framed_run.py`,
      `test_offline_runs.py`, `test_page_run_real_browser.py`
    - `apps/api/tests/unit/scripts/` (6) : `test_dataset_artefacts_measure.py`,
      `test_documents_dataset_measure.py`, `test_page_run_corpus.py`, `test_page_runs_measure.py`,
      `test_whole_documents_corpus.py`, `test_whole_documents_measure.py`
    - `docs/architecture/` (1) :
      `ADR-428-What-A-Set-Of-Documents-Gives-Is-Read-From-Whole-Documents.md`
    - `docs/superpowers/plans/` (1) : `2026-12-23-documents-entiers-plan.md`
    - `docs/technical/` (1) : `WHOLE_DOCUMENTS.md`
- 25/12/2026, 22 h 40 — **Derniers gestes, puis fin du chantier.**
  - `tools/validation_helpers.validate_date_format` retirée : plus rien ne l'appelait, et son message
    d'erreur montrait une date entière, ce que l'ADR-346 (b) interdit désormais.
  - Quatre anciens fichiers de tests portaient un prénom privé : remplacé par un prénom neutre
    (`test_draft_critique_batch.py`, `test_contact_order.py`, `test_contacts_listing_order.py`,
    `peer-connections.spec.ts`).
  - Contrôles rejoués après ces gestes : Black, Ruff, MyPy strict sur `agents/tools` (230 fichiers),
    107 tests, et l'API de dev, redémarrée à 22 h 34 avec toute la pile (pas par cette session),
    répond.
  - Copie de travail et journaux de banc supprimés ; les réponses de banc citées plus haut restent
    dans `apps/api/.tmp/whole-documents/`, hors de git.
  - **Reste à la main du propriétaire** : indexer les 103 fichiers neufs, les clés neuves des quatre
    `.env`, le commit, le déploiement, puis la relecture des PDF en production.
