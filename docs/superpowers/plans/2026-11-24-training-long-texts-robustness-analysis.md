# Entraînement : textes longs, fenêtre, cache et voix — analyse préalable

Date : 24 novembre 2026, nuit. Périmètre : le moteur d'entraînement partagé (`domains/training`),
donc le Quartier des langues ET le Théâtre, écrit ET oral, plus le même défaut hors entraînement.
Statut : analyse, aucun code métier. Elle suit la revue de robustesse du lot L11
([plan v2](2026-11-19-language-quarter-v2.md), journal de revue) et le « go » du propriétaire sur
ses six propositions. Toute hypothèse ci-dessous a été confrontée au code ou mesurée ; ce qui reste
à prouver est marqué **À PROUVER** avec la preuve attendue.

---

## 1. Synthèse d'alignement

### 1.1 Intention réelle

Une personne peut coller un long texte partout (une scène, une liste de vocabulaire, un document,
un long message) et parler longtemps. Trois promesses en découlent, que le lot L11 ne tient
qu'en partie :

1. **Rien n'échoue en silence, rien de payé n'est perdu** : une limite qui va bloquer se dit
   AVANT que la personne investisse, jamais après un appel payé.
2. **Une borne publiée est une borne tenue par toute la chaîne** (ADR-184) : si le formulaire
   accepte 32 tours de 12 000 caractères, la conversation, le bilan et la voix les tiennent, ou
   disent exactement ce qu'ils n'ont pas lu.
3. **Le coût suit l'usage sans jamais retirer de contexte au modèle** (directive du 24/09) : le
   levier est le cache, jamais une coupe d'historique décidée pour économiser.

### 1.2 Périmètre cible (les six points validés, précisés par l'analyse)

| # | Point | Ce que l'analyse en a fait |
|---|---|---|
| 1 | Fenêtre d'historique à l'écrit | Confirmé, ÉLARGI : il faut aussi refuser dès l'enregistrement une scène qui, seule, ne tient pas (sinon séance inutilisable) |
| 2 | Garde générique des bornes + recensement | Recensement FAIT : le défaut existe aussi dans l'écriture et les assistances des Outils (§2.9) |
| 3 | Cache des appels d'entraînement | RESSERRÉ : seulement les appels qui se répètent dans une séance (partenaire, aide) |
| 4 | Budget oral dérivé du modèle | Confirmé, AGGRAVÉ : limites vendeur contradictoires (Fish Audio) et compression vocale incompatible avec de longues instructions (§2.7) |
| 5 | Champ obligatoire hors borne | Reste une décision métier (Q1) |
| 6 | Preuves payantes | Budgets chiffrés (Q3) ; une partie oral demande un compte et une clé (Q3) |

### 1.3 Valeur

- **Auto-hébergement** : sur un créneau à petite fenêtre (modèle local, plafond par défaut 32 768),
  une scène collée longue rend aujourd'hui l'entraînement inutilisable en cours de séance, et une
  scène chinoise longue empêche même la fiche (§2.2). C'est la promesse « textes longs » d'L11
  qui n'est pas tenue partout.
- **Production** : rien n'y casse aujourd'hui (fenêtre d'1 million) ; la valeur y est le coût des
  longues séances (§3.1) et la voix (§2.7).
- **Hors entraînement** : 21 bornes de sortie atteignables qu'aucun prompt ne dit (§2.9), même
  cause que l'incident du 24/11.

### 1.4 Arbitrages retenus (le COMMENT, décidé)

| Id | Arbitrage | Justification (pattern en place) |
|---|---|---|
| A1 | UN mécanisme de fenêtre pour l'écrit et l'oral : `live_budget.fitted` généralisé (rendu → nombre de tours omis), deux budgets | « Une porte » ; le mécanisme existe, testé, pour l'oral |
| A2 | Budget écrit = fenêtre du créneau − `max_tokens` du créneau − surcoût, compté par l'estimateur actuel (`invoke.prompt_tokens`) | Même calcul que le refus actuel (`invoke.py:143-145`) : ce qui tenait avant tient à l'identique |
| A3 | Le partenaire, l'aide et la recherche en cours de séance omettent les tours les plus anciens ; le modèle en est averti par la phrase déjà utilisée à l'oral | ADR-284 : une instruction par contexte, émise seulement quand le contenu existe |
| A4 | Le bilan lit les tours les plus récents qui tiennent ; son enregistrement garde EXACTEMENT les tours lus (`evidence_ids`) ; l'écran dit « ce bilan porte sur les N derniers échanges sur M » | ADR-185 : une coupe se dit ; le champ existe déjà (`DebriefRecord`, `FeedbackRecord`) |
| A5 | Une scène qui ne tient pas, même sans aucun tour, est refusée à l'enregistrement de la préparation (création et modification), avec le champ à raccourcir ; le refus à l'appel reste le filet | « Une panne se dit avant que la personne investisse » |
| A6 | Le partenaire qui ne relit plus le début le dit à la personne, une fois, en ligne discrète dans la conversation | « Une coupe se dit » ; décidé, pas une question |
| A7 | Cache : seuls les appels répétés (partenaire, aide) placent la scène au-dessus du repère `DYNAMIC_CONTEXT_MARKER` ; fiche, bilan, exercices et recherche restent sans repère | Un appel unique paierait l'écriture sans jamais relire (ADR-309) |
| A8 | Budget oral déclaré par modèle vocal (`LiveModelCapabilities`), complétude vérifiée au démarrage ; tant qu'un vendeur n'est pas mesuré, la valeur actuelle (12 000) reste | « Déclaré, jamais déduit » ; ne jamais régresser sur une limite non prouvée |
| A9 | Pour un fournisseur à compression vocale, la cible et le seuil de compression d'une séance d'entraînement restent au-dessus de la taille de ses instructions | Sinon la compression ne peut pas atteindre sa cible (§2.7) |
| A10 | Garde générique par REGISTRE : chaque borne de chaque schéma de sortie est déclarée « dite » (constante + paramètre du prompt), « tolérée » ou « inatteignable » (avec raison) ; la dette existante hors entraînement est une liste qui ne fait que diminuer | « Déclaré, jamais déduit » ; une garde qui lit des noms ne valide que des noms (preuve par fixture rouge) |
| A11 | Aucune modification de la porte `structured_output.py` / `anthropic_schema.py` (chantier en cours d'une autre session) : la dette hors entraînement se corrige dans les PROMPTS des domaines | Ne pas écrire dans un chantier parallèle non commité |
| A12 | Observabilité par journaux structurés (faits seulement), pas de nouvelle métrique Prometheus | L'entraînement n'a ni métrique ni panneau ; une métrique sans panneau est interdite (cliquet) ; jetons et cache sont déjà visibles par créneau |
| A13 | Estimateur : marge ×2 conservée ; chaque appel journalise le rapport « jetons comptés par le fournisseur / estimation » pour la recalibrer sur des données | Une seule mesure aujourd'hui (1,56) ; décider sur données |
| A14 | Aucune nouvelle source dans `apps/web/src` si on peut l'éviter : les lignes d'écran vont dans les composants existants | Garde Tailwind déjà rouge (2 502 > 2 500) par d'autres sessions |

### 1.5 Questions résiduelles bloquantes (décisions métier)

- **Q1 — Champ de prose obligatoire qui dépasse sa borne** (consigne du partenaire, résumé du bilan…).
  (a) garder le refus de toute la réponse (aujourd'hui) ; (b) couper à la dernière phrase entière
  sous la borne quand le dépassement est d'au plus 25 %, refuser au-delà. **Recommandation : (b)**.
  Ce que (b) change : un texte du modèle peut arriver amputé de sa fin (journalisé) ; ce qu'il
  évite : une fiche payée perdue. Touche ADR-184/284 (« réparer ce qui est mécaniquement réparable »).
- **Q2 — Rôle de la scène dans le cache (A7)** : la scène (texte de la personne, documents, ticket)
  passe du message utilisateur au message système, toujours enveloppée comme contenu externe —
  comme la boucle ReAct le fait déjà pour les documents des espaces (`react_turn_layout.py:167-185`).
  Changement de posture de confiance assumé ? **Recommandation : oui**.
- **Q3 — Budgets et comptes des preuves payantes** :
  - écrit, deux familles de modèles (exercices depuis une liste collée, Théâtre avec longs documents,
    longue séance avec fenêtre forcée petite) : **environ 0,35 €** ;
  - oral : limite réelle d'invite chez Fish Audio et ElevenLabs, comportement de la compression
    vocale avec 12 000 jetons d'instructions : **sur quel compte et quelle clé** (la voix utilise la
    clé de la personne), et **quel budget** ;
  - optionnel pour Q1 : 10 fiches par famille sur scène longue pour mesurer le taux de dépassement,
    environ 0,25 € par famille.
- **Q4 — Dette hors entraînement** (écriture, assistances des Outils, §2.9) : la corriger dans ce
  programme (prompts seulement, garde commune), ou la laisser à la session qui travaille sur la
  porte des réponses structurées ? **Recommandation : dans ce programme**, sans toucher la porte.

---

## 2. Dépouillement et analyse systémique

### 2.1 Faits vérifiés (preuve)

| Id | Fait | Preuve |
|---|---|---|
| F1 | À l'écrit, chaque appel renvoie TOUTE la conversation ; rien n'est omis | `language_quarter.py:298` (`_dialogue`), `theatre.py:116` (`private_context`, `skipped=0` à l'écrit) |
| F2 | Un prompt trop grand est refusé AVANT envoi, donc sans dépense : `training_context_limit` | `invoke.py:143-145` |
| F3 | La personne voit « Cette répétition dépasse le contexte autorisé du modèle. Prépare un exercice plus court. » | `locales/fr/translation.json` (`training_context_limit`) |
| F4 | Bornes publiées : 32 tours, 12 000 caractères par message, scène 12 000 + objectif 4 000, documents 24 000 | `core/constants.py:2446-2472` |
| F5 | Production : les 5 créneaux d'entraînement ont une fenêtre de 1 000 000 de jetons (`verified`), un prix de cache, `max_tokens` 5 000 à 10 000 | lecture seule du 24/11 (`llm_config_overrides` × `llm_models`) |
| F6 | Modèle local : fenêtre plafonnée par défaut à 32 768 ; modèle inconnu : 128 000 | `OLLAMA_NUM_CTX_DEFAULT_CAP`, `DEFAULT_CONTEXT_WINDOW` (`core/config/llm.py:168`) |
| F7 | Les enregistrements de bilan gardent déjà `evidence_ids` (« dialogue offert au coach »), lus par l'écran | `language_schemas.py:240`, `feedback.py:143`, `types/language.ts:258`, `types/training.ts:114` |
| F8 | Mais à la publication, `evidence_ids` = TOUT le dialogue du moment, pas ce qui a été lu | `language_publication.py:203`, `executions.py:330` |
| F9 | Aucun prompt d'entraînement ne porte `DYNAMIC_CONTEXT_MARKER` ; la scène voyage dans le message utilisateur ; les adaptateurs ne marquent que les rôles d'instruction | `core/prompt_layout.py` (docstring), `anthropic_payload.py` (`mark_static_system_prefix`) |
| F10 | Production, 30 jours : 25 appels d'entraînement, 0 jeton lu en cache, 0 écrit ; aucune réplique écrite du partenaire | lecture seule `token_usage_logs` du 24/11 |
| F11 | Précédent : la boucle ReAct place du contenu externe enveloppé dans des messages système | `react_turn_layout.py:167-185` |
| F12 | Oral : un seul budget (12 000 jetons) pour tous les fournisseurs ; `LiveModelCapabilities` ne déclare aucune capacité d'instructions ; le modèle choisi est connu à la construction | `live_budget.py:37`, `providers/protocol.py:63`, `live_inputs.py:30` (`chosen.model`) |
| F13 | Compression vocale envoyée à un fournisseur : déclenchement 25 000, cible 8 000 | `LIVE_CONTEXT_TRIGGER/TARGET_TOKENS_DEFAULT` (`core/constants.py:8586`), `gemini.py:309` |
| F14 | Fish Audio reçoit les instructions comme remplacement d'invite, sans borne côté LIA | `fishaudio_live.py:234` |
| F15 | Les tests de bornes énumèrent chaque champ à la main | `tests/unit/domains/training/test_language.py:158-245` |
| F16 | `invoke` et `_complete_answer` sont à une complexité de 13 (interdit à 15) ; `language_quarter.py` 416 lignes logiques sur 600 | `scripts/audit/measure_cc.py`, `measure_sloc.py` |
| F17 | L'entraînement n'a ni métrique Prometheus ni panneau ; ses jetons sont visibles par créneau dans les métriques LLM | recherche dans `infrastructure/observability` |
| F18 | Les boutons qui révoqueraient un appel payé attendent sa fin (correctif du 24/11) ; 43/43 parcours navigateur verts | `TheatreControls.runBusy`, passage e2e du 24/11 23 h 58 |

### 2.2 Simulation gratuite : ce que pèse chaque appel écrit

Rendu réel des messages (`policy.messages_for`), compté par l'estimateur de production (marge ×2
comprise), comparé à la fenêtre moins le `max_tokens` par défaut du créneau. Texte naturel
espagnol ou chinois (des caractères répétés fausseraient le comptage). Script :
`window_simulation.py` (bloc-notes de session ; à reprendre en fixture de test, §4).

| Cas | Appel | Estimation | 32 768 | 128 000 | 1 000 000 |
|---|---|---:|---|---|---|
| Espagnol, scène 2 000, 20 tours courts | bilan | 16 398 | tient | tient | tient |
| Espagnol, scène 12 000 + 4 000, 32 tours 1 000/600 | partenaire | 39 740 | **refus** | tient | tient |
| idem | bilan | 44 046 | **refus** | tient | tient |
| Espagnol, messages au maximum publié (12 000/4 000), 32 tours | partenaire | 251 704 | **refus** | **refus** | tient |
| idem | bilan | 256 010 | **refus** | **refus** | tient |
| Chinois, scène 12 000 + 4 000, AUCUN tour | fiche | 29 298 | **refus** | tient | tient |
| Théâtre, préparation et 2 documents au maximum, 0 tour | réplique | 25 960 | tient | tient | tient |
| idem, 32 tours 1 000/600 | réplique | 59 486 | **refus** | tient | tient |
| Théâtre en chinois, préparation au maximum, 0 tour | réplique | 87 476 | **refus** | tient | tient |

Lecture : (1) une séance ordinaire tient partout ; (2) les bornes publiées ne sont tenues qu'avec
une très grande fenêtre ; (3) sur petite fenêtre, une scène longue rend la séance inutilisable dès
le début (chinois) ou en cours (espagnol) ; (4) la production n'est pas touchée aujourd'hui.

### 2.3 Hypothèses, confrontées

| Id | Hypothèse | Statut |
|---|---|---|
| H1 | Le mécanisme de l'oral (`fitted`) peut servir à l'écrit | VRAI en principe : il prend un rendu paramétré par le nombre de tours omis ; à généraliser (il renvoie un texte, il faut aussi le nombre omis et une fonction de mesure) |
| H2 | Il faut un nouveau champ pour dire ce qu'un bilan a lu | FAUX : `evidence_ids` existe, est exposé à l'écran ; seule sa VALEUR doit devenir « ce qui a été lu » (F8) |
| H3 | Le rythme d'échange (ADR-311) peut décider du cache d'entraînement | FAUX : il règle la seule boucle ReAct ; l'unité pertinente ici est le type d'appel |
| H4 | Déplacer la scène dans le système est inédit | FAUX : précédent ReAct (F11) ; reste un changement de posture (Q2) |
| H5 | La limite de 16 384 jetons citée pour un fournisseur vocal est fondée | VRAI : blog des développeurs du fournisseur et message d'erreur de l'API (instructions + outils), fenêtre 32 768, sortie 4 096 par réponse |
| H6 | Les fournisseurs vocaux tiennent 12 000 jetons d'instructions | **NON PROUVÉ** : Fish Audio se contredit (32 000 jetons sur sa page de configuration, 4 000 caractères dans son guide) ; ElevenLabs ne documente rien. À PROUVER (Q3) |
| H7 | La compression vocale garde les instructions | **NON PROUVÉ** : seule une bibliothèque tierce l'affirme ; la doc officielle dit seulement cible < seuil. À PROUVER (Q3) |
| H8 | Le défaut « borne dite par le seul schéma » se limite à l'entraînement | FAUX : écriture et assistances des Outils (§2.9) ; les 23 autres schémas de la porte n'ont aucune borne de texte |
| H9 | Une scène trop longue est vue tôt | FAUX aujourd'hui : vue au premier appel payant (fiche) ou, au Théâtre, après le démarrage |
| H10 | La fenêtre ne change rien quand tout tient | À GARANTIR par test : messages octet pour octet identiques à aujourd'hui quand rien n'est omis |

### 2.4 Biais traqués

- **Faux positif évité** : « `evidence_ids` dit ce que le coach a lu » — non, il dit ce qui existait
  à la publication (F8).
- **Faux positif évité** : « le cache est déjà actif chez les fournisseurs automatiques » — vrai pour
  le préfixe stable (système + début du JSON, la conversation étant en dernier), mais la production
  ne l'a jamais exercé (F10) et les fournisseurs à marquage explicite n'en profitent pas (F9).
- **Faux négatif évité** : réinventer un découpeur — le mécanisme existe (H1).
- **Faux négatif évité** : réinventer un champ de couverture — il existe (H2).
- **Faux positif évité** : « le défaut des bornes est partout dans LIA » — recensé, il est circonscrit (H8).

### 2.5 Flux de bout en bout (après les lots)

1. La personne enregistre sa préparation → le serveur vérifie que la scène tient seule dans le plus
   petit budget des appels qui la lisent (A5) → sinon refus dit, saisie gardée.
2. Elle demande la fiche, puis parle → chaque appel construit ses messages avec 0 tour omis ; s'il
   ne tient pas, le mécanisme commun cherche le plus petit nombre de tours omis (A1-A3).
3. La réplique publiée garde, si des tours ont été omis, à partir de quel tour elle a lu (A6).
4. Le bilan lit ce qui tient ; son enregistrement garde les tours lus ; l'écran dit la couverture (A4).
5. À l'oral, le budget vient de la capacité déclarée du modèle vocal choisi (A8), et la compression
   d'une séance d'entraînement reste au-dessus des instructions (A9).

### 2.6 Contrats et modèles touchés

| Élément | Changement | Compatibilité |
|---|---|---|
| `TrainingPolicy.messages_for` | paramètre `skipped` (tours omis), défaut 0 | interne ; les deux politiques |
| `TrainingPolicy.live_prompt` | reçoit le budget du modèle vocal choisi | interne |
| `DebriefRecord.evidence_ids`, `FeedbackRecord.evidence_ids` | valeur = tours LUS | même forme ; anciens enregistrements = tout lu, vrai |
| `Evidence` (réplique générée) | champ optionnel « lu à partir du tour n », absent sinon | contenu chiffré en JSON, pas de migration ; modèle `frozen`/`extra=forbid` : lecture des anciens contenus à tester |
| `LiveModelCapabilities` | champ déclaré de capacité d'instructions | complétude au démarrage (les 4 fournisseurs, modèles Gemini et inconnu) |
| API préparation (POST/PATCH) | nouveau refus `training_scene_too_long` (422) avec le champ | nouveau code ; i18n ×6 ; l'écran le dit |
| Prompts écrits (partenaire, aide, coach, réplique et bilan du Théâtre) | paramètre de note d'omission, vide quand rien n'est omis | garde des paramètres produits |
| Fichier de lignes | la phrase d'omission sert l'écrit et l'oral ; une phrase propre au bilan | `PromptName` |
| Export du compte | inclut le nouveau champ optionnel | test d'aller-retour |

### 2.7 La voix : ce que l'analyse a trouvé

- Chez le fournisseur qui documente 16 384 jetons (instructions + outils, fenêtre 32 768), des
  instructions de 12 000 jetons laissent environ 16 000 jetons à la conversation avant troncature :
  une longue scène écourte la mémoire de l'échange vocal.
- Chez le fournisseur à compression (déclenchement 25 000, cible 8 000) : si les instructions
  comptent et restent, 12 000 jetons d'instructions dépassent la cible ; la compression ne peut
  alors que tout retirer de la conversation, ou échouer. **À PROUVER** (H7), d'où A9.
- Chez Fish Audio (Théâtre oral) : si la vraie limite est 4 000 caractères, toute scène un peu
  longue est refusée par le vendeur ; si c'est 32 000 jetons, 12 000 tiennent. **À PROUVER** (H6).
- Chez ElevenLabs : aucune limite documentée. **À PROUVER** (H6).
- Aujourd'hui, un refus vendeur se lit par `VoiceVendorRefusal` (deux faits) : il est dit, pas
  expliqué. Après A8, il est prévenu avant toute connexion (`training_live_context_too_long`).

### 2.8 Cas limites

Nominaux et alternatifs : rien omis (identité stricte) ; omission croissante tour après tour ;
aide pendant une séance longue (vue « apprenant », consigne masquée) ; recherche en cours de
séance au Théâtre ; reprise d'une séance héritée (`inherited_evidence_count`) ; carte refaite ;
préparation modifiée après des tours ; reprise orale (génération > 1).

Limites : scène seule trop longue (refus à l'enregistrement, filet à l'appel) ; tours omis = tous
(seule la scène reste) ; fenêtre inconnue (valeur de table) ; administrateur qui change le modèle
ou `max_tokens` du créneau entre deux appels (recalcul à chaque appel) ; scène acceptée puis
créneau réduit (refus à l'appel, dit) ; chinois et emoji ; texte sans ponctuation finale (Q1) ;
bilan qui cite un tour non lu (impossible : la validation lit les preuves existantes).

Dégradés : estimation coûteuse sur très long texte (borner le nombre de rendus, mesurer) ; modèle
vocal sans capacité déclarée (valeur prudente déclarée, jamais une déduction) ; vendeur qui refuse
malgré le budget (refus vendeur dit) ; pile de dev recréée pendant une preuve (preuve rejouée,
budget redemandé).

### 2.9 Recensement hors entraînement (porte des réponses structurées)

30 appels de la porte ; 23 schémas résolus statiquement sans aucune borne de texte. Bornes de
SORTIE atteignables qu'aucun prompt ne dit :

| Domaine | Schéma | Bornes non dites (atteignables) |
|---|---|---|
| Écriture | `ModelProposal`, `ModelReview`, `ModelSummary`, `WordDocumentProposal` | note ≤ 2 400, citations ≤ 6, bloc ≤ 4 000 (et 1 600 blocs, 240 000 caractères : inatteignables en pratique) |
| Assistances des Outils | `MemoryProposalDraft` | contenu ≤ 500, sujet ≤ 100, nuance ≤ 300, preuve ≤ 8 000 |
| | `ProposedReminder` | contenu ≤ 2 000 |
| | `SearchQuery` | requête ≤ 400 |
| | `EventDraft`, `TaskDraft`, `ProposedTicket` | titres ≤ 1 024, descriptions ≤ 8 192 / 8 000 (peu atteignables) |

Les schémas de REQUÊTE des assistances (consignes de 500 caractères, identifiants) ne sont pas
concernés. Vu en passant : `tool_assists.schemas` ne s'importe pas en premier (cycle
`agents.tools` ↔ `emails.content_generation`) — à confronter au cliquet des cycles (T0).

---

## 3. Piliers transverses

### 3.1 LLM, jetons, coûts, quotas

- **Ce que paie la plateforme** : les appels d'entraînement tournent sur la clé du déploiement ; le
  plafond du compte et le budget du jour de l'instance s'appliquent déjà (`enforce_usage_limit`,
  ADR-272). La fenêtre ne change pas QUI paie ; elle transforme des refus (gratuits) en appels
  (payés) quand la conversation dépasse la fenêtre : c'est voulu, la personne obtient sa réplique.
- **Taille par unité utile** (directive du 17/11) : une réplique du partenaire montre au plus
  4 000 caractères ; elle relit la scène et l'échange, ce qui est son travail de fond (pas
  d'agrément) ; on ne coupe donc pas l'historique pour le coût (directive du 24/09).
- **Le levier coût est le cache (A7)** : partie stable d'une réplique (instructions + scène + fiche)
  mesurée de 2 600 jetons (scène ordinaire) à 5 500 jetons (scène collée maximale). Avec marquage
  explicite, sur 32 tours : sans cache environ 176 000 jetons d'entrée stable, avec cache environ
  24 000 (une écriture à 1,25, puis des lectures à 0,1). Gain réel seulement quand les tours se
  suivent à moins de la durée de vie du cache ; nul aujourd'hui en production (F10).
- **Ce que le cache ne couvre pas** : la conversation qui grandit reste refacturée à chaque tour
  chez un fournisseur à marquage explicite (elle est dans un seul bloc JSON). Le couvrir demanderait
  d'envoyer l'échange comme une suite de messages avec un point de lecture glissant (ADR-362) :
  refonte du format, re-mesure de qualité payante. **Différé**, à rouvrir si l'usage écrit décolle.
- **Estimateur** : marge ×2 sur une seule mesure (1,56) ; elle fait refuser, sur petite fenêtre,
  des prompts qui auraient tenu (bande 1,56-2). A13 collecte les données pour la recalibrer.
- **Quotas et limites de débit** : aucun nouvel appel n'est créé (la fenêtre réutilise l'appel
  existant ; le refus précoce n'appelle aucun modèle). Mode plateforme sans clé personnelle :
  inchangé. Voix : toujours la clé de la personne, coût montré, jamais enregistré (ADR-300).

### 3.2 Registres, mémoire, persistance

- L'entraînement n'est pas un outil : pas d'`agent_effects` ni de consultation nouvelle. Les
  exécutions (`training_executions`), l'usage et les barrières de révision ne changent pas.
- Le contenu de séance est un JSON chiffré typé (`AttemptContent`) : les nouveaux champs sont
  optionnels, sans migration ; aller-retour (lecture d'un ancien contenu, export, copie, point de
  reprise) testé.
- Le carnet n'est pas touché ; un bilan partiel n'ajoute au carnet que ce qu'il a lu (déjà le cas :
  il ne cite que des tours existants).

### 3.3 Écran, ergonomie, mobile

- Bilan (langues et Théâtre) : une ligne sous le titre, texte simple, nombres exacts, dans les
  composants existants (`LanguageDebriefPanel.tsx`, `TheatreFeedbackReport.tsx`).
- Conversation : une ligne discrète, une seule fois, au premier tour où le partenaire ne relit plus
  le début.
- Préparation : le refus « scène trop longue » s'affiche comme les autres erreurs du formulaire,
  saisie gardée, champ désigné ; aucune nouvelle commande.
- Mobile d'abord : uniquement du texte qui se replie ; aucune largeur fixe. Accessibilité : texte
  statique (pas de zone vivante) ; le refus est annoncé par le mécanisme d'erreur existant.
- i18n : nouvelles clés dans les 6 langues ; FAQ (Quartier des langues, Théâtre) dans les 6.

---

## 4. Cartographie des impacts et matrice des risques

| Couche | Direct | Indirect |
|---|---|---|
| Serveur | `invoke.py` (un appel au mécanisme), nouveau module de fenêtre, les deux politiques, publication (tours lus), service de préparation (refus précoce), oral (budget par modèle, compression) | export, points de reprise, copie de séance, tests des paramètres de prompts |
| Prompts | 5 prompts écrits (note d'omission), 2 prompts répétés (repère de cache), fichier de lignes | garde des paramètres produits ; journal ADR-284 |
| Base | aucune migration | JSON chiffré : compatibilité de lecture |
| Écran | 2 panneaux de bilan, la conversation, les formulaires de préparation | parité i18n, FAQ |
| LLM | messages identiques quand rien n'est omis ; scène déplacée pour 2 appels | cache par créneau, facturation de l'écriture de cache déjà comptée (`cache_write`) |
| Hors entraînement | prompts de l'écriture et des assistances (Q4) | garde commune ; coordination avec la session « porte structurée » |

| Id | Risque | Probabilité | Impact | Mitigation | Preuve |
|---|---|---|---|---|---|
| R1 | Régression quand rien n'est omis | moyenne | élevé | identité octet pour octet des messages à 0 omis | TU sur chaque appel des deux politiques |
| R2 | Bilan partiel perçu comme moins bon | faible (prod) | moyen | couverture dite exactement ; seulement au-delà de la fenêtre | TU + e2e |
| R3 | Coût CPU du comptage répété | moyenne | moyen | compter chaque tour une fois et additionner, un seul rendu de vérification | TU de performance bornée |
| R4 | Scène au système : posture de confiance | faible | moyen | enveloppe de contenu externe conservée ; décision Q2 | TU : enveloppe présente |
| R5 | Cache payé sans relecture | moyenne | faible | seuls les appels répétés sont marqués | lecture `token_usage_logs` après déploiement (lu/écrit par créneau) |
| R6 | Capacité vocale déclarée fausse | élevée (non documentée) | élevé | valeur actuelle tant que non mesurée ; preuve payante | complétude au démarrage + preuve Q3 |
| R7 | Compression vocale qui vide la conversation | inconnue | élevé | cible et seuil au-dessus des instructions | TU des paramètres + preuve Q3 |
| R8 | Garde trop stricte (bornes inatteignables) | moyenne | faible | catégorie « inatteignable » avec raison | fixture rouge |
| R9 | Conflit avec la session « porte structurée » | moyenne | élevé | aucune écriture dans la porte ; prompts seulement | revue du diff |
| R10 | Garde Tailwind (déjà rouge) | élevée | faible | aucun nouveau fichier source web | garde |
| R11 | Cliquets complexité / taille | élevée | moyen | module dédié ; `invoke` et `_complete_answer` ne grossissent pas | cliquets |
| R12 | Refus précoce trop prudent (marge ×2) | moyenne | moyen | même estimateur qu'à l'appel (cohérent) ; recalibrage A13 | TU |
| R13 | Créneau réduit après l'enregistrement | faible | moyen | refus à l'appel conservé, dit | TU |
| R14 | Dérive i18n / FAQ | faible | faible | parité stricte, FAQ ×6 | `lint:i18n` |
| R15 | Pile de dev recréée pendant une preuve (vécu 2 fois le 24/11) | élevée | moyen | preuves sur un serveur autonome dédié, rejouées ; budget redemandé si perdu | — |

---

## 5. Plan de test directeur (socle TDD)

### 5.1 Matrice

| Niveau | Ce qui est prouvé |
|---|---|
| TU serveur | mécanisme de fenêtre (plus petit nombre omis, monotonie, rendu déterministe, refus quand la scène seule dépasse) ; chaque appel des deux politiques avec 0 et k omis ; note présente seulement si k > 0 ; tours lus publiés ; refus précoce (chinois, bornes maximales, petite fenêtre) ; capacité vocale complète et budget par modèle ; compression au-dessus des instructions ; registre des bornes (complétude, fixture rouge d'un champ ajouté sans déclaration) ; disposition de cache (message système identique entre deux tours d'une séance, repère à sa place, appels uniques sans repère) ; journaux sans contenu (garde) |
| Intégration PostgreSQL | séance longue sur créneau forcé à petite fenêtre : réplique avec omission, bilan partiel, enregistrement exact, barrières de révision intactes ; refus à l'enregistrement (création, modification) ; export et copie avec le nouveau champ ; ancien contenu relu |
| Vitest | ligne de couverture du bilan (nombres exacts, en et fr) ; ligne d'omission dans la conversation ; refus « scène trop longue » qui garde la saisie ; raisons orales |
| E2E hermétiques | bilan partiel affiché ; refus à l'enregistrement ; parcours Quartier des langues et Théâtre existants (43) |
| Simulations (gratuites, avant le code) | la simulation §2.2 devient une fixture : 32 768 / 128 000 / 1 000 000 × espagnol / chinois × ordinaire / collé / maximum ; les verdicts attendus deviennent des assertions |
| Preuves payantes (Q3) | deux familles : exercices depuis une liste collée, Théâtre documents longs, séance longue à fenêtre forcée petite (le partenaire continue, le bilan dit sa couverture) ; oral : limites réelles Fish Audio / ElevenLabs, compression avec instructions longues |

### 5.2 Scénarios à éprouver avant et pendant le développement

1. Identité stricte à 0 omis, pour chaque appel des deux politiques (rouge si un octet change).
2. Fenêtre de 32 768 : tour 1 tient, tour n omet, tour n+1 omet davantage, jamais moins.
3. Scène chinoise maximale : refus à l'enregistrement, saisie gardée.
4. Bilan après omissions : `evidence_ids` = les tours lus, l'écran dit « N sur M ».
5. Administrateur qui baisse `max_tokens` entre deux tours : recalcul.
6. Reprise orale après une longue conversation : budget du modèle choisi, note d'omission.
7. Registre : un champ borné ajouté à un schéma sans déclaration → garde rouge.
8. Cache : deux tours consécutifs d'une séance → message système identique ; fiche et bilan sans repère.

---

## 6. Plan d'actions séquencé

Chaque lot : test rouge d'abord, code, portes, revue à froid, ligne au journal de revue.

| Lot | Contenu | Dépend de | Fichiers principaux | Cliquets / portes |
|---|---|---|---|---|
| T0 | Hygiène : L11 + correctif des boutons commités par le propriétaire ; vérifier le cycle d'import vu en passant contre le cliquet | — | — | `task lint` |
| T1 | Mécanisme de fenêtre commun (généralise `fitted` : rendu, nombre omis, mesure) ; l'oral l'utilise, comportement inchangé | T0 | nouveau `training/history_window.py`, `live_budget.py` | CC, taille |
| T2 | Fenêtre écrite : `messages_for(skipped)` pour les deux politiques, un appel depuis `invoke`, note d'omission dans 5 prompts, tours lus jusqu'à la publication | T1 | `invoke.py`, `language_quarter.py`, `theatre.py`, `language_publication.py`, `executions.py`, `runner.py`, prompts, fichier de lignes | CC (`invoke`, `_complete_answer` à 13), paramètres produits, journaux |
| T3 | Refus précoce de la scène trop longue (création, modification) | T1 | `service.py`, `errors.py`, locales, formulaires | i18n, e2e |
| T4 | Écran : couverture du bilan, ligne d'omission (champ optionnel de la réplique), FAQ ×6, fiche de connaissance | T2 | `evidence.py`, panneaux de bilan, conversation, locales | Tailwind (aucun fichier neuf), parité |
| T5 | Garde générique des bornes par registre (entraînement + schémas de la porte), dette hors entraînement listée | — | nouveau test de garde, registre | fixture rouge |
| T6 | Dette hors entraînement (si Q4 = oui) : bornes dites dans les prompts de l'écriture et des assistances | T5 | prompts `writing_*`, `tool_assist_*` | registre vidé |
| T7 | Cache des appels répétés (si Q2 = oui) | T2 | 2 prompts, rendu des messages | identité de disposition |
| T8 | Oral : capacité déclarée par modèle, budget du modèle choisi, compression au-dessus des instructions ; valeurs vendeurs après preuve (Q3) | T1 | `providers/protocol.py` + 4 fournisseurs, `live_inputs.py`, `live_budget.py` | complétude au démarrage |
| T9 | Recalibrage de l'estimateur : journal du rapport compté / estimé | T2 | `invoke.py` (via le module de fenêtre) | garde des journaux |
| T10 | Champ obligatoire hors borne (si Q1 = b) : coupe à la dernière phrase entière, ponctuation des 6 langues | — | `tolerant.py`, `language_outputs.py`, `feedback.py` | TU par langue |
| T11 | Documentation : ADR-396 (écrit en L10) avec ces décisions, `LANGUAGE_QUARTER.md`, `THEATRE.md`, fiche 46, cartes (`task docs:maps`) | T2-T8 | docs | `lint:docs` |
| T12 | Portes complètes (`ci:fast`), revue à froid exhaustive, preuves payantes (Q3) | tous | — | — |

Ordre recommandé : T0, T1, T2, T3, T4 (le défaut fonctionnel d'abord), puis T5-T6 (la classe de
défaut partout), puis T8 (la voix, après preuve), T7 et T9 (coût et données), T10 selon Q1.

---

## 7. Grille d'auto-évaluation

| Critère | Réponse |
|---|---|
| Analyse complète, sans zone de flou bloquante ? | **Non, pas à 100 %.** Quatre inconnues ne se lèvent pas par le code : limites réelles Fish Audio et ElevenLabs (H6), comportement de la compression vocale (H7), politique du champ obligatoire (Q1), posture de la scène au système (Q2). Elles sont isolées dans T8, T10, T7 et ne bloquent pas T1-T6. |
| Hypothèses confrontées au code réel ? | Oui pour toutes celles qui relèvent du code (tableau §2.3, preuves §2.1) ; les deux restantes relèvent des vendeurs et sont marquées À PROUVER. |
| Jetons, coûts, registres, mobile cadrés ? | Oui : simulation chiffrée (§2.2), coût par unité (§3.1), aucun nouveau registre ni migration (§3.2), écran texte seul et mobile d'abord (§3.3). |
| Plans d'actions et de tests assez précis pour démarrer ? | Oui pour T0-T6 : chaque lot nomme ses fichiers, ses tests rouges et ses cliquets. T7, T8, T10 démarrent après Q1-Q3. |

---

## 8. Décisions du propriétaire et avancement

Décisions du 25 novembre : **Q1 = (b)** couper à la dernière phrase entière si le dépassement
est d'au plus 25 % ; **Q2 = oui** (la scène au message système, enveloppée) ; **Q3 = preuves
payantes à l'écrit seulement** (environ 0,35 €), aucune preuve orale : aucune limite vocale non
prouvée n'est abaissée ; **Q4 = oui**, la dette hors entraînement se corrige par les prompts
(un paramètre de prompt et son producteur, jamais la porte des réponses structurées).

- [x] **T0** — Cycle d'import à froid corrigé : `agents/tools/__init__.py` ne réexporte plus les
  quatre outils e-mail (personne ne les importait de là ; le registre importe `emails_tools` par
  son chemin). Test `tests/unit/domains/agents/emails/test_content_generation_cold_import.py`
  (3 modules), rouge puis vert ; registre d'outils, outils d'auteur, imports à froid des brouillons
  verts (60). Commits de L11 et du correctif des boutons : au propriétaire.
- [x] **T1** — Mécanisme commun `training/history_window.py` (`fit_history` : plus petit nombre de
  tours omis, les `keep` derniers jamais, chaque rendu une fois ; `omitted_note` ; `prompt_tokens`
  déplacé) ; `live_budget.fitted` s'y appuie, comportement inchangé ; fichier de lignes renommé
  `training_history_lines.txt` (+ phrase du bilan). Tests `test_history_window.py` (19) ; 1 112
  tests entraînement + prompts verts ; MyPy, Ruff, Black propres.
- [x] **T2** — Fenêtre écrite : `messages_for(..., omitted=)` dans les deux politiques (contrat
  `MessagesFor`), la phrase d'omission AVANT le contexte enveloppé (`before_context`), seulement
  quand l'appel lit une conversation ; `invoke` passe par `_fitted_messages` (complexité 13
  inchangée), garde les 2 derniers tours (`TRAINING_HISTORY_KEPT_TURNS`), journalise
  `training_history_windowed` (nombres seuls) ; la publication garde `omitted_turns` (réplique,
  bilan des langues, bilan du Théâtre), `evidence_ids` = tours LUS, citations tenues à ces tours.
  Preuves : `test_written_window.py` (9), refus `training_context_limit` non envoyé (premier test
  de ce refus), deux parcours PostgreSQL à fenêtre forcée petite (langues, Théâtre), deux
  mutations tuées ; 317 tests verts ; MyPy propre sur l'entraînement.
- [x] **T3** — Refus à l'enregistrement : `training/scene_fit.require_scene_fits` mesure chaque
  appel déclaré `TrainingPolicy.scene_purposes` (langues : fiche, partenaire, bilan ; Théâtre :
  réplique, bilan, recherche ; l'aide exige la question de la personne), toute conversation omise,
  contre la fenêtre du créneau moins son budget de sortie, l'estimateur de l'appel ; appelé par
  `create` et `edit` dans un fil ; refus `training_scene_too_long` (422) dit par `TheatreStatus`
  (6 langues). Preuves : `test_scene_fit.py` (4, dont le chinois collé et les documents),
  PostgreSQL (création refusée sans séance ni reçu, modification refusée sans changement),
  mutation tuée ; 382 tests verts ; parité i18n.
- [x] **T4** — Écran : la première réplique écrite sans le début de l'échange le dit, une fois
  (`firstWindowedReply`, `lib/training-evidence-view.ts` ; conversations des langues et du
  Théâtre) ; les deux bilans disent combien de répliques n'ont pas été relues ; clés
  `theatre.window.*` et `theatre.errors.training_scene_too_long` dans les 6 langues ; FAQ
  (langues q4/q5, Théâtre q2/q3) dans les 6 langues ; aucun nouveau fichier source web (garde
  Tailwind). Preuves : 4 tests (2 parcours d'application, 2 rapports), 2 mutations tuées ;
  181 tests Théâtre + langues, 123 FAQ ; `tsc`, ESLint, cliquets complexité et accessibilité.
  Limite : à l'oral, une reprise qui écarte d'anciens tours le dit à la voix, pas encore à l'écran.
- [x] **T5** — Garde `tests/unit/test_model_output_bounds_guard.py` : schémas trouvés (prompts de
  l'entraînement par `response_schema`, appels de la porte et de `ask_slot` dont le schéma est un
  nom, intermédiaires déclarés dans `WRAPPERS` : écriture, documents, radio, évaluation,
  discussions) ; registre `DECLARED` (Stated, StatedTighter, Tolerated, Unreachable, Pending) ;
  une borne « dite » doit figurer dans son prompt ET recevoir sa valeur d'un `.format` ; dette en
  attente figée (`PENDING_FROZEN`, ne fait que diminuer) ; cas factice prouvant qu'un oubli est vu.
- [x] **T6** — Dette dite par les prompts : fiche (`starter`), écriture (note, sources, bloc ;
  la note n'est dite que si le réglage n'est pas 0 : `writing_assist_lines.txt`), assistances
  (description d'événement, notes de tâche, sujet et nuance d'une mémoire) ; les bornes du
  rappel, du ticket et de la requête étaient déjà dites (mon recensement initial cherchait des
  nombres, pas des paramètres). Garde du cache des prompts complétée (constantes justifiées).
  1 693 tests verts (hors `workboard_brief_handoff`, fichier non suivi d'une autre session).
- [x] **T6b** — Discussions proactives (13 bornes « en attente », trouvées par la garde de T6 au
  travers du module enveloppe, hors du recensement de l'analyse) : chaque valeur écrite en dur
  devient une constante de contrat `DISCUSSION_*` (même valeur, jamais un réglage : c'est la
  règle déjà écrite pour ces bornes dans `constants.py`), lue par le schéma ET passée par
  `discussion_llm._system_prompt` aux trois prompts (contexte, décision, règles de lecture). Une
  14ᵉ borne trouvée en route est dite aussi : le délai d'un report (1 à 86 400 s) refusait toute
  la décision. La garde n'a plus de dette différée : le mécanisme « en attente » est supprimé.
  Preuves : garde verte (aucune borne non dite), test de comportement (chaque appel lit ses
  bornes, aucun `{…}` brut ; mutation tuée), 612 tests unitaires et 196 d'intégration verts.
- [x] **T7** — Cache des appels répétés (Q2) : la réplique du Théâtre, la réplique et l'aide du
  Quartier des langues finissent leur message système par la scène de la séance, enveloppée
  comme contenu externe, au-dessus du repère `DYNAMIC_CONTEXT_MARKER` (paramètre `{scene}` des
  trois prompts, gardés par l'hygiène du cache avec la raison de chaque paramètre) ; la
  conversation suit seule dans le message humain. Fiche, exercices, bilans et recherches gardent
  leur disposition. `history_window.fiction` est l'unique enveloppe (deux copies retirées).
  Preuves : 13 tests de disposition (même message système d'un tour à l'autre, préfixe marqué par
  le façonneur Claude et clé de cache OpenAI stable, rien de perdu, la consigne privée jamais
  lue par l'aide, appels uniques sans repère), aide de test partagé `tests/helpers/training_calls`,
  1 175 tests unitaires et 119 d'intégration de l'entraînement verts.
- [x] **T8** — La voix (Q3, aucune preuve orale) : la référence officielle de l'API Live du
  fournisseur à compression dit que l'instruction système reste toujours entière ; une
  instruction de séance au-delà de la cible configurée laissait donc la compression effacer tout
  l'échange. `live_budget.compression_window` place alors la cible à mi-chemin entre
  l'instruction et le seuil (le rapport par défaut du fournisseur), le seuil ne bouge jamais
  (aucune fenêtre de modèle déclarée), les réglages de l'opérateur restent sinon. Le rendu de la
  voix passe hors de la boucle d'événements (`asyncio.to_thread` dans ses deux appelants).
  **Écart assumé à A8** : pas de capacité d'instructions déclarée par modèle. Sans limite
  prouvée sous 12 000 jetons, chaque valeur déclarée laisserait le budget à 12 000 : un champ
  qui ne change aucune décision serait du code inerte. À rouvrir dès qu'une limite vendeur est
  mesurée. 4 tests (dont un bout en bout sur `private_inputs`), 59 tests unitaires et 38
  d'intégration vocale verts.
- [x] **T9** — Recalibrage de l'estimateur : chaque appel écrit envoyé journalise
  `training_prompt_estimate` (jetons de référence, réserve de la garde, jetons comptés par le
  fournisseur, lectures du cache comprises, et leur rapport), par le lecteur unique des usages ;
  aucune ligne quand le fournisseur ne compte rien. Le décompte de référence se fait hors de la
  boucle, avec le rendu ; complexité d'`invoke` inchangée (13). 2 tests sur le transport inerte
  (rapporté, non rapporté), garde des journaux verte.
- [x] **T10** — Coupe à la phrase (Q1) : `tolerant.prose_within` coupe un texte obligatoire d'au
  plus 25 % au-delà de sa borne à sa dernière phrase entière (fins latines et pleine chasse),
  si la coupe garde au moins la moitié ; sinon refus inchangé ; journal
  `training_answer_parts_cut` (longueurs seules). Appliqué à la réplique (partenaire et Théâtre),
  la scène et la consigne de la fiche, la réponse de l'aide, le résumé du bilan, l'appréciation
  et l'objectif du bilan du Théâtre, l'explication du point de grammaire et le commentaire
  d'une observation. Revue à froid : les marges d'espaces ne comptent plus dans la borne, un
  guillemet ou une parenthèse fermant la phrase reste avec elle (y compris « … » espacés et
  pleine chasse), un guillemet ouvrant la phrase suivante n'est pas pris, et le texte entier
  est lu pour qu'un « 3. » coupé de « 3.14 » ne finisse aucune phrase. 17 tests, 283 tests
  unitaires de l'entraînement verts.
- [x] **T11** — Documentation : `THEATRE.md` (textes longs, fenêtre, cache, voix), renvoi depuis
  `LANGUAGE_QUARTER.md`, fiches de connaissance 44 et 46 alignées sur la FAQ (six langues déjà
  écrites en T3-T4), amendements d'ADR-309 (la scène d'une séance est une partie statique) et
  d'ADR-184 (chaque borne d'une réponse est dite, tolérée ou hors d'atteinte ; coupe à la
  phrase), une ligne dans `CLAUDE.md` (règle ADR-184, `AGENTS.md` régénéré, budget tenu), et la
  note du plan Quartier v2 pour ADR-396 (lot L10, à écrire là-bas : citer ce §8). Audit des
  documents vivants : 0 lien cassé, 0 chemin périmé, 0 orphelin. Aucune carte vivante touchée
  (aucun domaine ni module d'infrastructure nouveau).
- [x] **T12** — Portes, revue à froid, preuves payantes. Ruff, Black et MyPy verts sur les
  170 fichiers touchés ; suite unitaire backend complète : 62 636 verts, 17 rouges, aucun de ce
  programme (7 verts rejoués seuls, les autres sur des chantiers voisins : `llm_cache.py`,
  `user_data_map.py` et la table `record_sources`, le domaine `mail_analysis` non indexé, la
  route `/after` du tableau, deux alertes sans recette, `workboard_brief_handoff`, et le lien
  d'INDEX.md vers ce plan, non encore indexé) ; intégration entraînement 119, voix 38,
  discussions 196 ; frontend Théâtre et Langues 181 ; parité i18n ; audit des documents
  (aperçu après indexation) sans constat vivant. Preuves payantes (0,086 € sur 0,35 €, aucune
  écriture en base, deux familles de modèles) : exercices depuis une liste collée valides
  (9 items, 4 types) ; Théâtre avec trois documents de 8 000 caractères, le second tour lit
  9 031 jetons depuis le cache (−78 %) ; fenêtre réduite (24 tours sur 30 laissés de côté) :
  réplique et bilan valides sur les deux familles, le bilan ne cite que les tours lus ; cache
  automatique de la seconde famille : 2 304 jetons relus (−60 %) ; rapport de l'estimateur 1,43 à
  1,48 et 1,00 (la marge ×2 tient, à recalibrer sur les journaux de production).
