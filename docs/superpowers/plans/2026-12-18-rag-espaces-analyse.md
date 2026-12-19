# RAG des espaces — analyse et décisions

> **Document de référence du chantier** (18/12/2026). Il dit POURQUOI et QUOI ; le plan d'exécution
> `2026-12-18-rag-espaces-plan.md` dit COMMENT et dans quel ordre. Les deux font foi ensemble. Une
> décision prise après cette date s'inscrit dans la section « Décisions ajoutées » du plan, qui prévaut.

---

## 1. Demande et arbitrages du propriétaire

- **Demande** (18/12) : la recherche dans les espaces de connaissances est-elle « basique » ? Faut-il un
  fournisseur Cohere (`embed-v5.0-pro`, `parse-v5.1`) ?
- **Arbitrages successifs** :
  1. Cohere **écarté** (« beaucoup d'efforts pour peu de gains théoriques ») ; le modèle d'embedding
     reste celui d'aujourd'hui.
  2. Un **reclassement** est demandé avec les fournisseurs déjà configurés ; « a priori seul JEV est
     pertinent ». JEV passe en 1.16 (chantier d'une autre session, non déployé au 18/12).
  3. « Toutes les simulations et tests » demandés avant un plan ; enveloppe de mesure accordée : 3 $.
  4. « OK avec tes recommandations » : le **plancher sur le verdict JEV est accepté** (seul cas où un
     verdict JEV écarte un passage) ; le **seuil cosinus reste à 0,62**.
  5. Dernière passe d'analyse systémique demandée avant tout code (faite, ce document en est le résultat).
  6. Formalisation demandée pour une exécution sûre sur la durée (le plan d'exécution).
  7. Au déploiement en production, l'agent lance lui-même toutes les mises à jour de données, pour que
     l'existant profite pleinement de ce qui a été livré (18/12, 21 h 49).
  8. Un seul déploiement, global, une fois tous les lots finalisés : en DEV d'abord, puis en production
     (18/12, 22 h 03).
  9. Le reclassement est livré avec deux interrupteurs, observation puis application, basculés depuis
     l'administration ; un compteur provisoire sur l'écran JEV dit « OK » après 7 jours ou quand le
     volume observé suffit (18/12, 22 h 16).
- **Non engagé** : le lot 6 (titre et section dans le texte vectorisé).

## 2. Le système aujourd'hui (code lu le 18/12)

- **Découpage** : `rag_spaces/processing.py::_split_into_passages`, `RecursiveCharacterTextSplitter`
  (1 000 caractères, recouvrement 200). Deux écrivains de passages, tous deux par
  `RAGChunkRepository.bulk_create_chunks` : `processing.py` (documents) et `system_indexer.py` (FAQ).
- **Recherche** : `rag_spaces/retrieval.py`. Les 15 plus proches (`limit × 3`) par cosinus, porte à
  0,62 sur le seul score sémantique, bonus lexical ≤ 0,05 normalisé par le meilleur score lexical du
  corpus, 5 passages gardés, 2 000 jetons au plus (ADR-242).
- **Route lexicale** : `rag_spaces/lexical.py` + `infrastructure/store/bm25_index.py`. Un index BM25
  **en mémoire**, par compte et par génération, reconstruit en lisant **tout** le corpus du compte
  quand une révision change (`rag_corpus_revisions`, déclencheurs de la migration `b25e4f6a0d93`).
- **Étiquette lue par le modèle** : `prompts/v1/rag_context_format.txt` — espace et nom de fichier.
  Pour un mail, le nom est le sujet : deux messages d'un même fil s'y lisent pareil.
- **Lecture des PDF** : `document_ocr/pages.py::pdf_pages` et `rag_spaces/extraction.py::extract_text_pdf`
  appellent `page.get_text()` ; un tableau y sort une cellule par ligne.
- **Porte JEV** : `infrastructure/llm/jev_runtime.py::choose_many_with_jev` — un état, plusieurs
  questions, **une** requête, **une** facture, plafonds vérifiés avant (`enforce_usage_limit` lève).

## 3. Faits de production (lecture seule, 18/12/2026, agrégats seulement)

| Fait | Valeur |
|---|---|
| Passages | 45 308, dont 92 % issus de fils de mail (un fil ≈ 15 passages) |
| Recherches en 7 jours | 120 ; **41 % au-delà de 5 s, 30 % au-delà de 10 s** |
| Cause de la lenteur | l'index lexical en mémoire est reconstruit : **43 constructions pour 58 réutilisations** en 7 jours (compteurs `memory_bm25_cache_*`). Chronologies croisées : 17/17 recherches lentes au premier usage d'un worker, 5/5 juste après une publication de document, 0/35 au-delà de la 4e recherche suivante. À froid 10-12 s, à chaud 0,6-1 s |
| Mémoire | ~240 Mo par index tenu (mesure dev à la taille de la prod) ; 3 tenus au 18/12 |
| Saturation | dans 70 % des recherches, les 15 candidats dépassent tous 0,62 |
| Passages de mail sans date ni expéditeur dans leur texte | 93 % (38 779 / 41 502) |
| En-têtes de message (`## <instant ISO> <expéditeur>`) | 2 727 passages sur 41 591 ; **chaque** passage de mail en a un avant lui (médiane 7 passages en arrière, p95 19, maximum 77) ; 9 passages de mail portent un autre titre Markdown |
| PDF | 56 fichiers, 339 pages natives dont **97 avec un tableau plausible** (160 tableaux), 155 pages scannées (toutes lues) |
| Démarrage de l'API | `start_period` 180 s ; un démarrage avec migration a pris 2 min 22 s sur le Pi (mesure du 25/10, `test_api_boot_budget_guard.py`) |

## 4. Le banc de mesure

- **Corpus** : la documentation publique du dépôt au dernier commit (37 852 passages, mêmes découpage et
  embeddings que les espaces). **Questions** : 314 écrites par un modèle à partir d'un passage chacune
  (contenu, et « ancrées » quand elles nomment leur document), 60 sur identifiants rares, 60 messages
  hors sujet écrits à la main ; moitiés calibration et validation. **Corpus neuf** écrit après avoir
  figé la lecture : les guides publics en six langues, 125 questions.
- **Juges** : deux modèles de familles différentes, note la plus basse gardée.
- **Dépense** : 2,83 $ sur 3 $ (embeddings 1,32 ; JEV 1,04 au tarif du catalogue ; modèles 0,47).
- **Où sont les données** : `apps/api/.tmp/rag-bench/` (hors git) et la sauvegarde hors dépôt
  `LIA-sauvegardes/2026-12-18_cohere-rag-analyse/` (vecteurs payés, scripts de mesure de production).
  Lignes JEV : `apps/api/.tmp/jev-practices/rows/rerank.jsonl` ; expérience :
  `apps/api/scripts/jev_practices/experiments/rerank.py`.

## 5. Résultats mesurés

**Ordre livré** (validation) : bon passage premier 48,0 %, dans les cinq 70,4 %. L'effet de taille est
la vraie limite : bon passage dans les cinq 96 % sur 356 passages, 68 % sur 37 852 ; passages hors
sujet injectés 0,38 → 1,80 par message.

**Reclassement par JEV 1.16, une requête pour tous les candidats** (deux conditions par passage,
`answers` et `useful`, tri par leur somme puis par rang cosinus) :

| Candidats | Bon passage premier | Dans les cinq |
|---|---|---|
| Ordre livré | 48,0 % | 70,4 % |
| 15 plus proches | 65,6 % | 80,8 % |
| 15 plus proches + 10 lexicaux | **69,6 %** | **84,8 %** |
| Corpus neuf, 6 langues, 3 tirages (+ lexicaux) | 72,0-74,4 % | 92,0 % |

- **Réponses écrites** à partir des cinq passages (168 questions, deux juges d'accord) : exactes
  57,1 % → 68,5 %, fausses 8,3 % → 3,0 %. Mesuré avec une requête par couple ; la forme groupée classe
  aussi bien (bon passage premier 65,6-69,6 % contre 67,2-68,8 % par couple), ses réponses écrites
  n'ont pas été rejouées.
- **Plancher sur `useful`** : un message hors sujet reçoit 0,59 passage à 0,30 et 0,24 à 0,50 (ordre
  livré : 2,07) ; aucun bon passage retiré de 0,20 à 0,50 sur 323 questions ; le `useful` le plus bas
  d'un bon passage transmis vaut 0,55, le suivant 0,85. Sans plancher, un candidat lexical (sans porte
  sémantique) fait recevoir cinq passages à tout message hors sujet.
- **Stabilité** (3 tirages) : `useful` bouge de 0,023 en moyenne (p95 0,11, maximum 0,34) ; 2,8 % des
  passages changent de côté d'un plancher ; même premier passage sur 96,8 % des questions.
- **Coût et délai** : 7 000 à 11 400 jetons par requête (≈ 0,0005 $) ; médiane 171-197 ms, p95
  258-393 ms depuis le poste de dev.

**Route lexicale en base** (PostgreSQL jetable, même extension que la production) :

- Colonne `tsvector` remplie par le découpeur de l'application (l'analyseur de PostgreSQL perd les
  identifiants : 25 % contre 47 %) ; index GIN 16 Mo pour 37 852 passages.
- Remplissage de 37 852 passages : 34 s sur le poste ; l'index vectoriel ne grossit pas (294 Mo avant et
  après ; explication probable, non vérifiée dans le code de pgvector : la nouvelle version d'une ligne
  rejoint l'élément de son vecteur inchangé) ; la recherche sémantique rend les mêmes quinze dans 199 cas
  sur 200 (197 après VACUUM, qui prend 1 s).
- Requêtes : un comptage plafonné par mot (0,03 à 8 ms selon le mot, en plan générique comme en plan
  sur mesure), puis un classement (< 1 ms). **La forme « une seule requête avec les mots joints » prend
  plus d'une seconde par question** : interdite.
- Qualité, formule livrée (cosinus + 0,05 × score lexical normalisé), sur 400, 1 500, 5 000 et 37 852
  passages, trois sortes de questions, premier et cinq premiers : la coupure « mots présents dans au plus
  5 % du périmètre, au moins 50 passages » est égale ou meilleure que le BM25 livré dans 23 cas sur 24
  (identifiants à 37 852 passages : premier 36,7 % contre 30,0 %) ; une baisse : identifiants à 5 000
  passages, premier 4/9 contre 5/9 (une question).
- Comme candidats proposés à JEV (dix meilleurs lexicaux ∪ quinze plus proches), bon passage présent :
  contenu 87,8 % contre 86,9 % avec le BM25, identifiants 81,7 % contre 70,0 %, ancrées 72,7 % contre
  74,0 %. Seul, le top 10 lexical en base trouve un peu moins de bonnes réponses « de contenu » (46,4 %
  contre 49,4 %) et plus d'identifiants (60,0 % contre 46,7 %).
- Le plancher de 50 est neutre là où il a été mesuré (400 passages : mêmes chiffres qu'avec 5 % seuls) ;
  il évite un plafond de 2 sur un compte de 40 passages (raisonné, non mesuré).

**Provenance** (24 cas fictifs, deux familles de modèles) : « quelle est la valeur en vigueur » et
« qui m'a écrit » passent de 1/48 bonnes réponses avec l'étiquette d'aujourd'hui à **48/48** avec la
ligne `Message sent <instant> by <expéditeur>` sous la source.

**Tableaux PDF** (`page.find_tables()`, PyMuPDF 1.28.2) : tableau à traits 0 → 100 % des lignes
reconstituées ; aucun faux positif sur cadre, deux colonnes, formulaire ; **tableau sans traits non
détecté** (limite dite) ; mots conservés sur 92 des 97 pages réelles ; **100 ms même sur une page de
texte sans tableau** ; la bibliothèque imprime une ligne sur la sortie standard au premier appel.

**Retirés par la mesure** : plafond de passages par document (aucun gain), lecture en trois bandes
(perd le gain), seuil 0,66 (−7 points sur un petit corpus), changement de modèle d'embedding.

## 6. Décisions par lot

### Lot 1a — recherche lexicale en base

- **Où** : une colonne `lexemes tsvector` nullable sur `rag_chunks`, index GIN, et un index partiel
  sur `id WHERE lexemes IS NULL` (trouver les passages à remplir sans parcourir la table).
  *Écartés* : table à part (jointure, et un deuxième écrivain à tenir à jour au déplacement d'un
  document) ; index calculé en SQL (deuxième découpage, perd identifiants et chinois).
- **Écriture** : une seule porte, `bulk_create_chunks`, calcule les mots (dans un thread) pour chaque
  passage créé. Un passage sans mot reçoit un `tsvector` vide, jamais NULL.
- **Remplissage de l'existant** : une troisième moitié de la tâche de maintenance des espaces
  (`rag_maintenance_tick`, un seul worker, toutes les 120 s, première passe au démarrage), par lots de
  500, 30 s au plus par passe. *Écartés* : la migration (toutes les migrations tournent dans une seule
  transaction : verrou exclusif tenu le temps du remplissage) et le démarrage (le budget de 180 s serait
  dépassé : déploiement en échec). Pendant le remplissage (quelques minutes après le déploiement), la
  route lexicale ne voit que les passages remplis : le bonus est partiel, jamais une erreur.
- **Lecture** : dans **le même instantané** que la recherche sémantique (plus besoin de révision pour
  la cohérence), sous un point de sauvegarde : une panne lexicale garde les résultats sémantiques.
  Périmètre identique : compte (ou système), espaces, modèle ; la dimension n'est ajoutée que lorsqu'un
  même nom de modèle porte deux générations dans le périmètre (le prédicat `vector_dims` relit chaque
  vecteur de 6 Ko).
- **Calcul** : N = passages remplis du périmètre ; plafond = max(⌈5 % de N⌉, 50) ; un mot présent dans
  1 à plafond passages est rare, poids `ln((N − df + 0,5)/(df + 0,5) + 1)` ; score d'un passage = somme
  des poids de ses mots rares ; bonus = score / meilleur score du périmètre (même sémantique qu'avant).
- **Retiré dans le même lot** (code mort sinon) : l'index en mémoire et son paquet
  `infrastructure/store`, la dépendance `rank-bm25`, le réglage `MEMORY_BM25_CACHE_MAX_USERS`, les trois
  métriques et leurs deux panneaux. La table `rag_corpus_revisions`, ses déclencheurs et son modèle sont
  retirés au lot 1b, à part pour garder chaque lot relisable ; les deux partent dans le même déploiement
  (arbitrage 8).
- **Le réglage `RAG_SPACES_BM25_BONUS_WEIGHT` garde son nom** : il règle toujours le poids du bonus
  lexical ; le renommer imposerait de toucher quatre fichiers `.env` vivants pour rien.

### Lot 1b — retrait de la table des révisions

Dans le même déploiement que le 1a (arbitrage 8) : migration qui retire les déclencheurs, la fonction,
la table ; retrait du modèle, du classement RGPD, de l'assistant de tests `database_contracts.py` et de
ses deux appels dans `conftest.py`, et du test de la migration. Un retour arrière après le déploiement
passe par la descente des migrations (celle du 1b recrée la table et ses déclencheurs) avant de remettre
l'image précédente, comme pour toute migration.

### Lot 2 — date et expéditeur d'un passage de mail

- Déduits **à la lecture**, des passages stockés (aucune migration, effet immédiat sur l'existant) :
  la date et l'expéditeur du message auquel appartient le **premier caractère** du passage. L'en-tête
  est reconnu par sa forme stricte (`mail_render._render_message`) dans les documents de type `mail`
  seulement ; on remonte au plus 100 passages (maximum mesuré : 77).
- Ligne ajoutée sous la source, en anglais technique, l'instant tel que le fil le stocke (UTC, ISO
  8601) : la forme mesurée 48/48. L'outil `search_user_documents_tool` publie les mêmes champs (le mode
  ReAct sait ce que sait le pipeline). L'aide à la rédaction (`writing/research.py`) n'est pas touchée.
- Un corps de message qui imite une ligne d'en-tête est lu comme un en-tête : même confiance que le
  passage lui-même (contenu non fiable, ADR-262).

### Lot 3 — reclassement par JEV

- **Deux usages, deux interrupteurs** (arbitrage 9), tous deux livrés éteints dans le déploiement
  global, la même requête et la même lecture :
  - **observation** (`passage_rerank_observation`) : lancée en arrière-plan après la recherche, la
    personne n'attend pas ; chaque verdict est comparé à l'ordre livré (statistiques d'accord
    existantes) ; comptabilité hors tour propre, attribuée à la personne ;
  - **application** (`passage_rerank`) : appel en ligne, ordre JEV avec plancher, retour à l'ordre livré
    sur tout échec, délai dépassé ou plafond atteint ; prioritaire si les deux sont allumés.
- **La requête** : **une seule** pour tous les candidats (15 plus proches admis + 10 meilleurs
  lexicaux, 25 au plus, textes identiques demandés une fois), deux conditions par passage avec la
  formulation mesurée.
- **Plancher par défaut 0,30** sur `useful` (porte de type `PROBABILITY`, réglable de 0 à 1 depuis
  l'administration) : 0,55 est le plus bas mesuré d'un bon passage, à plus que le mouvement entre tirages.
- **Le compteur de l'écran JEV** (provisoire) : sous l'usage d'observation, « jour n sur 7 · n
  recherches sur 120 », puis « OK » après 7 jours depuis la première observation ou dès 120 recherches
  observées (le volume de 7 jours mesuré le 18/12). Compter depuis la première observation, et non
  depuis l'interrupteur : sept jours sans observation ne disent pas « OK ». Alors l'agent présente le
  compte rendu de décision ; le propriétaire bascule depuis l'administration, sans redéploiement ;
  l'observation et son compteur sont retirés à la version suivante.
- **Conditions** : JEV 1.16 actif en dev (seuils lus sur 1.16 seulement ; il part en production avec le
  déploiement global) ; lot 1a fini ; banc de requalification rejouable (lot 5a). Mode système (FAQ)
  hors reclassement.

### Lot 4 — tableaux des PDF

- Une lecture de page commune aux deux lecteurs : un tableau plausible (≥ 2 lignes, ≥ 2 colonnes,
  ≥ 50 % de cellules remplies) est réécrit en Markdown à sa place ; si un mot de la page manque, la page
  se lit comme avant ; détection lancée seulement si la page porte assez de tracés pour un tableau.
- Les PDF déjà indexés sont relus après le déploiement, par l'agent (arbitrage 7) : seulement les PDF
  natifs dont la lecture change, original présent. Ils sont remis en file par la transition existante
  `RAGJobsRepository.requeue_documents_for_reindex` ; la reprise existante les relit un par un, leurs
  passages échangés atomiquement, sans reconstruction de génération ni réembedding des fils de mail. La
  réindexation d'administration, elle, relirait tous les documents de tous les comptes. Un PDF déjà lu
  par OCR réutilise ses passages stockés et ne gagne rien (limite dite).

### Lot 5 — banc dans le dépôt

5a (prérequis du lot 3) : construction du corpus public, embeddings, couples question-passage, en scripts
du dépôt et tâches (les étapes payantes demandent un plafond). 5b (facultatif) : questions, juges,
réponses, provenance.

## 7. Choix de conception touchés

| ADR | Ce qui change | Ce qui est perdu |
|---|---|---|
| ADR-242 (fusion hybride) | la route lexicale passe en base ; application allumée, des candidats lexicaux entrent, admis par le plancher JEV et non par la porte sémantique | rien en 1a ; application allumée, « le lexical n'admet ni n'évince » ne vaut plus |
| ADR-325 (décisions JEV) | exception voulue par le propriétaire : un verdict JEV écarte un passage ; un même reclassement porte deux usages (observation puis application) et une fenêtre d'observation provisoire | plancher réglable à 0 depuis l'administration pour l'annuler ; l'observation est retirée après la décision |
| ADR-262 (libellé Gmail) | l'étiquette lue par le modèle porte l'expéditeur de chaque passage de mail | rien : le nom affiché reste le sujet ; rien n'est stocké, affiché ni journalisé en plus |
| ADR-400 (lecture des documents) | un tableau du calque texte est lu comme un tableau | rien |

## 8. Impacts

- **Back** : recherche, écriture des passages, maintenance, lecture des PDF, outil de recherche
  documentaire ; modules neufs `lexical_terms`, `lexical_fill`, `mail_provenance`, `jev_rerank`.
- **Base** : une colonne, deux index (≈ 16 Mo pour 40 000 passages) ; tas +~50 Mo de versions mortes
  après le remplissage, récupérées par l'autovacuum. Au 1b, une table et ses déclencheurs en moins.
- **Modèles et coûts** : aucun appel d'embedding en plus. Au 3, une requête JEV par recherche
  (≈ 0,0005 $, soit environ 0,25 $ par mois au volume actuel), clé de la plateforme, deux plafonds.
- **Front** : l'écran JEV de l'administration (deux lignes et le compteur d'observation, leurs clés ×
  six langues) ; la FAQ (six langues) pour les lots 1a, 2, 3 et 4. Aucun écran neuf.
- **Registres** : dépense JEV comptée et attribuée ; statistiques JEV existantes ; mémoire, journal,
  export et suppression de compte inchangés (la colonne est une donnée dérivée, hors export).
- **Exploitation** : trois séries de métriques et deux panneaux en moins ; durées par étape dans
  `rag_retrieval_complete` ; une dépendance en moins.

## 9. Risques et parades

| Risque | Parade |
|---|---|
| Requête lexicale mal formée (plus d'une seconde) | forme imposée (comptages par mot, puis classement) ; plan relu sur les données de dev |
| Prédicat de dimension qui relit les vecteurs | posé seulement quand un nom de modèle ne désigne pas la génération |
| Mot plus long que la limite de PostgreSQL | mots de plus de 100 caractères écartés |
| Remplissage lent ou interrompu | lots repris, borne de temps par passe ; une ligne non remplie n'apporte aucun mot, jamais une erreur |
| Panne de la route lexicale | point de sauvegarde ; les résultats sémantiques restent |
| JEV lent, en panne, plafond atteint | observation en arrière-plan ; application : ordre livré, délai de 2 s ; la levée de la porte au plafond est rattrapée |
| JEV écarte un bon passage | aucun perdu sur 323 questions ; observation avant d'appliquer ; plancher réglable |
| Seuils lus sur 1.16 seulement | lot 3 construit sur 1.16 actif en dev, déployé avec lui ; banc de requalification obligatoire |
| « OK » du compteur trompeur | compté depuis la première observation, jamais depuis l'interrupteur ; le compte rendu de décision lit les journaux et l'écran, le propriétaire décide |
| Vos mails ne ressemblent pas au corpus du banc | raison d'être de la phase d'observation |
| Faux tableau | filtre de plausibilité ; un mot manquant → texte brut |
| En-tête imité dans un corps de mail | même confiance que le passage ; dit dans l'ADR |
| Arbre partagé avec d'autres sessions | tête des migrations relue au moment d'écrire ; déplacements de modules en une opération |
| Déploiement global : beaucoup de changements à la fois, ceux d'autres sessions compris | répétition complète en dev (DG1), mises à jour de données chronométrées, conditions des autres chantiers lues avant ; retour arrière par descente des migrations |

## 10. Plan de test directeur (résumé ; le détail est dans chaque tâche du plan)

- **Unitaires** : découpeur et littéraux (tous les cas actuels + apostrophes, chinois, mots longs) ;
  fusion ; panne lexicale isolée ; ordre de la maintenance ; provenance par oracle (fils rendus, découpés
  par le vrai découpeur, comparés aux décalages du texte complet) ; lecture de page PDF sur six documents
  synthétiques ; lecteur pur du verdict JEV.
- **Intégration** (PostgreSQL réel, sur l'hôte) : isolation entre comptes, mot rare et mot courant,
  petit et grand périmètre, lignes non remplies, générations ambiguës, remplissage repris et concurrent,
  provenance sur un fil indexé, comptabilité JEV.
- **Bout en bout et mesures** : en dev, remplissage chronométré, tailles, plans d'exécution, durées par
  étape sur de vraies recherches ; parcours de l'écran JEV ; en production après chaque déploiement,
  lecture seule des compteurs.
- **Cas limites prioritaires** : question faite de mots courants ; recherche pendant le remplissage ;
  petit compte ; personne au plafond ; question en chinois ; espace en reconstruction ; document supprimé
  pendant la recherche ; annulation pendant l'appel JEV.

## 11. Ce qui n'est pas vérifié (et quand ce le sera)

- Durées sur le Pi : extrapolées du poste (rapport 2,7 mesuré sur le calcul) → répétées en dev (DG1),
  mesurées en production au déploiement global (DG2).
- Latence JEV depuis le Pi → mesurée pendant l'observation, après DG2.
- Ordre des candidats mélangé dans la requête JEV → mesuré au lot 3 (banc, T22).
- Hors sujet sur 29 messages seulement → l'observation le complète sur de vrais messages.
- Forme groupée lue sur la validation et le corpus neuf seulement (pas sur la calibration).

## 12. Sources

- Mémoire du chantier : `project_cohere_rag_opportunity_2026_12_18.md` (mémoire personnelle de la
  session d'origine ; ce document la remplace pour une autre session).
- Mesures JEV écrites aussi dans `.claude/skills/lia-jev/reference/measured.md` (ligne « Does a passage
  answer a question ») et `apps/api/.tmp/jev-practices/JOURNAL.md`.
