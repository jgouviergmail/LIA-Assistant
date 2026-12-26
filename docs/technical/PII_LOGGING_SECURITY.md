# PII_LOGGING_SECURITY.md

**Documentation Technique - LIA**
**Version**: 1.3
**Dernière mise à jour**: 2026-10-15
**Statut**: Documentation technique des contrôles et de leurs limites

---

## Table des matières

1. [Vue d'ensemble](#vue-densemble)
2. [Architecture PII Filtering](#architecture-pii-filtering)
3. [Détection et classification PII](#détection-et-classification-pii)
4. [Stratégies de filtrage](#stratégies-de-filtrage)
5. [Integration Structlog](#integration-structlog)
6. [Références GDPR et limites des contrôles](#références-gdpr-et-limites-des-contrôles)
7. [Performance et optimisations](#performance-et-optimisations)
8. [Code complet annoté](#code-complet-annoté)
9. [Testing et validation](#testing-et-validation)
10. [Monitoring et alerting](#monitoring-et-alerting)
11. [Troubleshooting](#troubleshooting)
12. [Ressources](#ressources)

---

## Vue d'ensemble

### Objectifs du filtrage PII

Les contrôles de journalisation limitent l'exposition des données ; ils ne
garantissent pas la détection exhaustive des informations personnelles et ne
constituent pas une certification de conformité.

Les clients OAuth/IMAP/SMTP gardent le statut du refus ou le type d'exception
dans les logs visibles, jamais le corps d'erreur d'un fournisseur. Une réponse
peut recopier le message ou les paramètres envoyés : l'encapsuler dans une
exception interne ne la rend pas fiable. Les outils ne la reprennent donc pas
comme instruction au modèle. La cause typée d'un refus de clé et un délai de
reprise restent utilisables ; les métadonnées d'invalidation OAuth conservent
une phrase fixe. Les diagnostics de contenu restent réservés à DEBUG, dont
l'accès et la durée d'activation doivent être maîtrisés.

Le système de filtrage PII (Personally Identifiable Information) vise à :

1. **Minimisation** : Réduire les données personnelles copiées dans les logs
2. **Sécurité des logs** : Limiter les fuites aux sites contrôlés et testés
3. **Traçabilité** : Corréler les événements avec des identifiants dont l'accès reste protégé
4. **Auditabilité** : Conserver les faits utiles sans recopier le contenu des échanges

### Qu'est-ce que le PII ?

```python
"""
Définition PII selon GDPR et OWASP

PII (Personally Identifiable Information):
Toute information permettant d'identifier directement ou indirectement une personne.

Catégories de PII dans LIA:

1. Identifiants directs:
   - Email addresses (user@example.com)
   - Phone numbers (+33 6 12 34 56 78)
   - Full names (John Doe)
   - Physical addresses

2. Identifiants indirects:
   - IP addresses (contexte GDPR: peut être PII)
   - User IDs (selon contexte)
   - Device IDs

3. Données sensibles (Special Category Data):
   - Credit card numbers
   - SSN, passport numbers
   - Health data
   - Biometric data

4. Secrets techniques:
   - Passwords, hashed passwords
   - API keys, tokens
   - OAuth access_token, refresh_token
   - Cryptographic keys
   - Session IDs

Operational metadata to minimize and assess in context, not presumed anonymous:
- Request IDs, trace IDs
- Timestamps
- Error codes
- Aggregate statistics
- Domain names (sans user info)
"""
```

### Architecture globale

```mermaid
graph TB
    subgraph "Application Layer"
        API[FastAPI Routes]
        Services[Business Services]
        Agents[LangGraph Agents]
    end

    subgraph "Logging Layer"
        Structlog[Structlog Logger]
        Processors[Processors Chain]
    end

    subgraph "PII Filtering (CRITICAL)"
        PIIFilter[PII Filter Processor]
        FieldDetection[Field-Based Detection]
        PatternDetection[Pattern-Based Detection]
    end

    subgraph "Rendering"
        JSONRenderer[JSON Renderer]
        FileHandler[Log Files]
        Loki[Loki/Alloy]
    end

    subgraph "Monitoring"
        Grafana[Grafana Logs]
        Alerts[PII Leak Alerts]
    end

    API --> Structlog
    Services --> Structlog
    Agents --> Structlog

    Structlog --> Processors
    Processors --> PIIFilter

    PIIFilter --> FieldDetection
    PIIFilter --> PatternDetection

    FieldDetection --> JSONRenderer
    PatternDetection --> JSONRenderer

    JSONRenderer --> FileHandler
    JSONRenderer --> Loki

    Loki --> Grafana
    Grafana --> Alerts

    style PIIFilter fill:#FFB6C1
    style FieldDetection fill:#90EE90
    style PatternDetection fill:#90EE90
    style Alerts fill:#FF6347
```

---

## Architecture PII Filtering

### 1. Hybrid Detection Strategy

Le système utilise une **approche hybride** combinant 2 stratégies complémentaires.

```python
"""
Hybrid PII Detection Architecture

Strategy 1: Field-Based Detection (PRIMARY)
✅ Pros:
- Zero false positives (explicit field names)
- Very fast (O(1) dictionary lookup)
- Predictable behavior
- Easy to maintain (add new fields to sets)

❌ Cons:
- Requires knowing field names in advance
- Misses PII in free-text fields

Strategy 2: Pattern-Based Detection (SECONDARY)
✅ Pros:
- Catches PII in free-text (error messages, logs)
- Handles unknown field names
- Industry-standard regex patterns

❌ Cons:
- Risk of false positives
- Slower (regex matching)
- Requires maintenance (regex patterns)

Combined Approach:
1. Check field name (fast, no false positives)
2. If not matched, check patterns (catch free-text PII)
3. Minimize false positives with conservative patterns
"""
```

#### Architecture en couches

```mermaid
graph LR
    subgraph "Layer 1: Field-Based"
        SensitiveFields[Sensitive Fields]
        PIIFields[PII Fields]
        PhoneFields[Phone Fields]
    end

    subgraph "Layer 2: Pattern-Based"
        EmailPattern[Email Pattern]
        PhonePattern[Phone Pattern]
        CardPattern[Credit Card Pattern]
        TokenPattern[Token Pattern]
    end

    subgraph "Layer 3: Transformation"
        Redact[Redact - REDACTED]
        Pseudonymize[Pseudonymize - SHA-256]
        Mask[Mask - Last 4 digits]
    end

    SensitiveFields --> Redact
    PIIFields --> Pseudonymize
    PhoneFields --> Mask

    EmailPattern --> Pseudonymize
    PhonePattern --> Mask
    CardPattern --> Mask
    TokenPattern --> Redact

    style Redact fill:#FF6347
    style Pseudonymize fill:#FFD700
    style Mask fill:#87CEEB
```

### 2. Field Sets Configuration

```python
# apps/api/src/infrastructure/observability/pii_filter.py

# Sensitive field names to always redact (exact match, case-insensitive)
SENSITIVE_FIELD_NAMES = {
    "password",
    "hashed_password",
    "secret",
    "api_key",
    "apikey",
    "token",
    "access_token",
    "refresh_token",
    "auth_token",
    "bearer",
    "authorization",
    "cookie",
    "session",
    "session_id",
    "csrf",
    "private_key",
    "credit_card",
    "card_number",
    "cvv",
    "ssn",
    "social_security",
}

# PII field names that should be pseudonymized (not fully redacted)
PII_FIELD_NAMES = {
    "email",
    "e_mail",
    "email_address",
    "user_email",
}

# And any name built on one: ``emails``, ``*_email``, ``*_emails``,
# ``*_email_address(es)`` — ``recipient_email``, ``sample_emails``.
_ADDRESS_FIELD_NAMES = frozenset({"emails", "email_addresses"})
_ADDRESS_FIELD_SUFFIXES = ("_email", "_emails", "_e_mail", "_email_address", "_email_addresses")

# Phone field names that should be masked
PHONE_FIELD_NAMES = {
    "phone",
    "phone_number",
    "mobile",
    "mobile_number",
    "telephone",
    "tel",
}
```

### 2bis. Content Fields — rédaction sensible au niveau (audit 2026-07, C7)

Depuis la vague 2 de l'audit, un quatrième jeu de champs existe : `CONTENT_FIELD_NAMES`
(destinataires `to`/`cc`/`bcc`, `subject`, `body`, adresses, coordonnées
`lat`/`lng`/`lon`/`latitude`/`longitude`, noms résolus `contact_name`/`display_label`,
`mappings`, previews `content_preview`/`result_preview`, `params` bruts, texte de
requêtes `original_query`/`final_query`/…).

Politique : **compteurs/IDs à INFO ; contenus à DEBUG ou rédigés.**

- À `INFO` et au-dessus (`warning`, `error`, `critical`) : ces champs sont
  **rédigés** (`[REDACTED]`) par `add_pii_filter` — le processeur reçoit le
  `method_name` structlog et active `sanitize_dict(..., redact_content=True)`.
- À `DEBUG` : ils passent tels quels (moins la pseudonymisation pattern-based
  des emails), pour le troubleshooting.
- **Un compte n'est pas un contenu** (2026-09-25) : sous un nom exact, un entier,
  un booléen ou `None` passe — les comptes `location` et `content` du recensement
  des types sémantiques (`by_category`) sortaient `[REDACTED]`. Un flottant (il peut
  être une coordonnée), un texte, une liste ou un dict reste rédigé. Exception : sous
  un nom de **coordonnée**, dont les nombres SONT le contenu, tout reste rédigé.
- **Un fait d'une autre forme porte un nom qui dit ce qu'il est.** Sous un nom de
  contenu, un identifiant ou un réglage serait perdu : douze lignes des sessions
  vocales journalisaient leur identifiant sous `origin=` (le point de départ d'un
  itinéraire) et le relais de notifications son bundle id sous `topic=` — devenus
  `origin_id=` et `bundle_id=`. Le garde
  `test_log_content_guard.py::test_no_fact_is_logged_under_a_name_the_filter_withholds`
  refuse le contraire, en demandant au filtre lui-même ce qu'il masquerait (noms
  exacts seulement : un suffixe ne masque que du texte, et l'AST ne dit pas si une
  valeur en est).

C'est un **filet systémique** : les sites d'appel restent la première ligne de
défense (ne pas logger de contenu à INFO), mais un futur `subject=` ou `lat=`
à INFO ne peut plus fuir de PII. Tests : `tests/unit/infrastructure/observability/
test_pii_filter.py::TestContentFieldRedactionAtInfo` et `::TestContentFieldNamesKeepFacts`.

#### Extension CA-1 (audit S9, 2026-07)

L'audit S9 a relevé des sites qui loggaient encore du contenu utilisateur à INFO
sous des noms de champ non couverts par le filet. Six noms ont été ajoutés à
`CONTENT_FIELD_NAMES` :

| Champ | Sites de fuite (INFO) | Contenu |
|-------|-----------------------|---------|
| `user_message` | `agents/services/orchestration/service.py` (8 sites HITL) | message brut de l'utilisateur |
| `summary` | `agents/tools/calendar_tools.py`, `agents/tools/mixins.py` | titre d'événement calendrier |
| `title` | `agents/tools/tasks_tools.py` | titre de tâche |
| `content` | `agents/tools/reminder_tools.py`, `agents/services/hitl/item_filter.py` | corps de rappel / item HITL |
| `new_content` / `original_content_preview` | `conversations/service.py` (`last_user_message_updated`) | message de conversation édité |
| `original_content` / `reformulated_intent` | `agents/services/orchestration/service.py`, `agents/services/hitl/resumption_strategies.py` | message original + demande d'édition HITL |
| `user_response` / `original_user_response` / `clarification_response` | `agents/services/hitl_classifier.py`, `agents/nodes/clarification_node.py`, `agents/nodes/planner_node_v3.py`, `agents/services/hitl/resumption_strategies.py` | réponse HITL brute + réponse de clarification |
| `original_filename` | `rag_spaces/service.py`, `rag_spaces/processing.py` (INFO), `attachments/llm_content.py` (WARNING) | nom de fichier uploadé (PII : « CV Jean Dupont.pdf ») |
| `exclude_criteria` | `agents/nodes/for_each_confirm_node.py`, `agents/services/hitl/item_filter.py`, `agents/services/orchestration/service.py` | texte d'exclusion FOR_EACH de l'utilisateur |

**Noms ambigus (`title`/`summary`/`content`)** : ils servent aussi de kwargs de
**construction d'objets** (`WikipediaResult`, `BraveSearchItem`, `ChatStreamChunk`,
`wrap_external_content`…) et, sur quelques sites web (`web_fetch_success`,
`wikipedia_search_success`), de contenu **public**. Le filet étant *basé sur le
nom de champ et n'agissant que sur les event dicts de log*, les kwargs de
construction ne sont pas affectés. Les rares sites logger publics loggent déjà
`url=`, ce qui rend le titre rédigé redondant. Règle pour l'avenir : un log de
contenu public qui a besoin de la valeur brute à INFO doit l'émettre à `DEBUG`
(filet désactivé) ou logger une longueur/booléen. Tests :
`test_pii_filter.py::TestContentFieldNetHardening`.


### 2ter. Credentials OAuth / liens signés — jamais en clair (SEC-012, audit 2026-07-13)

L'audit de sécurité du 2026-07-13 a relevé que des credentials à usage unique
fuyaient encore dans les logs, sous des formes que les jeux de champs ci-dessus
ne couvraient pas :

- le **state OAuth** (CSRF) logué brut sur ~34 sites (`core/oauth/flow_handler.py`,
  `domains/connectors/service.py`) ;
- les **URL de vérification / réinitialisation** loguées entières
  (`domains/auth/service.py`), leur token à usage unique dans la query string ;
- le **`state`** est aussi un nom de champ ambigu — il porte parfois l'état
  applicatif LangGraph (non sensible), donc une rédaction inconditionnelle
  casserait l'observabilité.

Réponse — le filtre PII central devient couvrant, sans toucher les sites d'appel :

| Cas | Traitement | Détail |
|-----|-----------|--------|
| `state` **token-like** (≥ 20 car. base64url, ex. `token_urlsafe(32)`) | **Fingerprint** `fp_<sha256[:12]>` | Non réversible, mais **corrélable** (init ↔ callback) sans exposer le secret. Un `state` court (« running ») ou un dict LangGraph est laissé intact. |
| Valeur d'un query-param sensible dans **toute URL loguée** (`?token=`, `&code=`, `state`, `code_verifier`, `client_secret`, …) | **Masquage de la valeur** (`token=[REDACTED]`), nom du paramètre conservé | Ancré sur une frontière `?`/`&` → un `code=200` en texte libre n'est jamais touché. |
| Champs PKCE / OAuth non ambigus : `code_verifier`, `code_challenge`, `client_secret`, `authorization_code`, `auth_code`, `oauth_state`, `id_token` | **`[REDACTED]`** (ajoutés à `SENSITIVE_FIELD_NAMES`) | — |

Défense en profondeur complémentaire : `auth/service.py` ne passe plus les URLs
signées de vérification/reset au logger (même masquées par le filtre).

C'est un **filet systémique** : les 34 sites `state=` sont couverts sans être
modifiés, et toute future URL signée loguée est neutralisée automatiquement.
Helpers : `fingerprint_secret()`, `sanitize_url_query()`. Tests :
`tests/unit/infrastructure/observability/test_pii_filter.py::TestSec012CredentialRedaction`
(fingerprint corrélable, state applicatif préservé, masquage URL, redaction PKCE,
sentinelle absente de bout en bout).



### 2quater. Ce qu'une ligne CITE, et le garde qui lit la valeur (ADR-317, 2026-09-24)

Le filet par nom de champ ne voyait ni ce qu'un texte d'erreur **cite**, ni un
contenu rangé sous un nom inconnu. Mesuré le 2026-09-24 (chaque appel de journal
de `src` au-dessus de DEBUG, valeur par valeur) : 438 valeurs portaient les mots
de la personne. Réponse en quatre couches ([ADR-317](../architecture/ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md)) :

| Couche | Où | Ce qu'elle fait |
|--------|----|-----------------|
| Source SQL | `infrastructure/database/session.py`, `errors.py`, `core/repository.py` | tout moteur `hide_parameters=True` (garde `test_sql_parameters_hidden_guard.py`) ; une erreur de base est journalisée par ses **faits** lus sur le pilote (`db_error`, `sqlstate`, `constraint`, `table`, `column`) ; le libellé `db_query_errors_total{error_type}` vient du SQLSTATE |
| Citations | `observability/quoted_content.py` | au-dessus de DEBUG, sur toute chaîne **et sur le traceback rendu** : `DETAIL`/`CONTEXT` de PostgreSQL, `[parameters: …]`, argument asyncpg, messages PostgreSQL qui citent leur entrée, `input_value=` de Pydantic (jusqu'au dernier marqueur de la ligne) — la contrainte, la table, la requête et la classe restent |
| URL | `pii_filter.sanitize_url_query` | au-dessus de DEBUG, les paramètres de recherche (`q`, `query`, `$search`, `srsearch`, `input`, `address`…) ; à **tous** les niveaux, les clés de fournisseur en query string (`key=` Google, `appid=` OpenWeatherMap), qu'une `HTTPStatusError` rend avec l'URL |
| Corps de fournisseur (2026-10-15) | `domains/voice/vendor_refusal.py`, clients HTTP | un refus quitte un client par ses **faits** : statut HTTP et code fournisseur borné, jamais un extrait de son corps. Les clients vocaux publient `details = {status_code, vendor_code}` et la forme d'une réponse illisible ; les connecteurs à clé API, Places, Routes et téléphonie conservent leurs statuts et catégories sans prose fournisseur. Le garde `test_vendor_body_excerpt_guard.py` refuse, dans tout module de `src` qui importe httpx ou aiohttp, une tranche d'un `.text` (directe ou par alias) hors ligne DEBUG, sans exemption restante. Les erreurs de transport conservent leur catégorie ; une réponse absente ne devient pas un refus HTTP inventé |
| Traces (2026-10-02) | `observability/tracing.py` (`_redact_request_target`) | l'instrumentation FastAPI nomme le span d'après le template mais enregistrait la cible CONCRÈTE : `http.target` portait le nom de la personne, `http.url` aussi la chaîne de requête (mesuré sur 0.65b0) ; les deux deviennent le template, `unmatched` hors route |
| Traces natives de FastAPI (2026-11-23) | `main.py` (`telemetry=`) | depuis la 0.142, FastAPI trace lui-même chaque requête, avec `url.path` — le chemin CONCRET — et `url.query`, sans la réécriture ci-dessus (mesuré sur 0.163.2 : le nom de la personne et le terme cherché dans les attributs du span). Il se tait tant que le middleware d'instrumentation est dans la pile, et se réveillerait le jour où `configure_tracing` échoue après avoir posé le fournisseur : l'application est donc construite avec `tracing`, `metrics`, `logs` et `auto_configure` à faux, pour que la trace d'une requête garde UNE porte (`TestFastApiNativeTelemetryIsShut`) |
| Libellés de métriques (2026-11-25) | `connectors/clients/operation_label.py` | le libellé `operation` de `connector_api_requests_total` et `connector_api_duration_seconds` nomme une ROUTE : chaque segment de ressource devient un marqueur. Un identifiant d'agenda Google EST une adresse (encodée `%40` dans le chemin) et passait tel quel : Prometheus gardait l'adresse de chaque personne dont l'agenda était lu, Grafana l'affichait (mesuré en production le 2026-11-25). Un segment qui porte `@` ou `%40` devient `{address}`, décidé par la valeur quel que soit le fournisseur ; le test lit le compteur après une vraie lecture d'agenda. L'API d'administration de Prometheus n'est pas ouverte : les séries déjà écrites sortent avec la rétention, sept jours après le déploiement |
| Noms | `CONTENT_FIELD_NAMES`, `_CONTENT_FIELD_SUFFIXES` | noms exacts ajoutés seulement quand AUCUNE ligne ne les emploie à autre chose (`query`, `topic`, `keyword`, `input`, `stdout`…) ; suffixes (`*_preview` sauf `*_id_preview`, `*_query`, `*_content`, `*_text`…) qui ne rédigent que du texte ou des listes — `has_content=True` ou `extra_body={…}` restent |
| Ingestion (2026-09-25) | `infrastructure/observability/promtail/promtail-config.yml` | les autres conteneurs écrivent du texte brut que ce filtre ne voit jamais : pendant un redémarrage de l'API, Next.js journalisait « Failed to proxy <url> » avec toute la query string proxifiée (le `?token=` du webhook Pub/Sub). Le collecteur (Grafana Alloy depuis le 2026-10-02, qui exécute ce même fichier) masque les MÊMES paramètres pour chaque ligne avant Loki : identifiants et coordonnées toujours, texte de recherche hors DEBUG (une ligne sans niveau compte comme au-dessus) ; seule la valeur est remplacée, arrêtée aussi à une barre oblique inverse (le collecteur lit les lignes de l'API échappées en JSON : manger le `\` d'un guillemet échappé casserait la ligne). `test_promtail_query_redaction_guard.py` tient ses deux listes égales à celles du filtre et fait tourner ses expressions contre `sanitize_url_query` sur un corpus ; le pipeline a d'abord été exécuté par Promtail 3.2.1 lui-même (`-dry-run -stdin`), puis par Alloy sur dev : les lignes du corpus, émises par un conteneur jetable, reviennent de Loki identiques au filtre (5 sur 5) |
| Serveur web (2026-12-26) | `apps/web/src/lib/server-log-redaction.ts`, posé par `src/instrumentation.ts` | le masque du collecteur protège Loki, pas le journal Docker du conteneur : 45 lignes de `lia-web-prod` y portaient encore le jeton du webhook en clair (mesuré le 2026-12-26). Le serveur Next remplace lui-même toute la query string d'une URL par `?[REDACTED]` dans tout ce qu'il écrit, sans liste de noms à tenir |

`STRUCTLOG_META_FIELDS` se réduit aux quatre champs d'enveloppe que la chaîne écrit
et qu'aucun appelant n'écrit (`event`, `logger`, `level`, `timestamp`) : aucun
processeur n'ajoute les paramètres d'appel, et `filename=` — un nom de pièce
jointe — contournait toutes les règles. Dans un traceback chaîné, le `DETAIL`
s'arrête à la jonction que Python écrit entre deux exceptions : les cadres de pile
de la suivante restent lisibles.

**Aux sites d'appel**, la convention est un **fait** à la place du texte :
`query_length=len(query)`, un identifiant (`interest_id`, `label_id`), l'hôte d'une
URL (`url_host=url_host(url)`, qui ne lève jamais — événements de sécurité et de navigation),
ou la ligne passe en DEBUG. Une sortie de modèle illisible passe par
`log_unreadable_text(logger, event, text, level=…)` (`observability/log_facts.py`) :
sa longueur au niveau voulu, ses mots sur une ligne DEBUG à part.

Les enveloppes communes de retry et de coupe-circuit conservent le type de
l'exception, les tentatives et les transitions, sans recopier sa prose dans les
logs opérationnels. L'exception d'origine reste disponible pour la classification
par l'appelant. Dans le navigateur, les diagnostics Firebase ne contiennent ni
corps de notification ni préfixe de jeton d'appareil ; les erreurs du SDK sont
journalisées par leur type et restent inchangées pour l'appelant. Le flux SSE
ne recopie pas un message malformé dans son avertissement de parsing. Ces
propriétés ont des tests avec des contenus privés sentinelles ; elles ne
constituent pas un audit de toutes les bibliothèques tierces du navigateur.

**Le garde** `tests/unit/test_log_content_guard.py` lit la VALEUR (AST sur `src`) :
refusée si c'est un aperçu tronqué d'autre chose qu'un identifiant, ou si ses
feuilles sont des mots de contenu (le DERNIER mot décide : `query_length` est une
longueur, `detection_query` une requête) ; le nom du champ ne compte que si la
valeur n'est pas déjà une métadonnée ; un `name=` nu doit dire de quel nom il
s'agit. Les exceptions sont écrites avec leur raison dans `ALLOWED` (borne
numérique, nom de l'espace système de FAQ, réglage d'instance, adresse configurée
par l'opérateur, type de média) ; une exception
qui ne correspond plus à aucune ligne fait échouer le test.

**Limites énoncées** : les messages de nos propres exceptions en général (30 sites
`raise` interpolent une valeur ; les cinq personnels ont été corrigés), les textes
d'erreur de fournisseurs hors formats reconnus, et un corps interpolé ENTIER que le
garde des extraits ne lit pas —, et le niveau DEBUG en production (les contenus y sont permis par la
politique).

#### Purge de l'historique Loki (2026-09-25)

Le correctif d'ADR-317 ne purgeait rien : Loki gardait sept jours de lignes écrites
avant lui.
Deux demandes de suppression ont été posées sur le compacteur de production
(`deletion_mode: filter-and-delete`) :

| Flux | Fenêtre | Pourquoi |
|------|---------|----------|
| `{container="lia-api-prod"}` | du début de la rétention au démarrage de l'image corrigée (2026-09-25T03:42:17Z) | toute ligne de l'API antérieure au correctif peut porter les mots d'une personne |
| `{container="lia-web-prod"} \|= "token="` | toute la rétention | le secret du webhook Pub/Sub, en clair dans « Failed to proxy » |

Une ligne supprimée disparaît des requêtes dès l'acceptation de la demande (mesuré :
dernière heure avant le correctif, 1 811 lignes → 0 ; l'heure suivante, 2 548 lignes
intactes ; 322 lignes web → 0), puis est effacée physiquement après la période
d'annulation de 24 h et la compaction suivante — le statut de la demande passe alors
de `received` à `processed`. Le déploiement avait recréé les deux conteneurs : les
journaux `json-file` de Docker des anciens sont partis avec eux. Le Loki de dev n'a
pas été purgé : sa rétention de sept jours l'efface d'elle-même.

Procédure (depuis l'hôte, lecture seule hormis la demande elle-même ; `start`/`end`
en secondes Unix). L'image de Loki n'embarque plus de shell depuis la 3.5.8 : l'API
s'appelle depuis le conteneur Prometheus, qui en garde un, par le réseau de la pile
(programme dépendances, lot 6 — procédure éprouvée sur Loki 3.7.8 : 204 puis
`received`) :

```bash
# Poser la demande (réponse 204) ; le compacteur la traite par tranches de 24 h
docker exec lia-prometheus-prod wget -qO- --post-data='' \
  'http://loki:3100/loki/api/v1/delete?query=<LogQL encodé>&start=<début>&end=<fin>'
# Suivre son statut (received → processed)
docker exec lia-prometheus-prod wget -qO- 'http://loki:3100/loki/api/v1/delete'
```

Vérifier sur une **fenêtre témoin** qui contient des lignes (la dernière heure après
la fenêtre supprimée) : une requête hors rétention répond aussi `success` avec zéro
série.

### 3. Regex Patterns (Industry Standards)

The patterns live in `apps/api/src/infrastructure/observability/pii_filter.py`, and only
there — a copy in this page had gone stale (it still showed the generic
`prefix_suffix` token shape removed for its false positives). What they catch:

| Family | Detection | Replacement |
|--------|-----------|-------------|
| E-mail | RFC 5322 simplified, local part ≤ 64 (linear): letters and digits of every script (`zoë@…`, `contact@café.fr`), masked shapes (`fir***@…`, `f…@m….test`), at any depth of any container (list, tuple, set); a field named for an address (`email`, `*_email`, `*_emails`) hashes its text whatever its shape, a count or a flag kept (2026-10-25) | `email_hash_<sha256 prefix>` |
| Phone | international format, `+` and country code required | `***-***-<last 4>` |
| Card, 16 digits | any 4-4-4-4 grouping, no Luhn check (masking a non-card costs nothing) | `****-****-****-<last 4>` |
| Card, Amex | 15 digits grouped 4-6-5, starting 34/37, **Luhn check required** (15 digits are also order numbers) | `****-****-****-<last 4>` |
| Provider keys | signature-prefixed only: Stripe, GitHub, OpenAI (`sk-`, `sk-proj-`), Anthropic (`sk-ant-`), Google API key (`AIza` + 35), Google OAuth access token (`ya29.`), JWT | `[REDACTED_TOKEN]` |
| Quoted credentials | a `Bearer` value (the scheme kept), an `api_key` / `x-api-key` / `apikey` value inside a string | `Bearer [REDACTED_TOKEN]`, `[REDACTED]` |

Each family has its false-positive corpus in
`apps/api/tests/unit/infrastructure/observability/test_pii_filter.py`
(`TestProviderKeysCardsAndTheirLookalikes`, amended 2026-10-13, ADR-317).

---

## Détection et classification PII

### 1. Classification par sensibilité

```mermaid
graph TB
    subgraph "Critical - REDACTED"
        Passwords[Passwords]
        APIKeys[API Keys]
        Tokens[OAuth Tokens]
        Secrets[Cryptographic Keys]
        CVV[Credit Card CVV]
    end

    subgraph "High - PSEUDONYMIZED"
        Emails[Email Addresses]
        FullNames[Full Names]
    end

    subgraph "Medium - MASKED"
        Phones[Phone Numbers]
        Cards[Credit Card Numbers]
        SSN[SSN/Passport]
    end

    subgraph "Low - SAFE"
        UserIDs[User IDs - UUID]
        RequestIDs[Request IDs]
        Timestamps[Timestamps]
        ErrorCodes[Error Codes]
    end

    style Critical fill:#FF6347
    style High fill:#FFD700
    style Medium fill:#87CEEB
    style Low fill:#90EE90
```

### 2. Taxonomie des transformations

| Type PII | Transformation | Exemple Input | Exemple Output | Justification |
|----------|----------------|---------------|----------------|---------------|
| **Password** | REDACT | `"secret123"` | `"[REDACTED]"` | Sécurité absolue |
| **API Key** | REDACT | `"sk_test_abc123..."` | `"[REDACTED]"` | Sécurité absolue |
| **Email** | PSEUDONYMIZE | `"user@example.com"` | `"email_hash_a1b2c3d4"` | Traçabilité + GDPR |
| **Phone** | MASK | `"+1-555-123-4567"` | `"***-***-4567"` | Identification partielle |
| **Credit Card** | MASK | `"4532 1234 5678 9010"` | `"****-****-****-9010"` | PCI-DSS compliance |
| **User ID (UUID)** | KEEP | `"123e4567-e89b..."` | `"123e4567-e89b..."` | Correlation identifier linked to an account; protect access |

Le hash d'un e-mail n'est pas salé : quiconque connaît l'adresse le recalcule.
Il ne sert donc qu'à corréler ce qui n'a pas d'identifiant (une connexion
refusée pour une adresse inconnue). Un événement de compte se journalise par
son `user_id` et jamais par son e-mail, effacement compris (ADR-317 ;
garde `tests/unit/domains/users/test_account_logs_carry_no_email_guard.py`).

### 3. Pseudonymization (SHA-256)

```python
# apps/api/src/infrastructure/observability/pii_filter.py

def pseudonymize_email(email: str) -> str:
    """
    Pseudonymize an email address using SHA-256 hash.

    The same input bytes produce the same correlation key without writing the
    address literally. An unkeyed digest can be matched against guessed or known
    addresses. Its public prefix is not a salt or a secret, and the output is not
    a guarantee of anonymity, encryption or regulatory compliance.

    Args:
        email: Email address to pseudonymize

    Returns:
        SHA-256 hash of the email (first 16 characters for readability)

    Example:
        >>> pseudonymize_email("user@example.com")
        "email_hash_b4c9a289323b21a0"

        >>> pseudonymize_email("user@example.com")  # Same email, same hash
        "email_hash_b4c9a289323b21a0"

        >>> pseudonymize_email("admin@example.com")  # Different email, different hash
        "email_hash_258d8dc916db8cea"
    """
    email_hash = hashlib.sha256(email.encode("utf-8")).hexdigest()[:16]
    return f"email_hash_{email_hash}"
```

**Avantages pseudonymization vs anonymization** :

```python
"""
Pseudonymization vs Anonymization (GDPR Perspective)

Pseudonymization (SHA-256 hash):
✅ Allows correlation (same email = same hash)
✅ Debugging possible (trace user journey)
✅ Can be reversed WITH additional info (lookup table)
✅ GDPR Article 32 recommends this
✅ Logs remain useful for analytics
❌ Still considered "personal data" under GDPR
❌ Must follow GDPR obligations (right to erasure, etc.)

Full Anonymization (remove all identifiers):
✅ No longer "personal data" under GDPR
✅ No GDPR obligations apply
❌ No correlation possible
❌ Debugging very difficult
❌ Logs lose significant value
❌ Irreversible (cannot recover original data)

Decision: Use Pseudonymization
- Better balance: security + utility
- Recommended by GDPR Article 32(1)(a)
- Allows debugging without exposing emails
"""
```

---

## Stratégies de filtrage

### 1. Field-Based Detection (Primary Strategy)

```python
# apps/api/src/infrastructure/observability/pii_filter.py

def sanitize_dict(data: dict[str, Any]) -> dict[str, Any]:
    """
    Recursively sanitize a dictionary using field-based detection.

    This function uses a conservative **field-based approach** to avoid false positives:
    1. Redacts values for known sensitive field names (passwords, tokens, secrets)
    2. Pseudonymizes fields named for an address (``email``, ``*_email``,
       ``*_emails``) whatever the value's shape (emails → hash)
    3. Masks phone field names (phones → last 4 digits)
    4. Recursively processes nested dictionaries and every container
       (lists, tuples, sets), at any depth
    5. Sanitizes string values for pattern-based PII detection (emails, tokens)

    This hybrid approach (field names + patterns) provides the best balance
    between security and avoiding false positives.

    Args:
        data: Dictionary to sanitize

    Returns:
        Sanitized dictionary with PII redacted

    Example:
        >>> data = {
        ...     "user_id": "123e4567-e89b-12d3-a456-426614174000",
        ...     "email": "user@example.com",
        ...     "password": "secret123",
        ...     "phone": "+1-555-123-4567",
        ...     "created_at": "2025-11-14T10:00:00Z"
        ... }
        >>> sanitized = sanitize_dict(data)
        >>> print(sanitized)
        {
            "user_id": "123e4567-e89b-12d3-a456-426614174000",  # Account-linked identifier
            "email": "email_hash_b4c9a289323b21a0",  # Pseudonymized
            "password": "[REDACTED]",  # Redacted
            "phone": "***-***-4567",  # Masked
            "created_at": "2025-11-14T10:00:00Z"  # Safe
        }
    """
    sanitized: dict[str, Any] = {}

    for key, value in data.items():
        key_lower = key.lower()

        # Check if field name is sensitive (case-insensitive)
        if key_lower in SENSITIVE_FIELD_NAMES:
            sanitized[key] = redact_value(value)
            continue

        # Check if field is a known PII field (email)
        if key_lower in PII_FIELD_NAMES and isinstance(value, str):
            sanitized[key] = pseudonymize_email(value)
            continue

        # Check if field is a known phone field
        if key_lower in PHONE_FIELD_NAMES and isinstance(value, str):
            sanitized[key] = mask_phone(value)
            continue

        # Recursively sanitize nested structures
        if isinstance(value, dict):
            sanitized[key] = sanitize_dict(value)
        elif isinstance(value, list):
            sanitized_list: list[Any] = [
                (
                    sanitize_dict(item)
                    if isinstance(item, dict)
                    else sanitize_string(item) if isinstance(item, str) else item
                )
                for item in value
            ]
            sanitized[key] = sanitized_list
        elif isinstance(value, str):
            # Sanitize string values for PII patterns (emails, tokens in free text)
            sanitized[key] = sanitize_string(value)
        else:
            # Keep non-string, non-dict, non-list values as-is
            sanitized[key] = value

    return sanitized
```

### 2. Pattern-Based Detection (Secondary Strategy)

```python
# apps/api/src/infrastructure/observability/pii_filter.py

def sanitize_string(text: str) -> str:
    """
    Sanitize a string by detecting and redacting PII patterns.

    This function scans text for common PII patterns (emails, phones, credit cards, tokens)
    and replaces them with redacted or pseudonymized versions.

    Use case: Free-text fields like error messages, log messages, stack traces.

    Args:
        text: Text to sanitize

    Returns:
        Sanitized text with PII redacted

    Example:
        >>> text = "Contact user@example.com or call +1-555-123-4567 with card 4532 1234 5678 9010"
        >>> sanitize_string(text)
        "Contact email_hash_b4c9a289323b21a0 or call ***-***-4567 with card ****-****-****-9010"

        >>> text = "Error: Failed to authenticate with token sk_test_abc123xyz789..."
        >>> sanitize_string(text)
        "Error: Failed to authenticate with token [REDACTED_TOKEN]"
    """
    # Replace emails with pseudonymized hashes
    text = EMAIL_PATTERN.sub(lambda m: pseudonymize_email(m.group(0)), text)

    # Mask phone numbers
    text = PHONE_PATTERN.sub(lambda m: mask_phone(m.group(0)), text)

    # Mask credit cards
    text = CREDIT_CARD_PATTERN.sub(lambda m: mask_credit_card(m.group(0)), text)

    # Redact generic tokens/API keys
    text = TOKEN_PATTERN.sub("[REDACTED_TOKEN]", text)

    return text
```

> Simplified illustration. The function as it runs also strips URL credentials,
> withholds quoted content above DEBUG, and masks Amex numbers (Luhn), quoted
> `Bearer` and `api_key` values — `pii_filter.py` is the reference, and the
> families are listed in § « Regex Patterns » above.

### 3. Recursive Sanitization (Nested Structures)

```python
"""
Recursive Sanitization Strategy

Challenge:
Log events often contain nested structures:
- Nested dictionaries (user.profile.email)
- Lists of dictionaries ([{user1}, {user2}])
- Mixed structures (complex objects)

Solution:
Recursive traversal with type checking:

1. Dict → sanitize_dict(value) recursively
2. List → [sanitize_item(item) for item in list]
3. String → sanitize_string(value) pattern-based
4. Other → keep as-is (int, bool, None, etc.)

Example:
    Input:
    {
        "event": "user_batch_created",
        "users": [
            {"email": "user1@test.com", "phone": "+1-555-111-1111"},
            {"email": "user2@test.com", "phone": "+1-555-222-2222"}
        ],
        "metadata": {
            "admin_email": "admin@test.com",
            "api_key": "sk_test_abc123"
        }
    }

    Output:
    {
        "event": "user_batch_created",
        "users": [
            {"email": "email_hash_a1b2c3d4", "phone": "***-***-1111"},
            {"email": "email_hash_b2c3d4e5", "phone": "***-***-2222"}
        ],
        "metadata": {
            "admin_email": "email_hash_c3d4e5f6",
            "api_key": "[REDACTED]"
        }
    }
"""
```

---

## Integration Structlog

### 1. Processor Chain Configuration

```python
# apps/api/src/infrastructure/observability/logging.py

def configure_logging() -> None:
    """
    Configure structlog with appropriate processors for environment.

    All environments: JSON output for log aggregation (Loki)
    """
    # Determine log level
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    # Shared processors for all environments
    shared_processors = [
        structlog.contextvars.merge_contextvars,  # Merge context variables
        structlog.stdlib.add_log_level,  # Add log level (INFO, ERROR, etc.)
        structlog.stdlib.add_logger_name,  # Add logger name (__name__)
        structlog.stdlib.PositionalArgumentsFormatter(),  # Format args
        structlog.processors.TimeStamper(fmt="iso"),  # ISO 8601 timestamp
        structlog.processors.StackInfoRenderer(),  # Render stack traces
        structlog.processors.format_exc_info,  # Format exceptions
        structlog.processors.UnicodeDecoder(),  # Decode unicode
        add_opentelemetry_context,  # Inject trace_id and span_id (correlation)
        add_pii_filter,  # ✅ CRITICAL: Filter PII before rendering (GDPR)
    ]

    # Always use JSON output for Loki parsing
    processors = shared_processors + [
        structlog.processors.dict_tracebacks,  # Dict format for tracebacks
        structlog.processors.JSONRenderer(),  # Final JSON rendering
    ]

    # Configure structlog
    structlog.configure(
        processors=processors,  # type: ignore[arg-type]
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
```

**⚠️ CRITICAL ORDERING** : Le `add_pii_filter` **DOIT** être placé **AVANT** `JSONRenderer` pour garantir que le PII est filtré avant sérialisation JSON.

```python
"""
Processor Chain Order (CRITICAL)

✅ CORRECT:
shared_processors = [
    ...,
    add_opentelemetry_context,  # Add trace_id, span_id
    add_pii_filter,  # ✅ Filter PII (BEFORE JSON rendering)
]
processors = shared_processors + [
    structlog.processors.JSONRenderer(),  # Render to JSON
]

❌ INCORRECT:
processors = [
    ...,
    structlog.processors.JSONRenderer(),  # Render to JSON FIRST
    add_pii_filter,  # ❌ TOO LATE! PII already in JSON string
]

Why order matters:
1. add_pii_filter operates on Python dicts (easy manipulation)
2. JSONRenderer converts dict to JSON string (final step)
3. After JSONRenderer, no more modifications possible
4. If PII filter runs after JSON rendering, it's too late
"""
```

### 1bis. La configuration précède l'import de l'application

La chaîne ci-dessus ne protège que ce qui est journalisé **après** `configure_logging()`.
Tout ce qui écrit avant, ou tout logger lié avant, garde les valeurs par défaut de
structlog : rendu console (que le collecteur de journaux ne sait pas parser), **aucun filtre de niveau,
aucun `add_pii_filter`**. Mesuré le 2026-09-23 : `main.py` importait toutes les routes
avant d'appeler `configure_logging()`, et les outils (singletons construits à l'import)
liaient leur logger dans `__init__` — des lignes DEBUG `tool_execution_started` avec les
paramètres d'appel partaient dans les logs de production à `LOG_LEVEL=INFO`.

Deux règles, chacune tenue par un test :

- **La configuration est le premier import applicatif de `main.py`** :
  `infrastructure/observability/logging_bootstrap.py` appelle `configure_logging()` à
  l'import (garde `tests/unit/test_logging_configured_first_guard.py`).
- **Un logger est lié au moment où il écrit, jamais stocké à la construction d'un
  singleton** : les deux classes de base des outils exposent `logger` comme une propriété
  (`_ToolLoggerMixin`, test `test_tool_logger_follows_configuration.py`).

Limite connue : l'étape `alembic upgrade head` de l'entrypoint est un processus séparé
qui importe les modèles sans configurer structlog ; elle imprime une fois par démarrage
de conteneur une trentaine de lignes d'enregistrement (types de contexte, outils) au
format console, sans donnée personnelle.

### 2. OpenTelemetry Correlation

```python
# apps/api/src/infrastructure/observability/logging.py

def add_opentelemetry_context(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """
    Inject OpenTelemetry trace context into structured logs.

    Automatically adds trace_id, span_id, and trace_flags from the current
    OpenTelemetry span context to enable logs-traces correlation in Grafana.

    Args:
        logger: The logger instance
        method_name: The name of the log method called
        event_dict: The event dictionary to be logged

    Returns:
        The event dictionary enriched with OpenTelemetry context

    Example log output:
        {
            "event": "router_decision",
            "trace_id": "135a20fdc30eaf9a5711c54d34d9db2b",  # ✅ Correlation
            "span_id": "5711c54d34d9db2b",
            "trace_flags": "01",
            "email": "email_hash_a1b2c3d4",  # ✅ PII filtered
            ...
        }

    Grafana Correlation:
    - Click trace_id in logs → Jump to Tempo trace
    - Click span_id → See specific span details
    - Full distributed tracing context
    """
    # Get current OpenTelemetry span
    span = trace.get_current_span()

    if span:
        span_context = span.get_span_context()

        # Only inject if we have a valid trace context
        if span_context.is_valid:
            # Format trace_id as 32-character hex string (128-bit)
            event_dict["trace_id"] = format(span_context.trace_id, "032x")

            # Format span_id as 16-character hex string (64-bit)
            event_dict["span_id"] = format(span_context.span_id, "016x")

            # Add trace flags (sampled or not)
            event_dict["trace_flags"] = format(span_context.trace_flags, "02x")

    return event_dict
```

### 3. PII Filter Processor

```python
# apps/api/src/infrastructure/observability/pii_filter.py

def add_pii_filter(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """
    Structlog processor to filter PII from log events.

    This processor is designed to be used in the structlog processing chain
    before the final renderer (JSONRenderer). It sanitizes the event dictionary
    by detecting and redacting PII.

    Args:
        logger: The logger instance
        method_name: The name of the log method called
        event_dict: The event dictionary to be logged

    Returns:
        Sanitized event dictionary with PII redacted

    Example log transformation:
        Input event_dict:
            {
                "event": "user_login",
                "email": "user@example.com",
                "password": "secret123",
                "phone": "+1-555-123-4567",
                "trace_id": "135a20fdc30eaf9a5711c54d34d9db2b"
            }

        Output event_dict:
            {
                "event": "user_login",
                "email": "email_hash_b4c9a289323b21a0",  # Pseudonymized
                "password": "[REDACTED]",  # Redacted
                "phone": "***-***-4567",  # Masked
                "trace_id": "135a20fdc30eaf9a5711c54d34d9db2b"  # Safe, preserved
            }

    Usage in structlog:
        >>> structlog.configure(
        ...     processors=[
        ...         ...,
        ...         add_pii_filter,  # Add before JSONRenderer
        ...         structlog.processors.JSONRenderer(),
        ...     ]
        ... )
    """
    # Sanitize the entire event dictionary
    return sanitize_dict(event_dict)
```

---

## Références GDPR et limites des contrôles

### 1. Articles GDPR concernés

Le [RGPD, notamment ses articles 4, 5, 25 et 32](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32016R0679),
fournit des références pour analyser ces mesures ; cette documentation ne constate
pas la conformité de LIA ou d'un déploiement. Un UUID de compte reste rattachable
à la personne. Une empreinte d'adresse n'est pas présumée anonyme : le
[CEPD distingue la pseudonymisation de l'anonymisation](https://www.edpb.europa.eu/topics/ai-and-technology/anonymisation-pseudonymisation_en).

| Mesure technique | Preuve à vérifier | Limite |
|------------------|-------------------|--------|
| Filtrage avant journalisation | Chaîne Structlog et tests des producteurs | Les formats inconnus et les bibliothèques tierces demandent une inspection propre |
| Empreinte d'adresse pour corrélation | `pseudonymize_email` dans `pii_filter.py` | Un hachage sans secret permet la comparaison avec des adresses candidates |
| Identifiants de compte et de trace | Champs conservés par le filtre | Leur corrélation peut identifier une personne ; accès et conservation restent à maîtriser |
| Séparation des logs et des traces | Configuration des collecteurs et de l'instrumentation | Ne prouve ni anonymisation ni conformité globale |

### 2. Data Minimization (Art. 5(1)(c))

```python
"""
GDPR Article 5(1)(c): Data Minimization

"Personal data shall be adequate, relevant and limited to what is necessary
in relation to the purposes for which they are processed."

Application dans LIA:

❌ BAD: Log full user object
logger.info("user_created", user={
    "id": "123e4567-e89b-12d3-a456-426614174000",
    "email": "user@example.com",  # PII
    "full_name": "John Doe",  # PII
    "phone": "+1-555-123-4567",  # PII
    "address": "123 Main St",  # PII
    "created_at": "2025-11-14T10:00:00Z"
})

✅ GOOD: Log minimal necessary data
logger.info("user_created",
    user_id="123e4567-e89b-12d3-a456-426614174000",  # Account-linked correlation identifier
    email_hash="email_hash_a1b2c3d4",  # Pseudonymized for correlation
    created_at="2025-11-14T10:00:00Z"  # Safe timestamp
)

Result in logs:
{
    "event": "user_created",
    "user_id": "123e4567-e89b-12d3-a456-426614174000",
    "email_hash": "email_hash_a1b2c3d4",  # ✅ Correlation possible
    "created_at": "2025-11-14T10:00:00Z",
    "trace_id": "135a20fdc30eaf9a5711c54d34d9db2b"
}

Benefits:
- Fewer literal personal fields copied into this example
- Correlation still possible (same email = same hash)
- Debugging enabled (trace user journey)
- The email is not written literally here; other producers still need inspection
"""
```

### 3. Pseudonymisation (Art. 32(1)(a))

```python
"""
GDPR Article 32(1)(a): Security of Processing - Pseudonymisation

"The controller and processor shall implement appropriate technical measures including:
(a) the pseudonymisation and encryption of personal data"

Why Pseudonymization (not full anonymization)?

Pseudonymization benefits:
✅ GDPR recommends this explicitly (Art. 32)
✅ Maintains utility (correlation possible)
✅ Reversible WITH additional info (lookup table)
✅ Allows debugging (trace user journey with email_hash)
✅ Reduces risk (hash instead of clear email)

Limits:
- Anonymisation and pseudonymisation have different purposes and risk models.
- A deterministic digest preserves correlation and can also enable re-identification.
- This implementation alone establishes no legal compliance or anonymity guarantee.

Implementation:
- SHA-256 hash (one-way cryptographic hash)
- First 16 characters for readability
- Prefix "email_hash_" for identification
- Consistent hashing (same email = same hash)

Example:
    user1@example.com → email_hash_b36a83701f1c3191
    user1@example.com → email_hash_b36a83701f1c3191 (same)
    user2@example.com → email_hash_2b3b2b9ce842ab8b (different)

Security:
- The public "email_hash_" label is added after hashing; it is not a salt.
- Known or guessed addresses can be hashed and matched against the digest.
- Protect access and retention; do not publish these identifiers as anonymous data.
"""
```

---

## Performance et optimisations

### 1. Benchmarks

```python
"""
PII Filtering Performance Benchmarks

Test environment:
- Python 3.14
- MacBook Pro M1 (8-core CPU)
- 1000 log events with PII

Results:

1. Field-Based Detection:
   - Average: 0.05ms per event
   - Throughput: 20,000 events/sec
   - CPU overhead: ~2%

2. Pattern-Based Detection (Regex):
   - Average: 0.15ms per event
   - Throughput: 6,666 events/sec
   - CPU overhead: ~5%

3. Combined (Hybrid):
   - Average: 0.08ms per event (field-based dominates)
   - Throughput: 12,500 events/sec
   - CPU overhead: ~3%

4. Nested Structures (5 levels deep):
   - Average: 0.25ms per event
   - Throughput: 4,000 events/sec
   - CPU overhead: ~8%

Conclusion:
- PII filtering overhead: <1% impact on total request latency
- Field-based detection very fast (O(1) lookup)
- Regex slower but acceptable (<0.2ms)
- Nested structures have higher cost (recursive traversal)

Recommendation:
- Use field-based detection for known fields (PRIMARY)
- Use pattern-based only for free-text (SECONDARY)
- Minimize nesting depth in log events (<3 levels)
"""
```

### 2. Optimisations appliquées

```python
"""
Performance Optimizations

1. Field Name Lookup (O(1) Set)
✅ Use set (not list) for field name lookup
   - SENSITIVE_FIELD_NAMES = {"password", "api_key", ...}
   - O(1) lookup instead of O(n) linear search
   - 10x faster for 20+ field names

2. Case-Insensitive Matching (Single Conversion)
✅ Convert field name to lowercase ONCE
   - key_lower = key.lower()
   - Check against lowercase set
   - Avoid repeated .lower() calls

3. Short-Circuit Evaluation
✅ Check field name BEFORE pattern matching
   - Field-based detection: 0.05ms (fast)
   - Pattern-based detection: 0.15ms (slower)
   - Skip regex if field matched (3x speedup)

4. Compiled Regex Patterns
✅ Pre-compile regex at module load time
   - EMAIL_PATTERN = re.compile(...) at import
   - Avoid re-compilation on every call
   - ~5x faster than runtime compilation

5. Type Checking Before Recursion
✅ Check isinstance() before recursive call
   - Skip non-dict/non-list values (int, bool, None)
   - Reduce unnecessary recursion depth
   - ~20% speedup for mixed-type events

6. String Substitution Chaining
✅ Chain regex substitutions (no intermediate strings)
   - text = PATTERN1.sub(lambda m: ..., text)
   - text = PATTERN2.sub(lambda m: ..., text)
   - Memory-efficient (in-place modification)
"""
```

### 3. Memory Footprint

```python
"""
Memory Usage Analysis

Test: 10,000 log events with PII filtering

Without PII Filtering:
- Memory: 15.2 MB (raw logs)
- Storage: JSON serialization ~15 MB

With PII Filtering:
- Memory: 15.8 MB (sanitized logs)
- Storage: JSON serialization ~14.5 MB (shorter strings)

Memory Overhead:
- +0.6 MB (4% increase)
- Temporary dict copies during sanitization
- String allocations for hashed emails

Storage Savings:
- -0.5 MB (3.3% reduction)
- "[REDACTED]" shorter than actual passwords
- "***-***-4567" shorter than full phone
- "email_hash_a1b2" comparable to full email

Net Impact:
- Memory: +4% (acceptable)
- Storage: -3% (slightly better)
- CPU: +3% (acceptable)

Conclusion:
PII filtering has minimal memory impact and provides
significant security benefits. Trade-off is very favorable.
"""
```

---

## Code complet annoté

### pii_filter.py (330 lignes)

Voir le fichier complet déjà détaillé dans [SECURITY.md](SECURITY.md#protection-des-données-sensibles).

Le code complet est disponible dans :
- [apps/api/src/infrastructure/observability/pii_filter.py](../../apps/api/src/infrastructure/observability/pii_filter.py)

Fonctions principales :
1. `pseudonymize_email(email: str) -> str` - Pseudonymization SHA-256
2. `mask_phone(phone: str) -> str` - Masquage téléphone (last 4 digits)
3. `mask_credit_card(card: str) -> str` - Masquage carte bancaire
4. `sanitize_string(text: str) -> str` - Pattern-based detection
5. `sanitize_dict(data: dict) -> dict` - Field-based detection + recursion
6. `add_pii_filter(logger, method_name, event_dict) -> dict` - Structlog processor

---

## Testing et validation

### 1. Test Suite complète

```python
# apps/api/tests/unit/test_pii_filter.py

"""
Unit tests for PII filtering in structured logs.

Test coverage:
- Email detection and pseudonymization ✅
- Phone number detection and masking ✅
- Credit card number detection and masking ✅
- Sensitive field redaction ✅
- Nested structure sanitization ✅
- Token/API key detection ✅
- Case-insensitive field matching ✅
- Edge cases (empty, None, numeric) ✅

The cases below illustrate properties to verify. They are not a current test
count or coverage measurement; use the actual test report for those values.
"""

class TestEmailPseudonymization:
    """Test email address pseudonymization."""

    def test_pseudonymize_email_generates_hash(self) -> None:
        """Test that email is converted to SHA-256 hash."""
        email = "user@example.com"
        result = pseudonymize_email(email)

        assert result.startswith("email_hash_")
        assert len(result) == 27  # "email_hash_" (11) + 16 hex chars

    def test_pseudonymize_email_is_consistent(self) -> None:
        """Test that same email produces same hash (for correlation)."""
        email = "user@example.com"
        result1 = pseudonymize_email(email)
        result2 = pseudonymize_email(email)

        assert result1 == result2  # ✅ Correlation possible

    def test_pseudonymize_email_different_for_different_emails(self) -> None:
        """Test that different emails produce different hashes."""
        email1 = "user1@example.com"
        email2 = "user2@example.com"
        result1 = pseudonymize_email(email1)
        result2 = pseudonymize_email(email2)

        assert result1 != result2  # ✅ Different hashes


class TestDictSanitization:
    """Test dictionary sanitization."""

    def test_sanitize_dict_with_nested_dict(self) -> None:
        """Test sanitization of nested dictionaries."""
        data = {
            "user": {
                "email": "user@example.com",
                "password": "secret",
                "profile": {
                    "phone": "+1-555-123-4567",
                    "created_at": "2025-11-14T10:00:00Z"
                }
            }
        }
        result = sanitize_dict(data)

        # Email pseudonymized
        assert "user@example.com" not in str(result["user"]["email"])
        assert "email_hash_" in result["user"]["email"]

        # Password redacted
        assert result["user"]["password"] == "[REDACTED]"

        # Phone masked
        assert result["user"]["profile"]["phone"] == "***-***-4567"

        # Timestamp preserved
        assert result["user"]["profile"]["created_at"] == "2025-11-14T10:00:00Z"

    def test_sanitize_dict_with_list(self) -> None:
        """Test sanitization of lists containing dictionaries."""
        data = {
            "users": [
                {"email": "user1@example.com", "password": "secret1"},
                {"email": "user2@example.com", "password": "secret2"},
            ]
        }
        result = sanitize_dict(data)

        for user in result["users"]:
            assert "example.com" not in str(user["email"])
            assert "email_hash_" in user["email"]
            assert user["password"] == "[REDACTED]"
```

### 2. Testing en environnement réel

```bash
# Test PII filtering in development

# 1. Start API with debug logging
export LOG_LEVEL=DEBUG
uvicorn src.main:app --reload

# 2. Trigger user creation with PII
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "testuser@example.com",
    "password": "SecurePassword123!",
    "full_name": "John Doe"
  }'

# 3. Check logs (should show filtered PII)
tail -f logs/app.log | jq '.email, .password'

# Expected output:
# "email_hash_b4c9a289323b21a0"  # ✅ Pseudonymized
# "[REDACTED]"  # ✅ Redacted
```

### 3. Validation checklist

```markdown
# PII Filtering Validation Checklist

## Email Filtering
- [ ] Email in field "email" → pseudonymized
- [ ] Email in free text → pseudonymized
- [ ] Same email → same hash (correlation)
- [ ] Different emails → different hashes

## Sensitive Fields
- [ ] Password → [REDACTED]
- [ ] API key → [REDACTED]
- [ ] Token → [REDACTED]
- [ ] Session ID → [REDACTED]

## Phone Numbers
- [ ] US format (+1-555-123-4567) → ***-***-4567
- [ ] International (+33 6 12 34 56 78) → ***-***-5678
- [ ] Phone in free text → masked

## Credit Cards
- [ ] Visa (4532 1234 5678 9010) → ****-****-****-9010
- [ ] Amex (3782 822463 10005) → ****-****-****-0005

## Nested Structures
- [ ] Nested dict (user.profile.email) → filtered
- [ ] List of dicts ([{user1}, {user2}]) → filtered
- [ ] Deep nesting (5+ levels) → filtered

## Edge Cases
- [ ] Empty string → preserved
- [ ] None values → handled correctly
- [ ] Numeric values → preserved
- [ ] Boolean values → preserved

## Performance
- [ ] PII filtering < 1% CPU overhead
- [ ] Memory footprint < 5% increase
- [ ] No blocking operations

## Technical protection checks (not a compliance attestation)
- [ ] Data minimization applied
- [ ] Pseudonymization used (not full anonymization)
- [ ] Correlation possible (email_hash)
- [ ] Inspect producer output for personal contents and document remaining limits
```

---

## Monitoring et alerting

### 1. Métriques Prometheus

```python
# proposition (non implémentée) — le filtrage PII réel vit dans src/infrastructure/observability/pii_filter.py

from prometheus_client import Counter, Histogram

# PII filtering metrics
pii_filter_applications_total = Counter(
    "pii_filter_applications_total",
    "Total number of PII filter applications",
    ["filter_type"],  # field_based, pattern_based
)

pii_items_filtered_total = Counter(
    "pii_items_filtered_total",
    "Total number of PII items filtered",
    ["pii_type"],  # email, phone, credit_card, password, token
)

pii_filter_duration_seconds = Histogram(
    "pii_filter_duration_seconds",
    "Duration of PII filtering operations",
    ["filter_type"],
    buckets=[0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1],  # Sub-millisecond precision
)
```

### 2. Alertes Grafana

```yaml
# proposition d'alerte (non déployée — noyau actif : ADR-119)

groups:
  - name: pii_security
    interval: 1m
    rules:
      - alert: PIIFilteringDisabled
        expr: absent(pii_filter_applications_total)
        for: 5m
        labels:
          severity: critical
          component: security
        annotations:
          summary: "PII filtering not operational"
          description: "PII filter has not recorded any applications in 5 minutes. This may indicate filtering is disabled or broken."

      - alert: PIILeakDetected
        expr: rate(pii_items_filtered_total{pii_type="email"}[5m]) == 0 AND rate(http_requests_total[5m]) > 0
        for: 10m
        labels:
          severity: warning
          component: security
        annotations:
          summary: "Potential PII leak - no emails filtered"
          description: "No emails have been filtered in 10 minutes despite HTTP traffic. Possible PII filtering bypass."

      - alert: PIIFilteringPerformanceDegraded
        expr: histogram_quantile(0.99, rate(pii_filter_duration_seconds_bucket[5m])) > 0.01
        for: 5m
        labels:
          severity: warning
          component: performance
        annotations:
          summary: "PII filtering performance degraded"
          description: "P99 PII filtering latency > 10ms. May impact request throughput."
```

### 3. Dashboard Grafana

```json
{
  "dashboard": {
    "title": "PII Filtering & Security",
    "panels": [
      {
        "title": "PII Items Filtered (by type)",
        "targets": [
          {
            "expr": "rate(pii_items_filtered_total[5m])",
            "legendFormat": "{{pii_type}}"
          }
        ],
        "type": "graph"
      },
      {
        "title": "PII Filtering Latency (P50/P95/P99)",
        "targets": [
          {
            "expr": "histogram_quantile(0.50, rate(pii_filter_duration_seconds_bucket[5m]))",
            "legendFormat": "P50"
          },
          {
            "expr": "histogram_quantile(0.95, rate(pii_filter_duration_seconds_bucket[5m]))",
            "legendFormat": "P95"
          },
          {
            "expr": "histogram_quantile(0.99, rate(pii_filter_duration_seconds_bucket[5m]))",
            "legendFormat": "P99"
          }
        ],
        "type": "graph"
      }
    ]
  }
}
```

---

## Troubleshooting

### Problème 1: PII visible dans les logs

**Symptôme** : Emails ou passwords visibles dans Grafana Logs.

**Cause possible** :
- PII filter mal positionné dans processor chain
- Field name non reconnu
- Pattern regex ne match pas

**Solution** :

```python
# Vérifier l'ordre des processors
# apps/api/src/infrastructure/observability/logging.py

shared_processors = [
    ...,
    add_opentelemetry_context,
    add_pii_filter,  # ✅ MUST be before JSONRenderer
]
processors = shared_processors + [
    structlog.processors.JSONRenderer(),  # Final rendering
]

# Si nouveau field name avec PII, ajouter à SENSITIVE_FIELD_NAMES
# apps/api/src/infrastructure/observability/pii_filter.py

SENSITIVE_FIELD_NAMES = {
    "password",
    "hashed_password",
    "new_field_name",  # ✅ Add here
    ...
}
```

### Problème 2: Performance dégradée après activation

**Symptôme** : Latence des requêtes augmentée de 10-20% après PII filtering.

**Cause** : PII filtering trop agressif ou nested structures trop profondes.

**Solution** :

```python
# 1. Vérifier la profondeur de nesting des log events
import sys

def measure_depth(obj, depth=0):
    if isinstance(obj, dict):
        return max([measure_depth(v, depth+1) for v in obj.values()] + [depth])
    elif isinstance(obj, list):
        return max([measure_depth(item, depth+1) for item in obj] + [depth])
    return depth

# Log event depth should be < 5 levels
depth = measure_depth(event_dict)
if depth > 5:
    logger.warning("log_event_too_deep", depth=depth)

# 2. Simplify log events (remove unnecessary nesting)
# ❌ BAD: Deep nesting
logger.info("user_created", user={
    "profile": {
        "contact": {
            "email": "user@example.com",  # 3 levels deep
        }
    }
})

# ✅ GOOD: Flat structure
logger.info("user_created",
    user_id="123",
    email_hash="email_hash_a1b2c3d4",  # 1 level
)
```

### Problème 3: Correlation impossible après pseudonymization

**Symptôme** : Impossible de suivre le parcours utilisateur dans les logs.

**Cause** : Email pseudonymized mais pas de user_id associé.

**Solution** :

```python
# ✅ GOOD: Always log user_id WITH email_hash for correlation
logger.info("user_action",
    user_id="123e4567-e89b-12d3-a456-426614174000",  # Primary ID
    email_hash="email_hash_a1b2c3d4",  # Secondary correlation
    action="login"
)

# Query in Grafana:
# {user_id="123e4567-e89b-12d3-a456-426614174000"} | json
# OR
# {email_hash="email_hash_a1b2c3d4"} | json

# Both queries will return the same log events (correlation works)
```

---

## Ressources

### Documentation interne

- [SECURITY.md](SECURITY.md) - Architecture de sécurité globale
- [OBSERVABILITY_AGENTS.md](OBSERVABILITY_AGENTS.md) - Observabilité complète
- [AUTHENTICATION.md](AUTHENTICATION.md) - BFF Pattern et sessions

### Standards et références

**GDPR**
- [GDPR Article 4(5) - Pseudonymisation](https://gdpr-info.eu/art-4-gdpr/)
- [GDPR Article 5 - Data Minimization](https://gdpr-info.eu/art-5-gdpr/)
- [GDPR Article 32 - Security of Processing](https://gdpr-info.eu/art-32-gdpr/)

**OWASP**
- [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
- [OWASP Data Protection Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Data_Protection_Cheat_Sheet.html)

**PCI-DSS**
- [PCI-DSS Requirement 3.4](https://www.pcisecuritystandards.org/) - Credit card masking

**RFC Standards**
- [RFC 5322 - Internet Message Format (Email)](https://tools.ietf.org/html/rfc5322)

### Outils de validation

```bash
# Scan de logs pour PII leaks (regex-based)
grep -E '\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b' logs/app.log

# Test pseudonymization consistency
python -c "
from src.infrastructure.observability.pii_filter import pseudonymize_email
email = 'test@example.com'
print(pseudonymize_email(email) == pseudonymize_email(email))
"

# Benchmark PII filtering performance
python -m pytest tests/unit/test_pii_filter.py --benchmark-only
```

---

**Dernière révision** : 2026-07-07
**Prochaine révision** : 2026-10-07 (tous les 3 mois)
**Responsable** : Security & Compliance Team

## Source « libellé Gmail » d'un espace RAG (ADR-262)

Suivre un libellé **copie du contenu personnel** : chaque fil qui le porte
devient un document Markdown de l'espace, stocké sous l'arborescence de
l'espace et découpé en chunks vectorisés comme n'importe quel document. Les
règles qui encadrent cette copie sont vérifiées par des tests, pas par une
convention :

| Règle | Où |
|---|---|
| Le choix est explicite et réversible : le libellé posé dans Gmail est l'opt-in, le libellé retiré est la suppression (au passage suivant) | `mail_sync.apply_history` |
| Le contenu des pièces jointes n'entre jamais dans un document ; seuls leurs **noms** sont rendus | `mail_render._render_message` |
| Le nom affiché du document est le **sujet**, jamais un participant : une liste de documents ne divulgue aucune adresse | `mail_render.document_name` |
| Aucun cache : un fil lu ici devient un fichier, jamais une entrée Redis — une copie de plus serait une surface de plus | ADR-262, décision 3 |
| Aucun sujet ni aucune adresse au niveau INFO ; les journaux ne portent que des identifiants et des compteurs | `mail_sync`, `mail_source_service` |
| Délier un libellé propose de supprimer les documents indexés ; supprimer l'espace ou le compte les supprime en cascade | `RAGMailSyncService.unlink_label` |

Le drapeau `RAG_SPACES_MAIL_SYNC_ENABLED` est **à false par défaut** : aucune
boîte aux lettres n'est recopiée parce qu'une version a été installée.
