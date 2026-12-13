# Accès externe à LIA — API personnelle en texte brut (Siri, ESP32) puis serveur MCP : analyse

**Date** : 2026-11-29 · **Version** : 4 (2026-12-11 : texte brut seulement, un seul genre de clé, accès complet sans confirmation)
**Statut** : analyse validée ; aucune ligne de code métier écrite.
**Suite** : [spécification](../specs/2026-11-29-external-access-design.md) · [plan d'implémentation](2026-11-29-external-access-plan.md)
**Version précédente** : `git show 09a9421e6:docs/superpowers/plans/2026-11-29-external-access-analysis.md` (v2 du 29/11) ; la v3 du 11/12 n'a pas été commitée.

## 0. Le besoin, et ce que la v4 retient

Exposer depuis LIA une route protégée par une **clé personnelle**, générée dans les réglages. Elle
permet à Raccourcis iOS (déclenché par Siri), à une application équivalente sur Android, à un ESP32 ou
au serveur d'un site d'envoyer une demande en texte et de recevoir la réponse **en texte complet**. La
demande est traitée **comme si elle était reçue dans l'application** et apparaît dans la discussion
désignée (la Principale par défaut, une annexe sinon).

**Décisions du propriétaire du 11/12** :
1. L'API REST passe d'abord, pour être essayée avec Siri et des ESP32. Le serveur MCP et son OAuth
   viennent dans un second temps, sur le même cœur.
2. **Texte en entrée, texte en sortie, toujours du texte brut.** Si la réponse doit être lue à voix
   haute, c'est l'appareil qui la lit.
3. **Pas de mode « automatisation »** : chaque demande est un message de la personne.
4. **Une option « accès complet »**, réglée avec la clé, qui valide d'elle-même ce qui demanderait une
   confirmation.

**Valeur** :
- « Dis Siri, demande à LIA… » : Raccourcis envoie la dictée, reçoit un texte et le lit ;
- un bouton ou un petit écran ESP32 interroge l'agenda, la météo ou une liste ;
- un site personnel délègue une tâche depuis son serveur.

Il n'y a ni application à ouvrir, ni compte de plus, ni appel LLM ajouté.

## 1. Dépouillement

### 1.1 Intention réelle et non-dits

- **Siri** : la personne parle ; Raccourcis dicte, envoie le texte, reçoit un texte et le lit
  (« Énoncer le texte » sur l'iPhone). Non-dits :
  - le texte reçu doit se lire tel quel : ni markdown, ni HTML, ni JSON à démonter ;
  - la limite d'attente de Raccourcis n'est documentée nulle part (§1.4) ;
  - un tour ReAct dure souvent plus d'une minute (§1.3) : l'attente asynchrone est le cas courant ;
  - une question de LIA (« quel Paul ? ») se répond en reparlant, comme dans le chat.
- **ESP32** : un bouton, un écran ou un haut-parleur que la personne actionne. Le texte brut évite tout
  analyseur JSON sur la carte.
- **Site web** : toujours depuis le **serveur** du site. Une clé dans une page publique donne accès au
  courrier et à l'agenda de la personne. CORS reste fermé par conception.
- **Une clé volée permet tout ce que la clé permet.** Avec l'accès complet, cela inclut d'écrire,
  d'appeler ou de créer sans confirmation (§4.2) ; d'où les parades : niveaux, débit, révocation
  immédiate, avertissement à la création.
- **« Comme dans l'application »** veut dire :
  - mêmes réglages, mémoire, personnalité, plafonds et registres ;
  - la demande et la réponse apparaissent dans la discussion ;
  - un acte demande la même confirmation, sauf ce que l'accès complet valide.

### 1.2 Faits vérifiés dans le code (11/12)

| Fait | Preuve | Conséquence |
|---|---|---|
| L'API n'accepte que le cookie de session | `core/session_dependencies.py` | Une clé Bearer est une nouvelle surface de sécurité |
| Primitives de jeton déjà là : préfixe obligatoire, Bearer ou clé nue, SHA-256 | `domains/ingestion/token_auth.py` (`extract_token`, `hash_token`) | Les remonter dans un module commun, ne pas les recopier |
| Lecture bornée d'un corps de requête | `domains/ingestion/parser.py::read_bounded_body`, déjà réutilisée par `scheduled_actions/webhook_router.py` | Borne de 16 Kio dans la route (plafond global de 21 Mio) |
| Un seul tour à la fois par compte | `core/conversation_execution.py` (`ConversationBusy`, `RunBusy`) | Une demande pendant un tour web ou une routine reçoit « occupé » |
| Le moteur des tours hors chat conduit le tour de la personne, reprend une question et borne une attente | `infrastructure/scheduler/out_of_turn_run.py` (`stream_instruction`), précédent `voice_delegation.delegate` | Le cœur s'appuie dessus |
| `stream_chat_response` accepte déjà `browser_context` et `hitl_decision` ; `internal_turn` accepte déjà `cancellable` | `agents/api/service.py`, `agents/api/internal_admission.py` | `StreamRequest` fait suivre deux champs (la décision structurée n'est plus utile) |
| `spoken_by_person=False` rend le tour automatisé, et la porte des effets le traite comme un tour **sans personne** | `out_of_turn_run.py:762`, `effects/gate.py:76,125` | Raison de plus d'abandonner le mode automatisation : chaque demande externe est un tour de la personne |
| L'admission tire elle-même le `stream_id` | `infrastructure/streaming/run_admission.py:326` | La poignée ne le scelle pas |
| `cancellable=True` ne fait que réserver le droit d'arrêter ; le pilote du tour guette le signal et déclare la fin | `agents/api/channel_gateway.py:178` (`_StopWatch`), `_settle_stop` | Guetteur à extraire et à armer dans `stream_instruction` (sert aussi le bouton Stop de l'app) |
| L'arrêt web vise l'exécution active par son flux | `agents/api/run_controls.py:35`, `RunBusy.run_id` / `stream_id` | Annuler une poignée = retrouver le flux par le `run_id` |
| Un acte natif demande **toujours** par un brouillon ; aucun outil natif ne déclare `confirm` (seul MCP le dérive) | fiche du chantier VII, revérifiée dans `registry/catalogue.py` | L'accès complet se branche sur le chemin des brouillons |
| Les autorisations répondent à un brouillon avant sa carte, dans une exécution de nœud à part ; une seule porte décide de la couverture | `agents/nodes/draft_standing.answer_by_standing`, `agents/authority/standing.standing_approval` | L'accès complet = une source d'approbation de plus, à cette porte |
| Le registre des actes déclare chaque type de brouillon : dispensable (courriel, SMS, appel, création d'événement, de tâche, de contact ou de routine, opérations d'application listées) ou jamais dispensé, avec sa raison (9 suppressions, formulaires de site, commandes sur l'hôte, accès réseau d'un script, outils connectés, prise en main du navigateur) ; les modifications et partages « pas encore lus » demandent | `agents/authority/acts.py:223-305`, vérifié à la boot | L'accès complet couvre exactement ce que ce registre déclare dispensable, une seule vérité |
| L'opérateur a un interrupteur des autorisations | `core/config/agents.py:1490` (`act_authorizations_enabled`) | Éteint, l'accès complet se comporte comme Standard |
| L'approbation d'un brouillon a une seule lecture, avec deux genres (`draft_critique`, `standing_authorization`) ; l'exécuteur n'admet que ce second genre comme dispense | `effects/draft_approval.valid_draft_approval` (chantier VII), `services/draft_executor._approval_of` | Un troisième genre pour la clé, déclaré dans `DRAFT_APPROVAL_KINDS` et admis par l'exécuteur |
| Une réponse en mots à une question se classe comme dans le chat ; un choix « lequel ? » se lit sans modèle | `orchestration/approval_decision.py`, `_read_disambiguation` | Le message suivant de l'appareil répond à une précision ; aucun point d'entrée de réponse n'est nécessaire |
| Une question en attente se lit strictement, avec son `message_id` et son genre | `agents/api/hitl_pending.py:95` | Décider : reprise (précision, choix) ou refus 409 (confirmation) |
| Les titres d'annexes ne sont pas uniques | `conversations/models.py` | Règle d'ambiguïté (409) |
| `plain_surface_ctx` (Telegram) retire les cartes ; quatre lecteurs | `run_origin.py:108,120`, `card_html.py:72`, `turn_preparation.py:318`, `channel_gateway.py:46` | À généraliser en « surface de réponse » |
| Le mode d'affichage `markdown` est un choix de premier rang, sans directive HTML ni carte | `core/constants.py:8251`, `response_node.py:2715` | Les tours externes tournent en `markdown`, puis le texte est aplati |
| Le texte brut a une seule porte, qui ne fait que raccourcir | `domains/agents/display/plain_text.py` (`markdown_to_plain_text`) | Tout ce qui sort de l'API passe par elle |
| Les sections du prompt de réponse se calculent dans `get_response_prompt` ou viennent de `response_node.py` | `prompts/__init__.py:418-543` | La section `answer_surface` se calcule dans `get_response_prompt` |
| Plafonds de taille : `response_node.py` à 2 153/2 153 ; `core/exceptions.py` à 835/839 | `scripts/audit/measure_sloc.py` | Zéro ligne dans `response_node.py` ; les leviers d'erreur dans `exceptions_domains.py` |
| Les exécutions sont des lignes durables (`run_id`, `stream_id`, `phase`, `end_state`) ; la phase compte `DRAINING` ; une fin peut ne pas être déclarée | `conversations/execution_models.py`, `core/conversation_execution.py:20-37` | État déduit des faits, table totale |
| L'anti-scanner ne compte que les 404 sans route et les 401 de connexion : 20 chemins inconnus **distincts** en 60 s valent 15 min de bannissement | `core/http_scan.py:43-56`, `infrastructure/rate_limiting/http_scan.py:22-36` | Une mauvaise clé, ou une URL fautive répétée, ne bannit pas le foyer |
| Limite globale de 300 requêtes/min par adresse | `core/constants.py:2573` | Partagée par le foyer, largement suffisante |
| Une section de réglages s'inscrit dans quatre fichiers | `lib/settings-sections.ts`, `settings-section-registry.tsx`, `lib/settings-search.ts`, `lib/settings-section-icons.ts` | Tâche front complète |
| Le web lit chaque réponse « à la porte » ; toute liste fermée est déclarée face au serveur | ADR-411, `test_web_closed_lists_guard.py`, `test_web_strict_objects_guard.py` | `decode` et déclarations pour l'écran des réglages |
| Un guide markdown en six langues se lit côté serveur | `components/guides/HowContent.tsx` | Même patron pour le guide d'intégration |

### 1.3 Mesures de production (11/12)

Conditions : lecture seule forcée, 30 jours, agrégats seulement.

| Mesure | Valeur | Conséquence |
|---|---|---|
| Tours de chat de la personne | 316 sur 3 comptes actifs (ReAct 191, pipeline 78, `auto` historique 47) | Échantillon réel, petit |
| Durée en pipeline | p50 22,6 s · p95 39,8 s ; 38,5 % au-delà de 25 s ; 3,8 % au-delà de 45 s | Un tour pipeline tient souvent dans 45 s |
| Durée en ReAct | p50 37,2 s · p90 226 s ; 66,5 % au-delà de 25 s ; 42,4 % au-delà de 45 s | **L'attente asynchrone est le cas courant** |
| Coût d'un tour de chat | p50 0,023 € · moyenne 0,071 € (ReAct en moyenne 0,103 €) | Ordre de grandeur d'une demande externe |
| Sortie du nœud de réponse | p50 1 016 jetons, p90 2 631 (mode `html_cards`) | Le mode `markdown` devrait la réduire (S5) |
| Tours de chat par jour actif et par compte | p50 5 · max 49 | Plafond journalier par clé : 100 |
| Routines | 274 exécutions, p50 89 s | Une demande pendant une routine est « occupée » |
| Occupation d'un compte | médiane 0,09 % du temps ; compte le plus chargé 1,75 % | « Occupé » est rare mais réel |
| Fins d'exécution | 559 normales, 16 interrompues, **53 sans fin déclarée** (8 %) | La table d'état couvre la fin non déclarée |
| Annexes | 1 compte, 1 annexe, aucun titre en double | Règle d'ambiguïté théorique aujourd'hui |
| Comptes actifs | 3, tous en `html_cards` ; modes `auto` ×2, `react` ×1 | Mode d'exécution choisi par demande |
| Brouillons validés en 30 jours | environ 50, dont 37 opérations d'application (mesure du chantier VII) | Beaucoup d'opérations d'application ne sont pas encore dispensables : l'accès complet les fera encore confirmer |

Requêtes `measure_external*.sql`, jouées par `run_remote.py sql` avec `default_transaction_read_only=on`.

### 1.4 Contraintes externes

- **Raccourcis / Siri** : aucune limite documentée pour « Obtenir le contenu de l'URL ». Des retours
  parlent de 30 s pour une intention d'application et de blocages plus longs ailleurs (sources au §4.6).
  **À prouver sur l'iPhone (S2)** avec 10, 25, 45 et 70 s. D'où une attente par défaut de **25 s** et une
  boucle d'interrogation dans le Raccourci.
- **Raccourcis, envoi du texte** : le corps « Fichier » avec l'en-tête `Content-Type: text/plain` transmet
  le texte tel quel ; c'est la forme que le guide montre (précédent : `docs/guides/GUIDE_IPHONE_SHORTCUTS_HEALTH.md`).
- **ESP32** : `HTTPClient::setTimeout(uint16_t)` s'exprime en ms, donc 65,5 s au plus ; le HTTPS demande
  `useBuiltinCACertBundle()` et l'heure NTP ; `getString()` rend le corps texte sans analyseur.
- **Cloudflare (tunnel de la prod)** : délai de lecture de 100 s historiquement, 125 s selon la doc lue le
  29/11. L'attente maximale est de **90 s**, sous les deux. Les règles anti-robots peuvent défier un
  client qui n'est pas un navigateur : **à prouver (S3)**, jamais en sondant la prod depuis le poste.
- **MCP (phase 2)** : la révision 2026-07-28 reste en vigueur ; le SDK `mcp` 2.3.0 est paru le 02/10.

### 1.5 Hypothèses

Vérifiées dans le code : toutes celles du §1.2. Prouvées par mesure : celles du §1.3.

À prouver avant d'en dépendre, sans bloquer le développement :
- H1 (S2) : un Raccourci lancé par Siri tient 25 s d'attente HTTP ; au-delà, la boucle suffit.
- H2 (S3) : le tunnel laisse passer un client non-navigateur sur `/api/v1/assistant/*`.
- H3 (S4) : un ESP32 tient 55 s d'attente en HTTPS à travers le tunnel.
- H4 (S5) : la consigne de surface fait apparaître les faits demandés en texte brut, sans dépasser +15 %
  de jetons de sortie.
- H5 (S10) : un plantage pendant une demande ne bloque jamais sa clé d'idempotence au-delà du bail.

### 1.6 Biais traqués

| Biais | Où | Verdict |
|---|---|---|
| Faux positif : « `cancellable=True` rend le tour annulable » | admission | Faux : il faut un guetteur |
| Faux positif : « le mode automatisation ne coupe que l'apprentissage » | D3 v2 | Faux : il rend le tour sans personne ; mode abandonné (décision 3) |
| Faux positif : « on peut sceller le flux dans la poignée » | v2 §6.5 | Faux : l'admission le tire |
| Faux positif : « valider automatiquement » serait un mécanisme nouveau | demande du 11/12 | Faux : la porte existe (`standing_approval`), le registre des actes dit ce qui peut l'être |
| Faux négatif : un point d'entrée pour répondre aux questions | v3 §6.3 | Inutile en texte brut : le message suivant répond à une précision, une confirmation se donne dans l'app |
| Faux négatif : réinventer le hachage de jeton, la lecture bornée, l'aplatissement en texte | ingestion, `plain_text.py` | Réutilisés |
| Fausse bonne idée : reprendre tel quel le chemin Telegram | `channel_gateway.py` | Toujours sur la Principale, en flux de jetons ; on en extrait le guetteur |
| Fausse bonne idée : passer par `RunOrigin` | porte des effets | Refuse au lieu de demander |

## 2. Analyse systémique

### 2.1 Le parcours de bout en bout (Siri)

```mermaid
sequenceDiagram
  participant P as Personne (Siri)
  participant S as Raccourci
  participant A as API LIA
  participant T as Tour LIA (graphe)
  P->>S: « Dis Siri, LIA » puis la demande dictée
  S->>A: POST /api/v1/assistant/messages?wait=25 (corps : le texte dicté)
  A->>A: clé, interrupteur, débit, plafonds, discussion, question en attente, admission
  A->>T: tour de la personne (stream_instruction)
  alt réponse en moins de 25 s
    A-->>S: 200, X-LIA-Status: answered, corps : la réponse en texte brut
    S-->>P: Énoncer le texte (sur l'iPhone)
  else tour plus long
    A-->>S: 202, X-LIA-Status: running, X-LIA-Request: poignée
    loop jusqu'à 8 fois
      S->>A: GET /api/v1/assistant/requests/{poignée}?wait=25
    end
    A-->>S: 200, answered (ou question)
    S-->>P: Énoncer le texte
  end
  T-->>A: demande et réponse archivées dans la discussion (visibles dans l'app)
```

Une précision (« Quel Paul ? ») revient comme une réponse de statut `question` ; la personne relance le
Raccourci, et son message suivant y répond.

### 2.2 Impacts transverses et non-régression

- **Moteur hors chat** (`out_of_turn_run.py`), partagé par les routines, les tickets et la voix : deux
  champs facultatifs dont les valeurs par défaut ne changent rien, et un guetteur armé seulement quand
  `cancellable` est vrai. Non-régression : suites des routines, du tableau de travail, de la délégation
  vocale, puis `task test:backend:agents`.
- **Telegram** (`channel_gateway.py`) : la ContextVar change de forme, le guetteur part dans un module
  commun, la consigne de surface s'ajoute (D4). Caractérisation avant tout changement.
- **Autorité d'acte** (chantier VII, ADR-418, code en cours dans la session « veille ») : une source
  d'approbation de plus dans `standing_approval`, un genre de plus au registre. Lot coordonné avec cette
  session, après ses propres lots.
- **Catalogue du tour** : un sixième filtre, actif pour un accès `read` seulement.
- **Archive** : un tampon `external_access`, posé par `with_origin_stamp`.
- **Prompt de réponse** : une section de plus, émise sur une surface texte seulement ; le préfixe en
  cache ne bouge pas.
- **Rien** dans `response_node.py` ni dans `agents/api/service.py`.

### 2.3 Cas limites

| Scénario | Comportement attendu | Tenu par |
|---|---|---|
| Une **confirmation** attend dans la discussion visée | 409 `question_pending`, corps : la question et le lien de la discussion ; rien ne tourne | règle de question en attente |
| Une **précision** ou un **choix** attend | le message de l'appareil y répond (reprise), comme un message tapé | `resume_pending=True` |
| Le Raccourci renvoie la même demande après une coupure (même `Idempotency-Key`) | un seul tour ; le second appel observe le premier | idempotence |
| Plantage entre la réservation d'idempotence et la poignée | la clé se libère au terme du bail (60 s) | bail à jeton de propriétaire |
| Refus (404, 409, 429) après la réservation | réservation libérée ; même verdict au nouvel essai | libération conditionnée |
| Le client abandonne (délai, coupure) | le tour continue ; la réponse se lit par la poignée et dans l'app | tâche supervisée |
| `DELETE /requests/{poignée}` pendant le tour | le tour s'arrête vraiment ; l'observation dit `failed` / `interrupted` | guetteur et `settle_stop` |
| Compte occupé (tour web, routine) | attente d'admission ≤ 10 s, puis 409 `busy` avec `Retry-After` | boucle d'admission bornée |
| Clé révoquée ou interrupteur éteint pendant un tour | le tour en cours finit ; tout appel suivant est refusé | vérification à chaque appel |
| Discussion réinitialisée entre la résolution et l'admission | 409 `discussion_changed`, rien d'archivé | révision gelée |
| Nom d'annexe ambigu ou absent | 409 avec la liste des titres / 404, sauf `create=1` | résolution des discussions |
| Corps trop gros, vide, en JSON | 413 / 422 / 415, chaque refus dit | lecture bornée, type de contenu |
| Clé passée dans l'URL | ignorée (401) | extraction par en-tête seulement |
| Appel depuis le JavaScript d'un autre site | aucun en-tête CORS | CORS inchangé |
| Redis indisponible | 503 avec `Retry-After: 60` (débit fermé) | admission |
| Plafond du compte ou de l'instance atteint | 429 `refused` avant tout tour | `check_user_allowed` |
| Clé **Standard** qui demande un acte | la carte attend dans l'app ; la réponse le dit (statut `question`) | chemin des brouillons |
| Clé **Complet** qui demande un acte dispensable (courriel, SMS, appel, création…) | l'acte part sans carte ; le registre range l'approbation sous la clé | `standing_approval` |
| Clé **Complet** qui demande une suppression, un formulaire de site, un outil connecté… | la carte attend dans l'app, comme en Standard | registre des actes |
| Accès complet avec l'interrupteur des autorisations éteint par l'opérateur | se comporte comme Standard ; l'écran le dit | `act_authorizations_enabled` |
| Exécution close sans fin déclarée | `unknown` / `end_not_declared`, jamais un succès | table d'état |
| Phase `draining` (arrêt d'un worker) | `running` | table d'état |
| Fichier produit par le tour | cité dans le texte, visible dans l'app ; aucune URL renvoyée | consigne de surface |
| URL mal tapée par un ESP32 en boucle | 404 sans bannissement (un seul chemin distinct) | anti-scanner |
| Langue de l'appareil différente de celle du compte | réponse et messages dans la langue du compte | `language_scope(user.language)` |

## 3. Piliers

### 3.1 LLM, coûts, quotas

- **Aucun appel LLM ajouté.** Une demande externe coûte un tour de chat : médiane 0,023 €, moyenne
  0,071 € aujourd'hui (mode `html_cards`). Le mode `markdown` retire la directive HTML et les cartes ; la
  sortie du nœud de réponse devrait baisser (S5).
- **Section de surface** : 60 à 100 jetons environ, dans la queue dynamique ; le préfixe en cache ne
  bouge pas (ADR-309).
- **Une réponse en mots à une question** passe par le classifieur, comme dans le chat.
- **L'accès complet** n'ajoute aucun appel : la couverture se lit dans le registre des actes, sans modèle.
- **Plafonds** : ceux du compte et de l'instance (ADR-272), lus avant le tour (429), puis par le flux.
  Le budget du compte reste le levier.
- **Débit** (Redis, fermé si Redis tombe) : 6/min et 100/jour par clé, 20/min par compte. Pire cas d'une
  clé emballée : 100 × 0,07 € = 7 €/jour, sous le budget du compte.
- **Appels fournisseurs par déclencheur** (règle 25, ADR-414) :
  - une demande lance les appels du tour, ceux d'un tour tapé ;
  - une observation ou un long-poll n'en fait aucun ;
  - l'écran des réglages et le cycle de vie d'une clé n'en font aucun.

### 3.2 Registres et mémoire

- **Chaque demande est un message de la personne** : source `user`, extractions et rappels comme pour un
  message tapé (D3).
- **Traçabilité** : chaque ligne archivée porte `external_access: {grant_id, kind}`. Les dépenses suivent
  le `run_id`, comme pour le chat.
- **Accès complet** : un acte qu'il valide est rangé au registre sous un **troisième genre
  d'approbation**, convenu le 11/12 avec le chantier VII (« qui a approuvé » se lit, ADR-418 §6).
  - La référence reste l'identifiant du brouillon ; la clé se lit dans l'origine du tour.
  - `standing_authorization` garde son sens : « la personne a dispensé cet acte vers cette cible ».
  - Les autorisations par acte et par cible (ADR-418) s'appliquent à tous les niveaux.
- **État LangGraph** : aucune clé ajoutée ; deux ContextVars, remises à zéro en `finally`.
- **Carte des données** :
  - les clés sont exportées (libellé déchiffré, niveau, dates), jamais les secrets ;
  - la suppression du compte agit en cascade et purge les familles Redis ;
  - l'interrupteur retire la capacité, jamais les enregistrements (ADR-280).

### 3.3 Front, ergonomie, mobile

- **Section « Accès externe »** dans Préférences › Notifications et communication, après `channels` :
  - l'interrupteur et l'adresse de l'API ;
  - les clés (libellé, niveau, création, dernier usage ; tourner, révoquer) ;
  - la création sous ré-authentification, avec le secret montré une fois (focus, annonce) ;
  - le niveau en trois `OptionCard` ; choisir **Complet** ouvre une seconde étape qui liste ce que LIA ne
    demandera plus, ce qu'elle demandera toujours, et dit que la personne reste responsable (comme la
    dispense de la carte, ADR-418 §5) ;
  - un lien vers le guide.
- **Guide intégré en six langues** : Siri pas à pas en premier, puis Android, ESP32, serveur, curl et
  dépannage. Les adresses viennent de la réponse du serveur.
- **Mobile d'abord** : une colonne, champs de 16 px, contrôles de 40 px, aucun défilement horizontal à
  320 px, `aria-disabled` pendant l'action, rafraîchissement sur place, noms accessibles traduits.

## 4. Livrables

### 4.1 Synthèse d'alignement

**Périmètre v1** : clés personnelles, API REST en texte brut `/api/v1/assistant/*`, consigne de surface
texte (D4, Telegram compris), accès complet, réglages et guides.
**Phase 2** : serveur MCP 2026-07-28 et OAuth 2.1 sur le même cœur (spécification, partie 2).

**Arbitrages retenus.** Chacun touche un choix écrit, qui est dit ici.
- **A1 — Un seul genre de clé : la personne qui parle** (décision 3). Le mode automatisation proposé le
  29/11 disparaît.
  - *Ce qui change* : chaque demande nourrit la mémoire comme un message tapé, y compris les demandes
    toutes faites d'un bouton.
  - *Ce qui est perdu* : rien de ce que tu utilises ; l'idée venait de ma recommandation du 29/11
    (éviter que des messages de machine nourrissent la mémoire).
- **A2 — Trois niveaux, dont l'accès complet** (décision 4) :
  - `read` : demander et lire, aucun outil qui agit ;
  - `standard` (par défaut) : LIA agit, et chaque confirmation se donne dans l'application ;
  - `full` : tout acte que le registre des actes déclare dispensable part **sans demander, vers n'importe
    quelle cible** ; le reste demande dans l'application ;
  - *Ce qui change* : ADR-418 dispense acte par acte et cible par cible ; une clé à accès complet dispense
    tous les actes dispensables vers toutes les cibles, pour les tours qu'elle lance ;
  - *Ce qui est perdu* : pour ces tours, la relecture de chaque carte, et la règle « un nouveau
    destinataire demande toujours » ;
  - *Ce qui est gardé* : suppressions, formulaires de site, commandes sur l'hôte, accès réseau d'un
    script, outils connectés (leur propre « ne plus demander »), prise en main du navigateur et
    modifications « pas encore lues » demandent toujours. L'interrupteur `ACT_AUTHORIZATIONS_ENABLED` de
    l'opérateur éteint aussi l'accès complet.
- **A3 — Questions en texte** : une précision ou un choix se répond par le message suivant (comme dans le
  chat) ; une confirmation se donne dans l'application. L'appareil reçoit alors 409 `question_pending`
  avec la question et le lien. Aucun point d'entrée de réponse, aucune décision structurée sur le fil :
  `confirm_always` ne peut pas voyager.
- **A4 — Attente par défaut de 25 s**, maximum 90 s. À revoir après S2.
- **A5 — Texte brut dans les deux sens** (décision 2) :
  - le corps de la requête est le message (`text/plain`) ; les options passent par la chaîne de requête ;
  - la réponse est toujours `text/plain; charset=utf-8` ; le statut, la poignée et le code d'erreur
    passent par les en-têtes `X-LIA-Status`, `X-LIA-Request` et `X-LIA-Error` ;
  - un corps JSON est refusé (415), et le refus le dit.
- **A6 — Mode d'exécution choisi par demande** (`mode=auto|pipeline|react`). Par défaut, celui du chat de
  la personne.
- **A7 — Corrections techniques de la v2** : poignée sans flux, annulation réelle, idempotence à bail,
  table d'état totale, numéros d'ADR et de fiche choisis au moment de les écrire.

**Le lot existe au programme de veille** : l'accès complet s'appuie sur le chantier VII (autorité
d'acte, ADR-418), tenu par la session « veille ». Son lot se fait après ceux du chantier et avec son
accord, pour ne pas croiser deux écritures sur `authority/` et `draft_standing.py`.

**Questions résiduelles** (non bloquantes, décisions produit) :
- Q1 — Après S2 : prévenir la personne par notification quand une réponse arrive après le départ de
  l'appareil, ou quand une confirmation l'attend dans l'app ?
- Q2 — Les preuves sur appareil demandent un déploiement en prod avec le drapeau allumé : il faudra ton
  feu vert au moment voulu.
- Q3 — L'accès complet couvre-t-il aussi les outils connectés (MCP) ? Recommandation : non ; chacun
  garde son « ne plus demander » (ADR-368), que tu règles outil par outil.

### 4.2 Cartographie des impacts et matrice des risques

**Impacts**
- **Back** :
  - nouveau domaine `domains/external_access/` (clés, interrupteur, admission, discussions, questions en
    attente, poignées, idempotence, observation, cœur, routeur REST texte) ;
  - nouveau lanceur `infrastructure/scheduler/external_turn_run.py` ;
  - modules touchés : `out_of_turn_run.py`, `run_origin.py`, `card_html.py`, `turn_preparation.py`,
    `channel_gateway.py`, `turn_catalogue.py`, `prompts/__init__.py`, `ingestion/token_auth.py`,
    `authority/standing.py` et `effects/preapproval.py` (lot coordonné), configuration, capacités,
    routes, familles Redis, carte des données, export.
- **Base** : deux tables (`external_access_grants`, `external_access_tokens`), un JSONB
  `users.external_access_preferences`, un index `(user_id, run_id)` sur `conversation_executions`.
- **LLM** : une section de prompt et un fichier de lignes ; aucun appel ajouté.
- **Front** : une section, un hook, une page de guide, six guides, les clés de traduction ×6, quatre
  fichiers d'inscription.
- **Docs** : un ADR (prochain numéro libre), un document technique, une fiche de connaissance, la FAQ ×6,
  les cartes vivantes ×6, `CHANNELS_INTEGRATION.md`, CLAUDE.md (≤ 3 lignes), une règle gitleaks.

**Risques**

| Risque | Prob. | Impact | Mesure concrète |
|---|---|---|---|
| Clé volée | moyenne | élevé | hachage seul, secret montré une fois, Standard par défaut, débit, révocation et rotation immédiates, dernier usage affiché |
| Clé à accès complet volée | faible | très élevé | seconde étape explicite à la création, liste de ce qui part sans demander, registre qui nomme la clé, révocation immédiate, suppressions et paiements exclus |
| Texte d'autrui relayé par un serveur avec une clé à accès complet (injection) | faible | élevé | le guide l'interdit noir sur blanc ; recommandation Standard pour un serveur ; la garde C3 du chantier VII, quand elle existera, s'appliquera |
| Réponse implicite à une confirmation | faible | élevé | une confirmation ne se donne jamais depuis l'appareil (409) |
| Délai de Siri inconnu | élevée | moyen | 25 s par défaut, poignée et boucle, S2 |
| Défi anti-robots de Cloudflare | moyenne | élevé | S3 ; règle d'exception documentée pour `/api/v1/assistant/*` si besoin |
| Régression Telegram (D4, ContextVar, guetteur) | moyenne | moyen | caractérisation d'abord, suites Telegram inchangées |
| Régression des routines, tickets, voix (moteur partagé) | faible | élevé | champs facultatifs, guetteur conditionnel, `test:backend:agents` |
| Croisement avec le chantier VII | moyenne | moyen | lot après les siens, avec l'accord de la session « veille » |
| Clé d'idempotence bloquée | faible | moyen | bail de 60 s, libération sur refus, test de plantage |
| Fuite dans les journaux | faible | élevé | faits seulement (ADR-317), garde `test_log_content_guard.py` |
| Démonstrateur exposé | faible | élevé | capacité éteinte, garde des routes exposées |

### 4.3 Plan de test directeur

| Niveau | Ce qui est prouvé |
|---|---|
| Unitaire | correspondances de niveau ; format de clé ; extraction ; normalisation des titres ; politique de la question en attente (reprise ou refus) sur chaque genre ; table d'état exhaustive et accord avec le chemin synchrone ; scellement des poignées ; filtre lecture seule sur tout le registre ; section de surface (émise ou non, préfixe identique) ; correspondance statut → HTTP et en-têtes ; corps texte de chaque statut |
| Intégration (PostgreSQL + Redis /15) | émission, rotation, révocation ; dernier usage ; aucune session tenue pendant l'attente (`pg_stat_activity`) ; débit fermé ; résolution des discussions et course à la réinitialisation ; parcours REST complet avec un graphe simulé (réponse, attente puis observation, précision puis message suivant, confirmation en attente → 409, occupé, plafond, annulation, idempotence, plantage) ; accès complet (acte dispensable sans carte et rangé sous la clé, suppression qui demande, interrupteur de l'opérateur éteint) |
| Agents | `task test:backend:agents` après le changement du moteur hors chat |
| Front (vitest) | états de la section, ré-authentification, seconde étape de l'accès complet, secret une fois avec le focus, noms traduits, rafraîchissement sur place, lecture « à la porte » |
| E2E (Playwright hermétique) | activer, créer (dont accès complet), copier, révoquer ; guide avec l'adresse de l'instance ; clavier seul ; 320 px |
| Gardes | routes du démonstrateur, parité des `.env`, familles Redis, couverture des capacités, carte des données, contenu des journaux, couverture des métriques, taille des fichiers, parité i18n, listes fermées du web, registre des actes, `task lint:docs` |
| Preuves réelles (propriétaire) | iPhone avec Siri, Android, ESP32 |

**Simulations**
- S1 — durées en prod : **faite**.
- S2 — limite réelle de Raccourcis et de Siri (10, 25, 45 et 70 s) : sur l'iPhone, après déploiement.
- S3 — tunnel et règles anti-robots : avec un vrai Raccourci et un vrai ESP32, jamais depuis le poste.
- S4 — ESP32 : TLS, NTP, attente de 55 s.
- S5 — complétude des réponses en texte brut et place de la section (avant ou après `user_query`) : en
  dev, sur le compte de preuve, avec le budget du plan.
- S6 — confirmations : Standard dans l'app ; Complet sans carte pour un acte dispensable, avec carte pour
  une suppression.
- S7 — concurrence entre web, routine et demande externe : occupation **mesurée**.
- S8 — limiteurs : minute, jour, compte, Redis en panne.
- S9 — coût par demande : chat **mesuré** ; demande externe après déploiement.
- S10 — idempotence et plantage entre la réservation et la poignée.
- S11 — longueur des réponses : `html_cards` **mesuré** ; texte brut dans S5.
- S12 — non-régression Telegram (caractérisation).

### 4.4 Plan d'actions séquencé

Le détail TDD est dans le [plan](2026-11-29-external-access-plan.md). Lots :
0. Mesures et préparation : S1, S7, S9 et S11 faites ; budget de S5.
1. Fondations : réglages, capacité, `.env` ; modèle et migration ; clés ; interrupteur et routes de
   réglages.
2. Porte d'entrée : authentification ; admission ; résolution des discussions.
3. Coutures partagées (caractérisation d'abord) : surface de réponse ; texte brut ; politique de la
   question en attente ; contexte d'accès, tampon et filtre lecture seule ; `StreamRequest` et guetteur
   d'arrêt.
4. Cœur : poignées et idempotence ; faits et table d'état ; lanceur ; `ExternalTurnService`.
5. Adaptateur REST texte ; métriques, tableau de bord et alerte.
6. Section de surface (D4).
7. Front : inscription, hook et section ; guides ; parcours e2e.

**Jalon 1 : déploiement de test avec ton feu vert, puis preuves S2 à S4 (niveaux Lecture seule et
Standard).**

8. Accès complet, coordonné avec le chantier VII.

**Jalon 2 : preuve S6 sur l'iPhone avec une clé à accès complet.**

9. Mesure S5 et réglage de la consigne.
10. Documentation.
11. Qualification finale.

### 4.5 Ce que la v4 change par rapport à la v3

- Texte brut dans les deux sens ; plus de format « lu », de JSON, ni de point d'entrée de réponse aux
  questions.
- Plus de mode automatisation ; un seul genre de clé.
- L'accès complet valide de lui-même, sur le registre des actes du chantier VII.
- Les questions : le message suivant répond à une précision ; une confirmation se donne dans l'app.
- Liste des discussions retirée de la v1 (non demandée).

### 4.6 Grille d'auto-évaluation

- **Analyse complète, robuste, viable, sans zone de flou bloquante ?** Oui. Le cœur, les coutures, les
  refus et le point d'accroche de l'accès complet sont vérifiés dans le code ; durées et coûts sont
  mesurés en prod. Ce qui reste (S2 à S5) fixe des valeurs par défaut et une formulation.
- **Hypothèses confrontées au code réel ?** Oui, chacune avec sa preuve (§1.2).
- **Tokens, coûts, registres, mobile cadrés ?** Oui : coût mesuré, aucun appel ajouté ; registres et
  mémoire décrits, avec le genre d'approbation de l'accès complet ; section mobile d'abord avec ses
  gardes.
- **Plan d'actions et plan de tests assez précis pour démarrer ?** Oui : chaque tâche nomme ses fichiers,
  ses signatures et ses tests. Le lot de l'accès complet dépend du chantier VII, et le plan le dit.
- **Non prouvé à ce jour, et dit** : la limite de Siri (S2), le tunnel pour un client qui n'est pas un
  navigateur (S3), l'ESP32 en TLS (S4), la consigne de surface (S5).
  - Sources sur Raccourcis : [délai d'une intention, forum Apple](https://developer.apple.com/forums/thread/788242),
    [blocages, Home Assistant](https://community.home-assistant.io/t/ios-shortcut-that-triggers-script-often-times-uit-despite-running-correctly/999257).
  - Sources MCP : [changelog 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/changelog.md),
    [SDK sur PyPI](https://pypi.org/project/MCP).
