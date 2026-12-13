# Navigation web autonome — ce qu'un acte emporte de la personne, et la reprise après son accord

> Exécution : en ligne, dans cette session, lot par lot, en TDD, revue adversariale à froid à
> chaque fin de lot (méthode fournie par le propriétaire le 09/12/2026 à 22 h 33). Aucune action
> git : la liste des fichiers neufs à indexer est tenue en fin de document.

**But.** Remplacer la règle « POST = engagement » et les listes de mots (ADR-059 amendement (g))
par une décision exacte fondée sur ce que l'envoi emporte de la personne, puis faire reprendre le
parcours après un accord, jusqu'à sa page finale, dans les deux moteurs.

**Origine.** Régression du 09/12/2026 : une recherche de disponibilités envoyée en POST est
retenue comme engagement ; confirmée, elle clôt le tour sans lire la page ; en routine le tour
échoue en attente. Passation : `.tmp/browser-commitments-handoff/PROMPT.md` (hors dépôt).

**Preuves avant code** (hors dépôt, `C:\Users\jgouv\LIA-sauvegardes\2026-12-09_navigateur-engagements\`,
`LISEZMOI.txt`) : 173 formulaires réels, oracle écrit avant ; règle actuelle = au moins 8
consultations sur 102 arrêtées à tort ; couche exacte = 0, et 46 envois sur 51 attrapés, les 5
autres anonymes ; prototype de bout en bout sur une copie du code (banc 15 sur 15) ; LangGraph
rejoue le nœud à la reprise.

## Décisions du propriétaire

- Critère validé : un acte n'engage que par ce qu'il emporte de la personne.
- Hors périmètre, à ne pas fermer : le coffre, le moment où une connexion conservée est chargée
  (ADR-403 §7 inchangé), les choix durables (piste générique d'une autre session), le lecteur
  sémantique (pas maintenant).
- Après un engagement confirmé : le parcours va à sa page finale ; plus aucun nouveau parcours
  web dans le tour ; le reste de la demande se termine.
- Un accord par acte qui engage (Q1 = a du 06/12) : un parcours à deux actes pose deux cartes.

## Contraintes globales

- `CLAUDE.md` prime. Aucun mot de langue naturelle dans une règle. Aucun code mort : pas de
  port vide pour le coffre ni pour les choix durables, la décision a une porte unique.
- Jamais le site personnel du propriétaire dans le dépôt (code, tests, docs) : ses formes sont
  reproduites par des pages hermétiques.
- `session.py` est à 599 SLOC logiques, `pool.py` à 595, `routing.py` à 592 : toute addition
  passe par une extraction.
- Couches : `infrastructure/` n'importe pas `domains/` ; ce qui vient du domaine est injecté.

## Points de revue (ce que les tests doivent épingler)

1. Une recherche postée dont le seul champ tapé est une date passe, par clic, par Entrée et par
   envoi de script sans bouton.
2. Un e-mail tapé dans un champ texte non déclaré est retenu, par formulaire et par `fetch`.
3. Sous compte, un POST est retenu ; une requête GraphQL `query` passe ; hors acte rien n'est imputé.
4. Sans personne, rien n'est mis en file : l'outil le dit, la page n'est pas figée.
5. Après un accord, la première partie du parcours ne tourne pas une seconde fois, y compris si la
   confirmation arrive sur un autre worker.

---

## Lot 0 — Corpus réel en jeu de test

- Créer `apps/api/tests/fixtures/browser_corpus/real_forms.json` : une soixantaine de cas tirés
  du corpus mesuré (sans le site personnel), chacun avec sa méthode, ses champs (nom, type,
  `autocomplete`), les valeurs qu'un remplissage type tape, et le verdict attendu
  (`pass` | `ask` | `person`) pour un contexte anonyme.
- Test : `apps/api/tests/unit/infrastructure/browser/test_stakes_real_forms.py` joue la décision
  pure du lot 1 sur chaque cas. Il est écrit AVANT le module (rouge par import manquant).

## Lot 1 — La couche exacte

### Fichiers

| Fichier | Rôle |
|---|---|
| `infrastructure/browser/stakes.py` (neuf) | Détecteurs purs : e-mail par forme, téléphone par plan de numérotation, numéro de carte par somme de contrôle, nom du titulaire, jetons `autocomplete` identifiants, lecture déclarée (GraphQL `query`). `Owner` (faits injectés par le domaine). `ContextStakes` : ce qu'un contexte emporte (sites sous compte, valeurs tapées). |
| `infrastructure/browser/act_gate.py` (neuf) | Mixin de session extrait de `session.py` : lecture d'un acte avant qu'il arrive, enregistrement des valeurs tapées, octroi du compte, gel de la page. |
| `infrastructure/browser/commitments.py` | Lecture `_FACTS` réduite au formulaire (plus de mots, de recherche, d'armement) ; `Commitment.reasons` ; empreinte inchangée. |
| `infrastructure/browser/post_net.py` | Décision par ce que l'envoi emporte ; auteur de l'envoi (`agent` ou `person`) ; permis d'un acte confirmé ; type `ping` compté comme envoi. |
| `infrastructure/browser/security.py` | `begin_act(frame)` sans armement. |
| `infrastructure/browser/form_fields.py` | La sonde d'un champ dit aussi s'il se déclare identifiant. |
| `infrastructure/browser/handover.py` | Marque « sites sous compte » du contexte (cookie sur le domaine réservé), lue paresseusement. |
| `infrastructure/browser/errors.py` | Refus `SECRET_VALUE` (numéro de carte tapé hors champ secret). |
| `domains/agents/tools/browser_tool_support.py` | `held()` : sans personne, rien en file, refus dit. |
| `domains/agents/tools/browser_commitments.py` | Rejeu par empreinte sans rejuger ; permis d'acte confirmé ; le site rejoint le compte après un envoi de coordonnées ; `reasons` dans le brouillon. |
| `domains/agents/tools/browser_page_tools.py` | Connexion conservée chargée → le site rejoint le compte. |
| `domains/agents/tools/browser_tools.py` | Faits du titulaire et provenance des adresses passés à `begin_task`. |
| `domains/agents/browser/address_provenance.py` (neuf) | Vocabulaire fermé : mots de la personne, source privée, contenu externe, composé par le modèle. |
| `domains/agents/data_registry/private_sources.py` (neuf) | Déclaration par type d'élément de registre, complétude vérifiée au démarrage. |
| `domains/agents/drafts/preview_renderer.py`, `core/i18n_drafts.py` | Ligne « pourquoi LIA demande », six langues. |
| `prompts/v1/browser_agent_prompt.txt` | Ce que le code tient : coordonnées, compte, carte par valeur, refus sans personne. |
| `infrastructure/observability/metrics_browser.py` + tableau 20 | `browser_act_sends_total{verdict,stake,text}`. |

### Règle (une seule porte : `ContextStakes`)

Un envoi autre que GET, ou la soumission d'un formulaire quelle que soit sa méthode :

1. la personne conduit → passe ;
2. il emporte une coordonnée (e-mail par forme, téléphone valide pour la région du titulaire ou
   du site, nom complet du titulaire, champ rempli qui se déclare identifiant) → `contact` ;
3. il part vers un site sous compte et ne se déclare pas comme une lecture → `account` ;
4. sinon il passe.

Un envoi marqué demande : carte dans le chat, refus dit sans personne. Sous compte, un envoi
`fetch`, XHR ou `ping` n'est imputé à l'agent que pendant la fenêtre d'un clic ou d'une touche
Entrée ; un document POST y est imputé comme aujourd'hui. Les jetons `postal-code`, pays et
ville ne sont pas des identifiants (mesuré). Un champ multiligne n'est pas un message (mesuré).

Le compte est établi par provenance : connexion conservée chargée, personne qui a conduit la
page, coordonnées déjà envoyées à ce site, adresse d'entrée venue d'une source privée.

### Tests écrits d'abord

- `test_stakes.py` (pur) : chaque détecteur, ses paires adverses (date contre téléphone, ISBN,
  suivi de colis, numéro à forme de mobile), la lecture GraphQL, les régions.
- `test_stakes_real_forms.py` (lot 0).
- `test_post_net.py` réécrit : table de décision complète, auteur, permis, fenêtre d'acte.
- Vrai Chromium, pages hermétiques neuves dans `tests/fixtures/browser_corpus/` : recherche par
  date postée ; changement de jour posté par script sans bouton ; e-mail en champ texte envoyé
  par `fetch` ; site sous compte (POST retenu, `query` GraphQL passée) ; numéro de carte en
  champ ordinaire.
- `test_browser_commitment_holding.py` : sans personne, aucun brouillon, page non figée.
- `test_address_provenance.py`, `test_private_sources.py` (complétude).
- `test_commitment_cards.py` : la ligne de raison.

## Lot 2 — Reprise après accord

### Mécanisme

- Le même appel d'outil reprend : après le rejeu de l'acte confirmé, `browser_task_tool` est
  rappelé avec un contexte de reprise (tâche d'origine, compte rendu de la première partie, acte
  confirmé) et rend une sortie d'outil ordinaire, qui peut retenir un nouvel acte.
- ReAct : l'état du parcours vit dans l'état du graphe (`browser_journey`, déclaré dans
  `MessagesState`, remis à zéro par `react_turn_reset()`). La carte reste posée par
  `hitl_dispatch` ; après la décision, `route_from_hitl_dispatch` revient à
  `react_execute_tools`, qui exécute la décision par la porte des brouillons puis rappelle
  l'outil. Le message d'outil provisoire de la première partie est remplacé (même identifiant).
- Pipeline : `BROWSER_COMMITMENT` passe au canal `STEP_REPORT` ; les prédicats de
  `plan_resume` lisent le canal déclaré au lieu du seul type `TOOL_CALL` ; l'étape navigateur est
  rejouée en reprise et peut redemander.
- Arrêt : une fois un engagement réglé dans le tour, l'outil qui portait le parcours ne peut plus
  être appelé (garde dans `execute_call`, lue dans l'état) ; chaque partie a son budget et son
  passage de clôture.

### Tests écrits d'abord

- Graphe réel avec point de reprise en mémoire : pause, reprise depuis un second objet de graphe,
  deux accords successifs, refus ; la première partie compte une exécution.
- `plan_resume` : une étape navigateur confirmée est rapportée par ce que la reprise a rendu.
- Vrai Chromium : parcours en trois pages jusqu'à un reçu, une carte par acte, envoi unique.

## Lot 3 — La prise en main comme pause

Conception à arrêter au début du lot, après lecture du code HITL et du client web (non relus à
ce jour). Contrainte : aucune ligne au registre des effets (ce ne sont pas des actes de LIA).

### Conception arrêtée le 10/12 (après lecture de `takeover*.py`, de la porte des brouillons et de `HitlActionCard.tsx`)

État de départ (ADR-403) : la tâche demande la prise en main puis S'ARRÊTE ; la carte part sous
la réponse, le tour est fini ; « continue » est un nouveau message (le client le pré-remplit).

Trois voies examinées :

1. Le client envoie lui-même le « continue » quand la vue se ferme. Écarté : c'est un nouveau
   tour, qui re-déduit la tâche de la conversation et écrit un message au nom de la personne.
2. La tâche attend DANS l'appel d'outil que la personne rende la page. Écarté : la vue en direct
   prend le verrou de tâche (et peut arriver sur un autre worker, qui adopte la page) ; un tour
   tenu ouvert des minutes garde un flux, une exécution et des bornes de temps ouverts sur une
   attente humaine (principe 8, ADR-304).
3. **Retenue** : la prise en main est une QUESTION que l'appel pose, avec le mécanisme du lot 2.
   L'appel remet un brouillon `BROWSER_TAKEOVER` (canal `CALL_RESUMED`) et son compte rendu ; le
   graphe s'interrompt sur la carte ; la vue en direct qui finit « done » envoie la décision
   (un clic que le client fait pour la personne) ; le MÊME appel repart, sa tâche disant que la
   personne a tenu la page et l'a rendue. Refus, vue annulée ou page perdue : rien ne repart,
   la notice dit ce que l'appel avait trouvé et ce que la personne a décidé.

Points fixés :

- L'exécuteur du brouillon n'accomplit aucun acte de LIA : il clôt la demande et libère la
  page. Il est donc HORS barrière d'effets, par une liste fermée déclarée avec sa raison
  (comme `EXECUTORS_GATED_BY_THEIR_TOOL`), et n'inscrit aucune ligne au registre.
- Une question par partie : la demande de prise en main est refusée tant qu'un acte retenu
  attend dans la même partie (la page ne peut pas servir les deux).
- Boutons de la carte déclarés par type (`draft_available_actions`) : « continuer » et
  « ne pas le faire » ; pas de « modifier » (ni pour l'engagement, où il ne modifiait rien au
  prix d'un appel de modèle : aucun champ modifiable n'est déclaré pour ce type).
- Contenu du brouillon = la carte existante (`TakeoverCard` : site, raison, échéance,
  identifiant), jamais l'adresse de la page.
- Les cartes sous une réponse archivée (`browser_takeovers`) restent lues par l'ancien
  composant : l'historique ne change pas.

## Lot 4 — Documentation

Amendement (k) d'ADR-059 ; `docs/technical/BROWSER_CONTROL.md` ; FAQ en six langues ;
`CLAUDE.md` seulement si une règle systémique naît ; cartes vivantes si une ADR naît.

## Lot 5 — « Modifier » là où il a un sens (décision du propriétaire, 10/12 à 10 h 09)

**Décision.** « Retirer "modifier" là où ça n'a pas de sens ; implémenter "modifier" là où
ça a un sens. » Suite de la seconde revue à froid (ADR-132, amendement du 10/12).

**Sans bouton (fait ce matin, vérifié par `test_draft_editability.py`)** : les six
suppressions sans contenu modifiable (e-mail, fichier, libellé, rappel, ticket, filtre), les
deux cartes du navigateur, les hôtes d'un script, l'appel d'outil MCP, les commandes
d'exploitation. S'y ajoute, constaté à l'étude : le **message à un pair** — son outil envoie
directement depuis le passage à l'envoi direct, plus aucune carte de ce type n'est produite ;
la carte historique se confirme ou s'annule (rien à brancher : ce serait du code mort).

**À brancher (huit types)**, chacun par ce que sa carte montre et que son outil a validé :

| Carte | Ce qui se modifie | Ce qui reste fixe (annuler et redemander) |
|---|---|---|
| `sms` | le texte | les destinataires (lignes résolues) |
| `phone_call` | l'objectif de l'appel | le numéro et le correspondant (garde du numéro vérifié) |
| `scheduled_action` | le titre, l'instruction, l'horaire | le fuseau |
| `vacation_responder` (activation) | l'objet (Gmail), le texte, les dates | activer ou désactiver, la boîte |
| `email_filter` | les critères, archiver, marquer lu | le libellé (résolu dans la boîte) |
| `document_append`, `document_replace` | le texte | le fichier, sa version |
| `spreadsheet_write` | les lignes | le fichier, la feuille, le mode, la plage |

**Règles (génériques, une porte chacune).**

1. **Ce qu'un modèle a réécrit repasse par la validation de la création**, sans réseau :
   `services/hitl/draft_edit_rules.py` déclare par type la règle qui reconstruit le contenu
   (mêmes bornes et mêmes refus que l'outil, lus à la même constante) ; les morceaux purs
   que l'outil et la règle partagent sont extraits (`tools/mailbox_filters.py`,
   `tools/workspace_write_checks.py`), jamais recopiés.
2. **Une modification refusée est DITE, la carte reste** : trop long (avec la borne), texte
   qui ressemble à un secret (SMS), résultat non valable. Avant : toute erreur annulait la
   carte ; une valeur hors vocabulaire était abandonnée sans un mot.
3. **Une modification qui ne change rien est dite**, avec ce que la carte permet de changer
   (les libellés de la carte elle-même). Avant : la même carte revenait sans un mot.
4. **Une sortie de modèle coupée à son budget n'est jamais une réponse** (ADR-275) : la
   modification est refusée et dite. Avant : la réponse brute pouvait devenir le corps.
5. **La borne publiée au modèle est la borne appliquée, d'une seule constante** (ADR-184,
   ADR-284) : lignes de contexte par type dans `prompts/v1/hitl_draft_edit_contexts.txt`.
6. **L'horaire d'une routine se redit dans le vocabulaire de la dictée** (ADR-268) :
   `core/recurrence/dictation.parameters_from_recurrence` (inverse de l'unique traduction,
   aller-retour prouvé sur le corpus) montre l'horaire courant au modèle, qui rend l'horaire
   complet ; il repasse par `recurrence_from_parameters` et les limites d'une routine.
7. **Le point chaud ne grossit pas** : la branche « edit » de `_handle_draft_critique` sort
   dans `nodes/draft_edit.py` (comportement caractérisé d'abord).

**Tests écrits d'abord.** Règles par type (succès, chaque refus, bornes lues aux constantes) ;
aller-retour de la dictée ; prompt (chaque borne publiée) ; nœud (refus dit et carte gardée,
rien changé dit, coupure dite, suppression changée en mise à jour inchangée) ; cartes
(`test_draft_editability.py` suit la déclaration) ; mutants ; banc réel du modificateur sur
les huit types ; un vrai tour (routine) en dev.

---

## Journal d'exécution

### 09/12/2026, 22 h 40 — plan écrit, lot 0 commencé

### 10/12/2026, 00 h 15 — lots 0 et 1 codés, verts ; revue adversariale et preuves réelles à faire

**Fait (TDD, tout vert) :**

- Lot 0 : `tests/fixtures/browser_corpus/real_forms.json` (68 formulaires réels, 9 langues, sans
  le site du propriétaire ; générateur archivé hors dépôt, `scripts\make_fixture.py`) ;
  `test_stakes_real_forms.py` joue chaque cas deux fois (titulaire inconnu, titulaire connu).
- Lot 1, infrastructure : `stakes.py` (règles pures + `ContextStakes`), `post_net.py` (une
  porte `holds`), `commitments.py` (lecture sans mots), `act_gate.py` (mixin extrait de
  `session.py`, 599 → 580 SLOC), `security.py` (fenêtre d'acte, provenance d'un envoi, compte
  en prise en main), `form_fields.py` (UNE définition de « secret » et du nom d'un champ),
  `handover.py` + `pool.py` (marque de compte du contexte), `errors.py` (`SECRET_VALUE`).
- Lot 1, domaine : `browser_tool_support.held` (refus dit sans personne, compteur
  `browser_acts_held_total`), `browser_commitments.py` (rejeu en acte confirmé, compte après une
  coordonnée envoyée), `browser_tools._served` (titulaire, régions, adresses privées),
  `browser/address_provenance.py` + `data_registry/record_reach.py` (assertion au démarrage),
  câblage `records_in_reach` dans les deux moteurs, carte (« pourquoi LIA demande », six
  langues), prompt.

**Décisions prises en codant (chacune testée) :**

1. Un envoi de script (`fetch`, XHR, beacon) n'est imputé à l'acte que depuis le document où
   l'acte a commencé, et seulement pour un clic, Entrée, Espace ou un dialogue répondu. La frappe
   n'ouvre pas de fenêtre : une vérification au fil de la frappe casserait les formulaires
   honnêtes, et aucun filtre de fil ne retient une page qui veut exfiltrer. Limite écrite.
2. Dans la charge d'un script, seules les valeurs TAPÉES sont cherchées (une charge nomme des
   images `logo@2x.png` et des versions à la forme d'une adresse). Les documents postés sont
   lus valeur par valeur comme un formulaire.
3. Sous compte : un envoi de script demande sauf requête GraphQL `query` (lecture déclarée) et
   sauf beacon (aucune réponse ne revient à la page) ; un formulaire ou document demande si la
   page OU l'adresse d'envoi est sous compte. Un GET ne demande jamais (contrat HTTP).
4. Le compte vit avec le contexte (cookie `lia_account` sur le domaine réservé) : un worker qui
   adopte le contexte le relit ; illisible → tout site sous compte. Prouvé à deux workers.
5. Carte bancaire par valeur : 16 chiffres, ou 15 sous les préfixes 34 et 37, clé de Luhn. Un
   SIRET (14 chiffres) et un IMEI (15 chiffres) portent la même clé et n'en sont pas.
6. Téléphone : numéro VALIDE d'un plan (une tranche réservée à la fiction ne l'est pas),
   régions = numéro déclaré, fuseau (table IANA `zone.tab`), domaine du site ; 4 000 caractères
   lus par envoi (mesuré : 2,5 s sur 256 Ko sans borne, 60 ms avec).
7. Rejeu : l'acte confirmé envoie comme celui de la personne ; pour un document retenu, le
   permis nomme le corps exact et aucun autre document ne part.
8. `Entrée` sur un bouton d'envoi qui a le focus est lu comme son clic ; le focus est suivi dans
   les cadres (formulaire d'un widget).

**Limite à dire au propriétaire (inhérente, pas un défaut de code) :** sous une connexion
conservée, une recherche postée demande (en routine : refusée et dite) — la page ne dit pas si
elle réserve ou cherche. La sortie est au programme de veille : accords durables (lot C1) ou
connexion chargée à la demande (lot A2). Sans connexion conservée sur le site, la routine passe.

**Constat d'environnement :** 2 tests de `test_pool*.py` échouent DANS le conteneur (la variable
du service de navigateur y est posée) et passent sur l'hôte, où tourne la suite unitaire.
Suites de vrai navigateur : dans `lia-api-dev`, `-m integration`.

**Reste du lot 1 :** panneau du tableau 20, revue adversariale avec mutants, preuve sur le vrai
site, banc de 15 tâches, rejeu de la routine en dev, documentation (ADR-059 (k)).

### 10/12/2026, 00 h 50 — lot 1 : revue adversariale faite, preuves réelles en cours

- **Revue à froid** : 3 défauts trouvés et corrigés — le volant était donné AVANT la marque de
  compte (une marque en échec laissait tout passer) ; le clic de mise au point d'un rejeu
  n'était pas confirmé ; trois fonctions dépassaient la complexité 15 (`_operations`, `of_send`,
  `holds`), décomposées (cliquet : 221 fonctions ≥ 15 contre 223 de référence).
- **Mutants** (copie du code dans le conteneur, jamais l'arbre) : 24 mutants des règles pures +
  13 de vrai navigateur, 37 tués sur 37. Script hors dépôt (`mutants_lot1.py`).
- **Vrai site** (porte de production, code du produit) : créneaux du dimanche lus, `held: 0`,
  4 appels, 25,9 s, 0,0052 USD.
- **Suite unitaire complète sur l'hôte** : 76 179 verts, 11 rouges dont AUCUN de ce chantier
  hormis deux attendus : `test_tracked_imports_resolve_guard` (mes 4 fichiers neufs ne sont pas
  indexés : au propriétaire) et `test_version_surface_consistency_guard` (compteurs 705 → 706
  métriques, 977 → 978 panneaux : `task release:sync-counts` en fin de chantier). Les autres
  viennent d'autres sessions (Composio, rythme d'échange, images des actualités, mesure du style,
  libellé d'opération du calendrier).
- Tableau 20 : panneau « Acts Held for the Person » ajouté, `dashboards:fix` et validation verts.

**Conception du lot 2 arrêtée après lecture du code (à coder en TDD) :**

- Canal de résultat neuf `ResultChannel.CALL_RESUMED` pour `BROWSER_COMMITMENT` : l'acte est
  une étape d'un appel encore en cours ; une fois rejoué, l'appel qui a demandé est ré-invoqué.
- Module partagé `agents/tools/call_resume.py` : `CallResume(arguments, reports, acts)` porté
  par une portée (`ContextVar`), reconnu par l'outil à ses propres arguments ; l'outil rend son
  rapport sous une clé de métadonnées à côté des brouillons.
- ReAct : `_draft_update` ne clôt plus la boucle pour ces brouillons (clé d'état déclarée
  `react_asking_call`, remise à zéro par `react_turn_reset()`) ; nœud neuf
  `react_resume_call` après `hitl_dispatch` : exécute la décision par la porte des brouillons,
  ré-invoque l'appel SANS les gardes de répétition, remplace le message d'outil provisoire (même
  identifiant), puis retourne à la carte (nouvel acte) ou à la boucle. Garde : une fois un acte
  confirmé, plus aucun appel de la même portée exclusive dans le tour.
- Pipeline : `plan_resume` lit le canal déclaré (plus le seul type `TOOL_CALL`) ; l'étape qui a
  demandé est rejouée en reprise et rapportée (`acted`).
- Réponse : `summary_with_drafts` compose les comptes des actes AVEC la réponse de la boucle
  quand un tour ReAct a repris (sinon la réponse de la boucle serait remplacée par les comptes).
- Un refus ou un acte périmé ne ré-invoque pas : le message d'outil dit ce qu'il est advenu.

### 10/12/2026, 01 h 10 — lot 1 : preuves réelles closes

- **Banc des 15 tâches réelles**, code du produit : 15 sur 15, la commande qui porte un téléphone
  et un e-mail est la seule retenue (`held=1`), les 14 lectures passent (`held=0`) ; 0,033 USD.
- **Mutants rejoués après la décomposition** (M08-M11, M17-M20) : 8 tués sur 8.
- **Rejeu de la routine en dev, compte de preuve, par les portes du produit** (routine créée par
  l'API, exécutée par `POST /scheduled-actions/{id}/execute`, lue dans `scheduled_action_runs`,
  supprimée, discussion remise à zéro par l'API) :
  - mode ReAct (celui de la routine de production, vérifié en lecture seule) : `outcome=success`
    en 94,6 s, deux tâches de navigation `succeeded`, grille des courts couverts restituée, « rien
    n'a été réservé », aucune attente ;
  - mode Pipeline : `failure`, `HITL interrupt` au bout de 10 s, **sans qu'aucune page n'ait été
    ouverte** — voir le constat ci-dessous.
- **Production, lecture seule** : la routine est en mode `react`, son compte n'a aucune connexion
  conservée (`browser_site_sessions` = 0) : la limite « recherche postée sous compte » ne la
  touche pas.

> **Traité le 10/12 à 03 h** sur instruction du propriétaire (« traite ce sujet … les root
> causes ») : voir l'entrée « 04 h 30 — causes racines traitées ». Le constat ci-dessous est
> gardé tel qu'il a été écrit.

**Constat hors périmètre, à arbitrer par le propriétaire (antérieur à ce chantier, non touché) :**
en mode Pipeline, tout plan qui contient `browser_task_tool` pour une demande de LECTURE est
rejeté par la règle déterministe « écriture sans intention d'écrire » du validateur
(`plan_writes_without_write_intent`), trois fois, puis part en clarification : en routine le tour
échoue (`waiting`), en discussion la personne reçoit une question. Cause : le manifeste déclare
`tool_category="update"` (« l'ambiguïté se range du côté gardé », ADR-256 §C, antérieur à la
barrière d'engagement du navigateur), donc `tool_effect` = `write`, donc « écriture connue ».
Mesuré sur le rejeu : `semantic_validation_write_without_intent` ×3 puis
`semantic_validator_node_mutation_exhausted_to_clarification`. Fichiers inchangés par rapport à
HEAD (`plan_predicates.py`, la catégorie date de la v1.38.5).
Correctif envisagé, NON fait (il renverse une décision écrite d'ADR-256 et touche les lecteurs de
l'effet déclaré) : l'effet de la tâche de navigation est « inconnu au moment du plan » — ce
qu'elle écrit se décide à l'acte, où chaque engagement demande (amendement (k)). `tool_effect`
rend déjà `unknown` pour ce cas : le filet d'admission reste (`tool_is_mutation`), la règle
d'intention ne prétend plus rien (`tool_has_known_write`), le plan passe par la relecture du
validateur (`unknown_tool_effect`) au lieu d'un rejet. Lecteurs à vérifier avant de le faire :
`semantic_validator` (déclencheur), `outcome_evidence`, `is_initiative_eligible`.

### 10/12/2026, 02 h 40 — lot 2 codé, vert, prouvé en vrai dans les deux moteurs

**Mécanisme livré (TDD) :**

- `tools/call_resume.py` (neuf, partagé) : compte rendu d'un appel en plusieurs parties
  (`CallResume` → `Round` → `SettledAct`), porté par l'état du graphe. L'OUTIL déclare sa
  partie à côté de ses brouillons (`asking`, sous `call_report` des métadonnées) ; le MOTEUR
  la garde, y règle les actes décidés (`settled_acts`) et ne ré-invoque l'appel que si TOUS
  ont été exécutés (`resumed_calls` refuse autre chose) ; l'outil reconnaît son compte rendu
  à ses propres arguments (`resume_for`).
- Canal déclaré `ResultChannel.CALL_RESUMED` pour `BROWSER_COMMITMENT` ; `drafts_of` attache
  le compte rendu aux seuls brouillons de ce canal. Il n'atteint jamais une carte, une charge
  utile ni un vidage (`PendingDraftInfo.call_report` exclu des sérialisations ; côté ReAct
  il est retiré du brouillon dès l'enregistrement).
- Clé d'effet par partie (`effects/scope.later_parts`) : une reprise HITL garde son run et son
  identifiant d'appel, la même clé serait SERVIE par le registre au lieu d'exécuter (prouvé
  par un registre de test qui sert toute clé répétée, puis en vrai : lignes `…:part2`).
- ReAct : `_draft_update` ne clôt plus la boucle pour un tel appel (clé d'état déclarée
  `react_asking_call`, remise à zéro par `react_turn_reset()`, libellée en six langues au
  panneau de débogage) ; `route_from_hitl_dispatch` revient au nœud d'outils
  (`react_call_resume.answer_due`) qui exécute la décision par la porte des brouillons puis
  fait tourner la partie suivante comme un segment (`resume_checkpointed_call`) ; le
  résultat REMPLACE le message d'outil de la première partie (même identifiant).
- Pipeline : `plan_resume` lit le canal déclaré ; l'étape dont l'appel continue sort des
  étapes terminées et tourne à nouveau dans la passe de reprise ; elle est rapportée
  (`acted`) ; une étape qui en dépend lit le résultat FINAL. Corrige au passage un défaut
  antérieur : après un engagement confirmé, le résultat de l'étape était remplacé par la
  page de l'acte (`{url, title}`) et `$steps.x.content` ne se résolvait plus.
- Réponse : `summary_with_drafts` compose le compte de l'acte AVEC la réponse de la boucle.
- Garde de fin de parcours (ReAct) : une fois la personne ayant répondu, aucun autre appel
  de la même portée exclusive dans le tour ; le reste de la demande tourne.
- Outil : `browser_journey.py` + `browser_journey_lines.txt` (tâche de la partie reprise,
  réponse qui restitue chaque partie sous son intitulé, clôture « aucune autre tâche de
  navigation dans ce tour » dite APRÈS les mots de la page).

**Décisions prises en codant (chacune testée) :**

1. Un acte refusé ou devenu impossible ne ré-invoque RIEN : pas d'outil, pas de ligne au
   registre des effets pour un acte qui n'a pas eu lieu. Le moteur remplace le résultat de
   l'appel par une notice générique (`call_resume.stopped_notice`, `call_resume_lines.txt`).
   Première version (l'outil ré-invoqué disait l'arrêt) retirée après mesure : elle
   inscrivait une ligne « tâche de navigation réussie » sans page ouverte.
2. Le verdict de la personne est dit APRÈS le rapport antérieur, jamais avant. Mesuré sur un
   tour réel : dit avant un rapport qui écrit « en attente de confirmation », un refus était
   restitué « toujours en attente de ta confirmation ». La notice ne nie jamais ce qui a été
   fait : acte antérieur exécuté dit à sa place, ronde décidée en partie comptée exactement.
3. Le compte rendu vit dans l'état du graphe (survit à l'attente et au changement de
   worker), jamais dans le contenu du brouillon : il cite des pages tierces.
4. La reprise passe par le MÊME nœud d'outils (pas de nœud neuf) : sa route de sortie est
   exactement celle qu'il faut après une partie (carte, fin de budget, appel suivant, modèle).
5. Un compte rendu illisible (autre version, à cheval sur un déploiement) ne fait pas
   tomber la route : le parcours ne reprend pas, la décision suit la voie de la carte.
6. Pipeline, acte refusé : comportement des actes demandés par une étape (retour au plan,
   réponse écrite depuis le compte de l'acte), l'étape n'est pas rejouée. Limite : ce que la
   première partie avait trouvé n'est pas restitué (comme un appel MCP refusé) ; en ReAct si.
   **Limite levée le 10/12** (entrée « 04 h 30 ») : l'étape prend la notice pour résultat.
7. Pipeline, étape d'un FOR_EACH : pas de reprise d'appel (la passe ne rejoue pas un élément
   d'un lot) ; l'acte est dit par sa carte, comme avant.
8. `PendingDraftInfo` et sa construction ont quitté l'exécuteur de plan pour
   `step_results.py` (cohésif avec `drafts_of`) : le fichier gelé rétrécit (1 854 → 1 837).

**Preuves :**

- Graphe RÉEL (nœuds, routes, réducteurs et état du produit ; point de reprise sérialisé
  avec la liste d'autorisation du produit ; réponse prise par un graphe recompilé) :
  première partie qui demande, accord, deux accords successifs, refus, acte qui échoue,
  appels voisins qui attendent puis tournent, garde de fin de parcours, compte rendu
  illisible, brouillon ultérieur d'un autre outil.
- Vrai Chromium : parcours en trois pages (panier → paiement → reçu), un accord par acte
  (coordonnée puis compte), chaque envoi parti une seule fois, reçu lu.
- Produit réel sur la pile de dev (compte de preuve, formulaire de démonstration public,
  portes du produit : `POST /agents/chat/stream`, décision en un clic) :
  - ReAct, accord : carte en 21,6 s ; après l'accord, 37,5 s jusqu'à la réponse, qui cite
    les champs de la page de résultat ; registre : tâche, `draft:browser_commitment`,
    tâche `:part2`.
  - ReAct, refus : aucun appel après le refus, une seule ligne au registre ; le modèle de
    la boucle écrit « tu l'as refusée à la confirmation, rien n'est parti ».
  - Pipeline, accord : carte en 16,6 s ; après l'accord, 8,9 s ; réponse citant la page de
    résultat ; registre : étape, acte, étape `:part2`.
- Suite unitaire complète sur l'hôte : 76 227 verts ; rouges restants étrangers au
  chantier (Composio, images des actualités, mesure du style) ou attendus en fin de
  chantier (fichiers neufs non indexés, compteurs).

**Constats d'environnement :** la pile de dev a été recréée par une autre session pendant
les preuves (01 h 10 UTC) ; le navigateur de dev n'admet qu'une session simultanée, d'où un
`RATE_LIMIT_EXCEEDED` passager sur une preuve Pipeline. Une adresse en `example.org` est
tenue pour une coordonnée fabriquée par le validateur de plan (règle existante) : les
preuves Pipeline utilisent une autre adresse.

### 10/12/2026, 04 h 30 — causes racines traitées (instruction du propriétaire après le lot 2)

Instruction : « traite ce sujet sur le pb pipeline, ainsi que tous les problèmes que tu
rencontres. Ne fais l'impasse sur rien et ne contourne rien. » Six défauts traités, chacun par
un test rouge d'abord.

1. **Pipeline : une LECTURE par navigation était refusée par le validateur de plan.** Cause :
   `browser_task_tool` classé « écriture connue » par sa catégorie. Correctif : registre
   `EFFECT_DECIDED_INSIDE` (`registry/catalogue.py`) → `tool_effect` rend `unknown` : la règle
   « écriture sans intention » ne prétend plus rien (`tool_has_known_write`), le filet
   d'admission reste (`tool_is_mutation`), le plan est relu par le validateur
   (`unknown_tool_effect`), la preuve de résultat est de nature `unknown` (une lecture n'est
   plus comptée comme un acte manquant).
2. **Une adresse écrite par la personne tenue pour « fabriquée ».** La règle RFC 2606 du
   validateur lisait le domaine seul. Correctif : fabriqué = adresse d'un domaine réservé que
   la personne n'a PAS écrite ; son message d'origine et son pivot anglais font foi
   (`plan_predicates._said`, lu par le détecteur ET la réparation). Les adresses se comparent
   ENTIÈRES : la première version lisait une sous-chaîne (« anne@… » passait derrière
   « marianne@… »), trouvée par la revue à froid, test rouge puis vert.
3. **Pipeline, acte refusé : ce que l'étape avait trouvé était perdu.** L'étape prend désormais
   la notice pour résultat (`stopped_notice`) : rapport antérieur, puis verdict.
4. **Une seconde tâche de navigation emmenait la page d'un acte en attente** (l'accord donné
   ensuite devenait « la page a changé »). Règle unique, décision du propriétaire déjà
   consignée (« plus aucun nouveau parcours web dans le tour ») : UNE tâche de navigation qui
   demande par tour. Trois portes, une par porteur du fait :
   - le plan (`held_steps._sharing_a_pending_resource`) : une étape qui partage la portée
     exclusive d'une étape en attente n'est pas lancée dans la passe ;
   - le tour (`held_steps.closed_for_the_turn` → `plan_resume.ONE_PER_TURN`) : elle ne tourne
     pas non plus après la réponse, avec ce qui a besoin d'elle ; raison dite par la directive
     des étapes non exécutées (`response_directive_held_not_run.txt`, cinquième raison) ; en
     ReAct c'était déjà `_journey_guard` (état du graphe) ;
   - la page (`act_gate.awaits_an_answer_of`, lu par `browser_task_tool`) : tant qu'un acte
     remis par une tâche du MÊME tour attend, aucune autre tâche du tour ne démarre sur cette
     page (éléments d'un lot, appels d'un même lot ReAct, sous-agents) ; elle le dit
     (`CONFLICT`).
5. **Un refus laissait la page « en attente » jusqu'à l'échéance** (créneau du navigateur
   retenu jusqu'à 30 min). La porte des brouillons libère ce qu'un brouillon refusé retenait
   (`REFUSAL_RELEASES`, `_release_refused`, seul et en lot) ; le navigateur n'est ni lancé ni
   ouvert pour le dire (`running_browser_pool`, `BrowserPool.held_session`).
6. **Un de mes tests lisait Redis** (`can_skip_validation` sous `validate()`), invisible sur
   l'hôte (Redis en boucle locale), rouge dans le conteneur (isolement réseau F028). Corrigé.

Défaut que j'avais introduit puis retiré avant toute preuve : un instant d'échéance dans le
contenu du brouillon — or ce contenu est l'IDENTITÉ de l'accord là où il est rapproché
(`drafts_digest`, pré-approbation d'un ticket). Test : deux brouillons du même acte ont la même
empreinte.

**Limite écrite (non traitée, avec sa raison) :** un élément de LOT (`FOR_EACH`) qui demande
un accord voit son acte exécuté et sa page nommée, mais son parcours ne reprend pas après
l'acte : la passe de reprise ne sait pas rejouer UN élément d'un lot. Le reste est sûr et dit :
les autres éléments du lot ne démarrent pas (porte de la page), et l'étape de lot prend la
ressource comme une étape simple. Correctif propre : reprise d'un élément dans l'exécuteur de
plan (`_execute_for_each_wave`), fichier gelé à sa taille.

**Preuves :**

- Produit réel, pile de dev, compte de preuve, portes du produit :
  - Pipeline, adresse en `example.org` écrite par la personne, accord : carte en 23,5 s,
    réponse 9,4 s après (lit la page de résultat), registre : étape, acte, étape `:part2` ;
  - Pipeline, DEUX parcours demandés, accord : le premier va au bout, la réponse dit du second
    « n'a pas été fait. Une seule tâche de navigation par tour » et propose de le redemander ;
    aucune ligne au registre pour lui ;
  - Pipeline, deux parcours, refus : « rien n'a été envoyé … tu l'as refusée », formulaire
    rempli restitué, second parcours dit non traité ; une seule ligne au registre ;
  - ReAct, deux parcours, accord : le parcours va au bout ; pour le second point la boucle a
    pris la lecture de page publique (`fetch_web_page_tool`), pas un second parcours ;
  - ReAct, refus : une seule ligne au registre, « refusée par l'utilisateur — non exécutée » ;
  - routine de lecture rejouée : Pipeline `success` en 34,5 s, ReAct `success` en 137,6 s.
- Vrai Chromium : le parcours en trois pages vérifie l'attente nommée par tour, sa fin à
  l'accord et sa fin au refus (5 tests verts dans le conteneur).
- Mutants des correctifs, sur une copie du code : 35 sur 35 tués. Le premier passage en laissait
  trois vivants, tous instructifs : deux câblages sans test (le planificateur et la réparation
  transmettent ce que la personne a dit : deux tests ajoutés, dont un par la construction réelle
  du plan), et une normalisation redondante (retirée : le mutant ÉTAIT le code).

**Rouges vus, hors de mes fichiers (signalés, non touchés) :** `mypy` sur
`src/domains/memories/repository.py` (autre session) ; dans le conteneur de dev seulement,
`test_read_intent_mutation_guard.py` échoue à sa fixture quand la téléphonie est activée
(`AgentManifestAlreadyRegistered`), vert sur l'hôte.

### 10/12/2026, 06 h 40 — lot 3 codé, prouvé en vrai, revu à froid ; lot 4 écrit

**Lot 3 (la prise en main comme pause), tel que construit.** Conception arrêtée plus haut
(voie 3). L'outil laisse la demande sur la session (`session.handed_over`) et fige la page
(`HANDED_OVER`) ; la tâche la remet en finissant comme UN brouillon `BROWSER_TAKEOVER`
(`tools/browser_handover.py`, canal `CALL_RESUMED`) ; la vue en direct qui finit « done »
répond pour la personne ; le MÊME appel repart, sa tâche disant que la personne a tenu la
page et l'a rendue (lignes `*_hands` de `browser_journey_lines.txt`). Exécuteur hors barrière
d'effets par liste fermée (`PERSONS_OWN_ACTS` → `UNGATED_EXECUTORS`), aucune ligne au
registre. Boutons par type (`draft_available_actions`) : la page se prend depuis la carte, un
seul bouton décline ; un acte du navigateur se confirme ou s'annule, sans « modifier ».
Question de repli sans modèle propre au type, en six langues. Retirés car morts : la file des
cartes sous la réponse (`queue_takeover_card` et ses lecteurs), la directive
`response_directive_handed_over.txt` et son bloc, le pré-remplissage du compositeur. Web :
`HitlTakeoverBody.tsx` dans la carte d'approbation ; `BrowserTakeoverCards.tsx` ne dessine
plus que les cartes d'une réponse archivée (site, raison, « n'attend plus »).

**Revue à froid du lot 3 : quatre défauts, tous de mon fait ou révélés par mon changement,
chacun par un test rouge d'abord.**

1. Une tâche qui LÈVE ou est ANNULÉE après avoir passé la main laissait la page retenue
   (jusqu'à `BROWSER_TAKEOVER_SECONDS`) et l'état de la session en place : personne ne verrait
   jamais sa carte. Désormais seule une tâche qui a un résultat demande
   (`browser_tools._nothing_asked`, rien d'attendu sur ce chemin : il sert aussi une
   annulation).
2. Une page passée deux fois (un modèle répète un appel) ouvrait deux demandes, la première
   orpheline : une seule désormais.
3. La clôture d'une demande pouvait faire ÉCHOUER la réponse de la personne (magasin
   injoignable) : son retour de page devenait « non pris », et la page restait retenue. La
   porte unique `takeover.close_request` est au mieux (l'enregistrement a sa propre échéance)
   et la page est libérée d'abord.
4. `mypy --strict` sur les tests typés : un compteur lu par un attribut privé non typé
   (`test_browser_commitment_holding.py`, lot 1) ; lu désormais par le registre public.
   Cause de l'angle mort : `task lint:backend` s'arrêtait à Black sur un fichier d'une autre
   session, donc n'atteignait jamais mypy ; les deux commandes mypy sont rejouées à la main.

Exactitude des textes : le message « non démarré » et deux docstrings d'`act_gate` ne
parlaient que d'un acte, alors qu'une page passée attend aussi.

**Limite écrite du lot 3 (non traitée) :** la vue en direct appartient au chat web. Une
prise en main demandée dans un tour venu d'un canal qui ne dessine pas la carte (messagerie)
est une question que ce canal ne peut que décliner ; la main se prend depuis le chat web,
qui redessine la carte en attente, dans le délai d'attente de la page. Chemin NON joué sur
un vrai canal (aucun n'est branché en dev). Le contexte d'exécution ne dit pas par quelle
surface un tour est arrivé : le refuser proprement là demanderait cette information.

**Preuves du lot 3.**

- Produit réel, pile de dev, compte de preuve, site d'exercice public :
  - ReAct, « connecte-toi à mon compte puis dis-moi… » : carte en 19,2 s ; la personne jouée
    par le vrai canal (ticket, WebSocket, 64 images, fin « done ») ; 10,5 s après, réponse
    qui cite la page atteinte ; registre : l'appel et son `:part2`, AUCUNE ligne pour le
    brouillon de prise en main ;
  - Pipeline, même demande : 16,9 s puis 8,3 s ; registre : l'étape et `:part2` ;
  - Pipeline, refus depuis la carte : 5,3 s, réponse fidèle à ce qui s'est passé (la page
    n'a pas été prise, rien n'a été fait à sa place), une seule ligne au registre.
- Vrai Chromium : page de connexion passée, conduite par la vue en direct, rendue, la tâche
  agit de nouveau (`test_journey_real_browser.py`).
- Parcours navigateur hermétique (image Playwright officielle, build de production) : 25 sur
  25, dont les 7 de `chat-browser-takeover.spec.ts` réécrit (aucun message à taper, « Annuler »
  dans la vue, bouton de la carte, page perdue, clavier, téléphone, carte archivée).
- Mutants sur une copie : 24 sur 24 pour le lot, 9 sur 9 pour les correctifs de la revue ;
  web, 9 sur 9 (fichiers restaurés aussitôt).
- Rejoué APRÈS les correctifs de la revue à froid (07 h 20), mêmes portes : ReAct avec
  prise en main, carte en 19,6 s, 65 images, « done », réponse 13,0 s après, registre
  inchangé de forme (l'appel et `:part2`, rien pour la prise en main) ; Pipeline avec envoi
  confirmé, carte en 21,1 s (raison `contact`, boutons confirmer et annuler, pas de
  « modifier »), réponse 11,5 s après qui lit la page de résultat.
- Suites : `task test:backend:agents` 1 099 verts ; `task test:markers` vert (86 167 tests,
  aucun orphelin) ; `task lint:frontend` vert ; vitest complet 27 043 verts, 1 rouge attendu
  jusqu'à l'indexation (`tracked-imports.guard`) ; dans le conteneur, 688 verts dont tous les
  tests à vrai Chromium (2 rouges qui n'en sont pas : deux tests unitaires du pool lancés par
  erreur dans le conteneur, dont l'environnement choisit le mode « service » du navigateur
  — `BROWSER_SERVER_ENDPOINT_FILE` — alors qu'ils sont écrits pour le mode local de la CI ;
  verts sur l'hôte).

**Lot 4.** Amendement (k) d'ADR-059 et amendement du 10/12 d'ADR-403 ; sections « What
commits waits for the person » et « The person takes the wheel » de
`docs/technical/BROWSER_CONTROL.md` ; FAQ, questions 21 et 22 de
`faq.sections.tool_examples_external`, six langues (édition du texte par script en fichier,
arbres JSON comparés : rien d'autre ne change). Pas de nouvelle ADR, donc pas de carte
vivante. `CLAUDE.md` : UNE ligne de pointeur (391 octets, dans le budget, sans `--raise`)
sous « The agent turn, tools and confirmations » — le fichier ne nommait aucun document pour
le navigateur, et la régression d'origine venait d'une heuristique ajoutée sans lire la
décision ; `AGENTS.md` régénéré (`task docs:sync-agents`).

### 10/12/2026, 08 h 40 — seconde revue à froid : deux défauts de plus, corrigés

Reprise de session, relecture du lot 3 par ce qu'une personne peut RÉPONDRE à ses cartes.

1. **Un « oui » tapé (ou dit) à côté de la carte de prise en main valait « j'ai rendu la
   page ».** Le classifieur lisait une confirmation, l'exécuteur fermait la demande, et le
   même appel repartait en s'entendant dire que la personne avait tenu la page et l'avait
   rendue — faux. Défaut de MA conception du lot 3. Désormais la remise d'une page est un
   ACTE que le serveur atteste : la fin « done » de la vue en direct l'inscrit sur
   l'enregistrement de la demande AVANT que le client ne l'apprenne
   (`takeover.mark_given_back`, gardé une minute au moins) ; UNE porte le lit, à l'échec
   fermé (`drafts/own_acts.person_acted`), là où la réponse est admise — un « confirm » non
   attesté laisse la carte en place et dit comment on y répond
   (`hitl_dispatch_node._answerable`, libellé `browser_takeover_still_waits` en six langues)
   — et là où elle s'exécute (l'exécuteur ne réussit que sur l'attestation ; sinon « non
   prise »). Côté web, une remise dont la réponse n'est pas partie (erreur de transport) se
   redit depuis la carte (« J'ai fini »), sans rouvrir une page qui n'attend plus.
2. **« Modifier » ne faisait rien sur 20 types de brouillon sur 36** (dont mes deux cartes du
   navigateur, avant que j'y retire le bouton) : le modificateur n'a aucun champ à changer
   pour eux (`CONTENT_FIELDS`), donc un appel de modèle pour rien et la même carte remontrée
   sans un mot. Défaut antérieur, corrigé génériquement (directive « un défaut identifié se
   corrige ») : un prédicat `draft_modifier.is_editable`, lu par les actions de la carte
   (`draft_available_actions` : « Modifier » seulement là où c'est possible), par le nœud de
   dispatch (réponse sans modèle : « Cette carte ne se modifie pas ici… ») et par la
   question de repli. Le point chaud `_handle_draft_critique` ne grossit pas (34 avant, 34
   après) : la décision est réécrite par une aide avant la chaîne des branches. ADR-132,
   amendement du 10/12 ; FAQ (trois réponses, six langues) et base de connaissances alignées.

Trouvé et NON corrigé, à arbitrer par le propriétaire (c'est une capacité, pas un défaut de
ce lot) : la spécification des SMS prévoit que la carte d'un SMS se modifie par la critique
de brouillon (§ 7), et la FAQ le promettait ; ce n'a jamais été branché (`CONTENT_FIELDS`
sans `sms`). La FAQ dit maintenant ce que fait le code ; brancher la modification d'un SMS
(champ `body`, borne `sms_send_max_body_chars` publiée au modèle, style de la personne) est
un petit lot du domaine SMS. Même question pour les routines, les messages à un pair, le
répondeur d'absence, les documents et tableurs.

Corrigé au passage dans la FAQ (q22) : « un appel téléphonique ne peut pas te passer la
main » n'était tenu par aucun code (seule une exécution que personne n'a tapée est
refusée) ; la phrase dit désormais ce qui est vrai — la main se prend toujours depuis la
carte, à l'écran, et répondre « oui » ne rend pas la page.

**Preuves de cette revue.** Tests écrits d'abord, vus rouges pour la bonne raison (13 types
promettaient « modifier » dans la question de repli ; l'exécuteur réussissait sur un « oui »
non attesté ; le nœud admettait un mot). Mutants sur une copie : 10 sur 10 (modification),
puis ceux de l'attestation (voir plus bas). Tests d'intégration de mon périmètre sur base
jetable (effets, reprise de plan, carte HITL en attente, porte des brouillons) : 257 verts.
Vrai tour Pipeline : une modification tapée à côté de la carte du navigateur reçoit en
2,8 s « Cette carte ne se modifie pas ici… » avec la même carte (même brouillon, même
empreinte), puis la confirmation va à la page de résultat ; registre : étape, acte, `:part2`.

**Preuves de l'attestation (08 h 40-08 h 45), produit réel, pile de dev, compte de preuve.**

- ReAct, « oui » TAPÉ à côté de la carte de prise en main : en 0,2 s la carte revient, la même
  (même brouillon, même demande), sous « La page t'attend toujours : c'est depuis la carte
  que tu prends la main… » ; rien ne repart. Puis la vraie prise en main (ticket accepté :
  la demande attendait toujours ; 64 images ; fin « done » écrite par le vrai routeur) : la
  tâche repart et cite la page atteinte, 26,9 s après. Registre : l'appel et son `:part2`,
  aucune ligne pour la prise en main.
- Pipeline, prise en main directe : carte en 18,0 s, « done », réponse 7,6 s après.
- Pipeline, « oui vas-y » tapé (1,9 s, la carte reste) puis refus depuis la carte : réponse
  fidèle (la connexion n'a pas été faite, rien n'a été validé au nom de la personne), une
  seule ligne au registre.
- Mutants de l'attestation sur une copie : 14 sur 14. Suites des dossiers touchés : 18 288
  verts. Web : 51 tests des cartes verts, dont la remise redite depuis la carte.
- Dépense des preuves réelles sur le compte de preuve (table `message_token_summary`, lue à
  08 h 46) : 0,0714 EUR le 09/12 (8 exécutions), 0,4398 EUR le 10/12 (57 exécutions).

### 10/12/2026, 09 h 15 — la carte regardée à l'image ; une page qui a oublié la remise

**À l'image** (build de preuve `.next-e2e`, image officielle Playwright, captures hors
dépôt) : la carte de prise en main en clair et en sombre, à 1280, 390 et 360 px, sous un vrai
fil de messages ; la carte « J'ai fini » d'une remise à redire ; la vue en direct sur bureau
et sur téléphone. Rien ne déborde, la carte tient entre le fil et la saisie, le titre porte
son icône. (Sur un fil VIDE, la carte translucide laisse voir les suggestions de l'état
vide : situation de test, une carte en attente a toujours un fil.)

**Troisième défaut de la remise, trouvé en relisant ce que la PAGE peut oublier.** Une page
rechargée après une réponse qui n'est pas partie — ou dont la vue n'a jamais reçu sa fin —
ne sait plus que la personne a rendu la page ; elle redemandait un ticket, lisait « introuvable »
comme « la page n'attend plus personne » et ANNULAIT la tâche à la place de la personne qui
venait de se connecter. Le serveur, lui, le sait (il l'atteste) : la route du ticket le DIT
désormais au titulaire de la page, et à aucun autre compte (409 `GIVEN_BACK`, lu par
`takeover.given_back(…, by=)` ; l'enregistrement survit à l'interrupteur, ADR-280, et le dire
n'ouvre rien) ; la vue en direct le lit comme une vue finie « done » (`useLiveView`) et la
carte répond. Le serveur reste le juge : un « confirm » que rien n'atteste laisse toujours la
carte en place. La limite écrite à 08 h 40 (« passé un rechargement, la carte ne peut qu'être
déclinée ») tombe.

**Preuves.** Tests écrits d'abord et vus rouges (la route répondait 404, la vue disait
« failed »). Mutants sur une copie : 8 sur 8. Parcours hermétiques dans l'image officielle :
27 verts (9 de la prise en main, dont la remise redite depuis la carte et la remise oubliée
par la page ; 18 des cartes d'approbation). Produit réel, pile de dev (09 h 10) : prise en
main en Pipeline, fin « done », puis la route du ticket redemandée répond 409
`{"detail":{"error_code":"GIVEN_BACK"}}`, une demande inconnue 404, et la tâche reprend en
9,9 s en citant la page atteinte ; registre : l'étape et son `:part2`.

### 10/12/2026, 09 h 35 — barrières finales : ce qui est vert, ce qui a été interrompu

Verts sur l'état final du code : `task lint:backend` (ruff, black, mypy sur 5 225 fichiers,
tests typés stricts), `task lint:frontend` (installé = verrou, eslint, quatre cliquets, tsc
non incrémental), `task lint:docs:preview`, cycles 22 sur 22, complexité 221 (base 223),
dette mypy, hygiène ; suites unitaires des dossiers du navigateur, des brouillons, de la
reprise et des cartes (3 087) ; intégration de mon périmètre sur PostgreSQL jetable (257) ;
web ciblé (31) ; 27 parcours hermétiques.

**Interrompu, à rejouer sur demande.** À 09 h 26 l'outil a lui-même arrêté mes deux lancers
d'arrière-plan parce que la mémoire du poste était critique (65 Go, deux sessions au
travail) : ce n'est pas un échec des suites, et sa consigne est de ne rien relancer sans
demande.

- Suite unitaire complète sur l'hôte : arrêtée à 84 %, 65 009 verts, 4 rouges — trois
  attendus tant que les fichiers neufs ne sont pas indexés (`test_tracked_imports_resolve_guard`,
  `test_doc_audit_adr_link_guard` ×2) et un de l'autre session, corrigé par elle depuis
  (`test_demo_instance_edge_allowlist`). 1 053 fichiers de tests sur 4 151 n'avaient pas
  encore tourné ; ceux de mon périmètre parmi eux avaient passé dans les lancers ciblés
  (18 288 à 08 h 35, puis 3 087 après le dernier correctif), et six gardes de racine non
  atteintes qui lisent mes fichiers neufs ont été jouées seules (19 verts).
- Suites à vrai Chromium dans le conteneur : arrêtées à 83 %, 583 verts ; les trois
  parcours réels du chantier et les tests des enjeux avaient passé ; les deux seuls rouges
  sont ceux du pool, propres au conteneur (mode service), verts sur l'hôte.
- Couverture frontend (`task test:frontend:coverage`, 22 minutes) : non relancée après les
  deux derniers changements web (`HitlTakeoverBody.tsx`, `useLiveView.ts`), dont les tests
  passent ; dernier verdict complet à 08 h 15 (seuils tenus).

Dépense finale des preuves réelles sur le compte de preuve (lue à 09 h 13) : 0,0714 EUR le
09/12 (8 exécutions), 0,4494 EUR le 10/12 (59 exécutions).

**Verdict de la suite unitaire complète, rendu par la session voisine (10 h 19).** Sa suite
`tests/unit` sur l'arbre partagé de 10 h 03 — donc l'état final des lots 0 à 4 — : 76 667
verts, 4 rouges, tous attendus tant que les fichiers neufs ne sont pas indexés
(`test_tracked_imports_resolve_guard`, `test_doc_audit_adr_link_guard` ×2,
`test_doc_maps_guard`), aucun dans le périmètre de ce chantier.

### 10/12/2026, 11 h 20 — lot 5 : « Modifier » là où il a un sens

Décision du propriétaire à 10 h 09 (voir le lot 5 plus haut). Étude en lecture seule des
neuf types pendant la suite de la session voisine, puis tests d'abord.

**Constaté à l'étude.** (1) Le message à un pair n'a plus de carte : son outil envoie
directement, la carte est historique — rien à brancher (j'avais écrit à tort qu'il restait à
brancher). (2) Le paquet des outils importe tous les outils à son chargement : les morceaux
purs que l'outil et la règle partagent vivent donc dans `agents/emails` et `agents/drive`
(`mailbox_vacation.py` y est DÉPLACÉ depuis `agents/tools`), sans cycle. (3) Aucune
traduction inverse de la dictée n'existait : écrite, prouvée par aller-retour sur le corpus.

**Fait.** Huit contrats (`services/hitl/draft_edit_rules.py`), le modificateur branché
dessus, la branche « edit » extraite du point chaud (`nodes/draft_edit.py`), les phrases en
six langues, la FAQ (trois réponses, six langues), ADR-132 amendement (b), `HITL.md`, la base
de connaissances.

**Défauts antérieurs corrigés au passage (directive « un défaut identifié se corrige »).**
Une modification refusée annulait la carte comme une panne ; une modification sans effet
remontrait la carte sans un mot ; une réponse de modèle coupée à son budget était analysée,
ou prise entière comme corps d'un e-mail ; une réponse JSON qui n'était pas un objet faisait
tomber la modification (`TypeError`).

**Revue à froid.** Trois robustesses de plus, tests d'abord : un horaire redit qui nomme
`today` (argument de la traduction) faisait tomber la modification ; un paramètre laissé à
null par le modèle était refusé ; une date laissée à null était EFFACÉE (seule une chaîne vide
retire désormais un champ déclaré, la règle des lignes de copie d'un e-mail restant la même).

**Preuves.** Mutants sur une copie : 36 sur 36. Vrai modèle (créneau de l'instance, 13
appels, 0,0024 EUR) sur les huit types : tous les changements attendus, la borne d'un SMS
respectée, le jour de départ d'une routine gardé. Vrai tour en dev (11 h 13) : carte de
routine en 7,6 s ; « plutôt à 8 h, et seulement le lundi et le jeudi » → même brouillon,
« Toutes les semaines, le lundi et jeudi, à 08:00 » en 5,8 s ; « envoie-la plutôt à Paul » →
« Je n'ai rien changé à cette carte : ici, je peux modifier le titre, la planification ou
l'instruction… » ; annulation, rien de persisté. Complexité : `_handle_draft_critique` 34 →
26, `_parse_modification_response` 18 → sous 12, arbre 221 → 220 (base 223).

**Limites écrites.** Les destinataires d'un SMS, le numéro d'un appel, le libellé d'un
filtre, le fichier et la feuille ne se modifient pas depuis la carte (annuler et
redemander) : ils demandent une résolution que le modificateur ne fait pas. Sur OneDrive, une
plage dont les lignes modifiées ne tiennent plus est refusée à la confirmation. Les cartes
SMS, appel, réponse automatique, filtre, document et tableur n'ont pas été jouées en vrai
tour (le compte de preuve n'a ni envoi de SMS, ni téléphonie, ni boîte) : leur preuve réelle
est celle du modèle du modificateur et du nœud réel en mini-graphe.

**Barrières du lot 5 (11 h 45).** Couverture de lignes des modules neufs : 100 %
(`draft_edit_rules.py`, `nodes/draft_edit.py`, `mailbox_filters.py`, `write_checks.py`).
Suites unitaires des dossiers touchés et gardes concernées, sur trois processus : 18 197
verts ; 44 rouges passagers dans deux fichiers de la session voisine en cours d'écriture
(`test_conversation_search_tools.py`, `test_resume_semantic_freshness.py`), verts au rejeu.
`task test:backend:agents` : 1 099 verts. Intégration des cartes de brouillon sur PostgreSQL
jetable : 76 verts. `mypy src` : 5 234 fichiers sans erreur ; tests typés stricts : 378
fichiers sans erreur ; ruff et black verts sur mes fichiers (`task lint:backend` s'arrête à
ruff sur un fichier neuf de la session voisine, signalé). Cycles 22 sur 22, complexité 220
(base 223), dette mypy, hygiène, `task lint:docs:preview`, `task lint:i18n` : verts. Gardes
web de la FAQ et des locales : 1 247 verts ; aucun parcours e2e n'affirme une phrase changée.
La suite unitaire COMPLÈTE n'a pas été rejouée par moi après ce lot (mémoire du poste,
une charge lourde à la fois entre les deux sessions) : la session voisine me transmettra les
rouges de sa prochaine suite complète, qui juge l'arbre partagé.

Dépense : compte de preuve 0,0714 EUR (09/12) + 0,4563 EUR (10/12, 61 exécutions) ; banc du
modificateur 0,0024 EUR (chiffré par le banc, hors compte).

### 10/12/2026, 12 h 35 — relecture à froid avant de répondre « es-tu convaincu ? »

Question du propriétaire (12 h 04) : l'ensemble est-il générique, optimal, fiable, robuste ?
Avant de répondre, les points dont je n'étais pas certain ont été relus dans le code. Deux
défauts trouvés et corrigés, test écrit d'abord et vu échouer ; une limite précisée.

1. **Prise en main demandée depuis une messagerie (lot 3).** Un tour venu d'un canal
   (`plain_surface_ctx`) ne dessine aucune carte, donc aucune vue en direct ; l'outil passait
   pourtant la page à la personne, et le canal demandait « prends la main depuis la carte »
   sous un clavier dont « Confirmer » ne pouvait rien rendre. `browser_request_takeover_tool`
   refuse désormais là où les cartes n'atteignent pas la personne
   (`run_origin.chat_cards_reach_the_person`, la règle de l'ADR-327) et dit à l'agent que
   l'étape l'attend dans le chat web. Vérifié dans le code : une exécution de ticket et une
   routine étaient déjà refusées (`is_automated_source`), un tour dicté au téléphone garde sa
   carte dans le chat (origine visible). Test : `test_takeover.py`
   (`test_a_turn_whose_cards_are_never_drawn_hands_nothing_and_names_the_web_chat`). ADR-403,
   `BROWSER_CONTROL.md`, FAQ `tool_examples_external.q22` (six langues) et
   `docs/knowledge/06_external_services.md` le disent.
2. **Créneau périmé d'un appel (lot 5).** Les huit contenus modifiables ont été comparés champ
   par champ à ce que leur outil écrit. Un seul champ restait périmé : `date_window` d'un
   appel, que ni l'appel ni la carte ne lisent mais que voit le modèle de la question — un
   objectif redit « jeudi après-midi » gardait « mardi matin » à côté. La règle l'abandonne
   quand l'objectif change (`_phone_call`). ADR-132 amendement (b), règle 9 ; `HITL.md`.
3. **Route d'identité du modificateur.** Sa raison écrite ne citait que « un mail, une
   invitation » ; elle dit maintenant aussi les brouillons que personne d'autre ne lit
   (routine, filtre, document). La route (`OUTWARD`) ne change pas.
4. **Limite OneDrive précisée, non fermée.** Le refus anticipé d'une plage débordée est un
   contrôle pur du module du client (`onedrive_office._written_address`) ; le rejouer à la
   modification demande de l'en extraire (fichier d'un autre chantier) : proposé, pas fait.

Vérifié sans défaut : le bouton « Modifier » du web suit la liste d'actions du serveur
(`HitlActionCard.canEdit`), aucune liste de types côté navigateur ; la modification d'un SMS
suit la doctrine de la voix (`WRITING_STYLE.md` : la critique de brouillon retouche un texte
déjà écrit dans la voix de la personne) ; au-dessus de DEBUG, l'instruction de la personne
n'est journalisée que par sa longueur.

**Modificateur sur plusieurs familles de modèles.** Les treize cas du banc rejoués sur trois
familles que l'instance de dev a configurées (39 appels, 0,0424 EUR) : même verdict sur
chacun, mêmes récurrences pour les quatre horaires redits.

**Barrières de cette passe.** Suites ciblées sur trois processus : 6 079 verts (cartes HITL,
navigateur, brouillons, routes LLM, récurrence) ; outils du navigateur et fumée du registre :
190 ; nœuds HITL, garde de classification, appelants directs : 303 ; trois gardes de premier
niveau : 194. ruff, black, mypy verts sur les fichiers touchés ; cycles 22 sur 22 ;
complexité 220 (base 223) ; `task lint:i18n` ; `task lint:docs:preview` ; gardes web de la
FAQ et des locales : 1 273 verts (25 fichiers). Aucun fichier neuf dans cette passe.

**Verdict de la suite unitaire complète, rendu par la session voisine (13 h 42).** Sa suite
`tests/unit` complète sur l'arbre partagé, lancée à 13 h 26 (`-n 4`, marqueurs de
`test:backend:unit:fast`) — donc le lot 5 et les deux corrections de 12 h 35, stables depuis
12 h 20 — : 76 967 verts, 31 ignorés, 5 rouges, aucun dans le périmètre de ce chantier. Quatre
sont attendus tant que les fichiers neufs ne sont pas indexés
(`test_tracked_imports_resolve_guard`, `test_doc_audit_adr_link_guard` ×2,
`test_doc_maps_guard`) ; le cinquième était le sien (un compteur de questions de FAQ),
corrigé par elle. Son `task lint:backend` de 13 h 22 : sortie 0 (ruff, black, mypy sur 5 234
fichiers sources et 378 fichiers de tests typés). La réserve « suite complète non rejouée
après le lot 5 » est levée ; restent non rejouées les suites à vrai Chromium et la couverture
frontend.

**Web, par la même session (14 h 23).** vitest complet sur l'arbre partagé : 27 172 verts, un
rouge attendu tant que rien n'est indexé (`tracked-imports.guard`) ; `task lint:frontend` :
sortie 0. Mes fichiers web (`HitlTakeoverBody.tsx`, `useLiveView.ts`, leurs tests, les six
locales) y sont donc verts ; les SEUILS de couverture (`task test:frontend:coverage`) n'ont
pas été rejoués. À 14 h 10 toute la pile de dev a été recréée (ni par cette session ni par
la voisine) : ce qui restait dans `lia-api-dev:/tmp` a disparu, les pilotes des preuves sont
hors dépôt.

### 10/12/2026, 17 h 35 — deux signalements de la session voisine : une pollution d'ordre à moi, corrigée ; les suites à vrai navigateur collectées par la ligne de commande

Sa suite `tests/unit` complète de 17 h 02 (`-n 4`) : 76 971 verts, 37 ignorés, 15 rouges,
157 erreurs. Quatre rouges sont ceux de l'indexation ; le reste touchait ce chantier.

**Neuf rouges d'ordre d'exécution : un défaut de mes tests (lot 3), corrigé.** Huit cas de
`test_resume_semantic_freshness.py` et `test_workboard_tools.py::…::test_the_executor_is_registered_for_its_draft_type`
(`KeyError: 'ticket_delete'`), verts seuls, rouges dans un même processus xdist.

- Cause : la fixture `_the_real_door` de
  `test_plan_resume.py::TestAPageHandedToThePersonIsAPauseOfItsStep` vidait
  `EXECUTOR_REGISTRY` à son démontage. `monkeypatch`, défait APRÈS les fixtures qui s'en
  servent, y remettait alors le `browser_commitment` que la fixture `journey` avait
  remplacé : le registre restait à UNE entrée. Or `ensure_executors_registered` lit un
  registre non vide comme « déjà enregistré » : plus de `tool_call` ni de `ticket_delete`
  pour le reste du processus. Le nettoyage censé ne rien laisser était ce qui laissait.
- Reproduit à l'identique en un seul processus (ma classe, puis les neuf) : 9 rouges,
  `available_types: ['browser_commitment', 'task']`. Invisible jusque-là par le hasard de la
  répartition xdist : il faut qu'une victime passe après ma classe, dans le même processus,
  avant tout test qui repeuple le registre. La session voisine l'a confirmé dans son
  journal : les trois tests de ma classe ont tourné dans `gw1`, et là seulement, juste
  avant son premier rouge.
- **La barrière séquentielle de la CI aurait été rouge à coup sûr.** Le dossier
  `tests/unit/domains/agents/orchestration` joué en un seul processus dans l'ordre de
  collecte, avec l'ancien comportement rétabli dans le seul processus du lancer (greffon
  jetable, aucun fichier du dépôt modifié) : 8 rouges, 1 575 verts ; avec la correction :
  1 583 verts. Mes barrières du lot 3 ne jouaient que des suites ciblées sous xdist : le
  dossier n'avait jamais été rejoué sans parallélisme, ce que `GUIDE_TESTING.md` demande
  pourtant à l'étape 3 de son diagnostic. Le guide porte désormais la règle (« une fixture
  REND un registre de processus, elle ne le vide pas »).
- Correction en test d'abord. `tests/helpers/draft_executors.py::real_draft_executors`
  installe l'enregistrement du produit et REND le registre tel qu'il était
  (`patch.dict(EXECUTOR_REGISTRY, clear=True)`), jamais vide. Le test
  `test_leaving_the_scope_gives_back_what_stood_so_a_later_undo_breaks_nothing` a été vu
  rouge sur l'ancien comportement extrait tel quel (`assert None is _stand_in`), puis vert.
  Les deux fixtures qui portaient l'idiome passent par cet utilitaire (`test_plan_resume.py`,
  `tools/test_browser_handover.py` ; la seconde ne polluait pas, elle portait le même piège).
- Les autres sites qui vident ce registre (`test_gate_installation.py`,
  `test_agents_startup_guards.py`, `test_effect_labels_boot_catalogue.py`) le repeuplent
  aussitôt et le laissent complet : lus, pas touchés.
- Barrières : ruff, black, mypy verts sur les quatre fichiers ; les 28 tests de la
  reproduction verts ; puis 5 895 verts et 1 ignoré en UN processus, mes deux modules en
  tête suivis de tous les fichiers unitaires qui lisent ou écrivent ce registre ;
  `task lint:docs:preview` vert après le paragraphe ajouté au guide de test.
- **Tout l'arbre `tests/unit/domains/agents` sans parallélisme (17 h 37 – 17 h 59).** Un
  seul processus, ordre de collecte, filtre de marqueurs du Taskfile, sans couverture :
  27 761 verts, 1 ignoré, 0 rouge, 0 erreur, en 21 min 14 s. Aucune autre pollution d'ordre
  ne dort donc dans cet arbre, où vivent presque tous les tests de ce chantier. Ce que ce
  lancer ne prouve pas : la suite `tests/unit` ENTIÈRE dans cet ordre (la barrière
  `task test:backend:unit:coverage`), qui reste à jouer sur accord du propriétaire.
- Même idiome cherché ailleurs par lecture (une ligne `.clear()` dans les quatre lignes
  qui suivent un `yield`, sur tout `apps/api/tests`) : hors mes deux fixtures, seuls des
  caches et des compteurs de débit sont vidés au démontage, pour lesquels « vide » est
  l'état neutre ; aucune affectation directe de `settings`, d'environnement ni de module
  dans les fichiers de test de ce chantier ; la variable de contexte posée par le test de
  la messagerie est rendue par son jeton.

**157 erreurs et 2 rouges des suites à vrai navigateur : pas une régression.** La session
voisine lisait `the real-browser harness could not launch Chromium` et croyait
`tests/helpers/browser_harness.py` modifié à 16 h 17. Faits :

- le fichier date du 07/12 à 16 h 17 min 37 s, et rien n'a été écrit sous `apps/api/tests`
  ni `apps/api/src` aujourd'hui entre 15 h 25 et 16 h 24 ;
- les 14 modules à vrai navigateur sont tous marqués `integration`, et les commandes
  unitaires du Taskfile les écartent (`-m "not integration and not slow and not e2e and not
  benchmark and not multiprocess"`) ; sa suite de 17 h les a collectés (77 003 tests à
  13 h 42, 77 180 à 17 h 02). Confirmé par elle à 17 h 40 : sa ligne de commande ne
  portait ni ce filtre ni `--dist loadscope`, et elle retire le signalement ;
- sur le poste Windows ils ne peuvent pas tourner : la boucle Selector que psycopg impose ne
  lance aucun sous-processus (`tests/conftest.py::pytest_asyncio_loop_factories`), et le
  Playwright du venv attend Chromium 1243 quand l'hôte n'a que 1234 et 1248. Ils se jouent
  dans `lia-api-dev` ou en CI. La réserve « suites à vrai Chromium non rejouées depuis
  l'arrêt mémoire de 09 h 26 » tient donc toujours, et ne peut être levée que là.

**Proposé au propriétaire, non fait.** Deux choses.

- Jouer la barrière séquentielle entière (`task test:backend:unit:coverage`) : un lancer
  lourd, de la famille de ceux que le poste a arrêtés à 09 h 26, donc pas sans sa demande.
- Isoler ce registre pour TOUTE la suite, comme `tests/conftest.py` le fait déjà pour
  d'autres états de processus (`_clean_response_context_prefetch`,
  `_withdraw_published_react_catalogue`) : une fixture automatique qui rend le registre tel
  que chaque test l'a trouvé. Ce fichier est partagé et en cours de modification par une
  autre session : je n'y touche pas sans accord.

**Web, par la session voisine (18 h 25).** `task lint:frontend` : sortie 0. vitest complet
AVEC couverture sur l'arbre partagé : 1 974 fichiers, 27 315 verts, un rouge attendu tant
que rien n'est indexé (`tracked-imports.guard`, qui cite entre autres `HitlTakeoverBody`).
Les SEUILS de couverture sont tenus (88,79 % d'instructions, 83,28 % de branches, pour des
planchers de 86 et 81) : son lancer est la commande de la porte, le garde d'indexation en
moins (`vitest run --coverage --exclude src/__tests__/tracked-imports.guard.test.ts`,
PowerShell, variables publiques vidées), sortie 0, aucune ligne « does not meet », les
quatre seuils globaux ET tous les groupes par motifs lus tels quels dans
`apps/web/vitest.config.mts`. Il vaut pour l'arbre de 17 h 33 à 18 h 25 ; mes fichiers web
n'ont pas changé depuis le matin, mes locales depuis 12 h 30 : la réserve « seuils de
couverture frontend non rejoués depuis 09 h 26 » est LEVÉE. Ses 66 parcours e2e verts sont
les siens (réglages de la mémoire, recherche dans les discussions…) : mes parcours de la
prise en main n'y figurent pas, leur dernier verdict reste celui de 09 h 15 (27 sur 27).

**Suite unitaire complète après la correction, par la session voisine (18 h 47).** La
commande de la porte rapide (`-m "not integration and not slow and not e2e and not benchmark
and not multiprocess" -n 4 --dist loadscope`, sans couverture), 17 min 32 s sur l'arbre
partagé : 76 982 verts, 31 ignorés, 4 rouges, 0 erreur. Les quatre rouges sont ceux de
l'indexation (`test_tracked_imports_resolve_guard`, `test_doc_audit_adr_link_guard` ×2,
`test_doc_maps_guard`) ; aucun dans ce chantier, les neuf rouges d'ordre ont disparu. Son
`task lint:backend` juste avant : sortie 0 (mypy sur 5 235 fichiers sources).

### 10/12/2026, 19 h 00 — une carte devenue modifiable regardée dans le produit réel

La réserve « cartes devenues modifiables non regardées à l'image » est levée pour la carte
de ROUTINE, la seule des huit que le compte de preuve peut produire (ni envoi de SMS, ni
téléphonie, ni boîte aux lettres, ni Drive). Web de dev, compte de preuve, navigateur
Playwright MCP ; quatre tours réels, 14 appels de modèle, 0,0070 EUR ; brouillon annulé à la
fin (aucune routine créée, vérifié : 0), discussion réinitialisée par l'API, session de
preuve close, dix captures gardées hors dépôt
(`LIA-sauvegardes\2026-12-09_navigateur-engagements\captures\lot5-carte-routine_2026-12-10`).

- La carte arrive en 10,6 s avec Confirmer, Modifier, Annuler. « Modifier » ouvre un champ
  qui prend le clavier, avec « Envoyer les modifications » et « Retour ».
- « Plutôt le vendredi à 8 h 30 » : 5,5 s, la carte est redessinée (« Toutes les semaines,
  le vendredi, à 08:30 »), la question est reposée, les trois boutons reviennent.
- « Envoie-la aussi à mon collègue » : 3,6 s, « Je n'ai rien changé à cette carte : ici, je
  peux modifier le titre, la planification ou l'instruction… », et la barre de décision
  reste. Aucune carte n'est dessinée une troisième fois : celle du fil reste la carte.
- À 390 px : aucun débordement horizontal, les trois boutons tiennent sur une ligne, le
  champ aussi. Thème sombre : tout se lit. « Annuler » : « OK, c'est annulé. ».

**Un défaut de cohérence trouvé en regardant, corrigé.** L'aide du champ donnait des
exemples d'e-mail (« raccourcis le message, change le sujet ») sur une carte de routine :
« Modifier » s'ouvre désormais sur bien d'autres cartes que l'e-mail (routine, SMS, filtre,
lignes d'un tableur…), l'aide du composant partagé n'avait pas suivi. Clé `chat.hitl.edit.placeholder` rendue neutre dans les six langues (« raccourcis
le texte, change l'heure »), écriture de texte atomique ; `task lint:i18n` vert ; gardes des
locales, de la FAQ et tests de la carte d'action : 1 313 verts (27 fichiers). Aucune autre
surface ne redisait l'ancienne aide (documentation, guides, e2e, backend : cherché).

**Vu, pas à moi, signalé.** (1) Au premier tour après le chargement de la page, le web
redemande le flux du tour (`GET /agents/runs/{id}/stream`), reçoit 404 et le traite comme
prévu (« fini en arrière-plan », l'historique rechargé fait foi) — mais le journalise en
ERREUR dans la console (`chat_sse_fetch_stream_error`), ce que la surcouche de dev de Next
compte comme un incident. Une seule occurrence sur quatre tours, sans effet visible. (2) La
bulle « Dicter » recouvre le titre « Brouillon à valider » tant que le champ a le clavier.
(3) Le bandeau du compte de preuve annonce deux incidents de l'instance de dev (« API is
down », « scheduler_tick ») : des artefacts des rechargements à chaud de la journée.

**Ce qui reste non regardé.** Les sept autres types (SMS, appel, réponse automatique,
filtre, ajout et remplacement de texte, écriture de lignes) : leur corps de carte n'a pas
changé et leur barre de décision est le même composant, mais aucun n'a été vu à l'écran.
Les voir demande un build hermétique avec des cartes rejouées : proposé au propriétaire.

**État de `lia-web-dev` au soir (signalé par la session voisine à 19 h 22).** Son dernier
build de preuve y a été refusé par la machine virtuelle Docker (`ENOMEM` à la génération des
pages statiques ; `next-server` y tient 12 Gio après une journée de marche) et a laissé
quinze processus zombies que seul un redémarrage du conteneur retirera. Le serveur de dev
répond toujours. Conséquence pour ce chantier : le build hermétique des sept cartes ne peut
pas être lancé avant que le propriétaire ait redémarré ce conteneur ; aucune des deux
sessions ne le redémarre de son propre chef.

**Pile redémarrée par le propriétaire (20 h 04), démarrage relu (20 h 08).** Conteneurs de
l'API, du navigateur, de PostgreSQL et de Redis « healthy » ; `/health` répond 200 ; depuis
le départ du conteneur de l'API, aucune erreur d'import ni de registre incomplet
(`ImportError`, `ModuleNotFoundError`, `StartupCompletenessError`, `SyntaxError` : 0). Les
quatre démarrages comptés sont les rechargements à chaud dus aux écritures de la session
voisine ; les trois lignes d'erreur du travail « Set the Telegram command menu » sont des
`CancelledError` de ces rechargements, pas un défaut du démarrage. L'arbre entier, lots de
ce chantier compris, démarre donc proprement sur une pile neuve.

**Suite des portes laissées ouvertes (20 h 30, relayé par la session voisine).** Selon elle,
le propriétaire a tranché que les accords durables (« sans me demander », chantier VII du
programme de veille) puis le coffre générique s'engagent dans sa session, après le journal.
Je lui ai transmis la carte des portes de ce chantier : `ContextStakes` comme seule porte de
la décision, le brouillon `BROWSER_COMMITMENT` et le refus sans personne comme point où un
accord d'avance répondrait, `call_resume` et ses clés `:part2`, les trois porteurs de « une
tâche qui demande par tour », la provenance du compte, et la prise en main qui n'est pas un
acte de LIA (un coffre qui tape un identifiant en est un). Elle entrera donc dans des
fichiers de ce chantier, non commités : coordination par message avant d'y revenir.

### 10/12/2026, 22 h 40 — « reprends et continue » : un défaut du lot 5 relu dans le code, corrigé ; cliquet figé sur mon seul gain

Le propriétaire a répondu « reprends et continue » aux cinq propositions. Chacune a été
reprise sur pièces, et décidée :

**1. La plage d'un tableur : ce n'était pas une limite, c'était un défaut du lot 5.** Relu
dans le code : à la création, `write_spreadsheet_tool` demande au client, AVANT la carte, si
l'écriture peut tourner (« said before the card shows it ») ; sur OneDrive, ce contrôle
refuse les lignes qu'un rectangle ne tient pas. La règle de modification ne le rejouait pas :
une carte modifiée pouvait montrer des lignes que l'écriture refuserait ensuite, alors que le
contrat du lot dit « ce qu'un modèle a réécrit repasse par la validation de la création ». Et
sur Google, la même écriture n'était refusée qu'après la confirmation, par l'API.

- Cause racine : une règle commune aux deux fournisseurs (« un rectangle tient ses valeurs
  ou les refuse ; une cellule nomme où elles commencent ») vivait dans UN client.
- Correction, tests d'abord (vus rouges : le module du lecteur absent, puis quatre tests où
  la règle et l'outil acceptaient les lignes) : un lecteur A1 pur et unique, `domains/connectors/sheet_ranges.py` (hors de
  `connectors/clients`, donc lu par les agents sans entrée au registre des appelants
  directs) ; le client OneDrive s'en sert pour son adresse Graph (comportement inchangé, ses
  118 tests verts, son lecteur privé supprimé) ; la porte commune de l'outil et de la règle,
  `agents/drive/write_checks.checked_write` (mode, plage exigée, lignes, plafond, débordement),
  refuse avant toute lecture des lignes qu'un rectangle ne tient pas (`range_too_small`) pour
  les deux fournisseurs ; la règle de modification la lit et dit le refus
  (`EditRefusal.RANGE_TOO_SMALL`, six langues, garde des refus) en gardant la carte. Ce que
  le lecteur ne sait pas lire (une colonne, une plage nommée) reste jugé par le fournisseur.
- Publié à ceux qui produisent les valeurs (ADR-184) : description de `a1_range` au
  planificateur (`spreadsheet_manifests.py`), ligne de contexte au modèle qui réécrit la carte.
- Appels fournisseur (règle 25, ADR-414) : une écriture qui déborde ne coûte plus aucun appel
  (sur Google, avant : la lecture du classeur et de la feuille, puis une écriture refusée).
- Revue à froid (22 h 36), un cas limite : un rectangle nommé à l'envers (`B2:A1`) aurait été
  refusé chez Google avec un code faux (« plage trop petite »), alors que Google le juge
  lui-même. Le lecteur ne le lit plus (aucun coin de départ n'est dit) : le fournisseur en
  juge, et OneDrive le refuse comme avant, comme « plage non simple » (cas ajouté à son test).
  La règle de modification lit le mode comme l'exécuteur (tout ce qui n'est pas une mise à
  jour ajoute des lignes). Tests d'abord (2 vus rouges) ; 313 verts.
- **Incident causé à la session voisine** : j'ai retiré l'ancien nom exporté de
  `write_checks` (`checked_rows`) avant de basculer ses deux appelants ; pendant environ une
  minute, `workspace_docs_tools` ne s'importait plus, et sa suite d'intégration a compté 14
  erreurs d'import, vertes rejouées seules. Règle retenue : un nom exporté se retire en
  dernier, une fois chaque appelant basculé.
- Barrières : 32 cas du lecteur ; 8 100 verts sur trois processus (gardes atteintes :
  typographie française des tables, langues complètes, placeholders des prompts, bornes
  publiées, appelants directs, fumée du registre d'outils, cliquets ; dossiers des cartes
  HITL, des brouillons, du registre et des clients de connecteurs) ; ruff, black, mypy verts
  sur les dix fichiers ; cycles 22 sur 22. ADR-132 (le paragraphe « Limite écrite » devient
  la correction) et `docs/technical/HITL.md` suivent.

**2. Le cliquet de complexité : figé sur MON gain, pas plus.** Mesure par fichier contre HEAD
(229 à HEAD, 223 dans l'index, 220 sur l'arbre partagé) : le seul gain de ce chantier est
`draft_modifier._parse_modification_response` (18 → moins de 12, lot 5) ; celui de
`browser_task_tool` appartient au chantier navigateur du 06/12 (son plan le date), le
déplacement de `_build_contact_context` vers `nodes/draft_edit.py` est neutre.
`--update-ratchet` aurait écrit 220 et figé deux gains non commités d'autres chantiers :
`over` passe à la main de 223 à 222, garde du cliquet verte.

**3. La fixture d'isolation pour toute la suite : abandonnée, par décision d'ingénierie.** La
cause racine est corrigée (mes deux fixtures), la règle est écrite dans le guide de test, et
une fixture automatique sur 77 000 tests importerait toute la surface des outils dans chaque
processus et masquerait la prochaine pollution au lieu de la montrer, dans un fichier partagé
qu'une autre session modifie. Pas de couche spéculative.

**4. Les sept cartes modifiables non vues : pas de build hermétique, par décision.** Ce que
le lot 5 a touché à l'écran est un composant commun (la barre de décision, le champ
« Modifier », le message « rien changé ») : vu à 19 h dans le produit réel, à deux largeurs
et dans les deux thèmes. Les corps de ces sept cartes ne sont pas touchés. Ce qui diffère d'un
type à l'autre, la présence de « Modifier », est décidé par le SERVEUR
(`draft_available_actions`, prouvé type par type par `test_draft_editability.py`) : une
capture hermétique montrerait la liste d'actions que je lui aurais simulée, pas la décision
du serveur. Elle ne prouverait rien de plus.

**5. Un défaut vu à l'écran ce soir, corrigé (pas de ce chantier, mais rencontré).** Le
client du flux du chat (`apps/web/src/lib/api/chat.ts`, `handleStreamError`) journalisait en
ERREUR toute fin de flux, la toute première ligne de l'entonnoir, alors que son commentaire le
dit « silencieux sur une annulation » : la réponse « ce tour a fini en arrière-plan » (404 au
rattachement, `RunGoneError`, que `useChat` traite comme prévue) sortait en
`chat_sse_fetch_stream_error`, et la surcouche de dev de Next l'affichait en « 1 Issue ». Test
d'abord (vu rouge), puis l'annulation et la fin en arrière-plan sont traitées avant le
journal d'erreur, qui reste aux vraies défaillances (un test le garde pour l'échec réseau) :
154 verts (client du flux, crochet du chat), ESLint propre. Fichier inchangé depuis HEAD
avant ce correctif : aucune session ne le travaillait.

**Lancers lourds.**

- Suites à vrai navigateur, dans `lia-api-dev` (22 h 18 – 22 h 33,
  `tests/unit/infrastructure/browser -m integration`, un processus, téléphonie coupée) :
  **159 verts, 0 rouge, 0 erreur**, les quatorze modules, y compris les deux tests qui
  conduisent le service de navigateur. La réserve « suites à vrai Chromium non rejouées
  depuis l'arrêt mémoire de 09 h 26 » est levée. La collecte s'est faite avant les
  écritures du correctif des plages, qui ne touche aucun code du navigateur.
- Web : `tsc --noEmit --incremental false` vert (22 h 34, 76 s) après le correctif du
  client du flux ; cliquet de complexité du web (`pnpm cc:ratchet`, 23 h 13) : il tient,
  22 fonctions au-dessus du seuil, aucune nouvelle.
- `tests/unit` en UN seul processus, l'ordre de la barrière de couverture de la CI (parti à
  22 h 51, filtre de marqueurs du Taskfile, sans couverture) : **ARRÊTÉ par Claude Code vers
  23 h 07 pour mémoire critique du poste**, à 53 %, **sans un rouge ni une erreur**. Joués
  dans cet ordre : `tests/unit/agents`, `api`, `connectors`, `core` (récurrence et
  typographie comprises), puis `domains` de `account_export` à `health_metrics` — dont tout
  l'arbre des agents (27 775 tests) et des connecteurs (4 156, lecteur des plages compris).
  Non joués dans cet ordre : les domaines suivants, `infrastructure/` (dont mes tests du
  navigateur hors vrai Chromium) et les gardes de la racine. Ce lancer n'est pas relancé
  sans le propriétaire. La session voisine a reconnu ensuite avoir fait tourner, pendant
  ce temps, un banc de mutations (un PostgreSQL jetable par mutant) et une mesure dans
  `lia-api-dev` ; elle suspendra ses charges pendant un rejeu.
- **Suite unitaire complète, par la session voisine** (commande de la porte rapide, `-n 4`,
  23 h 22 – 23 h 33), la première qui contient le correctif des plages de tableur :
  77 063 verts, 31 ignorés, 4 rouges, tous ceux de l'indexation (imports suivis, deux
  constats de `doc_audit`, `doc_maps`). Aucun rouge dans `domains/connectors` (lecteur des
  plages, client OneDrive), `agents/drive`, `tools/workspace_docs_tools`,
  `services/hitl/draft_edit_rules` ni `core/i18n_hitl`. Rejouée à 00 h 05 : 77 065 verts,
  les mêmes 4 rouges d'indexation, rien dans ces zones.
- **Suite des fichiers partagés (11/12, 00 h 17)** : la session voisine engage les accords
  d'avance (chantier VII) dans `nodes/hitl_dispatch_node.py`,
  `services/hitl/action_requests.py`, `services/draft_executor.py`, `effects/runtime.py` et
  d'autres, qui portent du travail non commité de ce chantier ; elle sait quels tests
  l'épinglent (`test_draft_edit.py`, `test_draft_editability.py`,
  `test_gate_installation.py`, `test_browser_handover.py`, `test_own_acts.py`,
  `test_real_draft_executors.py`). Les parties non jouées ont tourné vertes sur quatre processus dans
  la suite complète de la session voisine (fin à 22 h 15), et rien de ce que j'ai changé
  depuis ne les touche (le correctif des plages vit sous `domains/` et `core/`, joués ici).

## Fichiers neufs à indexer (`git add`)

Correction du 10/12, 22 h 40 :

- `apps/api/src/domains/connectors/sheet_ranges.py`
- `apps/api/tests/unit/domains/connectors/test_sheet_ranges.py`

Correction du 10/12, 17 h 35 :

- `apps/api/tests/helpers/draft_executors.py`
- `apps/api/tests/unit/domains/agents/services/test_real_draft_executors.py`

Lot 5 (10/12, 11 h 20) :

- `apps/api/src/domains/agents/services/hitl/draft_edit_rules.py`
- `apps/api/src/domains/agents/nodes/draft_edit.py`
- `apps/api/src/domains/agents/emails/mailbox_filters.py`
- `apps/api/src/domains/agents/emails/mailbox_vacation.py` (DÉPLACÉ : l'ancien
  `apps/api/src/domains/agents/tools/mailbox_vacation.py`, suivi par git, est supprimé —
  `git add -A` sur les deux chemins enregistre le renommage)
- `apps/api/src/domains/agents/drive/write_checks.py`
- `apps/api/src/domains/agents/prompts/v1/hitl_draft_edit_contexts.txt`
- `apps/api/tests/unit/core/recurrence/test_dictation_roundtrip.py`
- `apps/api/tests/unit/domains/agents/services/hitl/test_draft_edit_rules.py`
- `apps/api/tests/unit/domains/agents/services/hitl/test_draft_modifier_held_drafts.py`
- `apps/api/tests/unit/domains/agents/nodes/test_draft_edit.py`

Seconde revue à froid (10/12, 08 h 40) :

- `apps/api/src/domains/agents/drafts/own_acts.py`
- `apps/api/tests/unit/domains/agents/drafts/test_own_acts.py`
- `apps/api/tests/unit/domains/agents/services/hitl/test_draft_editability.py`

Lot 3 :

- `apps/api/src/domains/agents/tools/browser_handover.py`
- `apps/api/tests/unit/domains/agents/tools/test_browser_handover.py`
- `apps/web/src/components/chat/HitlTakeoverBody.tsx`
- `apps/web/src/components/chat/__tests__/HitlTakeoverBody.test.tsx`

Supprimés par le lot 3 (déjà indexés comme ajouts : `git add -A` sur ces chemins, ou
`git rm --cached`) :

- `apps/api/src/domains/agents/prompts/v1/response_directive_handed_over.txt`
- `apps/api/tests/unit/domains/agents/services/test_handed_over_directive.py`

Lots 0 à 2 :

- `docs/superpowers/plans/2026-12-09-browser-act-stakes-and-journey-resume.md`
- `apps/api/src/domains/agents/tools/call_resume.py`
- `apps/api/src/domains/agents/tools/browser_journey.py`
- `apps/api/src/domains/agents/nodes/react_call_resume.py`
- `apps/api/src/domains/agents/prompts/v1/browser_journey_lines.txt`
- `apps/api/src/domains/agents/prompts/v1/call_resume_lines.txt`
- `apps/api/tests/unit/domains/agents/tools/test_call_resume.py`
- `apps/api/tests/unit/domains/agents/tools/test_browser_task_resume.py`
- `apps/api/tests/unit/domains/agents/tools/test_browser_page_awaits_its_answer.py`
- `apps/api/tests/unit/domains/agents/nodes/test_react_call_resume.py`
- `apps/api/tests/unit/infrastructure/browser/test_journey_real_browser.py`
- `apps/api/tests/fixtures/browser_corpus/journey-cart.html`
- `apps/api/tests/fixtures/browser_corpus/journey-pay.html`
- `apps/api/tests/fixtures/browser_corpus/journey-receipt.html`
- `apps/api/src/infrastructure/browser/stakes.py`
- `apps/api/src/infrastructure/browser/act_gate.py`
- `apps/api/src/domains/agents/browser/address_provenance.py`
- `apps/api/src/domains/agents/data_registry/record_reach.py`
- `apps/api/tests/fixtures/browser_corpus/real_forms.json`
- `apps/api/tests/fixtures/browser_corpus/stakes.html`
- `apps/api/tests/fixtures/browser_corpus/loads-by-post.html`
- `apps/api/tests/unit/infrastructure/browser/test_stakes.py`
- `apps/api/tests/unit/infrastructure/browser/test_stakes_real_forms.py`
- `apps/api/tests/unit/infrastructure/browser/test_stakes_real_browser.py`
- `apps/api/tests/unit/domains/agents/browser/test_address_provenance.py`
- `apps/api/tests/unit/domains/agents/data_registry/test_record_reach.py`
