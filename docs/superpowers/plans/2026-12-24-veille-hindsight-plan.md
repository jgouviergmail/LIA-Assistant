# Veille Hindsight — six chantiers : conception et plan d'exécution

> **Pour l'agent qui exécute :** exécuter le lot que le propriétaire a engagé, tâche par tâche,
> INLINE — jamais de sous-agent (règle du propriétaire). Chaque tâche a une case `- [ ]` ; le
> **journal** en fin de document est la vérité de l'avancement : les lots 1 et 3 sont FAITS
> (25/12/2026), non commités, non déployés. Rien n'était codé quand ce document a été écrit
> (24/12/2026) : seules des lectures de code, des rejeux gratuits et deux mesures payées
> ont été faits, et chaque choix porte la mesure ou le fait de code qui le fonde. Si tu reprends
> ce chantier dans une autre session, lis d'abord la section **Reprendre**.

**But :** tirer de la veille du 23/12/2026 sur `hindsightai/hindsight` (commit `78034bca`, v1.4.1,
licence MIT) les améliorations que le code et les mesures justifient pour LIA, chacune de taille
raisonnable et appuyée sur une porte existante.

**Origine :** deux comptes rendus remis le 23/12, 0,90 € de mesures payées sur 1,25 € validés.
Décision du propriétaire le 23/12 à 19 h 51 (« ensuite tu prépareras tous les chantiers
identifiés »), signal le 24/12 à 17 h 18 (« les sessions RAG ont fini, prépare les chantiers »).

**Décision du propriétaire, 24/12 à 18 h 19 :** « je pense que seuls 1 et 3 sont vraiment
utiles ». Les lots 1 et 3 sont RETENUS (engagés à 18 h 58, faits le 25/12) ; les lots 2, 4, 5 et 6 ne le sont
pas. Leurs sections restent ici pour mémoire, avec ce qui a été mesuré : ne pas les reproposer
sans fait nouveau.

**Relecture à froid du 24/12 au soir** (sur sa question « es-tu sincèrement convaincu ? »). Elle
a changé le lot 1 : il était mesuré pour une recherche de 5 passages, alors que l'outil de
documents en demande 10. La règle est réécrite ci-dessous et le gain mesuré à cette limite est
plus grand. Elle a précisé le lot 3 (une seule lecture par ligne, une réponse vide qui dit
pourquoi) et levé un doute (les apostrophes).

**Outils et résultats des mesures (hors dépôt) :**
`C:\Users\jgouv\LIA-sauvegardes\2026-12-23_veille-hindsight\` (`outils\`, `resultats\`) ; copie de
travail des lignes payées dans `apps/api/.tmp/hindsight-study/` (ignorée par git).

---

## 1. Vue d'ensemble

| Lot | État | Ce que la personne y gagne | Ce qui est mesuré | Durée dérivée |
|---|---|---|---|---|
| 1. Espaces : tout le lot admis jugé, et des candidats par document | FAIT le 25/12 | le bon passage est trouvé plus souvent, surtout quand la question nomme son document | à 10 passages demandés, le bon passage est parmi ceux que la requête juge pour 82,1 % des questions aujourd'hui, 89,6 % avec le lot | ≈ 3 h 50 |
| 3. Chercher par tous les mots | FAIT le 24/12 | deux mots d'un souvenir retrouvent le message, même s'ils ne se suivent pas | aujourd'hui, deux mots d'un même message ne trouvent rien dans 81 à 87 % des cas | ≈ 3 h 25 |
| 2. L'ancien état d'un fait de vie | non retenu | LIA sait encore où la personne travaillait ou vivait avant | ancien état perdu dans 24 réponses sur 66 quand le message le tait | — |
| 4. Ce que LIA change dans la mémoire se voit et se défait | non retenu | un fait remplacé ou retiré à tort se voit et se rétablit | volume réel non mesuré | — |
| 5. Mesurer les gels de la boucle d'événements | non retenu | un gel laisse une trace | aucune mesure à l'exécution | — |
| 6. Le modèle d'embedding de chaque magasin de vecteurs | non retenu | un changement de modèle ne rend plus les souvenirs introuvables en silence | quatre magasins sans marqueur | — |

## 2. Ce qui a été revérifié le 24/12 (le dépôt a bougé depuis les mesures)

- **Recherche des espaces.** `rag_spaces/retrieval.py` a reçu la couverture (`coverage.py`), la
  lecture cohérente partagée (`read_consistently`, `Snapshot`) et la règle `unasked` (T26) ;
  `rag_spaces/document_listing.py` classe les documents par meilleur passage (agrégat exact, 0,9
  à 1,5 s : à la demande, jamais à chaque recherche). `retrieval.py` : 564 lignes logiques sur
  600, `repository.py` 565 : tout code neuf va dans un module neuf.
- **La session « RAG des espaces » est ACTIVE** : le 24/12 à 18 h 25 elle a annoncé écrire dans
  `rag_spaces/jev_rerank.py` et dans `retrieval._ranked`, les fonctions mêmes du lot 1. Le constat
  ci-dessous lui a été transmis à 18 h 32. Ce qu'elle dit avoir changé ce soir-là (son message de
  18 h 50 ; non commité, non déployé, à relire dans le code) : dans une recherche DEMANDÉE, les
  passages admis que la requête n'a pas lus suivent désormais ceux que JEV a classés, dans l'ordre
  livré, au lieu de n'être jamais servis ; le rang d'un passage admis ne dépasse plus
  `LEXICAL_RANK_BASE`. `_asked`, qui décide de ce qui est jugé, n'a pas changé : ces passages
  arrivent après quinze autres au moins, donc hors d'une réponse de 10, et le constat du lot 1
  tient. Les deux règles se complètent : quand la requête du lot 1 doit maigrir pour tenir, ce
  qu'elle ne lit pas suit, au lieu de disparaître.
- **Mes lignes payées du 23/12 rejouées sous la lecture exacte du produit** (gratuit) : seuil
  d'admission 0,62 appliqué, les deux lectures de `read_rerank` (ajouté d'office, demandé). Les
  chiffres « dans les cinq » sont IDENTIQUES à ceux du 23/12. Outil : `outils\p2_product_exact.py`.
- **D'où vient le gain des candidats par document** (même rejeu) : le bon passage n'entre que par
  cette route pour 8 questions qui nomment leur document (similarité 0,660 à 0,717, toutes
  au-dessus du seuil et du plancher JEV) et 3 questions de contenu. Ce sont des passages que le
  seuil ADMET et que la taille du lot laissait dehors.
- **Les deux meilleurs documents se lisent parmi les passages déjà trouvés** (gratuit) : pour 336
  listes sur 352 ; les 16 autres sont des messages hors sujet. Aucun agrégat n'est nécessaire.
  Outil : `outils\p2_best_docs_equiv.py`.
- **Ce qu'UNE requête juge, selon la limite de la recherche** (gratuit, soir du 24/12 ; modèle du
  code : lot de `3 × limite`, seuil, ordre livré avec son bonus lexical, 10 meilleurs lexicaux
  hors lot, requête de 25 textes ; il reproduit à l'unité près les listes jugées le 23/12). Sur
  374 questions avec réponse : 314 ont leur bon passage parmi les jugés à la limite 5, 307 à la
  limite 10. Demander plus fait juger le bon passage moins souvent : à 10, la requête ne juge que
  15 à 25 des 30 passages admis. Tout le lot jugé : 323. Outil :
  `outils\p2_shapes_product_rule.py`.
- **La forme « 2 documents × 5 passages » relue sur deux moitiés séparées** (même outil) : un
  troisième document n'ajoute rien, sur aucune moitié ; 8 passages par document au lieu de 5
  ajoutent 2 questions sur la moitié de calibration et aucune sur la moitié tenue à l'écart.
- **La lecture SQL des candidats par document**, mesurée sur le dev sur ses deux plus gros
  documents (810 passages) : 5 ms à chaud, 171 ms à froid. Un document y fait 2 passages en
  médiane, 8 au 90ᵉ centile.
- **Prompt d'extraction** : inchangé depuis le 22/12 à 02 h 17 ; les deux ancres de la formulation
  candidate du lot 2 s'y trouvent chacune une fois.
- **Recherche par mots** : cinq lecteurs de `core/sql_search.containing`, plus un sixième appel
  qui doit RESTER littéral (`memories/repository._mentions`) ; côté web, cinq endroits surlignent
  ou filtrent avec la demande entière (`findNormalizedMatches`). Mesuré sur le dev : `unaccent`
  lit déjà l'apostrophe typographique comme celle du clavier, et le trait d'union insécable comme
  l'autre ; lire tous les mots en UN pli par ligne (`ILIKE ALL`) est juste (jokers littéraux,
  deux colonnes lues comme un texte) et plus rapide qu'une condition par mot.
- **Mémoire, boucle, embeddings** : faits de code des lots 2, 4, 5 et 6, dans leurs sections.
- **Tête Alembic** : `caacf5a43f26` (tables du résident, 24/12). Aucun des deux lots retenus ne
  demande de migration.
- **Plans voisins** : dans `2026-12-18-rag-espaces-plan.md`, T24 (retrait de l'observation
  provisoire) reste à faire et touche `jev_rerank.py`, comme le lot 1 ; dans
  `2026-12-23-documents-entiers-plan.md`, les lots 6 et 7 ne sont pas cochés.

## 3. Contraintes globales

Celles du dépôt (`CLAUDE.md`, règles de zone) et du propriétaire, recopiées dans
`2026-12-18-rag-espaces-plan.md`, section « Contraintes globales » : elles valent ici mot pour mot.
Rappel de celles qui pèsent sur ces lots :

- Inline, sans sous-agent. Aucune action git. Arbre de travail de `main`, sans commit ; tenir la
  liste des fichiers neufs à indexer. La production tourne l'arbre de travail : ne rien laisser
  d'inachevé à la fin d'une séance.
- TDD (rouge, code, vert) ; revue adversariale à froid de chaque fichier en fin de lot ; mutations
  en mémoire, jamais dans l'arbre, ligne de base verte AVANT.
- Mesure payante : dire les modèles, le raisonnement et les budgets des créneaux, annoncer le
  budget, attendre l'accord. Jamais raisonner sur un modèle nommé.
- Production : lecture seule, agrégats, toute sonde jouée d'abord sur le dev, sur accord.
- Le dev est partagé et rechargé à chaud : grouper les écritures de `apps/api/src` d'un même
  changement dans la même minute ; s'annoncer aux sessions actives avant un banc.
- Un ADR suit le skill `lia-adr`, les six langues `lia-i18n`, un outil d'agent `lia-agent-tool`,
  une décision JEV `lia-jev`.
- Aucun observateur : tests en amont, usage direct, analyse après coup (règle du 23/12).

## 4. Décisions

| # | Lot | Décision | État |
|---|---|---|---|
| D1 | tous | quels lots retenir | PRISE le 24/12 à 18 h 19 : 1 et 3 |
| D2 | 1 | budget de T1.0 et de la relecture payée aux deux limites | PRISE le 24/12 à 18 h 58 : plafond 1,25 € accordé (≈ 1,0 € prévu) |
| D3 | 1 | le lot revient sur une décision de la session RAG (R-T19c : la requête ne juge pas les passages admis au-delà d'une place), et cette session écrit en ce moment dans les mêmes fonctions | PRISE le 24/12 à 18 h 58 (« vois avec elle qui est le plus pertinent ») : la session RAG recommande que cette session fasse le lot en entier ; ses fichiers sont libres depuis 19 h 30, elle laisse une note de reprise à la ligne T26 de son journal et relira le lot à froid |
| D4 | 3 | engager le lot ; il n'a ni budget ni migration | PRISE le 24/12 à 18 h 58 : engagé. Deux tours réels accordés le 25/12 à 11 h 37 (≈ 0,03 €), joués à 11 h 47 pour 0,0193 € |
| D5 | 1 | deux comptes de plus dans les journaux d'une recherche (prévus sous les noms `document_kept` et `fitted_out`) | PRISE le 25/12 à 19 h 53 (« ok ») : `no_room` sur `rag_rerank_completed`, `document_candidates_returned` sur `rag_retrieval_complete` |

Choix de conception touchés, à savoir avant de dire oui : le lot 1 amende ADR-242 et ADR-325 ; le
lot 3 amende ADR-417 (ce que « contient » veut dire).

---

## Lot 1 — Espaces : tout le lot admis jugé, et des candidats par document

### Enjeu mesuré

Banc gelé du dépôt (`scripts/rag_bench`, documentation publique, 37 852 passages). Deux mesures
qui ne disent pas la même chose, et il faut les deux.

**Ce qu'UNE requête juge** (rejeu gratuit du 24/12, 374 questions avec réponse, les deux moitiés
du banc) : part des questions dont le bon passage est parmi les passages jugés.

| | Recherche de 5 passages | Recherche de 10 passages |
|---|---|---|
| Aujourd'hui | 314 (84,0 %), 23 passages jugés | 307 (82,1 %), 24 passages jugés |
| Tout le lot admis jugé | 314, inchangé (le lot de 15 l'est déjà) | 323 (86,4 %), 36 passages |
| + candidats par document (2 × 5) | 328 (87,7 %), 32 passages | 335 (89,6 %), 44 passages |

Par genre de question, à 10 passages : celles qui nomment leur document 55 → 61 → 72 sur 77 ;
celles de contenu 203 → 213 → 214 sur 237 ; identifiants exacts 49 sur 60, inchangé. Sur le
corpus neuf en six langues (125 questions) : 116 → 119 à 5 passages ; 119 → 119 → 121 à 10.

L'outil de documents demande 10 passages (`documents_tools`, borne 10) ; en production le 23/12,
17 recherches sur 22 venaient de lui (journal du plan RAG). C'est donc la colonne de droite qui
décrit l'usage, et c'est elle que mes mesures du 23/12 ne couvraient pas.

**Ce qui est SERVI** (payé le 23/12, `jev-1.16.0`, plancher 0,30, 931 requêtes, 0,58 €, à la
forme d'une recherche de 5 passages seulement ; relu sous la règle du produit le 24/12) : bon
passage servi dans les cinq, questions qui nomment leur document 74,4 → 93,0 % (43 questions
tenues à l'écart), toutes questions 83,8 → 87,4 % (198), corpus neuf 92,8 → 95,2 % ; questions de
contenu 86,4 → 85,6 % (une question sur 125 sort des cinq, reste dans les dix) ; message hors
sujet 0,83 → 0,90 passage servi d'office. À 48 candidats (lot de 25 + lexicaux + 15 par
document) : 88,9 % dans les cinq, 0,00089 € et 269 ms contre 0,00045 € et 210 ms.

**Limites.** Un seul genre de corpus (documentation technique et ses guides) ; la part des
questions réelles qui nomment leur document n'est pas mesurée ; « jugé » n'est pas « servi », et
JEV n'a pas été redemandé à la forme d'une recherche de 10 passages. T1.0 et T1.8 lèvent ces
trois points avant et après le code.

### Règle

*Telle que construite (l'ordre des points 2 et 3 a été inversé à la mesure le 24/12 à 23 h 20,
voir le journal).* Quand un reclassement demande (`rerank_offer.reranking_asks`), la requête
juge, dans cet ordre de places :

1. les 15 premiers passages admis de l'ordre livré, puis les meilleurs lexicaux du périmètre que
   la recherche n'a pas admis (`RAG_LEXICAL_CANDIDATES`, 10) ;
2. pour chacun des `RAG_DOCUMENT_CANDIDATE_DOCUMENTS` (2) premiers documents des passages admis
   (ordre de similarité), ses `RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT` (5) passages les plus proches
   de la question que la recherche ne tient pas encore ;
3. le reste des passages ADMIS du lot, dans l'ordre livré.

Quatre invariants, chacun avec son test :

- **Un passage, une place, un statut.** Un passage venu par deux routes est demandé une fois. Son
  sort au plancher suit son STATUT, jamais la route : admis (dans le lot, au-dessus du seuil), il
  n'est jamais retiré d'une recherche demandée ; non admis (lexical ou par document hors lot), il
  n'entre que par le plancher, dans les deux lectures.
- **Demander plus ne fait jamais juger moins**, tant qu'une requête tient tous les textes : tout
  passage offert y a sa place. Dans une écriture dense (environ 35 passages de 1 000 caractères
  japonais), une recherche de 10 peut laisser le reste de son lot, jamais les 15 plus proches ni
  les candidats lexicaux.
- **La requête est bornée.** Par `JEV_PASSAGE_RERANK_MAX_PASSAGES` (25 → 60 : la plus grande forme
  des appelants d'aujourd'hui est 30 + 10 + 10) et par les deux contextes du fournisseur. Ce qui
  ne tient pas part par la fin : le reste des admis en remontant, puis les candidats par
  document ; un texte trop long pour la requête laisse sa place au suivant.
- **Tout échec sert l'ordre livré**, comme aujourd'hui ; rien n'est lu pour les espaces système
  ni quand aucun usage de reclassement n'est allumé.

Aucun passage admis → aucun document → aucune lecture de plus. Plusieurs générations : 10
candidats par document en tout, chaque génération à son tour (`rerank_offer.merged`).

### Conception

- **Module neuf `rag_spaces/document_candidates.py`** : `best_documents(candidates, keep)` (pur)
  et `nearest_in_documents(...)` (une lecture SQL par génération dans l'instantané : mêmes
  prédicats que `search_by_similarity`, `document_id = ANY(...)`, classement EXACT par la forme
  `distance + 0`, `row_number()` par document, passages déjà en place exclus).
- **`retrieval._read_generation`** appelle la lecture après la route lexicale et étiquette les
  candidats de fils de mail ; `_consistent_search` les compte dans `snapshot_sizes`.
- **Module neuf `rag_spaces/rerank_offer.py`** (ce que la recherche offre au reclassement, sorti
  de `retrieval.py`) : `reranking_asks`, `Beside`, `merged`, `candidates_of`, `ordered`.
- **`jev_rerank`** : `RerankCandidate` DÉCLARE sa route (`CandidateRoad`, sans défaut), jamais
  déduite d'un rang ; `rerank_request` donne les places et construit l'objet unique d'où sortent
  l'état, les questions et la lecture ; `read_rerank` lit le statut. La constante passe à 60.
- **La requête tient dans les deux contextes du fournisseur.** Le plan RAG a mesuré 25 passages de
  1 000 caractères à 25,4 k jetons estimés en japonais pour 32 k : au-delà, une requête dense
  serait refusée par `encode_decision_request` et la recherche retomberait en silence sur l'ordre
  livré. Le prédicat des deux contextes devient UNE fonction
  (`typesafe_client.fits_both_contexts`), lue par l'encodeur, par `jev_items.fitting_items` et
  par `rerank_request`. Compter coûte 12 à 18 ms pour la plus grande requête : la construction et
  l'encodage de tout le transport quittent la boucle d'événements.
- **Aucune lecture de la recherche ne charge le vecteur d'un passage** (`defer`, les trois
  lectures) : mesuré, c'était plus de la moitié de leur durée.
- **Journal** (D5, 25/12) : `no_room` sur `rag_rerank_completed` (les candidats que personne
  n'a jugés, la requête étant pleine) ; `document_candidates_returned` sur
  `rag_retrieval_complete` (les passages rendus que seule la lecture par document a apportés,
  comptés après la limite et le budget de texte : `rerank_offer.brought_by_documents`).

### Coût par déclencheur (ADR-414)

Une recherche reclassée : une lecture SQL de plus par génération, AUCUN appel fournisseur de
plus. La requête JEV unique grossit : ≈ 32 passages au lieu de ≈ 23 pour une recherche de 5
(0,00063 € contre 0,00045 €, +29 ms mesurés) ; ≈ 44 au lieu de ≈ 24 pour une recherche de 10,
soit environ le double (≈ 0,0009 € et ≈ +60 ms, d'après la liste de 48 candidats mesurée).
Reclassement éteint ou espaces système : rien ne change.

### Arbitrage et cas adverse

- Le lot revient sur R-T19c du plan RAG (« les rangs au-delà ne sont pas jugés »), qui gardait la
  requête à la forme mesurée le 18/12. Son coût est maintenant mesuré : 16 questions sur 374 à 10
  passages. Décision D3.
- Une question de contenu sur 125 sort des cinq servis (elle reste dans les dix) ; un message
  hors sujet reçoit 0,07 passage de plus.
- La requête double à 10 passages. À ce volume (22 recherches relevées en un jour) c'est moins
  d'un centime par jour ; ce serait à relire pour une instance à fort trafic.
- Lecture SQL à froid : 171 ms mesurés sur le dev pour deux documents de 810 passages en tout.
- Écartés par la mesure : un troisième document ; 8 passages par document ; élargir le lot à 40
  plus proches sans route par document ; mettre le titre dans le vecteur (tout revectoriser).

### Tâches

- [x] **T1.0 — Confirmation sur des corpus écrits après le gel (porte du lot ; D2).** *Passée le
  24/12 : à 10 passages la règle sert le bon passage pour 84 questions sur 90 contre 76, aucune
  perdue (journal).* Deux jeux,
  écrits à la main AVANT tout rejeu : (a) 40 questions qui nomment leur document, en six langues,
  sur des documents du banc jamais interrogés ; (b) 30 questions sur le corpus FICTIF de documents
  personnels du dépôt (`scripts/rag_bench/whole_documents_corpus.py` : factures, relevés, comptes
  rendus, fiches), formulées comme une personne nomme ses papiers. Rejeu gratuit aux deux limites,
  puis une passe JEV (≈ 280 requêtes, ≈ 0,17 €). Passe si, à 10 passages, la règle sert le bon
  passage pour au moins 5 questions de plus sur 70 et n'en perd pas plus d'une. Si aujourd'hui en
  sert déjà 63 ou plus, le jeu ne départage pas : écrire 20 questions plus dures avant de
  conclure. Échec : le lot s'arrête et le constat est rendu.
- [x] **T1.1 — Les documents à lire (pur).** `test_document_candidates.py` :
  `test_the_first_two_documents_of_the_admitted_passages_are_read`,
  `test_no_admitted_passage_reads_no_document`,
  `test_a_pool_within_one_document_reads_that_document_alone`.
- [x] **T1.2 — La lecture, sur vrai PostgreSQL** (hôte + testcontainers) : un autre compte jamais
  lu ; un espace en pause non plus ; une autre génération jamais comparée ; un passage déjà en
  place jamais offert deux fois ; cinq par document même quand l'index approché en rendrait
  moins ; égalités réglées par l'identifiant.
- [x] **T1.3 — Mesure de la lecture** sur le dev, à chaud et à froid, pour un document de 500
  passages ; projection sur l'hôte de production (2,7 fois plus lent). Au-delà de 50 ms au p95 à
  chaud : présenter la limite avant de continuer.
- [x] **T1.4 — Les places, le statut, la monotonie** (`test_jev_rerank.py`) : l'ordre des places
  de la règle ; un passage venu par deux routes demandé une fois ; un passage admis jamais retiré
  d'une recherche demandée, quelle que soit sa route ; un candidat non admis sous le plancher
  servi dans AUCUNE lecture ; PROPRIÉTÉ sur des lots tirés au hasard : la requête d'une limite
  plus grande contient celle d'une limite plus petite ; l'observation compare la même liste.
- [x] **T1.5 — La requête tient** : le prédicat unique (mêmes verdicts que l'encodeur sur ses cas
  existants) ; 44 passages de 1 000 caractères japonais perdent des candidats par la fin et
  gardent la forme d'aujourd'hui. Mesurer le comptage sur la boucle : au-delà
  de 10 ms sur le dev, le passer en `asyncio.to_thread`.
- [x] **T1.6 — Branchement** (`test_retrieval*.py`) : reclassement éteint → aucune lecture de
  plus et le même nombre de requêtes SQL ; espaces système jamais ; étiquette de mail sur un
  candidat par document ; couverture : `more_may_match` inchangé, `matched` compte aussi les
  candidats servis (corrigé le 25/12, voir le journal).
- [x] **T1.7 — Le banc dit ce que le produit fait** : `scripts/rag_bench/pairs.py` construit les
  listes de la règle aux deux limites (avec `best_documents` et un jumeau en mémoire de la
  lecture) ; `scripts/jev_practices/experiments/rerank.py` gagne les variantes correspondantes ;
  `requalify_readings.rerank_of` les lit.
- [x] **T1.8 — Relecture payée sur les listes exactes du produit, aux deux limites** (352
  questions, quatre listes, ≈ 1 400 requêtes, ≈ 0,85 € ; D2) : bon passage servi dans les cinq et
  dans les dix, la base redemandée dans la même demi-heure. Le plancher ne bouge pas : la paire
  version-seuils reste celle qualifiée (`jev_gates.py`). Si « servi » ne suit pas « jugé » à 10
  passages, le constat est rendu avant toute livraison.
- [x] **T1.9 — Preuve sur le dev** : un tour réel du compte de preuve (corpus fictif), application
  allumée EN PRÉVENANT les sessions actives, lecture de `rag_rerank_completed` et de la décision
  inscrite sur le run du tour ; interrupteurs remis.
- [x] **T1.10 — Documentation** : ADR-242 (amendement : une troisième source de candidats, le
  plancher pour seule porte d'un passage non admis), ADR-325 (amendement : toute la liste admise,
  la requête qui tient), deux lignes `ADR_INDEX.md`, `JEV_INTEGRATION.md`, `GUIDE_RAG_SPACES.md`,
  `HYBRID_SEARCH.md`, dossier de qualification, règle de zone `files-and-documents.md` +
  `task docs:sync-agents`, `measured.md` du skill `lia-jev`, et la décision R-T19c du plan RAG
  marquée remplacée. Aucune phrase de FAQ : rien de visible ne change, sinon de meilleurs passages.
- [x] **T1.11 — Portes, mutations en mémoire, revue à froid, journal.**

**À savoir :** ne rien écrire dans `jev_rerank.py` ni `retrieval.py` tant que la session RAG y
travaille ; T24 du plan RAG touche les mêmes fichiers.

---

## Lot 3 — Chercher par tous les mots

### Enjeu mesuré

Simulation gratuite sur l'historique des échanges du dev (agrégats, 23/12) : deux mots tirés d'un
même message de la personne, dans trois bandes de rareté. La lecture d'aujourd'hui (la demande
entière comme une suite littérale) ne trouve RIEN dans 210 cas sur 242, 206 sur 245, 195 sur 240.
« Tous les mots » rend 2, 3 ou 4 messages en médiane (10 à 14 au 90ᵉ centile) ; un seul mot en
rend 6 à 15. En production au 10/12 (fiche III du programme de veille) : l'outil de recherche
appelé 6 fois en 30 jours, les 3 dernières sans résultat. Et le paramètre de l'outil promet
autre chose que ce que le code fait : « Words the message contains » pour une sous-chaîne.

**Limites.** Un compte de dev ; l'usage du champ de recherche par la personne n'est pas compté ;
la raison des trois recherches vides de production n'est pas connue.

### Règle

Une recherche dans les mots de la personne ou de LIA trouve un texte quand CHACUN des mots de la
demande s'y trouve, dans n'importe quel ordre, sans égard à la casse ni aux accents, un mot
pouvant être dans un mot plus long. Un mot est une suite de caractères sans espace, la
ponctuation qui l'entoure mise de côté ; `c++`, `50%`, `rendez-vous` restent un mot. Une demande
sans espace (un mot, du chinois) se lit exactement comme aujourd'hui. Tout ce qu'une recherche
trouvait hier, elle le trouve encore : la nouvelle lecture n'est jamais plus stricte.

**Précisé à l'exécution (24/12) :** un mot porte au moins une lettre ou un chiffre. Un tiret,
« & », « + » ou une puce posés seuls entre deux mots ne sont pas des mots : sans cela « devis -
toiture » exigeait un tiret dans le message, et la page marquait tous les tirets. Une demande qui
ne porte aucun mot (un signe, un emoji) se lit telle quelle, comme une seule suite. Un blanc est
ce que Python lit comme tel (`str.split()`), la définition que la route vérifie déjà.

Sur plusieurs colonnes (titre et contenu du journal ; texte, nuance et sujet d'un souvenir),
chaque mot doit être dans l'une au moins. Le nom d'une personne reste une suite littérale
(`_mentions`).

**Ce que la règle ne fait pas, dit :** elle ne rapproche pas les formes d'un mot. « réunions »
ne trouve pas « réunion » (l'inverse oui, puisqu'un mot se lit dans un mot plus long), « payé »
ne trouve pas « payer ». Aucune racinisation en six langues n'est proposée : la recherche des
espaces elle-même n'en fait pas. C'est pourquoi une réponse vide dit quels mots sont absents.

### Conception

- **`core/sql_search.py`** : `search_words(search)` et
  `containing_every_word(search, *columns)`, qui plie le texte UNE fois par ligne et y lit tous
  les mots (`unaccent(texte) ILIKE ALL (ARRAY[…])`, les colonnes mises bout à bout séparées par
  un saut de ligne). Mesuré le 24/12 sur le dev : la forme est juste (un `%` et un `_` tapés
  restent des caractères, avec l'échappement par défaut) et plus rapide qu'une condition par mot
  (40 à 70 ms contre 65 à 93 ms pour quatre mots sur les échanges du plus gros compte, base
  chargée). `containing` reste la primitive littérale et le dit ; `first_position(words, search)`
  donne où placer un extrait (le premier mot trouvé) ; `absent_words(...)` dit, pour une
  recherche vide, lesquels de ses mots aucun texte du périmètre ne porte.
- **Tel que construit (24/12), trois précisions.** (1) La porte des mots absents est
  `conversations/discussion_search.words_never_said` (elle lit ce que la recherche a lu, restreinte
  comme elle) ; la porte SQL gagne `folded` et `holds`, que `containing` compose. (2) Un joker
  s'échappe APRÈS le pli : `unaccent` replie les signes pleine largeur `％`, `＿`, `＼` en `%`,
  `_` et en caractère d'échappement, si bien qu'un terme échappé en Python avant le pli ressortait
  avec des jokers (« 50％ » trouvait « 500 euros », rouge sur PostgreSQL). Le serveur replie puis
  échappe (`_folded_needle`) ; les deux recherches de comptes de l'administration, qui recopiaient
  la porte à la main (l'une sans aucun échappement), passent par `containing` ; une garde refuse
  tout `unaccent` écrit ailleurs (`tests/unit/test_search_fold_single_door_guard.py`). (3) Les
  motifs sont des sous-requêtes scalaires (calculés une fois par requête : PostgreSQL les
  recalculait à chaque ligne, `unaccent` n'étant pas immuable), et la lecture des mots absents
  replie chaque message une seule fois derrière une barrière d'optimisation (`OFFSET 0`). Mesuré
  sur le dev, formes alternées, mêmes résultats : 40 mots 27 ms → 15 ms ; mots absents à 13 mots
  71 ms → 35 ms.
- **Apostrophes et traits d'union** : rien à ajouter. `unaccent` lit déjà « ’ » comme « ' » et
  le trait d'union insécable comme l'autre (mesuré).
- **Lecteurs** : `conversations/discussion_search.search_discussions` (le champ du chat et
  l'outil), `conversations/exchange_listing` (`_of_owner`, et `_piece` qui place l'extrait),
  `conversations/message_reads.matching_content` (lu aussi par la source des discussions
  proactives), `journals/repository.get_for_user`, `memories/repository.search_part`.
- **Outil** (`lia-agent-tool`) : `CONVERSATION_SEARCH_QUERY_DESCRIPTION` dit la règle (« every
  word given must appear, in any order ») ; `passage_excerpt` place l'extrait sur le premier mot
  trouvé ; une recherche de plusieurs mots qui ne trouve rien rend les mots absents
  (`absent_words`), pour que le modèle retire le bon au lieu de deviner.
- **Web** : `searchWords`, `foldedSearchWords` et `findWordMatches` dans `lib/utils.ts` (le texte
  est replié une fois quel que soit le nombre de mots), lus par `ui/marked-text.tsx`
  (`MarkedText everyWord`, `MarkedRanges`), `lib/search-excerpt.ts`,
  `lib/rehype-search-highlight.ts`, `hooks/useChatHistorySearch.ts` (filtre local) et
  `chat/AssistantMessageBody.tsx`. Les deux découpeurs, Python et TypeScript, sont tenus égaux
  par un jeu de cas partagé (`apps/web/src/lib/__tests__/search-words.cases.json`, lu par les deux
  suites).
- **Hors périmètre, dit :** les recherches de la FAQ, des réglages, du fil, des relations, des
  serveurs MCP et des commandes ont chacune leur lecture et ne changent pas. Le surligneur du web
  ne déplie pas « œ » ni « ß » comme le serveur : un résultat trouvé par « coeur » n'y est pas
  marqué. Défaut d'avant ce lot, laissé.

### Coût par déclencheur

Aucun appel fournisseur. Un pli par ligne du compte, quel que soit le nombre de mots ; une
lecture d'agrégat de plus quand une recherche de plusieurs mots ne trouve rien.

### Arbitrage et cas adverse

- Qui tape une expression exacte voit aussi les messages qui portent ses mots séparés (2 à 4
  messages en médiane pour deux mots). Pas de syntaxe entre guillemets : rien ne la justifie à
  ces volumes.
- Chaque mot de plus est une chance de plus de ne rien trouver (une forme différente suffit) :
  d'où les mots absents dits par l'outil.
- Un mot courant de la demande est surligné partout dans un résultat.
- Le nombre affiché à côté d'une page grandit ; il reste exact (un seul énoncé pour la page et
  son compte).

### Tâches

- [x] **T3.1 — Les mots** (`tests/unit/core/test_sql_search.py`) : découpage, ponctuation,
  doublons, demande sans espace = lecture d'aujourd'hui, demande réduite à de la ponctuation =
  suite littérale ; SQL compilé relu (un seul pli, un tableau de motifs). *Fait : 42 cas partagés
  lus par les deux suites.*
- [x] **T3.2 — Chaque lecteur sur vrai PostgreSQL** (fichiers existants de
  `tests/integration/domains/conversations/` et des souvenirs, du journal) : deux mots séparés
  trouvent ; un mot absent ne trouve pas ; accents, casse, les deux apostrophes ; `%` et `_`
  littéraux ; un mot dans le titre et l'autre dans le contenu ; un mot à cheval sur deux colonnes
  ne trouve PAS ; la page et son compte d'accord ; un autre compte jamais lu ; un historique
  éteint lu par aucune recherche. Mesure : une demande de 30 mots sur le plus gros compte du dev.
  *Fait, plus les signes pleine largeur ; la mesure a porté sur 3, 6, 12 et 40 mots
  (`time_word_forms.py`, 791 lignes lisibles sur le compte le plus fourni du dev).*
- [x] **T3.3 — Le nom reste littéral** : « Jean Dupont » ne trouve pas un souvenir qui nomme Jean
  Martin et Paul Dupont.
- [x] **T3.4 — L'extrait** : `_piece` et `passage_excerpt` montrent le premier mot trouvé.
- [x] **T3.5 — L'outil** : description lue par le manifeste ET le schéma, test du texte publié ;
  recherche vide de plusieurs mots → les mots absents, et eux seuls ; recherche vide d'un mot →
  rien de plus qu'aujourd'hui ; tour factice ReAct et pipeline. *Fait ; l'outil réel a été joué
  sur le dev sans modèle (`prove_tool_every_word.py`) ; les tours factices sont ceux de
  `tests/agents/`.*
- [x] **T3.6 — Web** : `searchWords` / `findQueryMatches` et leurs cinq lecteurs, tests de
  surlignage (chaque mot marqué sur les caractères d'origine), filtre local d'accord avec le
  serveur ; jeu de cas partagé lu par les deux suites.
- [x] **T3.7 — Preuve sur le dev, au navigateur** : champ de recherche du chat, écran mémoire
  (souvenirs, échanges, journal), bureau et téléphone, deux mots séparés ; puis un tour réel qui
  appelle l'outil, dont une recherche vide. *Fait autrement, et dit : portes réelles et outil
  réel sur le compte de preuve (lecture seule) ; panneau du chat et message ouvert regardés à
  l'image sur un build hermétique, largeur de bureau. L'écran mémoire et la largeur de téléphone
  ont été regardés à l'image le 25/12 à 01 h 28 (320, 390 et 1 280 pixels, français et allemand) ;
  deux tours réels joués le 25/12 à 11 h 47 : voir le journal.*
- [x] **T3.8 — Documentation** : ADR-417 (amendement : ce que « contient » veut dire), ligne
  `ADR_INDEX.md`, `EXCHANGE_HISTORY.md`, règles de zone `conversations.md` et
  `memory-and-journal.md` + `task docs:sync-agents`, FAQ et guide utilisateur en six langues là
  où une phrase dit comment la recherche lit. *Fait ; la règle de zone de la mémoire n'avait
  aucune ligne à changer, la porte est dite au `CLAUDE.md` ; aucune phrase de FAQ ne décrivait
  la lecture, le guide utilisateur et les cartes vivantes ont reçu leur phrase.*
- [x] **T3.9 — Portes (API et web), revue à froid, journal.** *Voir le journal.*

---

## Lot 2 — L'ancien état d'un fait de vie (NON RETENU le 24/12, gardé pour mémoire)

### Enjeu mesuré

53 cas inventés en six langues, deux bras alternés, six répétitions, 816 appels, 0,32 € (23/12),
sur UNE configuration du créneau `memory_extraction`.

| Ce que LIA sait encore de l'ancien état | Prompt actuel | Formulation candidate |
|---|---|---|
| Le message NOMME ce que la personne quitte (102 réponses) | 102 | 101 |
| Le message le TAIT, emploi ou ville (66 réponses) | 42 (perdu dans 24) | 66 (perdu dans 0) |
| Le message le tait, habitude (36) | 35 | 36 |
| Quelque chose a pris fin sans remplaçant (42) | 39 | 42 |
| Erreur corrigée : rien du faux n'est gardé (36) | 33 | 36 |
| Simple avancée, un âge, une classe (36) | 34 | 36 |
| Suites du corpus existant (90) | 88 | 88 |

Prix : environ 2 souvenirs par changement de vie au lieu de 1,3. Fréquence réelle faible : un
emploi ou une ville ne change pas souvent. Formulation candidate : deux remplacements dans
`prompts/v1/memory_extraction_prompt.txt`, texte exact dans `outils\p1_evolution_bench.py`.

### Ce qu'il faudrait avant de livrer, si le lot était repris

La qualifier sur les trois jeux du banc d'admission (`measure_extraction_selectivity.py
--battery memory --judge`), deux bras alternés, six répétitions, deux familles (≈ 2 950 appels et
≈ 1,2 € par famille), avec trois critères écrits avant : les mesures d'admission ne reculent pas ;
l'ancien état est su dans 95 % au moins des messages qui le taisent ; chaque ancien état NAÎT
pérenne (le juge de l'épingle pourrait le lire « ponctuel », et il s'effacerait). Puis prouver ce
que le produit en fait (`MemoryService`, consolidation de nuit : `restatement.restates`), que le
banc ne lit pas. Touche ADR-415 et la trace d'ADR-235.

---

## Lot 4 — Ce que LIA change dans la mémoire se voit et se défait (NON RETENU le 24/12, gardé pour mémoire)

### Fait de code

| Changement | Qui l'écrit | Visible | Rétablissable |
|---|---|---|---|
| Un fait ponctuel s'efface | `memories/forgetting.forget_passing_facts` | oui (activité, liste « effacés ») | oui, tant que la trace le garde |
| Un fait est REMPLACÉ | l'extraction, `MemoryService.supersede_with_update` | non (le successeur paraît « appris », l'ancien texte nulle part) | non |
| Un fait est RETIRÉ | l'extraction, `MemoryService.invalidate_memory` | non | non |
| Deux faits sont FUSIONNÉS | la consolidation, `merge_unchanged_candidates` | non | sans objet : le fait gardé redit tous les mots de l'autre |

Un fait épinglé ou une consigne se remplacent et se retirent comme les autres (ADR-405). La ligne
reste 90 jours dans la trace ; `superseded_by_id` n'a aucun lecteur. Volume réel NON mesuré.

### Ce qu'il faudrait, si le lot était repris

D'abord compter en production (lecture seule) les lignes de la trace non effacées des 90
derniers jours, avec et sans successeur. Moins de cinq : une version réduite suffit (deux genres
d'activité déduits de la trace, sans colonne ni annulation). Sinon : la cause d'un départ
DÉCLARÉE là où il s'écrit (colonne `memories.correction` : `replaced`, `retired`, `merged`,
`undone`), un module `memories/corrections.py` (lister, annuler en UNE transaction, issues
`restored`, `gone`, `stale` ; une chaîne se défait par son dernier maillon), deux routes, deux
genres d'activité (`memory_replaced`, `memory_retired`), un bloc « Corrigés par LIA » à côté de
`ForgottenMemories`. L'annulation d'un remplacement retire le texte du nouveau fait tel qu'il est
au moment de la lecture : aucune colonne ne dit qu'un texte a été retouché (un rappel écrit lui
aussi sur la ligne). Une migration ; touche ADR-235 et ADR-415.

---

## Lot 5 — Mesurer les gels de la boucle d'événements (NON RETENU le 24/12, gardé pour mémoire)

### Fait de code

Un appel synchrone sur un chemin asynchrone fige tous les flux d'un worker. LIA s'en garde par
des règles (Ruff ASYNC2, `CLAUDE.md`), jamais par une mesure. Deux comptages relevés sur la
boucle : 84,5 ms pour 75 souvenirs lus avec leurs vecteurs (hôte de production, corrigé depuis) ;
37 à 52 ms par passe de `render_data_block` pour 200 éléments (poste de travail, 23/12). Aucun
gel n'a été constaté ni rapporté : c'est une assurance, pas la réponse à un défaut vu.

### Ce qu'il faudrait, si le lot était repris

Sur le patron de `startup/observability.start_worker_memory_sampler` (ADR-283) : une tâche par
worker qui observe son retard (`event_loop_lag_seconds`) et bat un cœur ; un fil démon hors
boucle qui, cœur trop vieux d'une seconde, compte `event_loop_stalls_total` et écrit UNE ligne par
gel, avec l'endroit du code où la boucle se trouve (emplacements seulement, jamais une valeur). Il
ne s'arme qu'au premier battement et s'arrête AVANT la tâche qui bat : ni le démarrage ni l'arrêt
ne se lisent comme un gel. Une alerte, sa fiche, deux panneaux, un ADR.

---

## Lot 6 — Le modèle d'embedding de chaque magasin de vecteurs (NON RETENU le 24/12, gardé pour mémoire)

### Fait de code

Quatre magasins gardent des vecteurs sans dire quel modèle les a écrits : les souvenirs, le
journal, l'historique des échanges, les centres d'intérêt. Les espaces le disent passage par
passage, le cache des outils MCP par son enveloppe (après le défaut du 20/09 : 384 dimensions
contre 1 536). `core/bootstrap.validate_embedding_configuration` refuse un modèle inconnu et une
largeur qui ne tient pas dans la colonne ; un autre modèle à largeur égale démarre, et tout ce qui
était appris devient introuvable sans une erreur.

### À retenir même sans le lot

**Le jour où un réglage `*_EMBEDDING_MODEL` change** (un fournisseur qui retire un modèle, par
exemple), les vecteurs de ces quatre magasins doivent être recalculés AVANT de servir, ou le
rappel des souvenirs et des échanges se tait sans erreur. Rien dans le code ne le rappelle.

### Ce qu'il faudrait, si le lot était repris

D'abord vérifier que chaque magasin correspond à son modèle aujourd'hui (20 lignes par magasin
re-vectorisées, cosinus avec le vecteur stocké ; lit du texte personnel : sur accord). Puis une
marque en base par magasin (clé `modèle:largeur`), posée au premier démarrage, et un démarrage qui
REFUSE une marque différente de la configuration en disant quoi faire ; un registre des magasins
tenu complet par une garde ; en réserve, le chemin de ré-embedding (API arrêtée, lots par
identifiant, reprise après coupure). Une migration, un ADR.

---

## Ordre, portes et durées

Durées dérivées du nombre de fichiers touchés, rapporté aux deux derniers précédents acceptés
(« le fil » : ≈ 110 fichiers neufs en 12 à 15 h ; parité des surfaces : ≈ 75 retouches en 6 à
8 h), soit 6 à 6,5 minutes par fichier, portes comprises. « Preuve sur le dev » est ce que le
propriétaire attend ; le reste (revue à froid, mutations, documentation, portes complètes) ne le
fait pas attendre.

| Lot | Fichiers | Porte d'entrée | Jusqu'à la preuve sur le dev | À part |
|---|---|---|---|---|
| 1 | ≈ 24 | D2 et D3 ; T1.0 d'abord (≈ 45 min, peut arrêter le lot) | ≈ 2 h 25, relecture payée comprise | ≈ 40 min |
| 3 | ≈ 34 | D4 | ≈ 2 h 40 | ≈ 45 min |

Les deux lots : ≈ 7 h 15. Ils ne se touchent pas et peuvent se faire dans l'ordre qu'on veut ; le
lot 3 n'attend personne, le lot 1 attend la session RAG. Ce qui allonge le calendrier sans être
du temps de travail : l'accord de budget, la coordination avec la session RAG, l'indexation des
fichiers neufs, la mise en production.

## Écarté à la mesure (ne pas reproposer sans mesure nouvelle)

JIT PostgreSQL (coûts 70 à 300 fois sous le seuil) ; plafonds de fils de calcul (30 µs le
classement) ; API par lots (volume trop faible à l'échelle d'une instance) ; priorités et
plafonds de concurrence des appels ; tests « histoires » en CI ; dédoublonnage par paires jugées ;
bras temporel et lecture de dates ; date de validité structurée ; disjoncteur du fournisseur de
décision ; tri par décision avant consolidation ; coupe au budget ; arrêt sur « preuves
suffisantes » ; graphe d'entités ; pages tirées de la mémoire (en réserve) ; ordre mélangé passage
+ document (gain nul) ; écart de comptage de jetons du fournisseur de décision (facturé sur local
= 1,11 à 1,15 dans six langues) ; compteur « le fait ajouté par le juge a-t-il servi » (il
faudrait un juge qui observe, retiré le 23/12) ; donner leur place aux meilleurs lexicaux que le
lot tient déjà (mesuré le 24/12 : identique à aujourd'hui, le bonus de l'ordre livré les remonte).
Non mesurées, dites comme telles : face MCP de la porte d'accès externe (recoupe le plan
« résident »), bilan annuel.

## Reprendre

1. Lire ce document en entier, puis la section « Contraintes globales » et « Pièges connus » de
   `2026-12-18-rag-espaces-plan.md`, puis la règle de zone du lot engagé.
2. Vérifier dans le code chaque nom cité au lot que tu commences : le dépôt bouge (six sessions
   y ont écrit les 23 et 24/12, dont celle du RAG dans les fonctions du lot 1).
3. Ne commencer qu'un lot que le propriétaire a engagé (tableau des décisions) ; le lot 1
   commence par T1.0.
4. `git status` : rien de ce plan n'est dans l'arbre tant qu'un lot n'est pas commencé.
5. Mettre le journal à jour à la fin de chaque tâche (date, fait, commande → résultat, écart et sa
   raison) ; une décision nouvelle du propriétaire s'ajoute au tableau des décisions, datée.

## Pièges connus

Ceux du plan RAG valent ici. S'y ajoutent :

- Les rejeux gratuits du banc RAG se lancent depuis `apps/api` avec quatre variables
  d'environnement factices (`Settings` les exige, aucune connexion n'est ouverte) ; les bancs
  payants se lancent DANS `lia-api-dev`, le script sur l'entrée standard.
- `python -` sans script ne se termine jamais sur ce poste : un script va dans un fichier.
- Une mesure faite à la forme d'une recherche de 5 passages ne dit rien d'une recherche de 10 :
  le lot n'a pas la même taille et la requête n'en juge qu'une part. Toute mesure du reclassement
  se lit aux deux limites.
- Un modèle de la règle du produit se valide en lui faisant reproduire des listes déjà jugées :
  deux de mes modèles du 24/12 étaient faux d'un détail (les lexicaux pris au-delà des dix
  meilleurs ; l'ordre livré sans son bonus) avant de reproduire celles du 23/12 à l'unité près.
- Les 931 lignes JEV du 23/12 portent des listes où les deux meilleurs documents sont choisis sur
  TOUT le corpus ; la règle du produit les lit parmi les passages admis. T1.8 redemande donc tout.
- Les durées lues sur le dev partagé bougent du simple au triple selon ce que les autres sessions
  y font tourner : comparer deux formes dans le même passage, jamais d'une heure à l'autre.
- Outil de mutation : un mutant voyage dans un FICHIER, « attrapé » exige qu'il ait été appliqué
  ET qu'un test ait échoué (défaut trouvé le 24/12 par la session « documents entiers »).

## Journal

| Tâche | État | Date | Preuves (commande → résultat) | Notes |
|---|---|---|---|---|
| Veille et mesures | fait | 23/12 | deux comptes rendus ; 931 requêtes JEV (0,58 €), 816 appels d'extraction (0,32 €) | mémoire de session `project_veille_hindsight_2026_12_23` |
| Revérification et plan | fait | 24/12 | lecture du code des six lots ; `p2_product_exact.py` → chiffres du 23/12 identiques sous la règle du produit ; `p2_best_docs_equiv.py` → 336 listes sur 352, les 16 autres hors sujet | rien de codé ; à INDEXER : ce plan |
| Décision du propriétaire | prise | 24/12, 18 h 19 | « je pense que seuls 1 et 3 sont vraiment utiles » | lots 2, 4, 5, 6 non retenus |
| Relecture à froid des lots 1 et 3 | fait | 24/12, soir | `p2_shapes_product_rule.py main` et `fresh` → à 10 passages 307 questions sur 374 ont leur bon passage jugé (314 à 5), 323 avec tout le lot, 335 avec les candidats par document ; forme 2 × 5 tenue sur deux moitiés ; `dev_costs.sql` → lecture par document 5 ms à chaud, 171 ms à froid ; `unaccent` lit les deux apostrophes ; `dev_like_all.sql` → `ILIKE ALL` juste et plus rapide | lot 1 réécrit (la règle d'origine était mesurée à 5 passages) ; lot 3 précisé ; constat transmis à la session RAG à 18 h 32 |
| Décisions du propriétaire | prises | 24/12, 18 h 58 | « lot 1 : ok pour le plafond, vois avec elle qui est le plus pertinent. OK pour lot 3 » | D2 : plafond 1,25 € accordé ; D3 : la session RAG recommande que cette session fasse le lot 1 en entier, elle le relira ; D4 : lot 3 engagé |
| Lot 1 | retenu, non engagé | | | après le lot 3 ; T1.0 d'abord |
| Lot 3 — code de l'API | fait, première salve appliquée au dev à 19 h 42 ; seconde salve prête | 24/12 | sur une copie de `apps/api/src` puis sur l'arbre réel : `pytest tests/unit/core/test_sql_search.py tests/unit/domains/agents/tools/test_conversation_search_tools.py` → 68 puis 69 passed ; quatre fichiers d'intégration des lecteurs → 66 passed ; routes, lecture de l'historique, sources proactives → 29 passed ; domaines touchés en unitaire → 1 694 passed ; `mypy src` (cache à part) → Success, 5 523 fichiers ; `semantic_contracts.py --check` → errors [] | TROIS écarts au plan, décidés à l'exécution et mesurés : (1) un mot porte une lettre ou un chiffre (un tiret, « & » ou une puce isolés ne sont pas des mots à exiger) ; (2) DÉFAUT trouvé et corrigé à la source : `unaccent` replie `％`, `＿`, `＼` en jokers APRÈS l'échappement (« 50％ » trouvait « 500 euros », rouge sur PostgreSQL) → le serveur replie puis échappe ; les deux recherches de comptes de l'administration avaient ce défaut ou n'échappaient rien, elles passent par la porte, et une garde (`test_search_fold_single_door_guard.py`) interdit un repli écrit ailleurs ; (3) motifs en sous-requêtes scalaires et repli unique par message pour les mots absents (`time_word_forms.py` sur le dev : 40 mots 27 ms → 15 ms ; mots absents à 13 mots 71 ms → 35 ms, mêmes résultats). Noms : `absent_words` du plan = `discussion_search.words_never_said` ; `findQueryMatches` = `findWordMatches` |
| Lot 3 — preuve sur le dev | fait (portes réelles, lecture seule) | 24/12, 19 h 56 | `prove_every_word.py` dans `lia-api-dev`, compte de preuve seul, comptes et durées : 808 messages lisibles (507 gardés par l'historique seul) ; 570 recherches de 2 ou 3 mots tirés en désordre de 300 messages → 570 retrouvées (15 lues comme une seule chaîne) ; extrait montrant un mot cherché 249 sur 249 ; mot absent nommé seul 57 sur 57 ; liste de l'historique et compte d'accord 60 sur 60, 431 morceaux sur 431 montrent un mot ; première page 20 ms en médiane (47 ms au 95ᵉ centile) | le tour RÉEL d'un modèle appelant l'outil n'est PAS joué : aucun budget payant n'a été accordé au lot 3 |
| Lot 3 — web | code et tests écrits ; contrôles en cours | 24/12 | `vitest run` ciblé (8 fichiers) → 116 passed ; `pnpm type-check` → exit 0 | parcours Playwright ajouté (`chat-history-search-discussions.spec.ts`), à jouer et à regarder à l'image |
| Lot 3 — documentation | fait | 24/12 | ADR-417 amendé, ligne d'index, `EXCHANGE_HISTORY.md`, `SECONDARY_CONVERSATIONS.md`, règle de zone `conversations.md` (une puce), porte du `CLAUDE.md`, guide utilisateur (une phrase, six langues, partie « chat » tamponnée, fait tenu par `facts.guard.test.ts`), cartes vivantes (entrée 417, six langues, `--restamp`) ; `claude_md_budget --include-unstaged` → exit 0 ; `agents_mirror --include-unstaged` → in sync ; `doc_maps --include-unstaged` → up to date | `task docs:maps` échoue sur l'INDEX git (domaines et ADR neufs d'autres sessions non indexés) : joué avec `--include-unstaged`. À dire au CHANGELOG et au changelog de la FAQ de la prochaine release : la recherche par tous les mots |
| Lot 3 — portes finales, mutations, parcours | fait | 24/12, 21 h 14 à 22 h 41 | `task lint:frontend` → exit 0 (ESLint, Prettier, quatre ratchets, `tsc` non incrémental) ; suite complète du web (`vitest run`, 29 939 tests) → 29 938 passed, 1 rouge : `tracked-imports.guard.test.ts`, qui lit l'index git (20 imports de fichiers non indexés de plusieurs sessions, dont `search-words.cases.json` de ce lot : vert une fois les neufs indexés) ; arbre réel : unitaires du lot et voisins → 2 955 passed ; intégration sur vrai PostgreSQL (9 fichiers) → 97 passed ; MyPy strict du back entier → Success (5 526 fichiers) ; ruff et black → exit 0 ; `lint:cc`, `lint:mypy-debt`, `lint:cycles`, `lint:hygiene`, `lint:i18n`, `semantic:check`, `lint:ci-parity`, `lint:lockfiles`, `lint:docs:preview` → exit 0 ; suite unitaire rapide entière → 84 496 passed, 29 skipped, 6 rouges après rejeu, aucun du lot (cinq lisent l'index git, un est le corpus des cartes de recherche web) ; `tests/agents/` → 1 065 passed ; vitest ciblé (14 fichiers) → 799 passed ; parcours hermétique → 2 passed, images regardées (panneau : « toiture » et « DEVIS » marqués ; message ouvert : les deux mots marqués) ; mutations en mémoire : API 46 tuées sur 47 (l'équivalent : la clause ESCAPE, `\` étant le défaut de PostgreSQL), web 23 sur 23 après deux tests ajoutés ; `prove_tool_every_word.py` (outil réel, sans modèle) → 8 retrouvées sur 8, les quatre réponses vides telles que conçues | NON fait à cette date, fait le 25/12 : le tour réel d'un modèle (ligne « Deux tours réels »), la largeur téléphone et l'écran des souvenirs regardés à l'image (01 h 28). À INDEXER : `tests/unit/test_search_fold_single_door_guard.py`, `tests/integration/domains/users/test_admin_account_search_db.py`, `apps/web/src/components/ui/__tests__/marked-text.test.tsx`, `apps/web/src/lib/__tests__/search-words.cases.json`, ce plan |
| T1.0 — premier passage, 70 questions | fait ; la clause « jeu trop facile » s'applique | 24/12, 22 h 13 | deux jeux écrits à la main AVANT tout rejeu (`outils/lot1/t10_questions_named.jsonl` : 40 questions qui nomment leur document, six langues, documents du banc jamais interrogés ; `t10_questions_personal.jsonl` : 30 questions sur le corpus fictif, 54 documents, 130 passages) ; `t10_gold.py` → 70 preuves citées tenues, aucune dans un autre document ; `t10_embed.py` → même modèle d'embedding qu'au gel du banc (cosinus 0,99985 sur une question gelée), 0,004 $ ; `t10_replay.py` (gratuit) → bon passage JUGÉ à 10 passages : aujourd'hui 63 sur 70, tout le lot admis 65, règle 69 ; `t10_jev.py` (249 requêtes distinctes, `jev-1.16.0`, 0,148 €, requête et lecteur du produit, plancher qualifié) → bon passage SERVI à 10 passages : aujourd'hui 63, règle 69, soit 6 de plus (n007, n011, n013, n040, p002, p004) et aucune perdue ; mêmes chiffres à 5 passages et dans les deux lectures ; les six gagnées sont servies à la place 1 ou 2 ; requête à 10 passages : 12,6 k → 21,4 k jetons, 0,00051 → 0,00081 €, 194 → 234 ms en médiane ; aucune requête ne dépasse les deux contextes | « servi » suit « jugé » sur les 70. Aujourd'hui sert pile 63 : la clause écrite d'avance s'applique, 20 questions plus dures avant de conclure |
| T1.0 — jeu plus dur, critère fixé AVANT de l'écrire | fixé | 24/12, 22 h 20 | aucune commande encore | 20 questions : 10 qui nomment leur document et 5 de contenu qui ne le nomment pas, sur des documents du banc jamais interrogés d'au moins 30 passages, passage tiré dans les deux derniers tiers (graine 2413), question dans une autre langue que le document et sans reprendre ses mots rares ; 5 sur les papiers fictifs qui se ressemblent (fiches, relevés), dans une autre langue que le français. Critère inchangé, lu sur les 90 : à 10 passages, au moins 5 questions de plus servies et pas plus d'une perdue ; en plus, sur les 20 seules, pas plus d'une perdue |
| T1.0 — jeu plus dur et verdict de la porte | fait : la porte est PASSÉE | 24/12, 22 h 22 | `t10_sample_hard.py` (graine 2413 : 15 passages de documents longs jamais interrogés, 5 de fiches et relevés fictifs) ; 20 questions écrites à la main AVANT tout rejeu (`t10_questions_hardmain.jsonl`, `t10_questions_hardpersonal.jsonl`), dans une autre langue que le document ; `t10_gold.py` → 20 preuves tenues ; `t10_replay.py` → bon passage JUGÉ à 10 passages : aujourd'hui 13 sur 20, règle 15 ; `t10_jev.py` (73 requêtes de plus, 0,046 € ; 322 en tout, 0,194 €) → SERVI à 10 passages, sur les 20 : aujourd'hui 13, règle 15 (h00, h13), aucune perdue ; sur les 90 : aujourd'hui 76, règle 84, soit 8 de plus et aucune perdue ; mêmes chiffres à 5 passages et dans les deux lectures ; les huit gagnées servies à la place 1 ou 2 ; requête à 10 passages sur les 90 : 12,5 k → 21,7 k jetons, 0,00051 → 0,00082 €, 200 → 239 ms en médiane (à 5 passages : 0,00044 → 0,00056 €, 192 → 205 ms) ; passages servis venus d'ailleurs que du lot admis : 0,17 → 0,51 par recherche de 10 | « servi » = « jugé » sur les 90. `t10_missed.py` : des 8 gagnées, 7 ont leur document en première place du lot admis. Les 6 que ni l'une ni l'autre ne servent : document à la 3ᵉ place ou au-delà (h06, h09, h15, n030), passage 8ᵉ de son document (h02), aucun passage admis du document (h14). Un 3ᵉ document en aurait donné 2 de plus : forme écartée à la mesure sur le banc gelé, non rouverte ici. Dépense du lot 1 à ce point : 0,20 € sur 1,25 € |
| T1.1 à T1.7 — code et tests, sur une COPIE de `apps/api` | fait, NON appliqué à l'arbre réel | 24/12, 22 h 25 à 23 h 47 | TDD ; route de chaque candidat DÉCLARÉE (`CandidateRoad`), requête construite une fois (`rerank_request`), prédicat unique des deux contextes (`typesafe_client.fits_both_contexts`), module neuf `rerank_offer.py` (l'offre au reclassement sort de `retrieval.py`, 567 → 559 lignes logiques) ; unitaires du lot et voisins → verts ; intégration sur vrai PostgreSQL (13 du fichier neuf, 89 des voisins) → 102 passed, 2 erreurs de Redis jetable sans identifiants à rejouer | T1.5 : comptage de 50 passages 7 ms, 16 ms en japonais → requête construite hors de la boucle (`asyncio.to_thread`) |
| Ordre des places, CHANGÉ à la mesure | fait | 24/12, 23 h 20 | `t15_order_under_cap.py` (gratuit, 589 questions) : quand une requête dense est coupée par la fin, placer les candidats par document AVANT le reste des admis garde le bon passage pour 533 questions contre 525 à 40 textes, 518 contre 514 à 30, 523 contre 521 à 35, égalité quand tout tient | la règle du plan disait l'inverse : 1. quinze admis et lexicaux, 2. candidats par document, 3. reste des admis ; ce qui part en premier est ce qu'une recherche plus large ajoute |
| T1.3 — lecture sur le dev | fait | 24/12, 23 h 28 | `t13_time_document_read.py`, `t13_time_ranking_forms.py` : document de 734 passages, 16 ms en médiane, 22 ms au 95ᵉ centile (≈ 60 ms projetés sur le Pi). Constat au passage : les lectures existantes chargeaient le vecteur de chaque passage (1 536 nombres) pour personne ; sans lui, 30 plus proches 43 → 19 ms, 10 par identifiant 16 → 7 ms | colonne écartée des TROIS lectures (`defer`, `repository.py` et `document_candidates.py`), test à l'appui : une recherche reclassée de 10 passages coûte moins de temps de base qu'avant le lot |
| T1.8 — relecture payée, requêtes exactes du produit | fait : CONCLUANT | 24/12, 23 h 51 | `t18_prepare.py` (gratuit), `t18_send.py` (1 310 requêtes, `jev-1.16.0`, 0,797 €, aucune erreur), `t18_read.py`, 352 questions tenues à l'écart, avant et après entrelacés. Recherche de 10 : bon passage servi 287 → 301 sur 323 (88,9 → 93,2 %), 14 gagnées, 0 perdue (p = 0,0001) ; qui nomment leur document 33 → 40 sur 43 ; contenu 108 → 113 sur 125. Recherche de 5 : 282 → 291 (87,3 → 90,1 %), 11 gagnées, 2 perdues (m0200, x023 : sorties des cinq). Premier passage juste 230 → 244 et 234 → 245. Hors sujet, contexte non demandé : 0,55 → 0,62 passage servi, les mêmes 25 messages sur 29 n'en reçoivent aucun | par recherche : 5 passages 0,00044 → 0,00061 €, 199 → 224 ms ; 10 passages 0,00047 → 0,00084 €, 201 → 257 ms. Dépense totale du lot 1 : 0,99 € sur 1,25 € |
| Le plancher sur la nouvelle requête | fait : il tient | 25/12, 00 h 46 | `requalify --usage passage_rerank` sur les 704 lignes neuves (`search5`, `search10`, rangées avec celles du banc) : aucun bon passage écarté de 0,10 à 0,60 ; à 0,30, 0,64 passage par message hors sujet | la forme livrée est désormais celle que le banc requalifie (`benches()`) |
| Revue à froid et mutations | fait | 25/12, 00 h 25 à 00 h 40 | relecture de chaque fichier sur la copie : deux gardes redondantes retirées, un booléen à la place de deux compteurs, prédicat à arguments nommés, « un texte qui ne tient pas laisse sa place » au lieu de fermer la requête, encodeur du transport sorti de la boucle ; mutations en mémoire (`mutate_lot1.py`, `mutant_plugin.py`) : 61 tuées sur 62 en unitaire (l'équivalente : la marge d'ajustement), 14 sur 15 sur PostgreSQL (l'équivalente : `+ 0`, que PostgreSQL 16 rend inutile et que la version 17 rendra nécessaire) | deux tests d'intégration ne prouvaient rien (leur question partageait un mot avec le passage, trouvé par la route lexicale) : corrigés. Les requêtes du code final sont, octet pour octet, celles payées en T1.8 |
| Application à l'arbre réel | fait, une salve | 25/12, 00 h 34 | `stage.py apply` (refuse si un fichier réel a bougé) ; ruff, black, MyPy strict du back entier → Success (5 539 fichiers), MyPy strict des sept tests typés → Success ; `lint:cc`, `lint:mypy-debt`, `lint:cycles`, `lint:hygiene` → exit 0 ; six instruments de `lint:docs` en aperçu → exit 0 ; intégration de tout `rag_spaces` (47 fichiers, Redis jetable) → 340 passed, 1 rouge de temps sous charge (`test_source_lease_kept_while_embedding`), 16 sur 16 rejoué seul | suite unitaire rapide entière (dix parts, 25/12) → 85 208 passed, 31 skipped, 11 rouges, aucun de ce lot : six lisent l'index git ou les comptes d'autres chantiers non indexés (cartes, deux liens d'ADR, budget du CLAUDE.md, imports suivis, comptes de métriques), un était le miroir `AGENTS.md`, régénéré depuis, quatre passent rejoués seuls ; `tests/agents` → 1 063 passed, 1 rouge de charge, vert rejoué seul. À INDEXER (lot 1) : `src/domains/rag_spaces/document_candidates.py`, `src/domains/rag_spaces/rerank_offer.py`, `tests/unit/domains/rag_spaces/test_document_candidates.py`, `tests/integration/domains/rag_spaces/test_document_candidates_db.py` |
| Seconde relecture à froid : DEUX DÉFAUTS trouvés et corrigés | fait, appliqué à l'arbre réel à 03 h 34 | 25/12, 02 h 35 à 04 h 25 | relecture entière de `document_candidates`, `rerank_offer`, `jev_rerank`, `retrieval`, `coverage`. (1) Le compte de la couverture (ADR-428) ne tenait pas les candidats que le reclassement fait entrer : cinq admis, deux candidats servis, cinq affichés → « les 5 qui correspondent sont tous là », faux, deux admis étaient laissés de côté. Né de la rencontre de la couverture (écrite le 23/12 au soir, non déployée) et des candidats lexicaux, rendu plus fréquent par ce lot. Corrigé par `rerank_offer.matched_count`. (2) Trois des quatre lectures d'enrichissement (les passages lexicaux, déjà avant ce lot, et le message d'un passage de courrier sur les deux routes) faisaient tomber TOUTE la recherche en échouant. Corrigé par une seule fonction (`retrieval._beside`) : chaque route sous son savepoint, un échec ne coûte que cette route, dite par `rag_rerank_candidates_failed`. Tests écrits d'abord ; contre l'ancien code, 7 cas unitaires sur 9 rouges (les deux autres sont des témoins) et 2 sur 3 sur PostgreSQL ; arbre réel : unitaires des espaces, outils documents et gardes → 1 213 passed ; intégration de tout `rag_spaces` → 343 sur 343, dont 9 rejoués seuls et 22 repris (connexion de l'hôte aux conteneurs figée par Docker Desktop de 03 h 51 à 04 h 05) ; mutations : 68 sur 69 en unitaire (l'équivalente connue), 9 sur 9 sur PostgreSQL ; MyPy strict du back entier → Success (5 546 fichiers) et des 440 fichiers de tests typés → Success ; `lint:cc`, `lint:cycles`, `lint:hygiene`, `lint:mypy-debt`, `lint:docs:preview` → exit 0 | aucun octet de la requête payée ne change : les mesures de T1.0 et T1.8 tiennent. La première relecture s'était dite satisfaite : elle avait lu le reclassement, pas ce que le résultat DIT de lui |
| T1.9 — preuve sur le dev | fait | 25/12, 03 h 36 | `t19_real_turns.py` dans `lia-api-dev` (fichiers de l'arbre, compte de preuve, corpus fictif déposé puis retiré par identifiants, reclassement allumé dans CE SEUL processus : aucun interrupteur de l'instance touché) ; question sur la note d'une fiche parmi d'autres semblables, un tour pipeline (14 s) et un tour ReAct (18 s) : la bonne note dans les deux réponses ; TROIS recherches, la fiche toujours à la première place et toujours apportée par la lecture par document. Contexte non demandé : 32 textes jugés (30 admis, 2 par document), 1 servi, dit « 1 sur au moins 31 » ; recherche demandée de 5 : 23 textes (15 admis, 4 lexicaux, 4 par document), 5 servis, dit « 5 sur au moins 16 ». Décisions inscrites sur le run de leur tour : 1 appel (0,00075 €) et 2 appels (0,00128 €) | 0,022 € en tout, corpus compris : dépense du lot 1 ≈ 1,01 € sur 1,25 €. L'API de dev ne se recharge plus depuis 03 h 26 (son surveillant de fichiers a échoué, erreur 12) : les tours ont tourné par `docker exec`, qui lit l'arbre ; le port 8000 servira le lot après un redémarrage du conteneur |
| Deux défauts voisins, trouvés en chemin et corrigés | fait | 25/12, 04 h 18 | (1) `qualification/service.py` : la classification des mails encodait ses lots SUR la boucle d'événements ; boucle figée 304 ms pour 48 mails, 48 ms pour 10 (poste de dev) → 16 ms dans les deux cas par `asyncio.to_thread`, test à l'appui, 4 442 unitaires du voisinage → passed. La sélection des souvenirs compte aussi sur la boucle : 19 ms au plafond de 200 faits, laissée. (2) `test_source_lease_kept_while_embedding.py` : chaque renouvellement n'avait qu'un quart de seconde, cadence du test ; avec 0,4 s de lenteur provoquée, 16 rouges sur 16 → 16 verts sur 16 à une seconde | aucun des deux ne vient de ce lot ; dits au propriétaire |
| Documentation du lot 1 | fait | 25/12 | ADR-242 et ADR-325 amendés (2026-12-24), deux lignes `ADR_INDEX.md`, `JEV_INTEGRATION.md`, `GUIDE_RAG_SPACES.md`, `knowledge/14_rag_spaces.md`, dossier de qualification, `rag_bench/README.md`, règles de zone `files-and-documents.md` et `models.md`, `AGENTS.md`, skill `lia-jev` (`measured.md`, `lia-map.md`), R-T19c du plan RAG marquée remplacée | `HYBRID_SEARCH.md`, cité par la tâche, parle de la recherche des souvenirs : rien à y changer. À dire au CHANGELOG de la prochaine release : reclassement allumé, une question qui nomme son document trouve son passage |
| Troisième lecture : une date hors calendrier dans un mail faisait tomber la recherche | fait, appliqué à l'arbre réel à 04 h 43 | 25/12, 04 h 26 à 05 h 02 | `rag_spaces/mail_provenance.py` n'attendait qu'une `ValueError` d'une date illisible ; un instant que le calendrier ne tient pas (« 0001-01-01 », le « non renseigné » de Graph, ramené dans un autre fuseau) lève `OverflowError`, qui n'en est pas une : toute recherche qui rencontrait ce fil échouait. Même trou à 13 endroits de 12 fichiers (briefing, Heartbeat, normaliseur Microsoft, notifications de changement, workbench, preuves d'efficacité, rappels, rendu des mails) : corrigés, et tenus par une garde qui lit l'arbre syntaxique (`tests/unit/test_instant_reading_overflow_guard.py`) ; elle voit les 13 trous dans l'index git et aucun dans l'arbre. 15 595 unitaires autour → passed. ADR-262 dit la règle | aucun ne vient de ces deux lots ; la garde est un filet : elle ne lit que les lectures placées sous un `try` qui nomme `ValueError` |
| Quatre autres défauts voisins : bords du calendrier, nuits de changement d'heure, phrase d'une recherche vide | fait | 25/12, 04 h 56 à 05 h 45 | (1) `core/date_contract.py` : « 9999-12-31 », qu'un modèle écrit pour « sans fin », faisait échouer l'appel (recherche de ce qui s'est dit, activité, documents générés, santé) ; la borne devient le bord du calendrier, prouvé sur PostgreSQL dans deux fuseaux. (2) `WallTime.read` tient la `ValueError` de son contrat pour une heure hors calendrier. (3) `reminder_tools.py` : « une heure avant » se comptait sur l'horloge. La nuit du 29 mars 2026, une heure avant 03 h 30 donnait 02 h 30, heure qui n'existe pas, donc l'instant même de l'événement ; la nuit du 25 octobre, quatre heures avant 06 h sonnait cinq heures avant. Compté en temps qui passe, l'instant rendu avec son décalage ; « un jour avant » garde l'heure affichée. (4) `search_conversations` : une recherche vide bornée à une période ou à un auteur disait « aucun message passé » ; elle dit « aucun message lu ». Tests écrits d'abord (13 rouges) ; un quatorzième, retiré à tort puis rétabli sous une forme exhaustive, a montré un trou de plus ; mutations : 15 sur 15 (`mutate_dates.py`), dont une d'abord survivante ; 9 626 unitaires et 109 sur PostgreSQL → passed | aucun ne vient de ces deux lots ; `REMINDERS.md` dit la règle des rappels relatifs |
| Suite unitaire entière sur l'arbre réel | fait | 25/12, 04 h 29 à 05 h 26 | 13 parts, suite rapide et `tests/agents` : 86 707 passed, 31 skipped, 25 rouges, aucun de ces deux lots : 8 passent rejoués seuls (charge, ou une autre session en train d'écrire), 5 lisent l'index git (fichiers neufs pas encore indexés), 1 compte les métriques d'autres chantiers, 11 attendent le code de « Documents entiers » (`test_for_each_rules_are_satisfiable.py`, écrit à 02 h 36 ; session prévenue) | ce qui a changé après le passage de sa part a été rejoué à part |
| Lot 3 — essai par le port de l'API | fait | 25/12, 09 h 37 à 09 h 42 | `http_every_word.py` (gratuit, aucun modèle appelé ; compte de preuve ; une session ouverte puis fermée). Le conteneur `lia-api-dev` est reparti seul à 07 h 06 et recharge de nouveau : son dernier démarrage (08 h 30) est postérieur à tous les fichiers des deux lots, aucun redémarrage n'est plus à demander. 140 recherches en HTTPS (90 dans les discussions, 40 dans l'historique des échanges, 10 dans l'écran Mémoire), comparées dans les deux sens à un calcul écrit à part, avec son propre repli des accents : 140 exactes, rien d'oublié, rien en trop, sur 1 059 messages ; les mêmes mots à l'envers, en capitales sans accents ou entre guillemets rendent la même réponse ; lues comme une seule chaîne, 1 des 50 combinaisons aurait été trouvée. Comptes de l'écran Mémoire exacts 50 sur 50 ; en pages de sept, aucune ligne deux fois ni sautée ; blanc, une lettre ou 201 caractères → 422, sans cookie → 401 ; 27 ms en médiane, 48 ms au 95ᵉ centile. Rejoués sur l'arbre du matin : 1 560 unitaires des deux lots → passed ; les 11 tests qui attendaient « Documents entiers » → verts | ce compte n'a ni directive ni fait durable : ces deux parties de l'écran n'ont été lues que vides ici, PostgreSQL les couvre (`test_memory_screen_search_db.py`). Reste, sur accord du propriétaire : un vrai tour de modèle qui appelle l'outil |
| Deux tours réels du lot 3 | fait : un juste, un FAUX | 25/12, 11 h 47 | accord du propriétaire à 11 h 37 ; `real_turns.py` dans `lia-api-dev`, compte de preuve, créneaux du dev tels quels (Claude Haiku 5.5, raisonnement bas pour la boucle et la réponse), deux échanges fictifs déposés puis demandés chacun à un moteur, tout retiré ensuite par identifiants. Pipeline : 12,4 s, 0,0071 € ; `search_conversations_tool` appelé une fois avec « plombier chaudière », deux mots séparés dans le message → 1 trouvé (0 avec l'ancienne lecture d'une seule chaîne), réponse juste. ReAct : 34,6 s, 0,0122 € ; l'outil n'est JAMAIS appelé (cinq recherches de souvenirs, puis agenda, mails, fichiers) et la réponse affirme « aucune trace », ce qui est faux | 0,0193 € en tout. La recherche du lot 3 est juste ; le tour ReAct a montré un défaut plus ancien, ligne suivante. Les quatre copies laissées dans l'historique par les tours de T1.9 ont été retirées par identifiants |
| Un outil que l'annonce des groupes tait n'est jamais cherché | corrigé, appliqué à l'arbre réel à 12 h 48 | 25/12, 11 h 55 à 13 h 10 | cause lue dans la requête journalisée : tous les outils sont différés, le modèle ne lit d'abord que la phrase de chaque groupe, et celle de `memory` ne disait que les souvenirs. Sur le catalogue entier (382 outils, 86 groupes), 166 outils n'étaient dits ni par leur usage ni par leur nom dans le prompt, 273 dans les espaces de noms d'OpenAI → 0 des deux côtés. Une seule fonction dit un groupe pour les deux fournisseurs (`tool_deferral.group_announcement` : la phrase, puis le nom des outils qu'elle peut taire). Trois descriptions devenues fausses le jour où un outil a rejoint leur domaine sont réécrites (`memory`, `sms` qui disait « No sending », `telephony` qui niait les appels passés) : l'analyseur du pipeline ne lit qu'elles. Tests écrits d'abord, rouges pour la bonne raison ; mutations 23 sur 23 (`mutate_announcement.py`) ; arbre réel, neuf parts (registre, modèles, nœuds, services, prompts, voix, téléphonie, `tests/agents`, toutes les gardes de `tests/unit`) → 18 320 passed, 6 rouges, aucun de ce changement : un d'une autre session (`draft_modifier.py`, écrit à 12 h 52), cinq qui lisent l'index git (fichiers neufs de plusieurs chantiers) ; ruff, black, `lint:cc`, `lint:hygiene`, garde des tailles, six instruments de documentation → exit 0 ; MyPy strict du back entier → Success, 5 548 fichiers (à 13 h 03 ; les deux erreurs vues à 12 h 53 étaient dans un fichier qu'une autre session écrivait) ; `semantic:check`, `lint:cycles`, `lint:mypy-debt` → exit 0 | prix : 942 jetons de plus dans la partie du prompt mise en cache (Claude), 2 290 dans les descriptions d'OpenAI ; aucun effet sur un modèle qui ne diffère pas ses outils. ADR-404 amendé, `REACT_EXECUTION_MODE.md`, règles de zone `models.md` et `agent-turn.md`, guide de création d'agent, skill `lia-agent-tool`. La question manquée rejoint l'instrument qui qualifie un modèle (`scripts/llm/tool_capacity_proof.py`, troisième cas) : ses deux premières visaient des outils que leur groupe annonçait. Vu sans rien dépenser : 24 tours ReAct du banc d'une autre session (12 h 57 à 13 h 10), sur le modèle qui avait échoué, ont trouvé et appelé leurs outils, trois appels du modèle par tour en médiane, comme avant ; aucun ne portait sur une ancienne discussion. NON PROUVÉ donc sur la question qui a échoué : à rejouer sur accord (≈ 0,012 € le tour, ≈ 0,016 € au plus les trois questions de l'instrument sur deux modèles). Aucun fichier neuf |
| Décisions du propriétaire sur les descriptions de domaine | prises | 25/12, 14 h 28 et 15 h 08 | « ok avec tes suggestions » : réécrire, mesures à l'appui, les descriptions des domaines qui taisent un outil ; ajouter un test qui oblige tout nouvel outil à être mentionné par son domaine ; rejouer la question ratée et poser les trois questions de l'instrument à deux modèles, ≈ 0,03 € en tout. Comparaison avant et après : « Complète, 0,65 € maximum » | le créneau d'analyse est resté à Claude Haiku 5.5 sans raisonnement (le propriétaire l'avait passé à Sonnet 5.6, puis remis lui-même) : un fonctionnement nominal se mesure sur ce qui sert d'ordinaire |
| Vingt descriptions de domaine réécrites, mesurées avant et après | fait, appliqué à l'arbre réel à 16 h 33 | 25/12, 14 h 35 à 16 h 33 | compte sans modèle : 45 outils de 13 domaines et 38 des 45 familles de réglages n'étaient dits par aucun mot de leur domaine. Requêtes écrites AVANT toute formulation, prompt réel, menu entier, 0,6103 € : moitié lue à l'aveugle, cinq langues, bon domaine 48 puis 69 sur 75, un domaine de trop 19 puis 5 ; étalonnage français 48 puis 70 sur 74 ; témoins 42 et 42 sur 43 ; pièges 35 et 35 sur 36 ; cas natifs 50 et 50 | la formulation finale donne 72 sur 75, chiffre qui n'est plus aveugle ; menu 14 634 → 15 277 jetons, ≈ 0,00006 € par tour ; `outils/descriptions/`, `resultats/descriptions/` |
| Un garde tient chaque domaine à dire chacun de ses outils | fait | 25/12, 16 h 33, affiné à 18 h 45 | `test_domain_says_its_tools_guard.py` : les mots copiés de chaque phrase, à côté des outils qu'ils annoncent ; un outil qui rejoint un domaine rougit tant que la phrase ne le dit pas, des mots retirés aussi, et des mots lus après « NOT for » n'annoncent rien | un test, pas un refus au démarrage : une formulation n'arrête jamais la production ; à INDEXER |
| Trois défauts sortis de ce compte | corrigés, appliqués à 16 h 33 et 18 h 14 | 25/12 | (1) les quatre outils d'autodiagnostic n'étaient proposés à AUCUN plan depuis août : trois lectures du domaine d'un agent, dont une dans son nom ; une seule porte désormais, `domain_taxonomy.home_domain`. (2) `devops` figurait au menu des comptes qui ne peuvent en utiliser aucun outil. (3) la même lecture dans sept autres modules : liens entre valeurs dits au planificateur, vérificateur, fermeture du catalogue, initiative, documents trouvés, groupes de la boucle ReAct, et l'inventaire d'audit | `test_agent_domain_registration.py` refuse toute nouvelle lecture d'un nom d'agent (13 anciennes versions de fichiers refusées, vérifié) |
| Question ratée rejouée, instrument posé à deux modèles | fait : JUSTE | 25/12, 18 h 19 et 18 h 21 | `real_turns.py`, compte de preuve, mêmes créneaux que le tour raté : `search_conversations_tool` appelé en premier, message retrouvé, les trois faits dans la réponse, 23,8 s, 0,0115 € ; traces retirées par identifiants. `tool_capacity_proof --deferred-only` : 3 questions sur 3 pour Claude Haiku 5.5 et pour gpt-6-luna, 382 outils, 0,0079 € | OpenAI accepte donc des descriptions d'espace de noms jusqu'à 1 023 caractères ; un seul tour réel, un seul tirage |
| Suites, portes et mutations des descriptions et de la porte | fait | 25/12, 16 h 39 à 19 h 09 | trois files sur l'arbre réel : 8 071, 10 870 et 8 025 passed ; gardes de la racine, registre et scripts rejoués après les dernières retouches : 6 562 passed ; intégration, services jetables : 84 passed ; MyPy strict du back entier → Success (5 550 fichiers) ; cycles, complexité, dette MyPy, hygiène, contrats sémantiques → exit 0 ; 33 mutants, tous attrapés sauf un équivalent ; plafonds de taille abaissés (`semantic_validator.py` 824, `emails_tools.py` 870) | cinq tests de quatre gardes attendent l'index git (99 fichiers neufs de plusieurs sessions, tous sur le disque ; les mêmes instruments sont verts en lecture de l'arbre) ; 130 tests au vrai navigateur ne tournent pas sur ce poste Windows (marqués `integration`, joués sous Linux) ; un test de `test_for_each_confirm_replay.py` vu rouge une fois à 16 h 39, vert 12 fois sur 12 seul et dans la file |
| Constaté en chemin, laissé au choix du propriétaire | proposé, rien de changé | 25/12, 18 h 30 | l'enrichissement web d'une réponse part aussi quand la question ne porte que sur ce que la personne a dit ou confié : 11 des 26 tours de dev concernés ; sur la question de la croisière il a ramené un navire homonyme, que la réponse a pris soin d'écarter | comportement d'origine ; le couper retire du contexte aux questions mixtes. Second point de lecture du cache après les domaines : une analyse relue ≈ 0,0004 € au lieu de ≈ 0,00096 € |
| D5 — deux nombres de plus dans les journaux d'une recherche | fait, appliqué à l'arbre réel à 20 h 00 | 25/12, 19 h 53 à 20 h 10 | accord du propriétaire (« ok ») après explication ; tests écrits d'abord, 5 rouges sur `KeyError`, puis `test_jev_rerank.py` → 108 passed, le reste de `rag_spaces` → 1 015 passed, gardes de journaux et de taille, outil de documents → 98 passed ; PostgreSQL → 45 passed, dont la recherche de bout en bout qui compte 0, 1 et 1 ; 10 mutations sur 10 attrapées (`outils/lot1/mutate_counts.py`) ; MyPy strict, ruff, black, hygiène, portes de documentation → exit 0 ; dev rechargé et sain à 20 h 02 | le compte prévu au plan se prenait dans l'ordre de JEV, avant la coupe au budget de texte : il aurait compté des passages jamais montrés (8 recherches sur 17 coupées en production le 23/12). Il se prend donc sur ce que la recherche rend ; lecteur prêt : `outils/lot1/read_counts.py` |
