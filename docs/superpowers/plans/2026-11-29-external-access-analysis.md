# Accès externe à LIA — API personnelle et serveur MCP : analyse

**Date** : 2026-11-29 · **Version** : 2 (relecture critique et décisions du propriétaire intégrées)
**Statut** : analyse validée ; aucune ligne de code métier écrite.
**Suite** : [spécification](../specs/2026-11-29-external-access-design.md) · [plan d'implémentation](2026-11-29-external-access-plan.md)

## 0. Le besoin

Exposer depuis LIA une route protégée par une **clé personnelle**, générée dans les réglages, qui
permette à un site web (côté serveur), à un ESP32, à Raccourcis iOS ou à une application équivalente
sur Android d'envoyer une demande texte en HTTPS et de recevoir la réponse de l'assistant **en texte
complet**. La demande est traitée **comme si elle était reçue dans l'application** et apparaît dans
la discussion désignée (la Principale par défaut, une annexe par son nom sinon).

Ajouts du propriétaire (29/11) : un **serveur MCP** conforme aux normes ; une **activation par la
personne** dans les réglages ; des **guides d'intégration** clairs, disponibles dans la section des
réglages où l'on active la fonctionnalité et génère les clés.

## 1. Réponse courte

Faisable, et l'essentiel existe déjà :

- un pont « demande externe → tour de chat visible → résultat texte borné », où une question posée
  par LIA est elle-même le résultat (ADR-301, `infrastructure/scheduler/voice_delegation.py`, construit
  sur `stream_instruction`) ;
- la mise en texte des réponses (Telegram : cartes retirées, `markdown_to_plain_text`) ;
- l'admission durable par compte, les quotas, les registres, la mise à jour des onglets (ADR-320) ;
- le SDK MCP 2.2.0 déjà dans les dépendances, qui parle la révision MCP **2026-07-28** et sait servir.

Le transport recommandé est HTTPS + JSON avec un `Authorization: Bearer`. L'attente synchrone est
bornée (45 s par défaut), puis le serveur répond 202 avec un jeton de suivi. Les confirmations sont
renvoyées comme résultat, et l'appareil y répond explicitement. À côté, un serveur MCP Streamable HTTP
sans état (2026-07-28) est servi par le même cœur.

## 2. Dépouillement

### 2.1 Faits vérifiés dans le code

| Fait | Où | Conséquence |
|---|---|---|
| L'API n'accepte que le cookie de session | `core/session_dependencies.py` | Une clé Bearer est une nouvelle surface de sécurité |
| Un seul tour à la fois **par compte** | `core/conversation_execution.py` (`ConversationBusy`) | Un appel externe pendant un tour web reçoit « occupé » |
| Le pont vocal : tour de la personne, attente bornée, tour qui continue après le délai, question = résultat | `voice_delegation.py`, `agents/telephony/live_tools_router.py` | Patron du cœur d'exécution |
| `StreamRequest` ne transporte ni position ni décision HITL structurée | `scheduler/out_of_turn_run.py` | Deux champs à ajouter (512/600 SLOC) |
| `internal_turn(answer_pending=False)` laisse une question en attente intacte | `agents/api/internal_admission.py` | Jamais de réponse implicite à une question |
| Les titres d'annexes **ne sont pas uniques** | `conversations/models.py` | Un nom peut être ambigu : il faut une règle |
| `plain_surface_ctx` (Telegram) : cartes de brouillon en texte | `agents/api/run_origin.py` | Réutilisable, à généraliser en « surface de réponse » |
| Le prompt de base demande de résumer ce que les cartes affichent | `prompts/v1/response_system_prompt_base.txt` (« UI Non-Duplication ») | **Défaut réel** : sans cartes, le texte perd des détails. Telegram l'a déjà |
| `response_node.py` est à 2 151 SLOC pour un plafond de 2 153 | ratchet | La consigne passe par les sections de contexte de `get_response_prompt` |
| Les exécutions sont des lignes durables : `run_id`, `stream_id`, `end_state` déclaré | `conversations/execution_models.py` | L'état d'une requête se **déduit des faits enregistrés** |
| L'URL du chat accepte `?conversation=<uuid>&conversation_revision=<n>` | `hooks/useDiscussionLocation.ts` | Lien direct « confirmer dans l'application » |
| CORS limité aux origines de l'app, journaux HTTP sans en-têtes ni query | `core/middleware.py` | Un appel depuis le JavaScript d'un autre site est bloqué, et c'est voulu |
| SDK `mcp==2.2.0` : `MCPServer`, `streamable_http_app(stateless_http=True)`, `TokenVerifier`, PRM, `RequestStateBoundary` | `.venv/.../mcp/server/` | Serveur MCP sans réinventer le protocole |
| Le serveur d'autorisation du SDK ne gère ni CIMD ni `iss` (RFC 9207) | `mcp/server/auth/routes.py` | Serveur d'autorisation propre à LIA, appuyé sur les modèles du SDK |

### 2.2 Contraintes externes vérifiées

- **Cloudflare** : délai de lecture du proxy de 125 s selon la doc actuelle (100 s historiquement).
  Au-delà : erreur 524.
- **ESP32** : `HTTPClient::setTimeout(uint16_t)` en ms, donc 65,5 s maximum, 5 s par défaut. Le HTTPS
  demande un magasin de certificats (`useBuiltinCACertBundle()`) et l'heure NTP.
- **Raccourcis iOS** : environ 60 s d'attente, selon des retours d'utilisateurs. À confirmer (S2).
- **MCP 2026-07-28** (lu sur la spécification officielle) :
  - transport : plus de handshake ni de session ; en-têtes `Mcp-Method` / `Mcp-Name` obligatoires ;
    `server/discover` ; vérification obligatoire de l'en-tête `Origin` ;
  - confirmations : motif « aller-retour » (MRTR), où la réponse est `InputRequiredResult` et
    l'état renvoyé par le client (`requestState`) doit être scellé et lié au principal ;
  - autorisation : OAuth 2.1, métadonnées de ressource protégée (RFC 9728) **obligatoires**, CIMD
    préféré, DCR déprécié mais toléré, RFC 8707 (audience du jeton), RFC 9207 (`iss`) ;
  - Tasks devient une extension.

### 2.3 Mesures (base de dev, lecture seule, 90 jours, petit échantillon)

- **Durées** (32 tours) : médiane 12,4 s, p90 37,3 s, p95 42,8 s, max 50,2 s. 6,3 % dépassent 45 s.
- **Coût** (186 tours visibles) : médiane 4 516 jetons en entrée et 833 en sortie, environ 0,0016 €.
  Au p90 : environ 40 000 / 8 300 jetons, environ 0,014 €.
- À re-mesurer en prod (S1, S9).

### 2.4 Non-dits, et la règle qui en découle
- **Site web** : uniquement depuis le **serveur** du site. Une clé dans une page publique donne
  accès au courrier et à l'agenda de son propriétaire.
- **Événements de capteurs** (ESP32 déclenché sans personne) : les webhooks de routine signés
  (ADR-386) restent le bon outil.
- **Une clé volée permet tout ce que la clé permet.** D'où les niveaux d'accès par clé (décision 1).

### 2.5 Biais écartés
- **Fausse bonne idée** : réutiliser tel quel le chemin Telegram. Il est toujours sur la Principale
  et perd les détails des cartes.
- **Fausse bonne idée** : utiliser `RunOrigin`. La porte des effets **refuse** alors l'action au lieu
  de la demander.
- **À ne pas réinventer** : le lanceur de tours (`stream_instruction`), le panneau de secret
  (`IngestionApiPanel`), la vérification ré-authentifiée (`useStepUpGuard`), le transport MCP (SDK).

## 3. Décisions du propriétaire (29/11, toutes les recommandations retenues)

1. **Niveau d'accès choisi par clé** (et par application MCP au consentement) :
   - « Lecture seule » ;
   - « Standard » : peut agir, mais les confirmations se font **dans l'application** ;
   - « Complet » : confirmations possibles depuis l'appareil.

   Par défaut : « Standard ».
2. **Discussion nommée inexistante** : 404, avec une option explicite `create_if_missing`.
3. **Apprentissage** : un message externe nourrit la mémoire comme un message tapé. Un réglage
   « automatisation » par clé coupe cet apprentissage.
4. **La consigne « surface texte » s'applique aussi à Telegram**, au nom de la cohérence entre surfaces.
5. **Création des clés depuis les réglages uniquement** en v1 (pas d'outil conversationnel).
6. **Serveur MCP** conforme à la révision 2026-07-28, avec OAuth 2.1 pour les clients qui l'exigent.
7. **Activation par la personne** dans ses réglages, éteinte par défaut, en plus de l'interrupteur de
   l'opérateur.
8. **Guides d'intégration** en six langues, dans la section des réglages.

## 4. Ce que la relecture critique a changé (v1 → v2)

- **Identifiants** : un magasin dédié `external_access_*` (clés personnelles et jetons OAuth) remplace
  la réutilisation des jetons d'ingestion. Une clé conversationnelle est bien plus puissante qu'un
  jeton qui dépose des données ; la partager avec SMS/Santé obligeait à toucher leur code (risque de
  régression) et à mélanger deux privilèges. Une seule porte de vérification pour tout l'accès externe.
- **Un cœur indépendant du transport** (`ExternalTurnService`), servi par deux adaptateurs (REST, MCP),
  au lieu d'un lanceur propre au REST.
- **Suivi d'une requête** : un **jeton de suivi scellé**, et un état **déduit des faits enregistrés**
  (exécution et sa fin déclarée, question en attente, réponse archivée lue par son `run_id` et son
  type de ligne). Plus de copie chiffrée de la réponse dans Redis : une seule vérité, valable aussi
  quand la confirmation a lieu dans l'application, sans état propre à un worker, sans rien à purger.
- **MCP 2026-07-28** : sans état. Les confirmations passent par MRTR : élicitation « formulaire » au
  niveau Complet, élicitation « URL » vers l'application au niveau Standard. Pour les tours longs, des
  jetons de suivi passés en argument, comme la spécification le recommande.
- **Activation par la personne**, et guides d'intégration intégrés aux réglages.

## 5. Ce qui reste volontairement hors v1 (dit, pas caché)

- **Compte occupé** : réponse `busy` avec `retry_after`, pas de file d'attente. Le chemin vers une
  file via les messages en attente (ADR-384) est décrit dans la spec.
- Pas d'audio, ni d'image, ni de fichier en entrée ; les fichiers produits sont seulement signalés.
- Pas de flux SSE côté REST ; pas d'extension Tasks MCP tant que le support des clients n'est pas
  mesuré ; pas de MCP Apps.
- La compatibilité MCP 2025-11-25 du SDK pour MRTR est **à confirmer par une étude préalable** (lot 0).

## 6. Impacts, coûts, registres, interface (résumé)

- **Back** :
  - nouveau domaine `domains/external_access/` (identifiants, cœur, REST, MCP, OAuth) et lanceur
    `infrastructure/scheduler/external_turn_run.py` ;
  - touchés : `out_of_turn_run.py`, `turn_catalogue.py`, `run_origin.py`, le formateur Telegram,
    `hitl_keyboard.py`, `prompts/__init__.py`, config, capacités, routes, familles Redis.
- **Base de données** : trois tables (`external_access_grants`, `external_access_tokens`,
  `external_access_clients`), un JSONB `users.external_access_preferences`, et un index sur les
  exécutions `(user_id, run_id)`.
- **LLM** :
  - aucun appel ajouté ; une demande externe coûte un tour de chat ;
  - consigne de surface d'environ 100 jetons, en fin de prompt (le cache du début est préservé) ;
  - les tours externes utilisent le mode d'affichage `markdown`, sans HTML écrit pour personne ;
  - une décision HITL structurée ne coûte aucun appel (le classifieur n'est appelé qu'en texte libre).
- **Quotas** : plafonds du compte et de l'instance, plus un débit par accès et par compte (par minute
  et par jour), refusé si Redis est indisponible.
- **Registres et mémoire** :
  - le tour est enregistré comme un tour de la personne, avec une trace `external_access` sur ses
    lignes archivées (audit « quelle clé a fait quoi ») ;
  - avec le réglage « automatisation » : pas d'apprentissage, source `scheduled` ;
  - aucune nouvelle clé d'état LangGraph.
- **Front** :
  - section « Accès externe » dans Préférences › Notifications et communication : activation, URL,
    clés, applications connectées, guides ;
  - page de consentement OAuth ; six langues ; mobile d'abord ; ré-authentification pour créer une clé.

## 7. Risques principaux

| Risque | Parade |
|---|---|
| Clé ou jeton volé | Hash stocké, secret montré une fois, révocation et rotation, `last_used`, niveaux d'accès, débit, Standard par défaut |
| Un message de l'appareil pris pour la réponse à une question | Réponse explicite exigée, sinon `question_pending` |
| Délais Raccourcis (60 s), ESP32 (65 s), Cloudflare (100–125 s) | Attente par défaut 45 s, plafond 90 s, puis jeton de suivi |
| Réponse texte privée des détails des cartes | Consigne de surface et mesure S5 |
| Faille OAuth (redirection, rejeu, détournement de jeton) | PKCE S256 obligatoire, redirection exacte, code à usage unique avec détection de rejeu, rotation des jetons de rafraîchissement, audience RFC 8707, `iss`, consentement protégé contre le CSRF et l'intégration en iframe |
| Récupération CIMD détournée (SSRF) | Passage par le seul récupérateur public validé (ADR-326), taille et durée bornées |
| Compte occupé | `busy` avec `retry_after` |
| Fuite dans les journaux | Faits seulement (ADR-317) |
| Démonstrateur | Capacité éteinte, garde des routes exposées |

## 8. Tests et simulations (résumé)

**Tests :** unitaires, intégration PostgreSQL + Redis, agents, e2e hermétiques, conformité MCP (client
du SDK et MCP Inspector), sécurité OAuth, et preuves réelles sur iPhone, Android et ESP32 (par le
propriétaire).

**Simulations :**
- S1 : durées réelles en prod.
- S2 : limite réelle de Raccourcis.
- S3 : tunnel Cloudflare et règles anti-bot.
- S4 : ESP32 (TLS, délai).
- S5 : complétude des réponses en surface texte, sur budget validé.
- S6 : parcours de confirmation.
- S7 : concurrence web et externe.
- S8 : limiteurs de débit.
- S9 : coût par demande.
- S10 : conformité MCP sur les deux révisions.

## 9. Auto-évaluation honnête

- **Satisfaction de la v1 de l'analyse ?** Non, pas pleinement. Les faits tenaient, mais trois choix
  de conception n'étaient pas les meilleurs : la réutilisation des jetons d'ingestion, un lanceur
  propre au REST, et la copie de la réponse dans Redis. Ils sont corrigés ci-dessus.
- **Satisfaction de la v2 ?** Elle est générique (transports, identifiants et discussions découplés),
  fiable (états déduits de faits déclarés, rien de tenu pendant une attente, idempotence, usage
  unique des confirmations) et sobre (aucun appel LLM ajouté).
- **Ce qui n'est pas encore prouvé, et le sera avant d'en dépendre** :
  - le comportement du SDK MCP sur la révision 2025-11-25 (lot 0) ;
  - la limite de Raccourcis (S2) ;
  - les règles Cloudflare (S3) ;
  - la qualité des réponses en texte (S5).
